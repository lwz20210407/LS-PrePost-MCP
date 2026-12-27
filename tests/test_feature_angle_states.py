"""G03. Hand-computable, reordered Tri3/Quad4 meshes for state-dependent angle propagation."""

import asyncio
import csv

import numpy as np
import pytest

from examples.workflows import feature_angle_states as flow
from ls_prepost_mcp.domain.model import KeywordDeck
from tests.test_feature_angle import MODEL


@pytest.fixture
def pair(tmp_path):
    pytest.importorskip("ansys.dyna.core")
    path = tmp_path / "panels.k"
    path.write_text(MODEL, encoding="ascii")
    nodes, tail = MODEL.split("*NODE\n")[1].split("*PART\n", 1)
    points = np.asarray([row.split(",") for row in nodes.splitlines()][::-1], dtype=float)
    ids, xyz = points[:, 0].astype(np.int64), points[:, 1:]
    current = xyz.copy()
    # Bring the inclined panel into the horizontal plane. The vertical panels remain upright.
    current[np.isin(ids, [3, 6]), 2] = 0
    rows = tail.split("*ELEMENT_SHELL\n", 1)[1].split("*END", 1)[0].splitlines()
    cells = np.asarray([r.split(",") for r in rows[::-1]], dtype=np.int64)
    cells[cells[:, -1] == 0, -1] = cells[cells[:, -1] == 0, -2]
    arrays = dict(node_ids=ids, node_coordinates=xyz, timesteps=np.array([0., .5]),
                  node_displacement=np.stack((xyz, current)), part_ids=np.array([20, 10]),
                  element_shell_ids=cells[:, 0], element_shell_part_indexes=(cells[:, 1] == 10).astype(int),
                  element_shell_node_indexes=15 - cells[:, 2:])
    return KeywordDeck.load(path), arrays


def test_shape_change_local_angle_and_part_cut(pair):
    plans, _ = flow.plan(*pair, 2, 101, 20., [10, 20])
    keyword, reference, current = (plans[k] for k in ("keyword", "reference", "deformed"))
    assert keyword["shell_ids"] == reference["shell_ids"] == [101]
    assert current["shell_ids"] == [101, 202]
    assert current["node_ids"] == [1, 2, 3, 4, 5, 6]
    assert current["edges"]["angle_cut"] == 1 and current["scope_count"] == 7
    plans, _ = flow.plan(*pair, 2, 101, 90., [10])
    assert plans["deformed"]["shell_ids"] == [101, 202]
    assert plans["deformed"]["edges"]["part_cut"] == 1
    plans, _ = flow.plan(*pair, 2, 101, 90., [10, 20])
    assert plans["deformed"]["shell_ids"] == [101, 202, 303, 304]
    assert plans["deformed"]["faces"][304] == [3, 8, 6, 6]


def test_empty_clip_keeps_the_angle_and_part_scope_and_never_runs_unfiltered_results(pair, monkeypatch):
    plans, _ = flow.plan(*pair, 2, 101, 45., [10], [1, 0, .4, 2, 1, .6])
    assert plans["reference"]["shell_ids"] == [202]
    current = plans["deformed"]
    assert not current["shell_ids"] and not current["node_ids"] and current["grown_count"] == 2
    operands = current["selector"]["predicate"]["operands"]
    assert operands[0] == dict(kind="parts", ids=[10])
    assert operands[1] == dict(kind="ids", ids=[101, 202])
    assert operands[2]["kind"] == "box"
    monkeypatch.setattr(flow, "call", lambda *a, **k: pytest.fail("Must not request a full field"))
    assert asyncio.run(flow.field(None, None, None, current, None, None)) == {
        "status": "empty_selection", "job_id": None, "rows": []}


@pytest.mark.parametrize("seed,angle,parts,state", [
    (True, 5, [10], 2), (101, 5, [20], 2), (101, 5, [10, 12], 2), (101, 5, [], 2),
    (101, 5, [10, 10], 2), (101, 5, [10], True), (101, 5, [10], 0), (101, 5, [10], 3),
    (101, True, [10], 2), (101, -1, [10], 2), (101, float("nan"), [10], 2),
])
def test_reject_ambiguous_or_invalid_scope(pair, seed, angle, parts, state):
    with pytest.raises(ValueError):
        flow.plan(*pair, state, seed, angle, parts)


def test_invalid_deformed_geometry_is_not_replaced_with_reference(pair):
    deck, arrays = pair
    arrays["node_displacement"][1, 0] = arrays["node_displacement"][1, 2]
    with pytest.raises(ValueError, match="Degenerate"):
        flow.plan(deck, arrays, 2, 303, 5., [20])
    arrays["node_displacement"][1, 0] = np.nan
    with pytest.raises(ValueError, match="coordinate"):
        flow.plan(deck, arrays, 2, 303, 5., [20])


def stress_pair(pair):
    deck, arrays = pair
    frames, _ = flow.plan(deck, arrays, 2, 101, 20., [10])
    sample = dict(arrays, timesteps=np.array([.5]), element_shell_stress=np.arange(84).reshape(1, 7, 2, 6),
                  element_shell_is_alive=np.array([[1, 1, 1, 1, 1, 0, 1]]))
    return frames["deformed"], arrays, sample


