"""Keep the first 16 D77 successes and both refused jobs distinct from any later retry."""

import json
import re

from tests.energy_reader_evidence import verify_d77
from tests.test_native_energy_baseline import ROOT, digest

EVIDENCE = ROOT / "docs/decisions/evidence/q12-sliding-ratio"


def test_original_prefix_and_timeout_artifacts_are_not_combined_into_one_success():
    old = EVIDENCE / "binary-d72.json"
    log = EVIDENCE / "binary-d77-attempts.json"
    assert digest(log) == "3fdf5d50f7f907562e70d599841223bf460ccfeb5f99a71c55bd42450797a0f6"
    data = json.loads(log.read_bytes())
    verify_d77(data)
    assert data["plan_sha256"] == "a37189ee349ce83ef151e478d12bf71f05ffbafebe5cf4417edeb2331e55a641"
    assert data["auditor_sha256"] == "c3408d8109757d5f75caa809034ae7ce26ce9883015672bfd6209b2e0008aa35"
    assert data["previous"] == digest(old) == "d32921f6c4c82c066065c4bb54e4f6ad22593d772b6efb2b23c3c9302178b5cc"
    earlier = json.loads(old.read_bytes())["runs"]
    lookup = {(r["native"]["file_version"], r["profile"], r["case"]): r for r in earlier}
    assert len(lookup) == 20
    ids = {k for r in earlier for k in (r["job"], r["native"]["jobs"][0]["job_id"])}
    successes, failures = data["runs"], data["failures"]
    assert len(successes) == 16 and len(failures) == 2
    assert {(r["version"], r["profile"], r["case"]) for r in successes} == {
        (v, p, c) for v, p, c in lookup if v != "4.14.0.1"
    }
    for row in successes + failures:
        previous = lookup[row["version"], row["profile"], row["case"]]
        original, = previous["native"]["jobs"]
        assert row["prior_job"] == previous["job"] and row["prior_child"] == original["job_id"]
        assert row["pid"] > 0 and row["elapsed_seconds"] > 0
        ids.update((row["job"], row["child"]))
        hashes = row["hashes"]
        assert all(re.fullmatch("[0-9a-f]{64}", token) for token in hashes.values())
        assert hashes["commands.cfile"] == original["script_sha256"]["commands.cfile"]
        assert hashes["energy.scl"] != original["script_sha256"]["energy.scl"]
        assert hashes["input_data"] == original["input_sha256"]
        assert hashes["energy-native.csv"] == original["csv_sha256"]
        if row["version"] == "4.14.0.1":
            assert row in failures and row["profile"] == "full" and row["case"] == "heart"
            assert row["status"] == row["engine_status"] == "failed" and row["artifacts"] == 0
            assert row["timed_out"] is True and row["returncode"] is None and row["prior_elapsed_seconds"] == 4.313
            assert not ({"passed", "summary", "samples", "part_rows"} & row.keys())
            continue
        assert row in successes and row["run"] == "qb" and row["status"] == "succeeded"
        assert row["timed_out"] is False and row["returncode"] == 0 and row["artifacts"] == 3
        assert row["samples"] == original["samples"] and row["part_rows"] == previous["series"]["part_rows"]
    assert len(ids) == 76
    assert sum(row["samples"] for row in successes) == 422096
    assert sum(row["part_rows"] for row in successes) == 66304
    assert {r["run"]: r["elapsed_seconds"] for r in failures} == {"qb": 146.859, "qc": 221.641}
