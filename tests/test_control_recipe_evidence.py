"""Current P10 evidence is source-bound; archived material evidence stays immutable."""
import hashlib
import json
import re
import subprocess
from pathlib import Path

from tools.contact_geometry_evidence import evidence_path, read_evidence

ROOT = Path(__file__).resolve().parents[1]


def strings(value):
    if isinstance(value, dict):
        for key, item in value.items():
            yield key
            yield from strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from strings(item)
    elif isinstance(value, str):
        yield value


def test_control_recipe_evidence_retains_actual_scope_and_explicit_native_projection():
    from tools.verify_p10_control_roundtrip import CAPTURE_SOURCE_PATHS, fixture

    data = read_evidence("P10")
    assert data["status"] == "partial" and data["task_acceptance_complete"] is False
    assert data["working_tree_dirty"] is False and data["native_executed"] is True
    assert data["typed_control_recognition"] == "unverified" and data["physical_response"] == "not_run"
    assert data["host"]["passed"] == len(data["host"]["cases"]) > 0
    assert all(row["passed"] for row in data["host"]["cases"])
    assert data["regression"]["actual_git_revision"] == "21978f8fd58a359754636503392cf4bb888d7b1d"
    assert data["regression"]["working_tree_dirty"] is False and data["regression"]["failed"] == 2
    expected = fixture()["expected"]["controls"]
    assert {row["profile"] for row in data["native_runs"]} == {"4.13", "4.10"}
    jobs = []
    for run in data["native_runs"]:
        assert run["actual_git_revision"] == data["actual_git_revision"] and run["working_tree_dirty"] is False
        assert run["creation_mode"] == "recipe" and run["recipe_reference"].startswith("model:control-output@")
        assert run["status"] == "passed" and run["differences"] == [] and all(run["guards"].values())
        assert run["explicit_expected"] == expected
        assert set(run["explicit_readback"]) == set(expected)
        for keyword, fields in expected.items():
            for name, value in fields.items():
                actual = run["explicit_readback"][keyword][name]
                assert type(actual) in (int, float) and abs(actual - value) <= 1e-13 + 1e-8 * abs(value)
        assert len(run["native_job_ids"]) == 3 and len(set(run["native_job_ids"])) == 3
        jobs += run["native_job_ids"]
    assert len(jobs) == len(set(jobs)) == 6
    sources = {item["path"]: item for item in data["capture_source_identity"]}
    assert set(sources) == set(CAPTURE_SOURCE_PATHS)
    for path, identity in sources.items():
        current = subprocess.check_output(["git", "hash-object", path], cwd=ROOT, text=True, timeout=15).strip()
        recorded = subprocess.check_output(["git", "rev-parse", data["actual_git_revision"] + ":" + path],
                                           cwd=ROOT, text=True, timeout=15).strip()
        assert current == recorded == identity["git_blob_id"], path
        assert hashlib.sha256((ROOT / path).read_bytes().replace(b"\r\n", b"\n")).hexdigest() == identity["sha256_lf"]


def test_new_control_contexts_have_reports_and_preserve_prior_capture_bytes():
    data = read_evidence("P10")
    p03 = read_evidence("P03")
    for path, evidence in ((evidence_path("P10"), data), (evidence_path("P03"), p03)):
        assert len(path.read_bytes()) < 512 * 1024
        report = path.with_name(evidence["report"]).read_bytes().replace(b"\r\n", b"\n")
        assert hashlib.sha256(report).hexdigest() == evidence["report_sha256_lf"]
        assert all(re.search(r"[A-Za-z]:[\\/]|\\\\[^\\]+\\", item) is None for item in strings(evidence))
    for record in data["preserved_historical_files"]:
        raw = (ROOT / record["path"]).read_bytes().replace(b"\r\n", b"\n")
        assert hashlib.sha256(raw).hexdigest() == record["sha256_lf"]


