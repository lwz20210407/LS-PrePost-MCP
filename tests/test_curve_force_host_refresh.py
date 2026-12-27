"""Check the refreshed raw RCFORC selection and its link to retained XYPlot comparisons."""

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "docs/decisions/evidence/q07-public-force"


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def test_real_force_inputs_and_filter_outputs_survive_the_database_extension():
    record = BASE / "host-d34.json"
    assert digest(record) == "63a8c1687643b156a38a1dd314acc1c1348356beeda74d9c9e3dcb2d2a6c1f82"
    current = json.loads(record.read_bytes())
    old = json.loads((BASE / "observations.json").read_bytes())
    matrix = json.loads((BASE / "matrix-d14.json").read_bytes())
    assert current["actual_git_revision"] == "c7e5663c553718f81328e42108cf388ac7cf07bf"
    assert current["tree"] == "6b55cee8228233ee0e76b9e879975bb0a9be640d"
    assert current["fresh_native_execution"] is False
    assert current["dataset_commit"] == old["commit"]
    assert len(set(current["units_git_blobs"].values())) == 1
    assert old["modules_sha256_lf"] == matrix["modules_sha256_lf"]
    pins = current["source_identity"]
    for name, signature in pins.items():
        assert digest(ROOT / name) == signature
    changed = [
        name for name, signature in old["modules_sha256_lf"].items()
        if pins["src/ls_prepost_mcp/" + name] != signature
    ]
    assert changed == current["refreshed_modules"] == ["domain/results/curves.py", "results_target_tools.py"]
    assert len(current["host"]) == 5 and current["matched_csv_files"] == 120
    jobs = set()
    formulas = {(v["profile"], v["case"]): v for v in current["formulas"]}
    assert len(formulas) == 10
    for observed, original in zip(current["host"], old["host"], strict=True):
        assert observed.keys() == original.keys()
        assert all(observed[k] == original[k] for k in observed.keys() - {"jobs"})
        assert set(observed["jobs"]) == {"full", "compact"}
        assert len(observed["filters"]) == 8
        assert set(observed["xy_pair_sha256"]) == {"s", "ms"}
        for profile, pair in observed["jobs"].items():
            jobs.update(pair + original["jobs"][profile])
            proof = formulas[profile, observed["case"]]
            assert proof["job_id"] == pair[1] and proof["formula_count"] == 10
    assert len(jobs) == 40
    comparisons = [row for batch in old["native"] + matrix["native"] for row in batch["comparisons"]]
    assert len(comparisons) == current["prior_comparisons"] == 80
    assert sum(r["samples"] for r in comparisons) == current["prior_samples"] == 120_000


def test_fresh_jobs_reproduce_every_previous_force_formula_and_csv():
    earlier = BASE / "host-d33.json"
    assert digest(earlier) == "a60aad2f8a5b65409d376a8e728dd9a255ba70ed9a9b6b6a04a6adba109c1e20"
    previous = json.loads(earlier.read_bytes())
    new = json.loads((BASE / "host-d34.json").read_bytes())
    assert previous["actual_git_revision"] == "8efc07c5290709cfabffbe11b0b29e7fccf75ac0"
    assert previous["source_repository"] == new["source_repository"]
    assert previous["dataset_commit"] == new["dataset_commit"]
    before, after = previous["source_identity"], new["source_identity"]
    assert set(before) <= set(after)
    assert {k for k, v in after.items() if before.get(k) != v} == {
        "src/ls_prepost_mcp/" + m + ".py" for m in ("domain/results/curves", "core/contracts", "compact_server", "server")
    }
    all_jobs = set()
    for old, fresh in zip(previous["host"], new["host"], strict=True):
        assert fresh == dict(old, jobs=fresh["jobs"])
        for row in (old, fresh):
            for jobs in row["jobs"].values():
                all_jobs.update(jobs)
    assert len(all_jobs) == 40
    for old, fresh in zip(previous["formulas"], new["formulas"], strict=True):
        assert fresh["job_id"] != old["job_id"]
        assert fresh == dict(old, job_id=fresh["job_id"])
