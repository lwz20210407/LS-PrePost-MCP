"""Five headless builds, independent raw-array and native CSV checks including rejected slots."""

import hashlib
import json
import subprocess
from datetime import datetime
from pathlib import Path

from tests.history_columns_evidence import PRIOR, check_history_source
from tests.history_host_evidence import READER, check_host
from tests.nonfield_reader_evidence import BINOUT, assert_binout_source
from tests.results_help_evidence import check_entry_source
from tests.server_policy_evidence import assert_server_extension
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
            archive = subprocess.check_output(["git", "show", active["actual_git_revision"] + ":" + name], cwd=ROOT)
            assert hashlib.sha256(archive.replace(b"\r\n", b"\n")).hexdigest() == signature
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


def test_rechecked_histories_and_counterexamples_after_physical_reader_change():
    record = BASE / "observations-d56.json"
    assert digest(record) == "928bf0eb56c3cad707832d789b824084a073e08338751cc43f1f171bb81dc21f"
    new = json.loads(record.read_bytes())
    assert new["actual_git_revision"] == "9d77ff8f0070e80a7162c399969cc46dbb07ad93"
    assert new["tree"] == "b039eef489d9815e59a6841618defa14799c9f98"
    assert new["source_count"] == 1276
    assert new["source_snapshot_sha256"] == "f1c33484e536f3b282cd8ce597a5df192b0c26d804e8509b6f742794a20d9509"
    assert new["plan_sha256"] == "e5d65a9ef9f9354d26e3aa662d67a8a20a7b83226a6d04871b7118d525f69457"
    builds = [json.loads((BASE / name).read_bytes()) for name in (
        "observations.json", "observations-d34.json", "observations-d35b.json", "observations-d56.json"
    )]
    old = builds[-2]
    assert old["families"] == new["families"]
    before, after = old["source_identity"], new["source_identity"]
    assert len(after) == 24
    assert after.keys() - before.keys() == {
        "src/ls_prepost_mcp/domain/results/physical.py", "src/ls_prepost_mcp/result_validity.py"
    }
    assert {p for p in before if before[p] != after[p]} == {
        "src/ls_prepost_mcp/server.py", "src/ls_prepost_mcp/native/versions.py",
        "src/ls_prepost_mcp/domain/results/lasso_backend.py", "src/ls_prepost_mcp/history_tools.py",
        "tests/test_history_native.py",
    }
    current_reader = check_host(BASE, "5922c87a64433b0f5b976b25092eba8f94ae7aef2aab8943162dd04d1d6d162e")
    for name, expected in after.items():
        if name == "src/ls_prepost_mcp/server.py":
            # Canonical calls use the strict parser on both builds.
            assert_server_extension(ROOT / name, expected)
        elif name == READER:
            assert digest(ROOT / name) == current_reader
        elif name == BINOUT:
            assert_binout_source(ROOT / name, expected)
        elif name in PRIOR:
            check_history_source(name, expected)
        else:
            check_entry_source(ROOT / name, expected)
    for a, b in zip(old["runs"], new["runs"], strict=True):
        assert dict(a, requests=b["requests"]) == b
        for left, right in zip(a["requests"], b["requests"], strict=True):
            assert right["process"]["pid"] > 0
            assert right == dict(
                left, native_job=right["native_job"], history_job=right["history_job"],
                engine_sha256=right["engine_sha256"], process=dict(left["process"], pid=right["process"]["pid"]),
            )
    evidence = BASE / "points-d56.json"
    assert digest(evidence) == "c30732a7fbed7a070838aa8964dbc13433ac0760d033ea72c26080ba59112a14"
    proof = json.loads(evidence.read_bytes())
    assert proof["head"] == new["actual_git_revision"]
    jobs = [item for batch in builds for run in batch["runs"] for row in run["requests"]
            for item in (row["history_job"], row["native_job"])]
    assert len({row["engine_sha256"] for build in builds for run in build["runs"] for row in run["requests"]}) == 120
    assert set(proof["hosts"]) == {"full", "compact"}
    assert len(proof["scl"]) == 30
    times = []
    for run in new["runs"]:
        cases = {r["case"]: r for r in run["requests"]}
        assert cases["shell1"]["scl_csv_sha256"] == cases["shell3"]["scl_csv_sha256"]
        for case in cases.values():
            child = proof["scl"].pop(case["native_job"])
            assert child["ids"] == case["entity_ids"]
            assert child["states"] == case["expected"]["states"]
            assert child["domain"] == case["domain"].upper()
            assert child["sample"] == (case["native_sampling"].upper() if case["domain"] == "shell" else "0")
            assert child["field"] == ("disp_z" if case["domain"] == "node" else "stress_x")
            times.append(tuple(map(datetime.fromisoformat, child["time"])))
    assert not proof["scl"] and all(a < b <= c < d for (a, b), (c, d) in zip(times, times[1:]))
    for batch in proof["hosts"].values():
        assert batch.keys() == cases.keys()
        for label, host in batch.items():
            jobs.append(host["job"])
            assert host["samples"] == cases[label]["compared"] and len(host["csv"]) == 2
            if label == "shell3":
                assert host["csv"] == proof["hosts"]["full"][label]["csv"]
                assert host["csv"] != cases["shell1"]["history_csv_sha256"]
                assert cases[label]["history_csv_sha256"] == []
            else:
                assert host["csv"] == cases[label]["history_csv_sha256"]
    assert len(jobs) == len(set(jobs)) == 252
    failed = cases["shell3"]
    assert len(proof["controls"]) == failed["mismatches"] == 12
    assert {(r["state"], r["id"]) for r in proof["controls"]} == {
        (state, element) for state in range(2, 8) for element in (25, 17)
    }
    for sample in proof["controls"]:
        assert sample["native_mid"] == sample["raw1"]
        assert abs(sample["native_mid"] - sample["raw3"]) == sample["absolute"] > sample["tolerance"]
        index = failed["entity_ids"].index(sample["id"])
        assert sample["tolerance"] == 2e-5 * abs(sample["raw3"]) + 1e-6 * failed["expected"]["peaks"][index]
    worst = max(proof["controls"], key=lambda r: r["absolute"] / r["tolerance"])
    assert worst["id"] == failed["worst_id"] == 25 and worst["state"] == failed["worst_state"] == 7
    assert worst["time"] == 100 and worst["absolute"] == failed["max_abs_error"]
    assert worst["absolute"] / worst["tolerance"] == failed["worst_ratio"] > 47000
