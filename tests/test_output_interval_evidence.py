"""Offline integrity checks for the historical Example 14 native round trips."""
import csv
import hashlib
import json
import re
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "docs/decisions/evidence/a09-output-interval"
MATRIX_SHA256_LF = "5e13957b6ce1052f943d02b760ff290d5d88c24698aaa5a9985cf7b95f8eacc4"


def test_example14_native_interval_matrix():
    controls = json.loads((DATA / "observations.json").read_bytes())
    public = json.loads((DATA / "native-readback.json").read_bytes())
    raw = (DATA / "native-versions.csv").read_text(encoding="ascii")
    assert hashlib.sha256(raw.encode()).hexdigest() == MATRIX_SHA256_LF
    assert public["public_source"]["sha256"] == controls["model_sha256"]
    assert public["recipe"] == controls["reference"]
    assert controls["native_executed"] is False and public["solver_executed"] is False
    assert (public["nodes"], public["elements"], public["parts"]) == (324, 192, [1])
    table = (ROOT / "examples/workflows/plate_intervals.csv").read_text(encoding="ascii")
    inputs = list(csv.DictReader(table.splitlines()))
    matrix = list(csv.DictReader(raw.splitlines()))
    versions = {"4.10.0.1", "4.11.0.1", "4.12.0.1", "4.13.0.1"}
    assert len(inputs) == 9 and len(matrix) == 36
    assert {row["file_version"] for row in matrix} == versions
    assert len({row["exe_sha256"] for row in matrix}) == 4
    assert len({row["save_job_id"] for row in matrix}) == 36
    jobs = set()
    for version in versions:
        group = [r for r in matrix if r["file_version"] == version]
        assert len({r["exe_sha256"] for r in group}) == 1
        cases = zip(inputs, controls["cases"], public["cases"], group, strict=True)
        for case, host, primary, row in cases:
            assert row["id"] == primary["id"] == host["id"] == case["id"]
            assert row["host_job_id"] == host["compact"]["job_id"] == primary["host_job_id"]
            assert row["input_saved_staged_sha256"] == host["output_sha256"] == primary["input_saved_staged_sha256"]
            dt = Decimal(case["dt"])
            assert dt == Decimal(row["export_dt_field"]) == Decimal(host["rendered_first_10_columns"])
            assert dt == Decimal(primary["dt"]) and len(row["export_dt_field"]) == 10
            assert Decimal(row["export_endtim_field"]) == Decimal("0.02") == dt * host["endtim_over_dt"]
            assert 0 <= float(row["max_coordinate_abs_error"]) <= 4e-8
            assert re.fullmatch("[0-9a-f]{64}", row["export_sha256"])
            for role in ("inspect_job_id", "reopen_job_id", "export_job_id"):
                assert re.fullmatch("[0-9a-f]{32}", row[role]) and row[role] not in jobs
                jobs.add(row[role])
            if version == public["file_version"]:
                assert row["export_sha256"] == primary["export_sha256"]
                assert row["export_dt_field"] == primary["export_dt_field"]
                assert row["save_job_id"] == primary["save_job_id"]
    assert len(jobs) == 108
