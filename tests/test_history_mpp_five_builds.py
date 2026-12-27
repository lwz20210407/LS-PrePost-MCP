"""Independent, retained D34 comparison of the original twenty-four history requests."""

import hashlib
import json
from pathlib import Path

from tests.version_policy_evidence import assert_version_extension

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "docs/decisions/evidence/q05-native-mpp"


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def test_five_build_histories_match_each_prior_curve_with_new_processes():
    path = BASE / "observations-d34.json"
    assert digest(path) == "f5b6de02dbb6b3a40db502f50a6f74bdb67c3470545dd48b0ca131b44652cad9"
    record = json.loads(path.read_bytes())
    assert record["head"] == "c7e5663c553718f81328e42108cf388ac7cf07bf"
    assert record["tree"] == "6b55cee8228233ee0e76b9e879975bb0a9be640d"
    prior = BASE / "observations.json"
    assert digest(prior) == record["prior"]["sha256_lf"]
    old = json.loads(prior.read_bytes())
    assert record["sources"] == old["sources"]
    active = json.loads((BASE / "observations-d35b.json").read_bytes())
    pins = active["source_identity"]
    # The archived run used the exact pre-G01 policy. Validate both the old bytes and the current addition.
    policy = "src/ls_prepost_mcp/native/versions.py"
    assert_version_extension(ROOT / policy, pins[policy])
    for name, signature in pins.items():
        if name != policy:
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


def test_new_capture_preserves_prior_values_and_uses_new_jobs():
    path = BASE / "observations-d33.json"
    assert digest(path) == "497a00771a0192928b8b91e115de576c77e868a51f732c9d1de25cea81b91e69"
    old = json.loads(path.read_bytes())
    new = json.loads((BASE / "observations-d34.json").read_bytes())
    assert old["head"] == "8efc07c5290709cfabffbe11b0b29e7fccf75ac0"
    assert new["source_count"] == 1180
    assert new["source_snapshot_sha256"] == "82ac3fe02007a027ca8170915a4d91764c22061d2d87b148f4a9a1cc0cb42067"
    assert old["source_identity"].keys() == new["source_identity"].keys()
    changed = {name for name, value in new["source_identity"].items() if value != old["source_identity"][name]}
    assert changed == {
        "src/ls_prepost_mcp/core/contracts.py",
        "src/ls_prepost_mcp/domain/results/lasso_backend.py",
        "src/ls_prepost_mcp/domain/results/mpp_shards.py",
        "src/ls_prepost_mcp/server.py",
    }
    jobs, engines = [], []

    assert old["sources"] == new["sources"] and old["prior"] == new["prior"]
    for a, b in zip(old["runs"], new["runs"], strict=True):
        for left, right in zip(a["requests"], b["requests"], strict=True):
            for row in (left, right):
                jobs.extend(row.pop("native_jobs"))
                jobs.append(row.pop("history_job"))
                database = row.pop("database_job")
                if database:
                    jobs.append(database)
                engines.extend(row.pop("engine_sha256"))
            assert left == right
        assert a == b
    assert len(jobs) == len(set(jobs)) == 140 and len(engines) == len(set(engines)) == 52


def test_shard_and_route_recheck_retains_inputs_and_every_value():
    path = BASE / "observations-d34.json"
    assert digest(path) == "f5b6de02dbb6b3a40db502f50a6f74bdb67c3470545dd48b0ca131b44652cad9"
    old = json.loads(path.read_bytes())
    path = BASE / "observations-d35b.json"
    assert digest(path) == "510e05d3ae940fe150e65cd4f74c8635706f14bc6bedeb5b804421ab8ad232d0"
    new = json.loads(path.read_bytes())
    assert new["head"] == "65c6664aa31bd18ea0d82a476e1b49158b7da6cd"
    assert new["tree"] == "6361b011f11d0a5d4bbb301c132638fed6a5238c"
    assert old["head"] == "c7e5663c553718f81328e42108cf388ac7cf07bf"
    assert new["source_count"] == 1188
    assert new["source_snapshot_sha256"] == "4fe13d201ff17c7627394d750de59fbe4b58796e8fdab86a9abd84b515731937"
    assert old["source_identity"].keys() == new["source_identity"].keys()
    changed = {name for name, value in new["source_identity"].items() if value != old["source_identity"][name]}
    assert changed == {
        "src/ls_prepost_mcp/domain/results/mpp_shards.py",
        "src/ls_prepost_mcp/history_tools.py",
    }
    jobs, engines = [], []

    assert old["sources"] == new["sources"] and old["prior"] == new["prior"]
    for a, b in zip(old["runs"], new["runs"], strict=True):
        for left, right in zip(a["requests"], b["requests"], strict=True):
            for row in (left, right):
                jobs.extend(row.pop("native_jobs"))
                jobs.append(row.pop("history_job"))
                database = row.pop("database_job")
                if database:
                    jobs.append(database)
                engines.extend(row.pop("engine_sha256"))
            assert left == right
        assert a == b
    assert len(jobs) == len(set(jobs)) == 140 and len(engines) == len(set(engines)) == 52
