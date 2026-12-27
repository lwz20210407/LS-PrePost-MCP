"""Offline validation for the public MM012 macro, with deliberately damaged extrusions."""

import hashlib
import json
from pathlib import Path

import numpy as np
import pytest

from examples.workflows import puck_geometry as puck

ROOT = Path(__file__).resolve().parents[1]
OBSERVATIONS = ROOT / "docs/decisions/evidence/a05-mm012/observations.json"


def sample():
    # A single extruded quadrilateral per layer, positive orientation along X.
    radius = puck.RADIUS
    face = ((radius, 0), (0, radius), (-radius, 0), (0, -radius))
    xyz = np.array([(x, y, z) for x in np.linspace(0, puck.LENGTH, puck.LAYERS + 1) for y, z in face])
    nids = np.arange(1, len(xyz) + 1)
    conn = np.array([nids[4*i:4*i+8] for i in range(puck.LAYERS)])
    eids = np.arange(101, 101 + puck.LAYERS)
    return nids, xyz, eids, np.ones_like(eids), conn, {1: nids[:4].copy(), 2: nids[-4:].copy()}


def test_reject_unreviewed_source_before_creating_an_output(tmp_path):
    import asyncio

    source, output = tmp_path / "source.cfile", tmp_path / "output"
    raw = b"*macro begin example\n".ljust(1070, b" ")
    source.write_bytes(raw)
    with pytest.raises(ValueError, match="pinned MM012"):
        asyncio.run(puck.run(source, output))
    assert source.read_bytes() == raw and not output.exists()
    with pytest.raises(ValueError, match="pinned MM012"):
        puck.local_macro(raw.replace(b"\n", b"\r\n"))


def test_extrusion_readback_checks_geometry_and_ordered_end_sets():
    a = sample()
    report = puck.validate_mesh(*a)
    assert report["bricks"] == 25 and report["wedges"] == 0 and report["nodes"] == 104
    assert report["axial_planes"] == 26 and report["nodes_per_end"] == 4
    assert report["end_set_sha256"]["2"] == hashlib.sha256(np.arange(101, 105, dtype="<i8").tobytes()).hexdigest()
    nids, xyz, *rest = a
    reordered = puck.validate_mesh(nids[::-1], xyz[::-1], *rest)
    assert reordered["end_set_sha256"] == report["end_set_sha256"]


@pytest.mark.parametrize("damage", [
    "unknown", "unused", "part", "primitive", "swap", "inverted", "axial", "radius", "bent",
    "set", "order", "repeated", "not_finite", "element_id", "duplicate_volume",
])
def test_fail_closed_on_mesh_drift(damage):
    ids, xyz, eids, pids, conn, ends = sample()
    if damage == "unknown":
        conn[1, 0] = 98765
    elif damage == "unused":
        ids = np.append(ids, 105)
        xyz = np.vstack([xyz, [0, 0, 0]])
    elif damage == "part":
        pids[2] = 2
    elif damage == "primitive":
        conn[5, 3] = conn[5, 2]
    elif damage == "swap":
        conn[6, 0], conn[7, 0] = conn[7, 0], conn[6, 0]
    elif damage == "inverted":
        conn[4] = conn[4, [0, 3, 2, 1, 4, 7, 6, 5]]
    elif damage == "axial":
        xyz[4:8, 0] += 0.00001
    elif damage == "radius":
        xyz[1, 2] *= 1.1
    elif damage == "bent":
        xyz[8, 1] *= 0.9
    elif damage == "set":
        ends[2][2] = 7
    elif damage == "order":
        ends[1] = ends[1][::-1]
    elif damage == "repeated":
        ends[1] = np.append(ends[1], 4)
    elif damage == "not_finite":
        xyz[5, 0] = np.nan
    elif damage == "element_id":
        eids[5] = eids[6]
    else:
        conn = np.repeat(conn, 2, axis=0)
        eids = np.arange(1, len(conn) + 1)
        pids = np.ones_like(eids)
    with pytest.raises(ValueError):
        puck.validate_mesh(ids, xyz, eids, pids, conn, ends)


def test_public_puck_observations_are_independent_and_version_specific():
    assert hashlib.sha256(OBSERVATIONS.read_bytes().replace(b"\r\n", b"\n")).hexdigest() == (
        "375b43cc41e86c8c8420c710a3a59a42295ebde57aabd521a19636d1e80f451f"
    )
    rows = json.loads(OBSERVATIONS.read_bytes())
    assert rows["url"] == puck.URL and rows["source_sha256"] == puck.ORIGINAL
    assert rows["adaptation_sha256"] == puck.LOCAL and rows["compiled_sha256"] == puck.PROGRAM
    observed = rows["versions"]
    assert [r["version"] for r in observed] == [f"4.{i}.0.1" for i in range(10, 15)]
    assert len({r[key] for r in observed for key in ("job", "preview")}) == 10
    assert len({r["executable_sha256"] for r in observed}) == 5
    for i, row in enumerate(observed):
        g = row["geometry"]
        assert (g["nodes"], g["solids"], g["nodes_per_end"]) == (
            (29276, 27100, 1126) if i < 3 else (29068, 26900, 1118)
        )
        assert g["axial_planes"] == 26 and g["length"] == 0.012 and abs(g["max_radius"] - 0.01) <= 6e-8
        assert g["wedges"] == 475 and g["bricks"] + g["wedges"] == g["solids"]
        assert g["nodes_per_end"] * g["axial_planes"] == g["nodes"]
        ref = observed[0 if i < 3 else 3]["geometry"]
        assert g["array_sha256"]["connectivity"] == ref["array_sha256"]["connectivity"]
        assert g["end_set_sha256"] == ref["end_set_sha256"]
    assert observed[3]["geometry"]["array_sha256"]["coordinates"] != observed[4]["geometry"]["array_sha256"]["coordinates"]
