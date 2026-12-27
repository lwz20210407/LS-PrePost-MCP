"""Default native time checks on five builds retain unconfirmed Part identities."""

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "docs/decisions/evidence/q01-native-comparison"


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def test_default_scope_preserves_unconfirmed_identity_despite_clock_agreement():
    path = BASE / "time-d33.json"
    assert digest(path) == "58175e93b8a7c19a4afda70ef2d9be675449eb3565a80674db39fd6d546f3b17"
    doc = json.loads(path.read_bytes())
    assert doc["actual_git_revision"] == "8efc07c5290709cfabffbe11b0b29e7fccf75ac0"
    assert doc["tree"] == "1ef73e38d2ba8f022492ed380d505181f08f9c09"
    assert doc["scope"] == "default" and len(doc["families"]) == 5
    for name, expected in doc["source_identity"].items():
        assert digest(ROOT / name) == expected
    assert [r["version"] for r in doc["runs"]] == [f"4.{v}.0.1" for v in range(10, 15)]
    counts = {"projectile": 16, "bolt": 102, "shell": 7, "long": 2001, "long-unconfirmed": 2001}
    samples, partial = 0, 0
    jobs, engines = set(), set()
    reader_vectors = {}
    for run in doc["runs"]:
        assert len(run["cases"]) == 5 and {r["case_id"] for r in run["cases"]} == counts.keys()
        for row in run["cases"]:
            k = row["case_id"]
            assert row["executable"]["file_version"] == run["version"]
            assert row["source_unchanged"] and row["directory_unchanged"]
            assert row["source_family_sha256"] in doc["families"]
            assert row["native_run"] and row["argv_uses_nographics"] and not row["graphics"]
            assert row["native_process"]["returncode"] == 0 and not row["native_process"]["timed_out"]
            assert row["process_isolation"] == "windows_job" and row["engine_status"] == "unverified"
            assert row["states"] == row["native_states"] == counts[k]
            assert reader_vectors.setdefault(k, row["reader_times_sha256"]) == row["reader_times_sha256"]
            proof = row["comparison"]
            assert proof["state_counts_equal"] and proof["times_equal"]
            assert 0 <= proof["max_abs_time_difference"] <= proof["time_tolerance"]
            assert row["checks"]["backends_agree"] == row["checks"]["lasso_overview"] == "passed"
            if k in ("projectile", "long-unconfirmed"):
                assert row["status"] == "partial" and row["checks"]["part_identity"] == "missing"
                assert row["part_id_scope"] == "unconfirmed_title_ids"
                assert row["part_title_mapping"] == "unconfirmed" and row["warnings_count"] > 0
                assert row["parts"] and all(p["title"] is None for p in row["parts"])
                partial += 1
            else:
                assert row["status"] == "succeeded" and row["part_id_scope"] == "stored_user_ids"
                assert row["part_title_mapping"] == ("internal_ordinal" if k == "bolt" else "stored_user_ids")
            samples += counts[k]
            jobs.update([row["result_info_job_id"], row["native_job_id"]])
            engines.add(row["engine_sha256"])
    assert samples == 20_635 and partial == 10 and len(jobs) == 50 and len(engines) == 25
