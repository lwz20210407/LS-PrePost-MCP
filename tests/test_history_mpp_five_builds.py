"""Independent, retained D33 comparison of the original twenty-four history requests."""

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "docs/decisions/evidence/q05-native-mpp"


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def test_five_build_histories_match_each_prior_curve_with_new_processes():
    path = BASE / "observations-d33.json"
    assert digest(path) == "497a00771a0192928b8b91e115de576c77e868a51f732c9d1de25cea81b91e69"
    record = json.loads(path.read_bytes())
    assert record["head"] == "8efc07c5290709cfabffbe11b0b29e7fccf75ac0"
    assert record["tree"] == "1ef73e38d2ba8f022492ed380d505181f08f9c09"
    prior = BASE / "observations.json"
    assert digest(prior) == record["prior"]["sha256_lf"]
    old = json.loads(prior.read_bytes())
    assert record["sources"] == old["sources"]
    pins = record["source_identity"]
    for name, signature in pins.items():
        assert digest(ROOT / name) == signature
    assert len(record["runs"]) == 5
    keys = {"history_job", "database_job", "native_jobs"}
    extra = {"configuration_sha256", "engine_sha256", "process_isolation"}
    unique_ids = set()
    engines = set()
    requests = []
    for run, previous in zip(record["runs"], old["runs"], strict=True):
        assert run.keys() == previous.keys()
        assert all(run[k] == previous[k] for k in previous.keys() - {"requests"})
        for item, was in zip(run["requests"], previous["requests"], strict=True):
            assert item.keys() == was.keys() | extra
            assert all(item[k] == was[k] for k in was.keys() - keys)
            assert item["process_isolation"] == "windows_job"
            assert len(item["configuration_sha256"]) == 64
            assert len(item["engine_sha256"]) == len(item["native_jobs"])
            assert item["max_abs_error"] == item["max_time_error"] == 0
            engines.update(item["engine_sha256"])
            for row in [item, was]:
                unique_ids.add(row["history_job"])
                unique_ids.update(row["native_jobs"])
                if row["database_job"] is not None:
                    unique_ids.add(row["database_job"])
            requests.append(item)
    assert len(unique_ids) == 140 and len(engines) == 26
    assert len(requests) == 24 and sum(row["samples"] for row in requests) == 40_828
    assert sum(len(row["history_csv_sha256"]) for row in requests) == 46