def test_current_control_receipts_bind_both_cli_exits_processes_and_separate_host_run():
    from tools.contact_geometry_evidence import INDEX

    def bound(entry, digest_key):
        path = ROOT / entry["path"]
        assert path.resolve().is_relative_to((ROOT / "docs/decisions/evidence").resolve())
        raw = path.read_bytes().replace(b"\r\n", b"\n")
        assert len(raw) < 512 * 1024 and hashlib.sha256(raw).hexdigest() == entry[digest_key]
        record = json.loads(raw)
        report = path.with_name("report.md").read_bytes().replace(b"\r\n", b"\n")
        assert hashlib.sha256(report).hexdigest() == entry["report_sha256_lf"] == record["report_sha256_lf"]
        assert record["actual_git_revision"] == entry["actual_git_revision"]
        assert record["working_tree_dirty"] is False and record["status"] == "partial"
        return record

    index = json.loads(INDEX.read_text(encoding="utf8"))
    selected = index["current"]["P10"]
    data = bound(selected, "sha256_lf")
    assert data == read_evidence("P10")
    assert data["host_replay"] == index["current_P10_host_replay"]
    host = bound(data["host_replay"], "evidence_sha256_lf")
    assert host["native_executed"] is False and host["verification_level"] == "L1"
    assert host["actual_git_revision"] == data["actual_git_revision"]
    assert host["source_snapshot_sha256"] == data["source_snapshot_sha256"] == selected["source_snapshot_sha256"]
    assert host["source_before_after_equal"] is True and host["overlapping_role_runs_not_unique_coverage"] is True
    assert host["passed"] == len(host["cases"]) == 108
    assert all(host[key] == value for key, value in data["host"].items())
    assert host["raw_receipts"] == data["raw_receipts"]["host_receipts"]
    assert host["raw_receipts"]["source_before_sha256"] == host["raw_receipts"]["source_after_sha256"]
    for key, count in (("product_source_identity", 48), ("test_source_identity", 4)):
        rows = host[key]
        assert len(rows) == len({row["path"] for row in rows}) == count
        for row in rows:
            local = (ROOT / row["path"]).resolve()
            assert local.is_relative_to(ROOT)
            raw = local.read_bytes().replace(b"\r\n", b"\n")
            assert hashlib.sha256(raw).hexdigest() == row["sha256_lf"], row["path"]
    assert len(data["native_runs"]) == 2
    capsule = {job["job_id"]: job for job in data["p08_refresh_capsule"]["native_jobs"]}
    for run in data["native_runs"]:
        assert type(run["cli_exit_code"]) is int and run["cli_exit_code"] == 0
        assert run["saved_sha256"] == run["staged_input_sha256"]
        for field in ("exit_receipt_sha256", "cli_log_sha256", "comparison_sha256", "readback_sha256"):
            assert re.fullmatch("[0-9a-f]{64}", run[field])
        assert [p["job_id"] for p in run["processes"]] == run["native_job_ids"]
        assert [p["action"] for p in run["processes"]] == ["inspect_model", "inspect_model", "export_keyword"]
        for process in run["processes"]:
            job = capsule[process["job_id"]]
            assert job["profile"] == run["profile"] and job["role"] == process["action"]
            assert process["returncode"] == 0 and process["timed_out"] is False and process["pid"] > 0
            assert process["graphics"] is False and process["nographics"] is True
            assert process["process_isolation"] == "windows_job"
            assert process["configuration_input"]["source_sha256"] == job["configuration_sha256"]
            assert process["configuration_input"]["source_modified"] is False
    prior = bound(data["previous_current"], "sha256_lf")
    previous_host = bound(host["previous_current"], "evidence_sha256_lf")
    assert data["regression"] == prior["regression"]
    assert previous_host["cases"] == host["cases"]
    assert set(capsule).isdisjoint(uid for run in prior["native_runs"] for uid in run["native_job_ids"])
