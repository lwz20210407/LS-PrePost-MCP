"""Single-pair reference kinematics. Deliberately independent of a solver installation."""

import asyncio
import copy
import json

import numpy as np
import pytest

from examples.workflows import joint_constraint_rank as rank
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.domain.model import joint_checks


def joint(kind, centre=(0., 0., 0.), axis=(1., 0., 0.), other=(0., 1., 0.)):
    point = np.asarray(centre)
    values = [point, point, point + axis, point + (other if kind == "UNIVERSAL" else axis),
              point + other, point + other]
    return kind, values[:len(joint_checks.RULES[kind][0])]


@pytest.mark.parametrize("kind,expected", [
    ("SPHERICAL", 3), ("PLANAR", 3), ("UNIVERSAL", 4), ("CYLINDRICAL", 4),
    ("TRANSLATIONAL", 5), ("REVOLUTE", 5), ("LOCKING", 6),
])
def test_single_and_duplicate_passive_constraints(kind, expected):
    for copies in (1, 2):
        item = rank.rank_passive_group([joint(kind)] * copies)
        assert item == dict(rows=copies * expected, rank=expected, loose_rank=expected,
                            sensitive=False, remaining_local_dof=6 - expected)


@pytest.mark.parametrize("shift,scale", [(0., 1.), (-4e6, .002), (110., 20000.)])
def test_coaxial_revolutes_and_skew_axes_have_different_mobility(shift, scale):
    p = np.full(3, shift)
    x, y = (scale, 0., 0.), (0., scale, 0.)
    base = joint("REVOLUTE", p, x)
    for point, direction, free in [(p + x, x, 1), (p + y, x, 0), (p, y, 0)]:
        result = rank.rank_passive_group([base, joint("REVOLUTE", point, direction)])
        assert result["rows"] == 10 and result["remaining_local_dof"] == free


def test_four_collinear_spheres_are_redundant_and_leave_one_local_rotation():
    line = [joint("SPHERICAL", (i, i, i)) for i in range(4)]
    data = rank.rank_passive_group(line)
    assert (data["rows"], data["rank"], data["remaining_local_dof"]) == (12, 5, 1)
    line[-1] = joint("SPHERICAL", (3., 2., 3.))
    assert rank.rank_passive_group(line)["remaining_local_dof"] == 0


def test_mixed_axis_pair_and_off_axis_sphere():
    axis = joint("CYLINDRICAL")
    for point, expected in [((3., 0., 0.), 5), ((0., 3., 0.), 6)]:
        item = rank.rank_passive_group([joint("SPHERICAL", point), axis])
        assert (item["rows"], item["rank"]) == (7, expected)


def test_nearly_parallel_axes_do_not_claim_a_definite_mobility():
    a = joint("REVOLUTE")
    b = joint("REVOLUTE", axis=(1., 1e-5, 0.))
    item = rank.rank_passive_group([a, b])
    assert item["sensitive"] and item["remaining_local_dof"] is None
    assert (item["rank"], item["loose_rank"]) == (6, 5)


@pytest.mark.parametrize("group", [
    [], [("UNKNOWN", [])], [joint("ROTATIONAL_MOTOR")], [joint("TRANSLATIONAL_MOTOR")],
    [joint("UNIVERSAL", other=(2., 0., 0.))], [joint("REVOLUTE", axis=(0., 0., 0.))],
    [joint("SPHERICAL", centre=(0., float("nan"), 0.))], [("REVOLUTE", [[1., 2., 3.]])],
])
def test_unusable_local_group_fails_closed(group):
    with pytest.raises(ValueError):
        rank.rank_passive_group(group)


def model(tmp_path, count=4):
    body = ["*KEYWORD", "*NODE"] + [f"{i},{(i - 1) // 2},0,0" for i in range(1, 9)]
    body += ["*SET_NODE_LIST", "10", "1,3,5,7", "*SET_NODE_LIST", "11", "2,4,6,8",
             "*CONSTRAINED_NODAL_RIGID_BODY", "101,0,10", "102,0,11", "*CONSTRAINED_JOINT_SPHERICAL"]
    body += [["1,2", "3,4", "5,6", "7,8"][i % 4] for i in range(count)]
    file = tmp_path / "mechanism.k"
    file.write_text("\n".join([*body, "*END", ""]), encoding="ascii")
    return file


def test_read_only_host_check_and_exact_capped_prefix(tmp_path):
    source = model(tmp_path, 51)
    before = source.read_bytes()
    result = asyncio.run(rank.run(source, profile="compact"))
    assert result["checked"] == 51 and result["summary_count"] == 50 and result["local_only_count"] == 1
    assert result["check_model_ok"] and result["joint_warnings"] == {"joint_overconstrained": 1}
    pair, = result["passive_groups"]
    assert pair["warned"] and (pair["rows"], pair["rank"]) == (153, 5)
    assert source.read_bytes() == before and list(tmp_path.iterdir()) == [source]


def test_incomplete_or_inconsistent_checks_are_not_accepted(tmp_path):
    source = model(tmp_path)
    _, report, _ = rank.inspect(source)
    from ls_prepost_mcp.domain.model.operations import check_deck

    serialized = json.loads(json.dumps(check_deck(str(source), include_mesh=False), allow_nan=False))
    raw = JobResult(operation="check_model", backend="keyword-engine", status="succeeded",
                    data=serialized).model_dump(mode="json")
    assert rank.compare(raw, report)["checked"] == 4
    for change in ["warning", "identity", "error", "count"]:
        altered = copy.deepcopy(raw)
        data = altered["data"]
        if change == "warning":
            data["warnings"].clear()
        elif change == "identity":
            data["joints"]["summary"][0]["nodes"]["n1"] = 7
        elif change == "count":
            data["joints"]["checked"] += 1
        else:
            data["errors"].append(dict(kind="joint_side_split", count=1))
            data["ok"] = False
        with pytest.raises(ValueError, match="MCP"):
            rank.compare(altered, report)


def test_suspicious_nodes_owners_and_motor_records_are_counted_separately(tmp_path):
    _, report, _ = rank.inspect(model(tmp_path))
    first, second, third, fourth = report["joints"]
    first["body_a"] = first["body_b"]
    second["body_a"] = [("cnrb", 101), ("cnrb", 999)]
    third["constrained_dof"] = None
    report["warnings"].clear()
    ids = np.arange(1, 9)
    data = rank.project(report, ids, np.zeros((8, 3)))
    assert data["excluded_checked"] == dict(same_body=1, ambiguous_owner=1, motor=1, single=1)
    assert data["passive_groups"] == []
    second["body_a"] = ("cnrb", 101)
    report["warnings"].append({**fourth, "kind": "joint_nodes_not_coincident"})
    pair, = rank.project(report, ids, np.zeros((8, 3)))["passive_groups"]
    assert pair["status"] == "offset_nodes" and "rank" not in pair
    report["warnings"].clear()
    with pytest.raises(ValueError, match="Undefined joint node"):
        rank.project(report, np.delete(ids, 6), np.zeros((7, 3)))


def test_unsupported_include_or_blank_model_is_rejected_before_mcp(tmp_path):
    source = tmp_path / "input.k"
    source.write_text("*KEYWORD\n*END\n", encoding="ascii")
    with pytest.raises(ValueError, match="No joint"):
        rank.inspect(source)
    source.write_text("*KEYWORD\n*INCLUDE\nmissing.k\n*END\n", encoding="ascii")
    with pytest.raises(ValueError):
        rank.inspect(source)
