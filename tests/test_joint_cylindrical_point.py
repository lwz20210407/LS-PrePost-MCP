"""R17 Vol I, page 10-62. A single non-rigid node may slide on a rigid axis."""
import pytest

from ls_prepost_mcp.domain.model import KeywordDeck, joint_checks
from ls_prepost_mcp.domain.model.operations import check_deck


def slider(tmp_path, *, card="1,2,0,4", axis="10", x="0", body="2,4,5,6", extra="", repeat=1):
    lines = [
        "*KEYWORD", "*NODE", f"1,{x},0,0", "2,0,0,0", "3,0,0,10", f"4,0,0,{axis}",
        "5,0,1,0", "6,1,0,0", "7,1,1,2", "8,1,2,3", "9,1,4,5",
        "*SET_NODE_LIST", "10", body, "*CONSTRAINED_NODAL_RIGID_BODY", "101,0,10",
        *extra.splitlines(),
    ]
    for jid in range(7, 7 + repeat):
        lines += ["*CONSTRAINED_JOINT_CYLINDRICAL_ID", f"{jid:10}slider", card]
    lines.append("*END")
    path = tmp_path / "slider.k"
    path.write_bytes(("\n".join(lines) + "\n").encode("ascii"))
    raw = path.read_bytes()
    result = joint_checks.check_joints(KeywordDeck.load(path))
    assert path.read_bytes() == raw
    return path, result


def other(nodes):
    return f"*SET_NODE_LIST\n20\n{nodes},7,8,9\n*CONSTRAINED_NODAL_RIGID_BODY\n102,0,20"


@pytest.mark.parametrize("card", ["1,2,0,4", "1,2,,4", f"{1:10}{2:10}{0:10}{4:10}", f"{1:10}{2:10}{'':10}{4:10}"])
def test_n3_zero_or_blank_uses_the_axis_of_n2_and_n4(tmp_path, card):
    path, result = slider(tmp_path, card=card)
    assert not result["errors"] and not result["warnings"] and not result["unverified"]
    row, = result["joints"]
    assert row["kind"] == "CYLINDRICAL" and row["jid"] == 7
    assert row["body_a"] is None and row["body_b"] == ("cnrb", 101)
    assert row["nodes"] == dict(n1=1, n2=2, n4=4)
    assert row["constrained_dof"] == 2 and row["free"] == ["translation along the N2-N4 axis"]
    raw = path.read_bytes()
    report = check_deck(str(path), include_mesh=True)
    assert not report["errors"] and report["joints"]["checked"] == 1
    assert report["joints"]["summary"] == [row]
    assert path.read_bytes() == raw


@pytest.mark.parametrize("kwargs,kind,nodes", [
    (dict(body="2,5,6", extra=other(4)), "joint_side_split", [2, 4]),
    (dict(body="2,5,6"), "joint_node_not_on_rigid_body", [4]),
    (dict(body="4,5,6"), "joint_node_not_on_rigid_body", [2]),
    (dict(extra=other(4)), "joint_node_multiple_bodies", [4]),
    (dict(extra=other(2)), "joint_node_multiple_bodies", [2]),
    (dict(body="1,2,4,5,6", extra=other(1)), "joint_node_multiple_bodies", [1]),
])
def test_missing_split_and_conflicting_axis_owners_name_real_nodes(tmp_path, kwargs, kind, nodes):
    _, report = slider(tmp_path, **kwargs)
    assert not report["joints"] and not report["unverified"]
    item, = report["errors"]
    assert item["kind"] == kind and item["nodes"] == nodes and item["jid"] == 7
    if kind == "joint_side_split":
        assert item["owners"] == {2: [("cnrb", 101)], 4: [("cnrb", 102)]}
        assert "even (B)" in item["message"] and "N1" not in item["message"]


@pytest.mark.parametrize("kwargs,code,text", [
    (dict(axis="0"), "joint_zero_axis", "N2 and N4"),
    (dict(card="1,2,0,2"), "joint_zero_axis", "N2 and N4"),
    (dict(card="1,2,0,0"), "joint_nodes_missing", "n4"),
    (dict(card="1,0,0,4"), "joint_nodes_missing", "n2"),
    (dict(card="0,2,0,4"), "joint_nodes_missing", "n1"),
    (dict(x="0.11"), "joint_nodes_not_coincident", "N1 and N2"),
])
def test_remaining_pair_and_axis_are_still_mandatory(tmp_path, kwargs, code, text):
    _, report = slider(tmp_path, **kwargs)
    assert not report["joints"]
    detail, = report["errors"]
    assert detail["kind"] == code and text in detail["message"]


