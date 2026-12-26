"""Q02/Q03 recorded real outputs. Offline assertions cannot re-certify a renderer."""
import json
from collections import Counter
from pathlib import Path

from examples.workflows import solid_fringe

ROOT = Path(__file__).resolve().parents[1] / "docs/decisions/evidence/q02-shell-fringe"
VERSIONS = {f"4.{n}.0.1" for n in range(10, 14)}
POINTS = {"solid-int": {"inner": 2, "mid": 1, "outer": 5}, "uqpy": {"inner": 2, "mid": 1, "outer": 3}}


def test_four_version_fields_and_negative_controls():
    data = json.loads((ROOT / "runs.json").read_bytes())
    runs = data["runs"]
    assert len({r["jobs"]["render"] for r in runs}) == len(runs) == 60
    assert Counter(r["matrix"] for r in runs) == {"node": 12, "fields": 22, "layers": 26}
    for row in runs:
        assert row["status"] == "succeeded" and row["file_version"] in VERSIONS
        assert row["family_sha256"] == data["sources"][row["case"]]["family_sha256"]
        assert row["units"] == "as_stored" and row["max_abs_error"] >= 0
        assert len(row["image"]["ticks"]) == 11 and row["image"]["quantity"] == row["quantity"]
        if row["matrix"] == "node":
            assert (row["selected"], row["total_nodes"], row["part_id"]) == (15, 106, 3000)
        else:
            assert row["native_rows"] == row["alive"] and row["deleted"] == 0
            assert row["reader_quantity"] == solid_fringe.READERS[row["quantity"]]
            if row["family"] == "shell":
                assert row["stored_point"] == POINTS[row["case"]][row["layer"]]
    assert {(r["file_version"], r["quantity"], r["state"]) for r in runs if r["matrix"] == "node"} == {
        (v, q, s) for v in VERSIONS for q, s in (("disp_z", 19), ("velo_z", 22), ("disp_magnitude", 22))
    }
    fields = [r for r in runs if r["matrix"] == "fields"]
    assert {r["file_version"] for r in fields} == {"4.13.0.1"}
    assert sum(r["alive"] for r in fields) == 6179
    # Each shell result covers a different subset. Keep the exact matrix behind the report.
    strain = "effective_plastic_strain"
    expected = {("ans", "solid", 22, q, None, 548) for q in solid_fringe.READERS}
    expected.update(("uqpy", "shell", 40, q, "mid", 75) for q in solid_fringe.READERS if q != strain)
    expected.update(("solid-int", "shell", 22, strain, layer, 8) for layer in POINTS["solid-int"])
    assert {(r["case"], r["family"], r["state"], r["quantity"], r["layer"], r["alive"])
            for r in fields} == expected
    assert Counter(r["reason"].split(" glyph")[0] for r in data["rejected"]) == {
        "Native field differs at element 1": 4, "Native field differs at element 1000001": 4,
        "Unrecognized": 6, "Constant or invalid field": 1, "Nodal image disagrees with reader: ['tick[0]']": 4,
    }


def test_geometry_evidence_is_bound_to_field_job_images_and_rows():
    data = json.loads((ROOT / "geometry.json").read_bytes())
    runs = json.loads((ROOT / "runs.json").read_bytes())["runs"]
    layers = {(r["file_version"], r["sha256"]["fringe.png"]): r for r in runs if r["matrix"] == "layers"}
    expected = {(v, c, layer) for v in VERSIONS for c in POINTS for layer in POINTS[c]}
    assert len(layers) == len(data["runs"]) == 26
    times = set()
    for row in data["runs"]:
        run = layers.pop((row["file_version"], row["png_sha256"]))
        for field in ("family_sha256", "state", "time", "part_id", "quantity", "layer", "stored_point", "case"):
            assert row[field] == run[field]
        assert row["native_sha256"] == run["sha256"]["native.csv"]
        assert row["center_count"] == run["alive"] and row["mesh_samples"] > 0
        assert row["view"] == run["view"]
        if row["view"] == "isometric-fit":
            # Older summaries had no separate zoom argument for this fixed preset.
            assert row["zoom"] in (None, 1.0) and run["zoom"] == 1.0
        else:
            assert row["view"] == "isometric" and row["zoom"] == run["zoom"] == 1.2
        assert row["mesh_check"] == (
            "boundary_only" if row["file_version"].startswith(("4.10.", "4.12.")) else "all_edges"
        )
        assert set(row["negative_controls"]) == {"frame_mismatch", "id_mismatch", "color_mismatch"}
        if row["requested_time"] is None:
            assert row["quantity"] == "stress_x"
            expected.remove((row["file_version"], row["case"], row["layer"]))
        else:
            assert run["requested_time"] == 38 and row["state"] == 39
            assert run["time_offset"] == row["time"] - 38 < 0
            times.add((row["quantity"], row["layer"]))
    assert times == {("stress_x", "mid"), ("stress_y", "inner")}
    assert not layers and not expected
    assert sum(r["center_count"] for r in data["runs"]) == data["total_centers"] == 1146
