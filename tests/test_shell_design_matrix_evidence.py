"""Check traceability of the public host-only matrix runs without distributing decks."""

import hashlib
import json
from decimal import Decimal
from pathlib import Path

from examples.workflows.shell_design_matrix import grid

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/decisions/evidence/a09-shell-matrix"


def lf_digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def test_matrix_observations_bind_each_cell_to_one_worker_and_receipt():
    data = json.loads((EVIDENCE / "observations.json").read_bytes())
    assert data["client_sha256_lf"] == lf_digest(ROOT / "examples/workflows/shell_design_matrix.py")
    assert not data["native_executed"] and not data["solver_executed"]
    jobs = set()
    decks = {}
    for run in data["runs"]:
        result = run["summary"]
        assert result["model_sha256"] == data["sources"][run["source"]]["input_sha256"]
        assert not result["native_executed"] and not result["solver_executed"] and result["pending"] == 0
        workers = result["workers"]
        assert run["observed_process_counts"] == ([workers] * (2 if run["stopped_after"] else 1)) + [0]
        cases = grid(run["thickness"], run["density"])
        good = {}
        eligible = []
        for i, (case, row) in enumerate(zip(cases, run["rows"], strict=True)):
            assert row["id"] == case["id"] and row["worker"] == 1 + i % workers
            if row["status"] == "failed":
                assert (
                    case["thickness"] == "6.1234567891" and "job_id" not in row and "deck_sha256" not in row
                )
                continue
            assert row["status"] == "succeeded" and row["job_id"] not in jobs
            jobs.add(row["job_id"])
            assert len(row["job_sha256"]) == len(row["deck_sha256"]) == 64
            good[row["id"]] = row["deck_sha256"]
            thickness = Decimal(case["thickness"])
            mass = thickness * Decimal(case["density"])
            if mass <= Decimal(result["budget"]):
                eligible.append((thickness, -mass, row["id"]))
        assert result["succeeded"] == len(good) == len(set(good.values()))
        assert result["failed"] == len(cases) - len(good)
        assert result["within_budget"] == len(eligible)
        assert result["thickest_observed_within_budget"] == max(eligible)[2]
        decks[run["name"]] = good
    assert len(jobs) == 63 and len(decks["beam-compact"]) == 45 and len(decks["shared-full"]) == 6
    assert decks["forming-compact"] == decks["forming-full"] and len(decks["forming-full"]) == 6
    beam = next(run for run in data["runs"] if run["name"] == "beam-compact")
    assert beam["summary"]["comparison_sha256"] == lf_digest(EVIDENCE / "beam.svg")