def test_gap_scales_with_rigid_axis_and_other_deck_nodes_do_not_set_the_tolerance(tmp_path):
    _, result = slider(tmp_path, x="0.0005", axis="1")
    assert len(result["joints"]) == 1 and not result["errors"]
    warning, = result["warnings"]
    assert warning["kind"] == "joint_nodes_not_coincident" and warning["pair"] == [1, 2]
    assert "N2" in warning["message"] and "N4" in warning["message"]


def test_unread_ownership_and_missing_positions_are_not_treated_as_free_points(tmp_path):
    for kwargs in (dict(card="1,2,0,99"), dict(extra="*CONSTRAINED_NODAL_RIGID_BODY\n108,0,999")):
        _, report = slider(tmp_path, **kwargs)
        assert report["unverified"] and not report["joints"] and not report["errors"]


def test_n1_on_a_separate_rigid_body_is_not_confirmed_as_a_nonrigid_point(tmp_path):
    path, result = slider(tmp_path, extra=other(1))
    assert not result["joints"] and not result["errors"]
    reason, = result["unverified"]
    assert "N1" in reason["reason"]
    report = check_deck(str(path), include_mesh=False)
    assert not report["complete"] and not report["joints"]["checked"]


def test_n1_on_the_axis_body_is_not_a_mobile_point(tmp_path):
    _, result = slider(tmp_path, body="1,2,4,5,6")
    assert not result["joints"] and not result["errors"]
    notice, = result["warnings"]
    assert notice["kind"] == "joint_same_body" and notice["body"] == ("cnrb", 101)


def test_node_axis_form_is_not_a_pair_of_rigid_bodies(tmp_path):
    _, result = slider(tmp_path, repeat=4)
    assert not result["errors"] and not result["warnings"] and not result["unverified"]
    assert [r["jid"] for r in result["joints"]] == [7, 8, 9, 10]


def test_four_node_cylinder_still_requires_both_rigid_sides(tmp_path):
    _, ordinary = slider(tmp_path, card="1,2,3,4", extra=other("1,3"))
    assert not ordinary["errors"] and not ordinary["warnings"] and not ordinary["unverified"]
    row, = ordinary["joints"]
    assert (row["body_a"], row["body_b"]) == (("cnrb", 102), ("cnrb", 101))
    assert row["constrained_dof"] == 4 and row["free"] == list(joint_checks.FREE["CYLINDRICAL"])
    _, invalid = slider(tmp_path, card="1,2,3,4", extra=other(3))
    issue, = invalid["errors"]
    assert issue["kind"] == "joint_node_not_on_rigid_body" and issue["nodes"] == [1]


@pytest.mark.parametrize("merge", [False, True])
def test_real_elastic_brick_corner_on_a_merged_or_single_rigid_axis(tmp_path, merge):
    pytest.importorskip("ansys.dyna.core")
    from tests.test_keyword_engine_joints import _deck

    lines = [
        "*NODE", f"{209:8}{30.:16}{-5.:16}{-10.:16}", f"{210:8}{30.:16}{-5.:16}{10.:16}",
        "*CONSTRAINED_EXTRA_NODES_NODE", f"{2:10}{209:10}{0:10}",
        "*CONSTRAINED_EXTRA_NODES_NODE", f"{2:10}{210:10}{0:10}",
    ]
    if merge:
        lines.extend(["*CONSTRAINED_EXTRA_NODES_NODE", f"{1:10}{209:10}{0:10}",
                      "*CONSTRAINED_RIGID_BODIES", f"{2:10}{1:10}"])
    lines.extend(["*CONSTRAINED_JOINT_CYLINDRICAL_ID", f"{7:10}elastic pin", f"{201:10}{209:10}{0:10}{210:10}"])
    path = _deck(tmp_path, extra="\n".join(lines), deformable=True)
    before = path.read_bytes()
    result = check_deck(str(path), include_mesh=True)
    assert result["ok"] and result["complete"] and result["joints"]["checked"] == 1
    row, = result["joints"]["summary"]
    assert row["nodes"] == dict(n1=201, n2=209, n4=210)
    assert row["body_a"] is None and row["body_b"] == ("part", 2)
    assert before == path.read_bytes()
