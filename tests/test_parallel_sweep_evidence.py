"""Read-only A09 receipt, overlap, native program and measurement regression."""

import csv
import hashlib
import json
import math
import re
from collections import Counter
from datetime import datetime
from pathlib import Path

import yaml

from ls_prepost_mcp.automation.sweeps import _plot
from ls_prepost_mcp.programs import render

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/decisions/evidence/a09-parallel"
RECIPE = ROOT / "src/ls_prepost_mcp/native/recipes/node_distance"
COLS = ("dx", "dy", "dz", "distance")


def file_lf(path):
    return path.read_bytes().replace(b"\r\n", b"\n")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def overlap(run, successful):
    """A PID value may recur after exit. One observed appearance per successful job."""
    events = run["events"]
    assert events[0] == [0, []] and events[-1][1] == [] and events[-1][0] <= run["duration_ms"]
    launched = Counter()
    for (start, previous), (end, active) in zip(events, events[1:]):
        assert start < end and len(active) == len(set(active)) <= 2
        launched.update(set(active) - set(previous))
        records = [run["cases"][i] for i in active]
        assert len({row["pid_slot"] for row in records}) == len(records)
        if len(records) > 1:
            assert max(datetime.fromisoformat(r["started_at"]) for r in records) < min(
                datetime.fromisoformat(r["finished_at"]) for r in records
            )
    assert set(launched) == successful and set(launched.values()) == {1}
    assert max(len(active) for _, active in events) == run["observed_peak"] == 2
    groups = {}
    for i in successful:
        row = run["cases"][i]
        groups.setdefault(row["pid_slot"], []).append((row["started_at"], row["finished_at"]))
    assert len(groups) == run["distinct_pid_values"]
    for intervals in groups.values():
        ordered = sorted(intervals)
        assert all(left[1] < right[0] for left, right in zip(ordered, ordered[1:]))


def test_archived_parallel_studies():
    raw = file_lf(EVIDENCE / "observations.json")
    assert sha(raw) == "79418de3ce35b9bd8f535eecb214b59503857668fc1c5b127b850b2acf10d3ad"
    data = json.loads(raw)
    assert data["commit"] == "22a2cf04259f352675fc523b18368d308d91ff56"
    assert data["version"] == "4.13.0.1"
    # Keep the 22a2cf0 definition byte-for-byte. Its original run had no 4.14 metadata.
    archived = file_lf(ROOT / "tests/data/a09-node-distance-413.yaml.txt")
    assert sha(archived) == data["recipe_sha256_lf"]
    expected = yaml.safe_load(archived)
    expected["versions_verified"].append("4.14.0.1")
    mode = expected["execution_modes"]["c_nographics"]
    mode["by_version"]["4.14.0.1"] = "verified"
    mode["evidence_by_version"] = {"4.14.0.1": "docs/decisions/evidence/a08-414/report.md"}
    active = file_lf(RECIPE / "recipe.yaml")
    assert sha(active) == "77dd56757dcff3225bae6acaf658f7e6bb7f3043b008f52f9e9a5269c8ee5ca1"
    assert yaml.safe_load(active) == expected
    template = file_lf(RECIPE / "template.scl")
    assert sha(template) == data["template_sha256_lf"]
    jobs, process_receipts, receipts = set(), set(), set()
    repeated = {}
    for key, total, initial, invalid in (("full", 50, 7, 0), ("invalid", 5, 3, 1)):
        run = data[key]
        assert run["initial_counts"]["pending"] == total - initial
        assert run["initial_counts"]["succeeded"] == initial - invalid
        assert run["counts"]["succeeded"] == total - invalid
        assert run["counts"].get("failed", 0) == run["initial_counts"].get("failed", 0) == invalid
        csv_bytes = file_lf(EVIDENCE / (key + ".csv"))
        assert sha(csv_bytes.replace(b"\n", b"\r\n")) == run["summary_sha256"]
        table = list(csv.DictReader(csv_bytes.decode("ascii").splitlines(), strict=True))
        assert len(table) == len(run["cases"]) == total
        plot = []
        assert len({r["plan_sha256"] for r in table}) == 1
        assert len({(r["start_id"], r["end_id"]) for r in table}) == total
        good = set()
        for i, (row, case) in enumerate(zip(table, run["cases"], strict=True)):
            assert row["id"] == case["id"] == f"case_{i:02}"
            assert row["model_sha256"] == data["model_sha256"]
            assert re.fullmatch("[0-9a-f]{64}", case["receipt_sha256"])
            plot.append(dict(id=row["id"], status=row["status"]))
            if row["status"] == "failed":
                assert invalid and i == 1 and row["start_id"] == row["end_id"]
                assert "distinct" in case["error"] and "pid_slot" not in case
                assert all(not row[k] for k in (*COLS, "job_id", "artifact", "sha256"))
                continue
            assert row["status"] == "succeeded"
            good.add(i)
            job = row["job_id"]
            assert re.fullmatch("[0-9a-f]{32}", job)
            assert row["artifact"] == f"c{i:02}/jobs/{job}/distance.csv"
            jobs.add(job)
            process_receipts.add(case["process_record_sha256"])
            receipts.add(case["native_receipt_sha256"])
            params = {k: int(row[k]) for k in ("start_id", "end_id")}
            assert sha(render(template.decode(), params).encode()) == case["program_sha256"]
            line = ",".join([row["start_id"], row["end_id"], *case["csv_values"]])
            assert sha(("start_id,end_id,dx,dy,dz,distance\r\n" + line + "\r\n").encode()) == row["sha256"]
            values = [float(row[k]) for k in COLS]
            assert values == list(map(float, case["csv_values"]))
            assert all(
                math.isclose(x, y, rel_tol=1e-6) for x, y in zip(values, case["expected"], strict=True)
            )
            assert math.isclose(math.hypot(*values[:3]), values[3], rel_tol=1e-6)
            plot[-1]["values"] = dict(zip(COLS, values, strict=True))
            pair = tuple(params.values())
            if invalid:
                assert repeated[pair] == (case["program_sha256"], row["sha256"])
            else:
                repeated[pair] = (case["program_sha256"], row["sha256"])
        overlap(run, good)
        svg = file_lf(EVIDENCE / (key + ".svg"))
        assert svg == _plot(plot) and sha(svg) == run["svg_sha256"]
        assert svg.count(b"<circle") == total - invalid
    assert len(jobs) == len(process_receipts) == len(receipts) == 54
    assert data["full"]["distinct_pid_values"] == 48
    assert [r["counts"]["succeeded"] for r in data["host"]] == [49, 50, 50, 50]
    assert [r["parameters"] for r in data["host"][1:]] == [50, 50, 50]
    assert data["host"][2]["sha256"] == data["model_sha256"]
