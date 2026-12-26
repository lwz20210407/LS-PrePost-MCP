"""Bounded node and thickness observations, including all failed requests."""

import hashlib
import json
import re
from collections import Counter
from pathlib import Path
from uuid import UUID

ROOT = Path(__file__).resolve().parents[1]
PATH = ROOT / "docs/decisions/evidence/q02-part-fields/receipts.json"
RECEIPTS = json.loads(PATH.read_bytes())
ROWS = RECEIPTS["rows"]


def lf_sha(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def test_part_receipts_bind_both_channels_and_current_examples():
    assert lf_sha(PATH) == "12bc76987e94244a54a992c6b7b9ba1018834512334e21e805c15e75943f0a84"
    assert RECEIPTS["task"] == "Q02"
    assert len(RECEIPTS["module_sha256_lf"]) == 5
    for source, sha in RECEIPTS["module_sha256_lf"].items():
        assert lf_sha(ROOT / source) == sha
    assert len({UUID(r["job_id"]) for r in ROWS}) == len(ROWS) == 41
    assert {r["profile"] for r in ROWS} == {"compact", "full"}
    assert len({r["family_sha256"] for r in ROWS}) == 2
    assert Counter(r["status"] for r in ROWS) == {"succeeded": 27, "failed": 14}
    assert sum(r.get("native_rows", 0) for r in ROWS) == 6622


def test_verified_fields_have_both_outputs_and_unambiguous_selection():
    for row in ROWS:
        args = row["request"]
        assert args["averaging"] == "none" and args["layer"] is args["stored_point"] is None
        assert (args["state"] is None) != (args["time"] is None)
        if row["status"] == "failed":
            assert row["error"] and not {"hashes", "image", "extrema"}.intersection(row)
            continue
        assert all(re.fullmatch("[0-9a-f]{64}", value) for value in row["hashes"].values())
        assert "fringe.png" in row["hashes"]
        assert row["image"]["quantity"] == args["quantity"] and len(row["image"]["ticks"]) == 11
        assert row["max_abs_error"] < 4.77e-7
        assert row["extrema"]["count"] == row["native_rows"]
        if args["family"] == "node":
            assert "nodes.csv" in row["hashes"] and "nodal.csv" in row["hashes"]
            assert row["connected"]["family"] == ("shell" if args["part_id"] == 3000 else "solid")
            assert row["native_rows"] == {10: 1326, 3000: 15, 1000: 30, 2000: 30}[args["part_id"]]
        else:
            assert args["part_id"] == 20 and args["quantity"] == "thickness"
            assert "thickness.csv" in row["hashes"] and row["native_table_rows"] == 1112
            assert args["time"] == 5 and row["state"] == 102 and row["native_rows"] == 556
            assert row["thinning"]["thinner"] == 518 and row["thinning"]["thicker"] == 38


def test_each_build_and_the_disagreement_cases_remain_visible():
    for minor in range(10, 14):
        group = [r for r in ROWS if r["file_version"] == f"4.{minor}.0.1"]
        assert len({r["executable_sha256"] for r in group}) == 1
        by_name = {r["name"]: r for r in group}
        assert all(by_name[key]["status"] == "succeeded" for key in
                   ("shell19", "velo_z", "disp_magnitude", "1000velo_z", "thickness"))
        assert "max_id" in by_name["1000disp_magnitude"]["error"]
        assert "tick[0]" in by_name["disp_z"]["error"]
        fits = {r["request"]["zoom"]: r["status"] for r in group if r["request"]["part_id"] == 2000}
        if minor == 13:
            assert fits == {0.6: "failed", 0.75: "failed", 1.: "failed", 1.2: "failed", 1.5: "succeeded"}
            assert "later state" in by_name["first"]["error"]
        else:
            assert fits == {1.2: "succeeded"}