@pytest.mark.parametrize("change", ["time", "slots", "alive", "ids", "nan", "bool", "outside"])
def test_stored_slot_rejects_wrong_axis_ids_and_undefined_values(pair, change):
    current, arrays, sample = stress_pair(pair)
    if change == "time":
        sample["timesteps"] = np.array([.7])
    if change == "slots":
        sample["element_shell_stress"] = sample["element_shell_stress"][:, :-1]
    if change == "alive":
        sample.pop("element_shell_is_alive")
    if change == "ids":
        sample["element_shell_ids"] = sample["element_shell_ids"][::-1]
    if change == "nan":
        sample["element_shell_stress"] = sample["element_shell_stress"].astype(float)
        sample["element_shell_stress"][0, 0, 1, 0] = np.nan
    point = True if change == "bool" else 3 if change == "outside" else 2
    with pytest.raises(ValueError):
        flow.stored_values(current, arrays, sample, "sxx", point)


@pytest.mark.parametrize("change", [None, "wrong_part", "wrong_scope", "point", "value", "flag", "duplicate", "state"])
def test_q03_checks_entire_part_before_publishing_selected_rows(pair, tmp_path, monkeypatch, change):
    current, arrays, sample = stress_pair(pair)
    stored = flow.stored_values(current, arrays, sample, "sxx", 2)
    assert stored["values"] == {662: (6, True), 559: (18, True), 443: (30, True), 202: (66, False), 101: (78, True)}

    async def mock(session, profile, operation, **args):
        assert operation == "extract_field" and args["part_ids"] == [10]
        assert args["mask"] == "all" and args["stored_point"] == args["state"] == 2 and not args["native_check"]
        data = dict(family="shell", quantity="sxx", units="as_stored", state=2, time=.5, mask="all", part_ids=[10],
                    sampling=dict(index=2, count=2), row_count=5, ids=[559, 101, 202, 662, 443],
                    values=[18., 78., 66., 6., 30.], alive=[True, True, False, True, True])
        if change == "wrong_part":
            data["part_ids"] = [20]
        if change == "wrong_scope":
            data["ids"][-1] = 303
        if change == "point":
            data["sampling"]["index"] = 1
        if change == "value":
            data["values"][-1] = 19.
        if change == "flag":
            data["alive"][2] = True
        if change == "duplicate":
            data["ids"][-1] = 101
        if change == "state":
            data["state"] = 1
        return dict(operation=operation, status="succeeded", job_id="field", backend=flow.lb.backend(), data=data,
                    checks=[dict(name=k, status="passed") for k in ("inputs_unchanged", "mask_policy_applied")])

    monkeypatch.setattr(flow, "call", mock)
    pending = flow.field(None, "compact", tmp_path / "d3plot", current, stored, tmp_path)
    if change:
        with pytest.raises(ValueError):
            asyncio.run(pending)
        assert not (tmp_path / "selected-shells.csv").exists()
    else:
        result = asyncio.run(pending)
        assert result["part_rows"] == 5 and [r["shell_id"] for r in result["rows"]] == [101, 202]
        with (tmp_path / result["csv"]).open(newline="", encoding="utf8") as stream:
            assert list(csv.reader(stream)) == [["shell_id", "part_id", "value", "alive"],
                                                ["101", "10", "78.0", "True"], ["202", "10", "66.0", "False"]]


@pytest.mark.parametrize("change", [None, "part_id", "node_ids", "node_coordinates", "entity_id", "state",
                                    "predicate", "stored_sampling", "value", "alive", "unconfirmed", "warning"])
def test_g04_cross_checks_selected_connectivity_coordinates_and_scalar(pair, monkeypatch, change):
    frame, arrays, sample = stress_pair(pair)
    stored = flow.stored_values(frame, arrays, sample, "sxx", 2)

    async def mock(session, profile, operation, **args):
        request = args["selector"]
        assert request == frame["selector"] and args["stored_point"] == 2 and args["quantity"] == "sxx"
        rows = []
        for uid in frame["shell_ids"]:
            value, alive = stored["values"][uid]
            face = frame["faces"][uid]
            sampled = dict(quantity="sxx", units="as_stored", state=2, time=.5, deletion_status="stored",
                           value=value, alive=alive, stored_sampling=dict(index=2, count=2))
            rows.append(dict(entity_id=uid, part_id=10, node_ids=face, result=sampled,
                             node_coordinates=[frame["xyz"][n] for n in face]))
        data = dict(source_kind="d3plot", configuration="deformed", read_only=True, validity="all", state=2,
                    entity_type="shell", state_time=.5, part_id_scope="stored_user_ids", count=len(rows),
                    entities=rows, predicate=request["predicate"])
        if change == "node_ids":
            rows[0][change] = [1, 1, 1, 1]
        elif change in rows[0]:
            rows[0][change] = -1
        if change in data:
            data[change] = -1
        if change in ("value", "alive"):
            rows[0]["result"][change] = -1
        if change == "stored_sampling":
            rows[0]["result"][change] = dict(index=1, count=2)
        if change == "unconfirmed":
            data["part_id_scope"] = "unconfirmed_title_ids"
        warnings = ["other"] if change == "warning" else sorted(flow.ALLOWED["d3plot"])
        return dict(operation=operation, status="partial", warnings=warnings, job_id="query", backend=flow.lb.backend(),
                    data=data, checks=[dict(name="input_bytes_unchanged", status="passed")])

    monkeypatch.setattr(flow, "call", mock)
    pending = flow.identify(None, "full", "d3plot", "d3plot", frame, stored)
    if change:
        with pytest.raises(ValueError):
            asyncio.run(pending)
    else:
        job = asyncio.run(pending)
        assert job["count"] == 2 and job["status"] == "partial"
