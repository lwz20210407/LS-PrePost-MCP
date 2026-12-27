"""Five headless builds, independent raw-array and native CSV checks including rejected slots."""

import hashlib
import json
from pathlib import Path

from tests.version_policy_evidence import assert_version_extension

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "docs/decisions/evidence/q05-d3plot-histories"


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def test_current_public_inputs_and_all_user_ids_are_discriminating():
    path = BASE / "observations-d34.json"
    assert digest(path) == "6721c79099fd03dbd6ed1dd92d65133eefc1d64a98e070c851890902cdae68d0"
    record = json.loads(path.read_bytes())
    assert record["actual_git_revision"] == "c7e5663c553718f81328e42108cf388ac7cf07bf"
    assert record["tree"] == "6b55cee8228233ee0e76b9e879975bb0a9be640d"
    active = json.loads((BASE / "observations-d35b.json").read_bytes())
    # The archived run used the exact pre-G01 policy. Validate both the old bytes and the current addition.
    policy = "src/ls_prepost_mcp/native/versions.py"
    assert_version_extension(ROOT / policy, active["source_identity"][policy])
    for name, signature in active["source_identity"].items():
        if name != policy:
            assert digest(ROOT / name) == signature
    assert {k: len(r["hashes"]) for k, r in record["families"].items()} == {"projectile": 17, "shell": 8}
    assert [r["version"] for r in record["runs"]] == [f"4.{i}.0.1" for i in range(10, 15)]
    jobs, engines, passed, refused = set(), set(), [], []
    for run in record["runs"]:
        assert run["profile"] == ("compact" if run["version"] in ("4.11.0.1", "4.14.0.1") else "full")
        cases = {r["case"]: r for r in run["requests"]}
        assert len(run["requests"]) == 6
        assert set(cases) == {"node", "solid", "shell1", "shell2", "shell5", "shell3"}
        assert cases["node"]["entity_ids"] == [5004, 4643] and cases["node"]["quantity"] == "displacement_z"
        assert cases["solid"]["entity_ids"] == [973, 1343] and cases["solid"]["quantity"] == "sxx"
        for name, slot, layer in [("shell1", 1, "mid"), ("shell2", 2, "inner"),
                                  ("shell5", 5, "outer"), ("shell3", 3, "mid")]:
            r = cases[name]
            assert r["entity_ids"] == [25, 17] and r["quantity"] == "sxx"
            assert r["stored_point"] == slot and r["native_sampling"] == layer
        for name, row in cases.items():
            jobs.update([row["history_job"], row["native_job"]])
            engines.add(row["engine_sha256"])
            assert row["engine_status"] == "unverified" and row["process"]["returncode"] == 0
            assert row["process"]["graphics"] is False and row["process"]["timed_out"] is False
            assert row["process"]["process_isolation"] == "windows_job"
            ref = row["expected"]
            assert min(ref["peaks"]) > 0 and ref["separation"] > 0.001 * max(ref["peaks"])
            assert row["compared"] == 2 * ref["states"]
            assert row["units"]["time"] == "source_native_time"
            assert row["units"]["value"] == ("source_native_length" if name == "node" else "source_native_stress")
            if name == "shell3":
                assert row["status"] == "failed" and "disagreement" in row["reason"]
                assert row["history_csv_sha256"] == [] and row["mismatches"] == 12
                assert row["scl_csv_sha256"] == cases["shell1"]["scl_csv_sha256"]
                assert ref["raw_sha256"] != cases["shell1"]["expected"]["raw_sha256"]
                refused.append(row)
            else:
                assert row["status"] == "succeeded" and len(row["history_csv_sha256"]) == 2
                assert row["mismatches"] == 0 and 0 <= row["worst_ratio"] <= 1
                passed.append(row)
    assert len(jobs) == 60 and len(engines) == 30
    assert len(passed) == 25 and sum(r["compared"] for r in passed) == 530
    assert len(refused) == 5 and sum(r["compared"] for r in refused) == 70


def test_new_capture_preserves_prior_values_and_uses_new_jobs():
    path = BASE / "observations.json"
    assert digest(path) == "b7f6b74dee1a04dc1f08ee9d51f41887af49542c7885e45aee747f495294dc43"
    old = json.loads(path.read_bytes())
    new = json.loads((BASE / "observations-d34.json").read_bytes())
    assert old["actual_git_revision"] == "8efc07c5290709cfabffbe11b0b29e7fccf75ac0"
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

    assert old["families"] == new["families"]
    for a, b in zip(old["runs"], new["runs"], strict=True):
        for left, right in zip(a["requests"], b["requests"], strict=True):
            for row in (left, right):
                jobs.extend([row.pop("history_job"), row.pop("native_job")])
                engines.append(row.pop("engine_sha256"))
                assert row["process"].pop("pid") > 0
            assert left == right
        assert a == b
    assert len(jobs) == len(set(jobs)) == 120 and len(engines) == len(set(engines)) == 60


def test_shard_and_route_recheck_retains_inputs_and_every_value():
    path = BASE / "observations-d34.json"
    assert digest(path) == "6721c79099fd03dbd6ed1dd92d65133eefc1d64a98e070c851890902cdae68d0"
    old = json.loads(path.read_bytes())
    path = BASE / "observations-d35b.json"
    assert digest(path) == "96236a0d789bd8c67db407564960ff7901538335a8766b9e8a9f5f663774b2bd"
    new = json.loads(path.read_bytes())
    assert new["actual_git_revision"] == "65c6664aa31bd18ea0d82a476e1b49158b7da6cd"
    assert new["tree"] == "6361b011f11d0a5d4bbb301c132638fed6a5238c"
    assert old["actual_git_revision"] == "c7e5663c553718f81328e42108cf388ac7cf07bf"
    assert new["source_count"] == 1188
    assert new["source_snapshot_sha256"] == "4fe13d201ff17c7627394d750de59fbe4b58796e8fdab86a9abd84b515731937"
    assert old["source_identity"].keys() == new["source_identity"].keys()
    changed = {name for name, value in new["source_identity"].items() if value != old["source_identity"][name]}
    assert changed == {
        "src/ls_prepost_mcp/domain/results/mpp_shards.py",
        "src/ls_prepost_mcp/history_tools.py",
    }
    jobs, engines = [], []

    assert old["families"] == new["families"]
    for a, b in zip(old["runs"], new["runs"], strict=True):
        for left, right in zip(a["requests"], b["requests"], strict=True):
            for row in (left, right):
                jobs.extend([row.pop("history_job"), row.pop("native_job")])
                engines.append(row.pop("engine_sha256"))
                assert row["process"].pop("pid") > 0
            assert left == right
        assert a == b
    assert len(jobs) == len(set(jobs)) == 120 and len(engines) == len(set(engines)) == 60
