"""Verify the two historical A09 plate sweeps from portable evidence alone."""
import csv
import hashlib
import json
import math
import re
from datetime import datetime
from pathlib import Path
from xml.etree import ElementTree

DATA = Path(__file__).resolve().parents[1] / "docs/decisions/evidence/a09-recipe-sweep"
REPORT = json.loads((DATA / "observations.json").read_bytes())
RUNS = "85ca228ab915abf1d49f8715f9d732c288ae4d59194fe3e848f8d34e28119898"


def read_text(filename):
    # Normalize Git checkout line endings. The native distance.csv below uses CRLF.
    return (DATA / filename).read_text(encoding="utf8")


def sha(text):
    return hashlib.sha256(text.encode("utf8")).hexdigest()


def test_plate_source_and_resume_totals():
    assert REPORT["schema"] == 1 and REPORT["recipe"] == "node_distance"
    assert REPORT["mode"] == "c" and REPORT["graphics"] is False and REPORT["worker_count"] == 1
    assert REPORT["identity"]["file_version"] == "4.13.0.1"
    assert REPORT["model"]["sha256"] == "b2216ba6bb662afda6bf4e87db55015d0e548c224f599e7b7d1ca7b394c4105e"
    assert REPORT["model"]["member"] == "ex_14_solid_elform_1.k" and REPORT["model"]["node_count"] == 324
    compact, full = REPORT["runs"]
    assert compact["profile"] == "compact" and full["profile"] == "full"
    assert compact["paused_counts"] == {"succeeded": 3, "pending": 47}
    assert full["paused_counts"] == {"succeeded": 2, "failed": 1, "pending": 47}
    assert compact["counts"] == {"succeeded": 50} and compact["status"] == "succeeded"
    assert full["counts"] == {"succeeded": 49, "failed": 1} and full["status"] == "failed"
    assert compact["repeat_resume_state_sha256"] == compact["state_sha256"]
    for run in REPORT["runs"]:
        assert run["state_sha256"] != run["paused_state_sha256"]
        assert sha(read_text(run["cases"])) == run["cases_sha256"]
        chart = read_text(run["comparison_svg"])
        assert sha(chart) == run["comparison_svg_sha256"]
        assert len(ElementTree.fromstring(chart).findall(".//{*}circle")) == 4 * run["unique_jobs"]


def test_pair_and_artifact_integrity_across_profiles():
    text = read_text("runs.csv")
    assert sha(text) == REPORT["runs_csv_sha256"] == RUNS
    rows = list(csv.DictReader(text.splitlines()))
    assert len(rows) == 100
    previous = None
    jobs, outputs = set(), {}
    for meta in REPORT["runs"]:
        profile = meta["profile"]
        subset = [row for row in rows if row["profile"] == profile]
        table = list(csv.DictReader(read_text(meta["cases"]).splitlines()))
        assert len(subset) == len(table) == 50
        errors = []
        for i, (row, case) in enumerate(zip(subset, table, strict=True)):
            assert case == {key: row[key] for key in ("id", "start_id", "end_id")}
            assert row["id"] == f"spot_{i+1:02}" and row["start_id"] == "1"
            if profile == "full" and i == 1:
                assert row["end_id"] == "999999"
                assert row["status"] == "failed" and row["error"] == "Unknown node user ID"
                assert not any(row[key] for key in ("job_id", "dx", "dy", "dz", "distance", "artifact_sha256"))
                continue
            assert row["status"] == "succeeded" and not row["error"]
            assert re.fullmatch("[a-f0-9]{32}", row["job_id"]) and row["job_id"] not in jobs
            jobs.add(row["job_id"])
            start, end = (datetime.fromisoformat(row[key]) for key in ("created_at", "finished_at"))
            assert end >= start and (previous is None or start >= previous)
            previous = end
            # 9 x 9 top-face nodes. The serpentine path reverses every column.
            x, y = divmod(i, 9)
            if x % 2:
                y = 8-y
            assert int(row["end_id"]) == 4*(9*x + y + 1)
            delta = (1.25*x, 1.25*y, 1.0)
            assert tuple(float(row[k]) for k in ("dx", "dy", "dz")) == delta
            distance = math.hypot(*delta)
            assert math.isclose(float(row["distance"]), distance, rel_tol=1e-6)
            errors.append(abs(float(row["distance"]) - distance))
            header = "start_id,end_id,dx,dy,dz,distance"
            values = ",".join(row[k] for k in header.split(","))
            assert sha(f"{header}\r\n{values}\r\n") == row["artifact_sha256"]
            identity = (row["bundle_sha256"], row["artifact_sha256"])
            assert outputs.setdefault(row["id"], identity) == identity
        assert len(errors) == meta["unique_jobs"]
        assert math.isclose(max(errors), meta["max_distance_abs_error"], abs_tol=2e-15)
    assert len(jobs) == 99 and len(outputs) == 50
