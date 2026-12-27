"""Correlate the two 4.14 MCP profiles and the four independent headless controls."""

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/decisions/evidence"
FILE = EVIDENCE / "q02-window-fringe/observations.json"
PROOF = json.loads(FILE.read_bytes())
CASES = PROOF["cases"]
PREVIOUS = json.loads((EVIDENCE / "q02-auto-point/observations-window.json").read_bytes())
REFERENCE = {row["name"]: row for row in PREVIOUS["rows"] if row["file_version"] == "4.13.0.1"}


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def test_native_desktop_capture_and_offline_registration_reread():
    assert digest(FILE) == "3d3c8c96c2701b8d29a64932d4da506247ed9b184271b4ff406a384f033b9348"
    assert PROOF["execution_tree"] == "555ab59cc843e2f15fd158df21ec93e3662847f1"
    assert PROOF["version"] == "4.14.0.1"
    assert PROOF["executable_sha256"] == "7d3e6c93b531e439df1514922acadfc4d410831f83faa2c5a4bef1aecc427cd2"
    # The actual native capture precedes the subpixel registration change.
    # Re-reading all the original images reproduced each row exactly.
    files = PROOF["module_sha256_lf"].copy()
    edge = "src/ls_prepost_mcp/fringe_window_shell.py"
    assert files[edge] == "e4dd2df2d97eac720cd48f1e3f63833532e7259f7ad20312f17c5606510344b3"
    latest = json.loads(FILE.with_name("observations-d14.json").read_bytes())
    assert latest["prior_sha256_lf"] == digest(FILE)
    assert latest["module_sha256_lf"].keys() == files.keys()
    files = latest["module_sha256_lf"]
    assert files[edge] == "63ee4bf33eedffb3ea84ef5400086f5f3c1a378df593dc3b1de8a294dbd9e986"
    assert len(files) == 14
    for path, expected in files.items():
        assert digest(ROOT / path) == expected, path


def test_profiles_replayed_each_request_with_distinct_jobs():
    assert len(CASES) == 10 and all(set(c["runs"]) == {"full", "compact"} for c in CASES.values())
    parents = [run for row in CASES.values() for run in row["runs"].values()]
    jobs = [job for run in parents for job in run.values()]
    assert len(parents) == 20 and len(jobs) == len(set(jobs)) == 132
    assert sum("render" in run for run in parents) == 18
    assert sum("tensor" in run for run in parents) == 18
    assert len({r["png"] for r in CASES.values() if "png" in r}) == 9
    for name, row in CASES.items():
        args = row["request"]
        assert args["render_mode"] == "private_desktop"
        assert args["units"] == args["time_units"] == "as_stored"
        assert row["overview_status"] == ("succeeded" if name.startswith("s-") else "partial")
        if row["overview_status"] == "partial":
            assert args["part_id"] is None and row["part_id_scope"] == "unconfirmed_title_ids"
        if name == "s-zero":
            assert row["status"] == "failed" and row["matches"] == [1, 2, 3, 4, 5]
            assert "png" not in row and "legend" not in row
            assert all(set(r) == {"job", "inspect", "overview", "tensor"} for r in row["runs"].values())
            continue
        assert row["status"] == "succeeded" and row["image_size"] == [1657, 767]
        assert row["max_abs_error"] < 3.85e-8
        assert row["titles"]["result_label_kind"] == "native"
        assert row["extrema"]["count"] == row["active"]
        assert len(row["legend"]["ticks"]) == 11 and len(row["legend"]["palette"]) == 10
        for side in ("min", "max"):
            assert row["legend"][side + "_id"] == row["extrema"][side]["id"]
        if name == "solid":
            assert (args["time"], row["state"], row["time"]) == (70.02, 16, 70.02789652944806)
            assert (row["active"], row["deleted"]) == (5050, 614)
            assert (row["legend"]["min_id"], row["legend"]["max_id"]) == (305, 1722)
        else:
            assert row["matches"] == [i + 1 for i, m in enumerate(row["mismatched"]) if m == 0]
            assert len(row["matches"]) == 1


def test_new_desktop_and_headless_are_independent_readings_of_the_same_fields():
    assert len(REFERENCE) == 6
    for name, old in REFERENCE.items():
        row = CASES[name]
        assert old["source_sha256"] == row["source_sha256"]
        assert old["tensor_sha256"] == row["tensor_csv"]
        assert old["exact_matches"] == row["matches"]
        assert (old["state"], old["time"], old["active"]) == (row["state"], row["time"], row["active"])
        if old["status"] == "succeeded":
            assert row["live_csv"] == old["reader_csv_sha256"]
            assert row["native_csv"] == old["plot_csv_sha256"]
            assert row["extrema"] == old["raw_extrema"]
            assert row["titles"]["result_name"] == old["result_name"]
            assert row["png"] != old["image_sha256"]


def test_window_display_is_checked_beyond_the_label():
    for a, b in (("uq-avg", "uq-node"), ("uq-default", "uq-nd")):
        first, second = CASES[a], CASES[b]
        assert first["extrema"] == second["extrema"] and first["tensor_csv"] == second["tensor_csv"]
        assert first["png"] != second["png"]
        for row, mode in ((first, "minmax"), (second, "nodal")):
            display = row["display"]
            assert display["observed"] == display["requested"] == mode
            assert (display["colored_pixels"], display["elements"], display["nodes"]) == (18368, 75, 104)
            assert display["incompatible_pixels"][mode] == 0
            if row["request"]["quantity"] == "von_mises":
                assert display["distinct"] == 0 and display["method"] == "unique_projected_interval"
                assert display["coherent_diagonal_conflicts"][mode] == 0
                assert all(n >= 2 for kind, n in display["multi_pixel_elements"].items() if kind != mode)
            else:
                assert display["distinct"] == 7 and display["mismatches"][mode] == 0
