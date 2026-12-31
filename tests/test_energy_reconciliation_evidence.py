"""Keep the public GLSTAT/MATSUM comparison tied to its workflow and flagged rows."""

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RECORD = ROOT / "docs/decisions/evidence/q06-energy-pair/observations.json"


def test_public_inputs_and_workflow():
    report = json.loads(RECORD.read_bytes())
    assert report["task"] == "Q06" and report["backend"] == "ls-dyna-ascii"
    assert report["native_executed"] is report["solver_executed"] is False
    for name in ("examples/workflows/energy_reconciliation.py", "tests/test_energy_reconciliation.py"):
        source = (ROOT / name).read_bytes().replace(b"\r\n", b"\n")
        assert hashlib.sha256(source).hexdigest() == report["source_sha256_lf"][name]
    upstream = report["upstream"]
    assert upstream["revision"] == "ef4235c60f0e09619b3005346e5c6a0ec13653f4"
    digests = set()
    for case in report["cases"]:
        for database in ("glstat", "matsum"):
            info = case["inputs"][database]
            assert info["url"] == (
                f"https://github.com/LLK-LL/K-agent/blob/{upstream['revision']}/"
                f"skills/lsdyna-kfile/template_build/{case['name']}/{database}"
            )
            assert len(bytes.fromhex(info["git_blob"])) == 20
            assert len(bytes.fromhex(info["sha256"])) == 32 and info["bytes"] > 0
            digests.add(info["sha256"])
    assert len(digests) == report["verified"]["original_git_blobs"] == 6


def test_comparison_includes_disagreements_and_repeated_short_output():
    report = json.loads(RECORD.read_bytes())
    cases = report["cases"]
    assert [case["name"] for case in cases] == ["cold_start", "drop_e2e_full", "drop_e2e"]
    totals = report["totals"]
    assert totals["input_pairs"] == 3 and totals["distinct_engineering_scenarios"] == 2
    assert totals["extract_database_jobs"] == report["verified"]["exports_byte_identical_to_first_run"] == 18
    assert sum(c["exported_rows"] for c in cases) == totals["exported_rows"] == 3645
    assert sum(c["comparison_rows"] for c in cases) == totals["comparison_rows"] == 1215
    assert sum(c["time_grid"]["samples"] for c in cases) == totals["paired_times"] == 405
    assert (
        sum(c["time_grid"]["printed_centers_differ"] for c in cases)
        == totals["printed_time_centers_differ"]
        == 362
    )
    components = ("kinetic_energy", "internal_energy", "hourglass_energy")
    for case, expected in zip(cases, ((0, 1, 0), (134, 2, 0), (0, 1, 0)), strict=True):
        n = case["time_grid"]["samples"]
        assert case["time_grid"]["unique_interval_pairing"] is True
        assert case["comparison_rows"] == 3 * n and case["exported_rows"] == 9 * n
        assert tuple(case["fields"][field]["outside"] for field in components) == expected
    block = cases[1]["fields"]["kinetic_energy"]
    assert block["first_outside"] == 68 and block["largest_excess"] == "7.570"
    assert sum(v["outside"] for c in cases for v in c["fields"].values()) == totals["outside"] == 138
