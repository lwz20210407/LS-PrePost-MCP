"""Default native time checks on five builds retain unconfirmed Part identities."""

import hashlib
import json
import subprocess
from pathlib import Path

from tests.version_policy_evidence import assert_version_extension

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "docs/decisions/evidence/q01-native-comparison"


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def test_default_scope_preserves_unconfirmed_identity_despite_clock_agreement():
    path = BASE / "time-d34.json"
    assert digest(path) == "10fb2a8cd88ea04da090292b73ccb6dc3f80ad61af9ee7a27b0cd11b9dd1b1ab"
    doc = json.loads(path.read_bytes())
    assert doc["actual_git_revision"] == "c7e5663c553718f81328e42108cf388ac7cf07bf"
    assert doc["tree"] == "6b55cee8228233ee0e76b9e879975bb0a9be640d"
    assert doc["scope"] == "default" and len(doc["families"]) == 5
    active = json.loads((BASE / "time-d35b.json").read_bytes())
    # The archived run used the exact pre-G01 policy. Validate both the old bytes and the current addition.
    policy = "src/ls_prepost_mcp/native/versions.py"
    assert_version_extension(ROOT / policy, active["source_identity"][policy])
    latest = json.loads((BASE / "time-d56.json").read_bytes())
    for name, expected in active["source_identity"].items():
        if expected != latest["source_identity"][name]:
            blob = subprocess.check_output(["git", "show", active["actual_git_revision"] + ":" + name], cwd=ROOT)
            assert hashlib.sha256(blob.replace(b"\r\n", b"\n")).hexdigest() == expected
    for name, expected in latest["source_identity"].items():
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


def test_new_capture_preserves_prior_values_and_uses_new_jobs():
    path = BASE / "time-d33.json"
    assert digest(path) == "58175e93b8a7c19a4afda70ef2d9be675449eb3565a80674db39fd6d546f3b17"
    old = json.loads(path.read_bytes())
    new = json.loads((BASE / "time-d34.json").read_bytes())
    assert old["actual_git_revision"] == "8efc07c5290709cfabffbe11b0b29e7fccf75ac0"
    assert new["source_count"] == 1180
    assert new["source_snapshot_sha256"] == "82ac3fe02007a027ca8170915a4d91764c22061d2d87b148f4a9a1cc0cb42067"
    assert old["source_identity"].keys() == new["source_identity"].keys()
    changed = {name for name, value in new["source_identity"].items() if value != old["source_identity"][name]}
    assert changed == {
        "src/ls_prepost_mcp/core/contracts.py",
        "src/ls_prepost_mcp/domain/results/lasso_backend.py",
        "src/ls_prepost_mcp/domain/results/mpp_shards.py",
        "src/ls_prepost_mcp/result_overview.py",
    }
    jobs, engines = [], []

    assert old["families"] == new["families"]
    for a, b in zip(old["runs"], new["runs"], strict=True):
        assert a["version"] == b["version"]
        assert a["report_sha256"] != b["report_sha256"] and a["junit_sha256"] != b["junit_sha256"]
        for previous, current in zip(a["cases"], b["cases"], strict=True):
            for row, parent in ((previous, old), (current, new)):
                assert row.pop("actual_git_revision") == parent["actual_git_revision"]
                assert row["native_process"].pop("pid") > 0
                jobs.extend([row.pop("native_job_id"), row.pop("result_info_job_id")])
                engines.append(row.pop("engine_sha256"))
                assert len(row.pop("inspect_response_sha256")) == 64
            assert previous == current
    assert len(jobs) == len(set(jobs)) == 100 and len(engines) == len(set(engines)) == 50


def test_shard_and_route_recheck_retains_inputs_and_every_value():
    path = BASE / "time-d34.json"
    assert digest(path) == "10fb2a8cd88ea04da090292b73ccb6dc3f80ad61af9ee7a27b0cd11b9dd1b1ab"
    old = json.loads(path.read_bytes())
    path = BASE / "time-d35b.json"
    assert digest(path) == "16332d1f5095ff0bea0a727d218db936752bd14d4c2305dba03191121133ab20"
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
        "src/ls_prepost_mcp/post_tools.py",
    }
    jobs, engines = [], []

    assert old["families"] == new["families"]
    for a, b in zip(old["runs"], new["runs"], strict=True):
        assert a["version"] == b["version"]
        assert a["report_sha256"] != b["report_sha256"] and a["junit_sha256"] != b["junit_sha256"]
        for previous, current in zip(a["cases"], b["cases"], strict=True):
            for row, parent in ((previous, old), (current, new)):
                assert row.pop("actual_git_revision") == parent["actual_git_revision"]
                assert row["native_process"].pop("pid") > 0
                jobs.extend([row.pop("native_job_id"), row.pop("result_info_job_id")])
                engines.append(row.pop("engine_sha256"))
                assert len(row.pop("inspect_response_sha256")) == 64
            assert previous == current
    assert len(jobs) == len(set(jobs)) == 100 and len(engines) == len(set(engines)) == 50


def test_default_scope_rechecks_all_five_clocks_after_physical_channel_changes():
    old = json.loads((BASE / "time-d35b.json").read_bytes())
    path = BASE / "time-d56.json"
    assert digest(path) == "7e356d8412b5abfaf79474b69d8c5daa3d6a1ec8358f9a66f9e350d1cf8df1ac"
    new = json.loads(path.read_bytes())
    assert new["scope"] == "default" and new["source_count"] == 1276
    assert new["actual_git_revision"] == "9d77ff8f0070e80a7162c399969cc46dbb07ad93"
    assert new["tree"] == "b039eef489d9815e59a6841618defa14799c9f98"
    assert new["source_snapshot_sha256"] == "f1c33484e536f3b282cd8ce597a5df192b0c26d804e8509b6f742794a20d9509"
    assert new["plan_sha256"] == "ab3a0f2756a290f996c7c91561be00215609203e450489a45642771da759da45"
    before, current = old["source_identity"], new["source_identity"]
    assert set(current) == set(before) | {"src/ls_prepost_mcp/domain/results/physical.py"}
    assert {k for k, token in before.items() if current[k] != token} == {
        "src/ls_prepost_mcp/native/versions.py", "src/ls_prepost_mcp/domain/results/lasso_backend.py",
    }
    all_ids = set()
    for label in ("d33", "d34", "d35b", "d56"):
        replay = json.loads((BASE / f"time-{label}.json").read_bytes())
        ids = {row[key] for run in replay["runs"] for row in run["cases"]
               for key in ("result_info_job_id", "native_job_id")}
        assert len(ids) == 50 and ids.isdisjoint(all_ids)
        all_ids.update(ids)
    assert len(all_ids) == 200
    jobs, engines = [], []

    assert old["families"] == new["families"]
    for a, b in zip(old["runs"], new["runs"], strict=True):
        assert a["version"] == b["version"]
        assert a["report_sha256"] != b["report_sha256"] and a["junit_sha256"] != b["junit_sha256"]
        for previous, current in zip(a["cases"], b["cases"], strict=True):
            for row, parent in ((previous, old), (current, new)):
                assert row.pop("actual_git_revision") == parent["actual_git_revision"]
                assert row["native_process"].pop("pid") > 0
                jobs.extend([row.pop("native_job_id"), row.pop("result_info_job_id")])
                engines.append(row.pop("engine_sha256"))
                assert len(row.pop("inspect_response_sha256")) == 64
            assert previous == current
    assert len(jobs) == len(set(jobs)) == 100 and len(engines) == len(set(engines)) == 50
