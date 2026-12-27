"""P05 plate projections on generated data. No external decks or native executable required."""

import asyncio
from copy import deepcopy

import numpy as np
import pytest

from examples.workflows import plate_loads as plate


def test_independent_lattice_and_disjoint_targets():
    xyz = np.array([[x*.012, y*.012, 0.] for y in range(21) for x in range(31)])
    fixed = np.flatnonzero(xyz[:, 0] == 0.) + 1
    driven = np.flatnonzero((xyz[:, 0] > .359) & (xyz[:, 1] > 0.) & (xyz[:, 1] < .24)) + 1
    center = np.flatnonzero(np.linalg.norm(xyz - [.18, .12, 0.], axis=1) < 1e-5) + 1
    assert [ids.tolist() for ids in (fixed, driven, center)] == [plate.TARGETS[i] for i in (3, 4, 5)]
    assert len(set([*fixed, *driven, *center, 131, 651])) == 43
    assert [s["count"] for s in plate.verify_sets(plate.TARGETS).values()] == [1, 2, 21, 19, 1]


def test_shared_curve_uses_an_unoccupied_id_and_cannot_be_changed_by_a_caller():
    edits = plate.build_edits("m-kg-s")
    assert [row["kind"] for row in edits] == ["spc", "prescribed_motion", "nodal_load", "gravity"]
    assert edits[1]["curve"]["points"] == plate.RAMP
    assert edits[2]["curve"] == edits[3]["curve"] == {"lcid": 2}
    edits[1]["curve"]["points"][1][1] = 7.
    edits[0]["target"]["selector"].clear()
    assert plate.RAMP[1][1] == .5 and plate.SELECTORS[3]["entity_type"] == "node"


@pytest.mark.parametrize("units", ["", "mm-t-s", "SI", None])
def test_explicit_assumption_required(units):
    with pytest.raises(ValueError, match="Declare"):
        plate.build_edits(units)


def test_another_plate_with_matching_length_is_rejected(tmp_path):
    src = tmp_path / "frf_plate_damping.k"
    src.write_bytes(b" " * 100266)
    with pytest.raises(ValueError, match="unmodified"):
        asyncio.run(plate.run(src, tmp_path.parent / "unpublished", "m-kg-s"))


@pytest.mark.parametrize("sid,what", [(1, "bool_id"), (2, "order"), (3, "missing"), (4, "duplicate"), (5, "node")])
def test_changed_set_rejected(sid, what):
    sets = deepcopy(plate.TARGETS)
    if what == "bool_id":
        sets[True] = sets.pop(1)
    if what == "order":
        sets[sid].reverse()
    if what == "missing":
        sets.pop(sid)
    if what == "duplicate":
        sets[sid].append(sets[sid][0])
    if what == "node":
        sets[sid] = [325]
    with pytest.raises(ValueError, match="Changed set"):
        plate.verify_sets(sets)


@pytest.mark.parametrize("keyword,field,value", [
    ("*BOUNDARY_SPC_SET", "dofrz", 0), ("*BOUNDARY_SPC_SET", "cid", False),
    (plate.MOTION, "dof", 2), (plate.MOTION, "vad", 1), (plate.MOTION, "lcid", 1),
    (plate.MOTION, "vid", 9), (plate.MOTION, "birth", .1), (plate.MOTION, "nsid", 5),
    ("*LOAD_NODE_SET", "m2", 1), ("*LOAD_NODE_SET", "sf", -4.), ("*LOAD_NODE_SET", "lcid", 1),
    ("*LOAD_BODY_Z", "sf", -9.81), ("*LOAD_BODY_Z", "cid", 1), ("*LOAD_BODY_Z", "sf", float("nan")),
])
def test_boundary_field_corruption_fails(keyword, field, value):
    records = deepcopy(plate.BOUNDARIES)
    for vid in (None, 0):
        records[plate.MOTION]["vid"] = vid
        assert plate.verify_boundaries(records) == vid
    records[keyword][field] = value
    with pytest.raises(ValueError):
        plate.verify_boundaries(records)


@pytest.mark.parametrize("what", ["damping", "point", "offset", "scale", "missing", "extra"])
def test_curve_semantics_checked_independently(what):
    points = {1: [[k, k*.001] for k in range(12)], 2: deepcopy(plate.RAMP)}
    headers = {1: plate.CURVE_HEADER.copy(), 2: dict.fromkeys(plate.CURVE_HEADER)}
    plate.verify_curves(points, headers, False)
    headers[2] = headers[1].copy()
    plate.verify_curves(points, headers, False)
    if what == "damping":
        points[1][5][1] = float("nan")
    if what == "point":
        points[2][1][1] = -.5
    if what == "offset":
        headers[2]["offa"] = .2
    if what == "scale":
        headers[2]["sfo"] = 10.
    if what == "missing":
        headers.pop(2)
    if what == "extra":
        points[3] = points[2]
    with pytest.raises(ValueError):
        plate.verify_curves(points, headers, False)


@pytest.mark.parametrize("change", ["xyz", "connectivity", "damping", "frf"])
def test_native_projection_rejects_damage(monkeypatch, change):
    before = (np.ones((4, 3)), np.array([[1, 2, 3, 4]]), dict(damping=[[i, 0.] for i in range(12)], frf_sha256="b"))
    xyz, cells, info = deepcopy(before)
    monkeypatch.setattr(plate, "readback", lambda _: (xyz, cells, deepcopy(info)))
    assert plate.compare(before, None, native=True)["max_coordinate_error"] == 0.
    if change == "xyz":
        xyz[2, 1] -= 1e-5
    elif change == "connectivity":
        cells[0] = [1, 4, 3, 2]
    elif change == "damping":
        info["damping"][0][1] = .1
    else:
        info[change + "_sha256"] = "c"
    with pytest.raises(ValueError):
        plate.compare(before, None, native=True)


@pytest.mark.parametrize("what", ["host", "unexpected_x", "different_y", "one_digit", "another_row", "nan"])
def test_only_the_observed_binary32_export_is_accepted(what):
    before = [[i, .1] for i in range(10)] + [[13., .00072], [14., .00083]]
    after = deepcopy(before)
    after[-2][1] = 7.2000001092e-4
    after[-1][1] = 8.2999997539e-4
    assert plate.damping_differences(before, before, native=False) == []
    changes = plate.damping_differences(before, after, native=True)
    assert [row["x"] for row in changes] == [13., 14.]
    if what == "unexpected_x":
        after[-1][0] = 14.01
    if what == "different_y":
        after[-1][1] = .000831
    if what == "one_digit":
        after[-1][1] = 8.2999997538e-4
    if what == "another_row":
        after[2][1] = float(format(float(np.float32(.1)), ".10e"))
    if what == "nan":
        after[2][1] = float("nan")
    with pytest.raises(ValueError):
        plate.damping_differences(before, after, native=what != "host")
