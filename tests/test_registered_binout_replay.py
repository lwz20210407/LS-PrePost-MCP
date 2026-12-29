"""Replay public NCFORC, DEFORC and SECFORC through the current compact result API."""

import hashlib
import json
import re
import subprocess
from itertools import product
from pathlib import Path

from tests.compact_policy_evidence import assert_compact_direct_extension
from tests.nonfield_reader_evidence import BINOUT, assert_binout_source, assert_nonfield_module
from tests.results_help_evidence import check_entry_source
from tests.server_policy_evidence import assert_server_extension
from tests.version_policy_evidence import assert_version_extension

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/decisions/evidence"
KEYS = {"ncforc": "ncmcp", "deforc": "rot", "secforc": "sec"}
REFERENCE = json.loads((EVIDENCE / "q06-profile-binout/observations.json").read_bytes())
PREVIOUS = EVIDENCE / "q06-registered-replay/observations.json"
CURRENT = EVIDENCE / "q06-registered-replay/observations-d35b.json"


def checksum(file):
    return hashlib.sha256(file.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def read():
    assert checksum(CURRENT) == "dcdb1be522211de316cd3b6ce6ca1163a175ddb1a85f6d5d495f2ef6ec32be0b"
    return json.loads(CURRENT.read_bytes())


def test_registered_binout_input_families_and_current_route_bindings():
    record = read()
    assert record["actual_git_revision"] == "65c6664aa31bd18ea0d82a476e1b49158b7da6cd"
    assert record["source_tree"] == "6361b011f11d0a5d4bbb301c132638fed6a5238c"
    assert record["source_count"] == 1188
    assert len(record["source_identity"]) == 19
    # The archived run used the exact pre-G01 policy. Validate both the old bytes and the current addition.
    policy = "src/ls_prepost_mcp/native/versions.py"
    assert_version_extension(ROOT / policy, record["source_identity"][policy])
    for path, sha256 in record["source_identity"].items():
        if path != policy:
            blob = subprocess.check_output(["git", "show", record["actual_git_revision"] + ":" + path], cwd=ROOT)
            assert hashlib.sha256(blob.replace(b"\r\n", b"\n")).hexdigest() == sha256, path
    reader = "src/ls_prepost_mcp/domain/results/lasso_backend.py"
    blob = subprocess.check_output(["git", "show", record["actual_git_revision"] + ":" + reader], cwd=ROOT)
    assert hashlib.sha256(blob.replace(b"\r\n", b"\n")).hexdigest() == (
        "5cf0ef245b3d65643b138ee8fe0a53e6553dfb0abd3bb65b608ab9fd4d6ef039"
    )
    for database, spec in REFERENCE["reference_cases"].items():
        assert record["sources"][KEYS[database]][spec["owner"]] == spec["staged_sha256"]
        assert spec["units"] == spec["time_units"] == "as_stored"
    assert len(REFERENCE["failed_attempts"]) == 8


def test_registered_channels_survive_all_five_builds_without_reusing_jobs():
    data = read()
    previous = {(r["version"], r["database"]): r for r in REFERENCE["clean_replays"]}
    assert set(previous) == set(product({f"4.{i}.0.1" for i in range(10, 15)}, KEYS))
    reports = data["replays"]
    assert len(reports) == 15
    assert {(r["version"], r["database"]) for r in reports} == set(previous)
    assert sum(row["samples"] for row in reports) == 129955
    assert len({row["engine_sha256"] for row in reports}) == 15
    ids = {i for row in previous.values() for i in [row["job_id"], *row["reader_jobs"].values()]}
    assert len(ids) == 35
    for row in reports:
        assert row["profile"] == "compact" and row["status"] == "succeeded"
        assert row["csv_directory"] == row["marker"] == "job"
        assert row["returncode"] == 0 and row["graphics"] is False and not row["diagnostics"]
        assert row["commit"] == data["actual_git_revision"] and row["source_tree"] == data["source_tree"]
        earlier = previous[row["version"], row["database"]]
        for key in ("reader_csv", "samples_sha256", "registry_sha256", "staged_sha256", "max_abs_error",
                    "max_time_error", "marker_sha256", "executable_sha256", "config_sha256", "samples", "series"):
            assert row[key] == earlier[key], key
        assert row["samples"] == REFERENCE["reference_cases"][row["database"]]["samples"]
        assert (row["max_abs_error"] > 0) == (row["max_time_error"] > 0) == (row["database"] == "secforc")
        for value in [row["prepared_job_id"], row["job_id"], *row["reader_jobs"].values()]:
            assert value not in ids and re.fullmatch("[0-9a-f]{32}", value)
            ids.add(value)
    assert len(ids) == 85


def test_metadata_free_shard_change_preserves_all_registered_samples():
    assert checksum(PREVIOUS) == "d5f6fa297443c9041fae8cdc64a7a195c7c077bd0ca20ae4ece2bea2d01f1d55"
    old = json.loads(PREVIOUS.read_bytes())
    new = read()
    assert old["actual_git_revision"] == "c7e5663c553718f81328e42108cf388ac7cf07bf"
    assert old["source_tree"] == "6b55cee8228233ee0e76b9e879975bb0a9be640d" and old["source_count"] == 1180
    assert new["source_snapshot_sha256"] == "4fe13d201ff17c7627394d750de59fbe4b58796e8fdab86a9abd84b515731937"
    assert new["sources"] == old["sources"]
    before, after = old["source_identity"], new["source_identity"]
    assert before.keys() == after.keys()
    assert {path for path in before if before[path] != after[path]} == {
        "src/ls_prepost_mcp/domain/results/mpp_shards.py",
    }
    jobs = set()
    for left, right in zip(old["replays"], new["replays"], strict=True):
        assert left.keys() == right.keys()
        changes = {k for k in left if left[k] != right[k]}
        assert changes <= {
            "commit", "source_tree", "pid", "prepared_job_id", "job_id", "reader_jobs",
            "engine_sha256", "manifest_sha256", "script_sha256",
        }
        assert {"commit", "source_tree", "prepared_job_id", "job_id", "reader_jobs", "engine_sha256"} <= changes
        for row in (left, right):
            for job in (row["prepared_job_id"], row["job_id"], *row["reader_jobs"].values()):
                assert job not in jobs
                jobs.add(job)
    assert len(jobs) == 100


def test_current_server_and_reader_match_all_registered_native_samples():
    path = CURRENT.with_name("observations-d56.json")
    assert checksum(path) == "257571365f72e53da4cf665fa31c00a25696e6903cec924c6bc5d40a1142f475"
    current = json.loads(path.read_bytes())
    assert current["actual_git_revision"] == "9d77ff8f0070e80a7162c399969cc46dbb07ad93"
    assert current["source_tree"] == "b039eef489d9815e59a6841618defa14799c9f98"
    assert current["source_count"] == 1276 and current["source_snapshot_sha256"] == "f1c33484e536f3b282cd8ce597a5df192b0c26d804e8509b6f742794a20d9509"
    assert current["plan_sha256"] == "e314ebe8453c87ede5ba35d2f89a19f68196ec5e57ff7290f7937cdca341d396"
    prior = read()
    assert current["sources"] == prior["sources"]
    before, after = prior["source_identity"], current["source_identity"]
    assert before.keys() == after.keys()
    assert {k for k, v in before.items() if v != after[k]} == {
        "src/ls_prepost_mcp/native/versions.py", "src/ls_prepost_mcp/server.py",
    }
    for file, token in after.items():
        if file == "src/ls_prepost_mcp/server.py":
            # Canonical extract_database avoids the legacy parser.
            assert_server_extension(ROOT / file, token)
        elif file == "src/ls_prepost_mcp/compact_server.py":
            # registered_readback sends both extract_database and run_script directly.
            assert_compact_direct_extension(ROOT / file, token)
        elif file == BINOUT:
            assert_binout_source(ROOT / file, token)
        else:
            check_entry_source(ROOT / file, token)
    assert_nonfield_module(ROOT / "src/ls_prepost_mcp/domain/results/lasso_backend.py", current["reader_sha256_lf"])
    original = json.loads(PREVIOUS.read_bytes())
    jobs = {i for row in REFERENCE["clean_replays"] for i in (row["job_id"], *row["reader_jobs"].values())}
    assert len(jobs) == 35
    for record in (original, prior, current):
        reports = record["replays"]
        assert len(reports) == 15 and sum(case["samples"] for case in reports) == 129955
        assert len({case["engine_sha256"] for case in reports}) == 15
        for row in reports:
            assert row["commit"] == record["actual_git_revision"] and row["source_tree"] == record["source_tree"]
            for uid in (row["job_id"], row["prepared_job_id"], *row["reader_jobs"].values()):
                assert re.fullmatch("[0-9a-f]{32}", uid) and uid not in jobs
                jobs.add(uid)
    assert len(jobs) == 185
    for old, measured in zip(prior["replays"], current["replays"], strict=True):
        assert old.keys() == measured.keys()
        changes = {k for k in old if old[k] != measured[k]}
        assert {"commit", "source_tree", "prepared_job_id", "job_id", "reader_jobs", "engine_sha256"} <= changes
        assert changes <= {
            "commit", "source_tree", "pid", "prepared_job_id", "job_id", "reader_jobs",
            "engine_sha256", "manifest_sha256", "script_sha256",
        }
