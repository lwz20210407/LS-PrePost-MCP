"""Check the refreshed raw RCFORC selection and its link to retained XYPlot comparisons."""

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "docs/decisions/evidence/q07-public-force"


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def test_real_force_inputs_and_filter_outputs_survive_the_database_extension():
    record = BASE / "host-d33.json"
    assert digest(record) == "a60aad2f8a5b65409d376a8e728dd9a255ba70ed9a9b6b6a04a6adba109c1e20"
    current = json.loads(record.read_bytes())
    old = json.loads((BASE / "observations.json").read_bytes())
    matrix = json.loads((BASE / "matrix-d14.json").read_bytes())
    assert current["actual_git_revision"] == "8efc07c5290709cfabffbe11b0b29e7fccf75ac0"
    assert current["tree"] == "1ef73e38d2ba8f022492ed380d505181f08f9c09"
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
    assert changed == [current["refreshed_module"]] == ["results_target_tools.py"]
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
