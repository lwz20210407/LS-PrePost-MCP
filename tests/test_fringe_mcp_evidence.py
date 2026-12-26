"""Q02 checked batch images. Preserve failures alongside successful MCP calls."""

import json
import math
import re
from pathlib import Path

import pytest

from ls_prepost_mcp.fringe_presentation import result_name
from ls_prepost_mcp.fringe_validation import READERS

ROOT = Path(__file__).parents[1] / "docs/decisions/evidence/q02-render-fringe"
CAPTURE = json.loads((ROOT / "receipts.json").read_bytes())
ROWS = CAPTURE["requests"]
PROFILES = {"4.10.0.1", "4.11.0.1", "4.12.0.1", "4.13.0.1"}
COMMON = {"minmax", "nodal", "none", "inn", "out", "wrong", "projectime"}


def test_packaged_operation_and_unique_jobs():
    assert CAPTURE["wheel"]["python_files"] == 207
    assert all(re.fullmatch("[0-9a-f]{64}", CAPTURE["wheel"][key]) for key in ("source_sha256", "wheel_sha256"))
    assert {r["file_version"] for r in ROWS} == PROFILES
    assert {r["profile"] for r in ROWS} == {"compact", "full"}
    assert len(ROWS) == 39 and sum(r.get("alive", 0) for r in ROWS) == 27696
    assert len({r["family_sha256"] for r in ROWS}) == 5
    assert {r["request"]["quantity"] for r in ROWS} == set(READERS)
    jobs = []
    for row in ROWS:
        assert set(row["jobs"]) == {"overview", "reader", "population", "render"}
        jobs.extend((row["job_id"], *row["jobs"].values()))
    assert len(set(jobs)) == len(jobs) and all(re.fullmatch("[0-9a-f]{32}", j) for j in jobs)


@pytest.mark.parametrize("version", sorted(PROFILES))
def test_shell_display_and_counterexample(version):
    records = {r["key"]: r for r in ROWS if r["file_version"] == version}
    assert COMMON <= records.keys()
    assert len(records) == (18 if version == "4.13.0.1" else 7)
    for mode in ("minmax", "nodal", "none"):
        r = records[mode]
        assert r["state"] == 40 and r["alive"] == 75 and r["deleted"] == 0
        assert (r["request"]["layer"], r["request"]["stored_point"]) == ("mid", 1)
        assert r["request"]["averaging"] == mode
        if mode != "none":
            display = r["display"]
            assert display["observed"] == mode and display["distinct"] > 0
            assert display["patches"] > 1200 and display["nodes"] == 104
            assert {k for k, n in display["mismatches"].items() if n == 0} == {mode}
    inner = records["inn"]["request"]
    assert (inner["layer"], inner["stored_point"]) == ("inner", 2)
    outer, wrong = records["out"], records["wrong"]
    assert outer["family_sha256"] == wrong["family_sha256"]
    assert outer["request"] == dict(wrong["request"], stored_point=5)
    assert outer["alive"] == 8 and outer["request"]["part_id"] == 3000
    assert wrong["request"]["stored_point"] == 3 and wrong["status"] == "failed"
    assert wrong["first_conflict"] == 17 and wrong["mismatches"] > 0
    assert "image" not in wrong and "sha256" not in wrong
    shot = records["projectime"]
    assert shot["request"]["time"] == 70 and shot["state"] == 15
    assert shot["time_offset"] == shot["time"] - 70 < 0
    assert (shot["alive"], shot["deleted"]) == (5050, 614)
    if version == "4.13.0.1":
        bolt = records["bolttime"]
        assert bolt["request"]["time"] == 5 and bolt["state"] == 102
        assert bolt["request"]["part_id"] == 10 and bolt["files"] == 103 and bolt["alive"] == 784
        assert bolt["time_offset"] == bolt["time"] - 5 > 0


def test_all_successes_bind_labels_and_same_frame_extrema():
    for row in ROWS:
        if row["key"] == "wrong":
            continue
        request, image = row["request"], row["image"]
        assert row["status"] == "succeeded"
        assert request["units"] == request["time_units"] == "as_stored"
        if request["state"] is not None:
            assert request["state"] == row["state"] and row["time_offset"] is None
        assert row["caption"] == result_name(request["quantity"])
        assert row["native_rows"] in (row["alive"], row["alive"] + row["deleted"])
        assert row["title_kind"] in ("named", "empty_source_placeholder")
        assert image["quantity"] == request["quantity"] and image["region_pixels"] > 0
        assert len(image["ticks"]) == 11 and all(math.isfinite(float(v)) for v in image["ticks"])
        assert set(row["sha256"]) == {"native.csv", "field-ready.txt", "fringe.png", "all_csv", "live_csv"}
        assert all(re.fullmatch("[a-f0-9]{64}", value) for value in row["sha256"].values())
        assert row["extrema"]["count"] == row["alive"] and math.isfinite(row["max_abs_error"])
        for key in ("min", "max"):
            value = row["extrema"][key]
            assert value["state"] == row["state"] and value["id"] == image[key + "_id"]
            assert math.isclose(value["value"], float(image[key]), rel_tol=5e-6)
