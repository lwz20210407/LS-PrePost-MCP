"""Bind the two save_model MCP profiles to before-save, raw reopen and no-job rejection receipts."""
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RECORD = ROOT / "docs/decisions/evidence/p11-save-stdio/observations.json"
BUILDS = {f"4.{n}.0.1" for n in range(10, 15)}
TOOLS = {"compact": "lspp_run_operation", "full": "save_model"}
TYPOS = ["expected_count", "expected_part_id", "output_dir"]
COUNTS = {"nodes": 1946, "elements": 1341}
PARTS = [10, 20, 100]


def read():
    blob = RECORD.read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(blob).hexdigest() == "c41a0991821ece0a020ecccf3f7fc2c52b0595a0f780a7444fda766b5da7e3f5"
    return json.loads(blob)


def test_save_model_stdio_five_builds_bind_source_and_preserve_previous_failure():
    record = read()
    assert record["actual_git_revision"] == "b946e7b515ffe656b47f4b25f36d8f148b241640"
    assert record["source_tree"] == "f3fdeb79e4812d94d75025cc13fa8c25a0e22401"
    assert record["source_count"] == 1181
    assert len(record["source_identity"]) == 14
    for path, checksum in record["source_identity"].items():
        content = (ROOT / path).read_bytes().replace(b"\r\n", b"\n")
        assert hashlib.sha256(content).hexdigest() == checksum, path
    prior = record["prior"]
    assert prior["head"] == "8efc07c5290709cfabffbe11b0b29e7fccf75ac0"
    assert prior["native_executed"] is False
    assert set(prior["observations"]) == {"c413", "f413"}
    for profile, rows in prior["observations"].items():
        assert [r["parameter"] for r in rows] == TYPOS
        assert all(r["input_rejected_before_dispatch"] is (profile == "c413") for r in rows)
    groups = record["groups"]
    assert len(groups) == 10
    assert {(g["version"], g["profile"]) for g in groups} == {(v, p) for v in BUILDS for p in TOOLS}
    assert len({g["executable_sha256"] for g in groups}) == len(BUILDS)
    for build in BUILDS:
        pair = [g for g in groups if g["version"] == build]
        assert len({(g["config_sha256"], g["executable_sha256"]) for g in pair}) == 1
    assert len({g["schema_sha256"] for g in groups}) == 2


def test_save_model_stdio_unknown_arguments_create_no_jobs_or_outputs():
    for group in read()["groups"]:
        fields = group["unknown_fields"]
        assert [r["field"] for r in fields] == TYPOS
        for row in fields:
            assert row["tool"] == TOOLS[group["profile"]]
            assert row["error"] is True and row["unexpected_output"] is False
            assert row["jobs_before"] == row["jobs_after"] == 0
            assert all(re.fullmatch(r"[0-9a-f]{64}", row[k]) for k in ("response_sha256", "trace_sha256"))


def test_save_model_stdio_completes_raw_reopen_or_refuses_before_writing():
    record = read()
    source = record["input_tree"]
    assert source["tree"] == "9d281ffdfffe187de61f688095cf96dcd63c35aa75169aa5234becc6e1f86528"
    assert set(source["files"]) == {"mainboltaexpl.k", "bolted_connection_a.k", "control_explicit.k", "includes.k"}
    ids = []
    receipts = []
    for group in record["groups"]:
        assert [r["case"] for r in group["requests"]] == ["valid", "count", "part"]
        for row in group["requests"]:
            ids.append(row["job_id"])
            kind = row["case"]
            expected_counts = dict(COUNTS, nodes=1947) if kind == "count" else COUNTS
            expected_parts = [10, 20, 101] if kind == "part" else PARTS
            assert row["parameters"] == dict(expected_counts=expected_counts, expected_part_ids=expected_parts)
            assert row["expected"] == dict(counts=expected_counts, part_ids=expected_parts)
            expected_phases = {"before_save"}
            if kind == "valid":
                expected_phases.add("after_reopen")
                assert row["status"] == "succeeded" and row["differences"] == []
                assert row["saved_files"] == source["files"]
            else:
                assert row["status"] == "failed" and row["saved_files"] == {}
                expected = expected_counts if kind == "count" else expected_parts
                actual = COUNTS if kind == "count" else PARTS
                field = "counts" if kind == "count" else "part_ids"
                assert row["differences"] == [dict(phase="before_save", field=field, expected=expected, actual=actual)]
            assert {o["phase"] for o in row["observations"]} == expected_phases
            for obs in row["observations"]:
                ids.append(obs["job_id"])
                receipts.append(obs["engine_sha256"])
                assert obs["status"] == "succeeded" and obs["engine_status"] == "unverified"
                assert obs["returncode"] == 0 and obs["graphics"] is False and obs["pid"] > 0
                assert obs["raw_reopen"] is (obs["phase"] == "after_reopen")
                assert obs["counts"] == dict(COUNTS, states=1) and obs["part_ids"] == PARTS
    assert len(ids) == len(set(ids)) == 70
    assert len(receipts) == len(set(receipts)) == 40


def test_before_and_after_model_check_change_are_separate_equivalent_runs():
    before = RECORD.with_name("pre-model-check.json").read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(before).hexdigest() == "717e804d2b743e3a2d64c1d30ffce8e10c4751846904e09d8ded2826115e15f1"
    old, new = json.loads(before), read()
    assert old["actual_git_revision"] == "c7e5663c553718f81328e42108cf388ac7cf07bf"
    assert old["source_tree"] == "6b55cee8228233ee0e76b9e879975bb0a9be640d"
    assert old["source_count"] == 1180
    for key in ("task", "input_tree", "prior", "auditor_sha256"):
        assert old[key] == new[key]
    prior_modules, current_modules = old["source_identity"], new["source_identity"]
    assert current_modules.keys() == prior_modules.keys()
    assert {path for path in prior_modules if current_modules[path] != prior_modules[path]} == {
        "src/ls_prepost_mcp/model_target_tools.py"
    }
    ids, receipts = [], []
    for record in (old, new):
        for group in record["groups"]:
            for request in group["requests"]:
                ids.append(request.pop("job_id"))
                receipts.append(request.pop("result_sha256"))
                for check in request["observations"]:
                    ids.append(check.pop("job_id"))
                    receipts.append(check.pop("engine_sha256"))
                    receipts.append(check.pop("reply_sha256"))
                    assert check.pop("pid") > 0
    assert len(ids) == len(set(ids)) == 140
    assert len(receipts) == len(set(receipts)) == 220
    assert old["groups"] == new["groups"]
