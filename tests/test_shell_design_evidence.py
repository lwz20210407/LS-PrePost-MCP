"""Check portable A09 evidence without requiring licensed software or public models."""

import hashlib
import json
from decimal import Decimal
from pathlib import Path

from examples.workflows import shell_design_sweep as design

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "docs/decisions/evidence/a09-shell-design"


def lf(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def test_real_design_receipts_and_nominal_values():
    report = json.loads((DATA / "observations.json").read_bytes())
    assert report["task"] == "A09" and report["client_lf"] == lf(Path(design.__file__))
    runs = report["runs"]
    assert [(s["run"], s["profile"], s["stopped_after"], s["retained"]) for s in runs] == [
        ("compact", "compact", 2, 2),
        ("full", "full", 0, 0),
        ("matrix", "compact", 17, 16),
        ("shared", "full", 0, 0),
    ]
    jobs = set()
    for run in runs:
        summary = run["summary"]
        matrix = run["run"] == "matrix"
        csv = DATA / "matrix50.csv" if matrix else ROOT / "examples/workflows/shell_design.csv"
        assert lf(csv) == run["cases_sha256_lf"]
        assert summary["model_sha256"] == report["sources"][run["source"]]["input_sha256"]
        assert summary["succeeded"] == (47 if matrix else 5) and summary["failed"] == (3 if matrix else 0)
        assert not summary["pending"] and not summary["solver_executed"] and not summary["native_executed"]
        assert run["selection"]["parts"] == ([1, 2] if run["run"] == "shared" else [1])
        assert set(run["selection"]["fields"]) == {"ro", "t1", "t2", "t3", "t4"}
        if matrix:
            assert summary["comparison_sha256"] == lf(DATA / "matrix50.svg")
        for case, row in zip(design.table(csv.read_bytes()), run["rows"], strict=True):
            assert all(case[k] == row[k] for k in ("id", "density", "thickness"))
            if row["status"] == "failed":
                assert matrix and row["id"] in {"g13", "g25", "g33"}
                assert not (row["deck"] or row["job_id"] or row["sha256"] or row["nominal_mass_per_area"])
                assert row["reason"]
            else:
                assert row["status"] == "succeeded" and row["deck"] == "decks/" + case["deck"]
                assert len(row["job_id"]) == 32 and row["job_id"] not in jobs
                jobs.add(row["job_id"])
                assert len(row["sha256"]) == len(row["receipt_sha256"]) == 64
                assert Decimal(row["nominal_mass_per_area"]) == Decimal(case["density"]) * Decimal(
                    case["thickness"]
                )
    assert len(jobs) == 62
    assert [r["sha256"] for r in runs[0]["rows"]] == [r["sha256"] for r in runs[1]["rows"]]


def test_five_save_reopen_pairs():
    report = json.loads((DATA / "observations.json").read_bytes())
    native = report["native"]
    assert native["status"] == "passed" and native["file_version"] == "4.13.0.1"
    assert native["mode"] == "c" and not native["graphics"] and not native["solver"]
    jobs = set()
    for src, row in zip(report["runs"][0]["rows"], native["rows"], strict=True):
        assert row["id"] == src["id"] and row["host_job"] == src["job_id"]
        assert row["deck_sha256"] == src["sha256"] and row["nodes"] == 6 and row["parts"] == [1]
        assert [r["role"] for r in row["observations"]] == ["before_save", "after_reopen"]
        for obs in row["observations"]:
            assert len(obs["job_sha256"]) == 64 and obs["pid"] > 0
            jobs.add(obs["job_id"])
    assert len(jobs) == 10


def test_four_build_reopen_receipts_link_to_original_jobs():
    runs = json.loads((DATA / "reopen.json").read_bytes())["runs"]
    original = json.loads((DATA / "observations.json").read_bytes())
    expected = {(f"4.{v}.0.1", "compact"): (6, [1]) for v in range(10, 14)}
    expected[("4.13.0.1", "matrix")] = (22, [1])
    expected[("4.13.0.1", "shared")] = (70, [1, 2])
    reads, saved = set(), set()
    for run in runs:
        cases = run["cases"]
        name = cases[0]["run"]
        assert run["mode"] == "c" and run["graphics"] is False
        nodes, parts = expected.pop((run["version"], name))
        rows = next(r for r in original["runs"] if r["run"] == name)["rows"]
        if name == "matrix":
            rows = [r for r in rows if r["id"] in ("g01", "g18", "g50")]
        for row, case in zip(rows, cases, strict=True):
            assert row["status"] == "succeeded" and case["run"] == name
            assert all(case[key] == row[key] for key in ("id", "thickness", "density"))
            assert row["job_id"] == case["host_job"] and row["sha256"] == case["deck_sha256"]
            assert case["model"] == row["deck"] and case["nodes"] == nodes
            assert case["parts"] == case["affected"] == parts
            saved.add(case["save_job"])
            assert [item["role"] for item in case["observations"]] == ["before_save", "after_reopen"]
            for obs in case["observations"]:
                assert obs["pid"] > 0 and len(obs["job_sha256"]) == 64
                reads.add(obs["job_id"])
    assert not expected and len(saved) == 28 and len(reads) == 56 and not (saved & reads)
