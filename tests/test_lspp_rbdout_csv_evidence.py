"""The selected finite CSV Service capture stays distinct from native RBDOUT."""
import hashlib
import json
import re
import subprocess
from pathlib import Path

from tools.current_ascii_evidence import read_current_ascii_evidence, read_historical_ascii_evidence

ROOT = Path(__file__).resolve().parents[1]
PRODUCTS = {
    "src/ls_prepost_mcp/domain/results/lspp_rbdout_csv.py",
    "src/ls_prepost_mcp/results_target_tools.py",
    "src/ls_prepost_mcp/domain/results/ascii_records.py",
    "src/ls_prepost_mcp/domain/results/lasso_backend.py",
    "src/ls_prepost_mcp/config.py", "src/ls_prepost_mcp/jobs.py",
    "src/ls_prepost_mcp/core/contracts.py", "src/ls_prepost_mcp/service.py",
    "src/ls_prepost_mcp/server.py", "src/ls_prepost_mcp/compact_server.py",
    "src/ls_prepost_mcp/operation_registry.py", "src/ls_prepost_mcp/registry.py",
}
TESTS = {"tests/test_lspp_rbdout_csv_" + name + ".py" for name in (
    "parser", "verifier", "service", "resource_bounds", "response_bounds")}
TESTS.add("tools/verify_lspp_rbdout_csv.py")


def record():
    return read_current_ascii_evidence(ROOT, "rbdout_csv")


def test_csv_capture_binds_all_twelve_consumed_products_and_six_test_verifier_sources():
    data = record()
    assert data["schema"] == "q06-rbdout-csv-service-evidence/v1"
    assert data["status"] == "partial" and data["verification_level"] == "L1"
    assert data["source_kind"] == "lspp_csv_export" and data["source_format"] == "rbdout"
    run, = data["runs"]
    assert run["working_tree_dirty"] is False and run["complete_source_files"] == 741
    assert run["actual_git_revision"] == "abcf22023311222e9d8dcf0f75d475f5fe6831ae"
    assert run["git_diff_sha256"] == hashlib.sha256(b"").hexdigest()
    for group, expected in (("product_source_identity", PRODUCTS), ("test_source_identity", TESTS)):
        items = data[group]
        assert len(items) == len({row["path"] for row in items}) == len(expected)
        assert {row["path"] for row in items} == expected
        for row in items:
            path = Path(row["path"])
            assert not path.is_absolute() and ".." not in path.parts
            raw = (ROOT / path).read_bytes().replace(b"\r\n", b"\n")
            assert hashlib.sha256(raw).hexdigest() == row["sha256_lf"], row["path"]
            blob = subprocess.check_output(["git", "rev-parse", run["actual_git_revision"] + ":" + row["path"]],
                                           cwd=ROOT, text=True, timeout=15).strip()
            assert blob == row["git_blob_id"] and re.fullmatch(r"[a-f0-9]{40}", blob)
    # Metadata routing and this new post-capture test are not claimed as executed capture dependencies.
    assert "tools/current_ascii_evidence.py" not in PRODUCTS | TESTS


def test_current_csv54_positive_and_stub_negative_have_finite_independent_roles():
    data = record()
    run, = data["runs"]
    assert run["source_count"] == len(run["cases"]) == 2
    curves = [curve for case in run["cases"] for curve in case["curves"]]
    assert len(curves) == run["successful_host_requests"] == 54
    assert all(len(case["curves"]) == len({row["component"] for row in case["curves"]}) == 27 for case in run["cases"])
    assert sum(row["compared_values"] for row in curves) == run["compared_values"] == 6804
    assert sum(row["nonzero_values"] for row in curves) == run["nonzero_values"] == 3640
    rotation = [row for row in curves if "rotation" in row["component"]]
    assert sum(row["compared_values"] for row in rotation) == run["rotational_values"] == 3024
    assert sum(row["nonzero_values"] for row in rotation) == run["nonzero_rotational_values"] == 1440
    assert all(row["exact_float64_token_comparison"] is True for row in curves)
    failed, = run["negative_cases"]
    assert run["expected_failed_host_requests"] == 1 and failed["status"] == "failed" and failed["artifacts"] == 0
    assert failed["native_parser_supported"] is False
    assert failed["source_stat_unchanged"] is True and failed["source_namespace_unchanged"] is True
    assert failed["size_bytes"] == 146
    identifiers = [row["job_id"] for row in curves] + [failed["job_id"]]
    assert len(identifiers) == len(set(identifiers)) == run["unique_host_uuids"] == 55
    assert all(re.fullmatch(r"[a-f0-9]{32}", uid) for uid in identifiers)
    assert run["all_input_sha_stat_namespace_unchanged"] is True
    assert run["all_product_source_before_after_unchanged"] is True
    assert run["native_call_attempts"] == 0 and run["native_executed"] is False


def test_csv_unknown_mapping_and_native_limits_are_not_upgraded_by_publication():
    data = record()
    assert data["native_executed"] is False and data["native_ascii_rbdout_supported"] is False
    assert data["native_check_supported"] is False and data["backend"] == "ls-prepost-csv-export"
    assert "Printed token 90 physical mapping unknown; IDs null" in data["limits"]
    assert "Units and angular units are caller declarations; frame unknown" in data["limits"]
    assert "Raw/unmasked deletion validity unknown" in data["limits"]
    assert all(case["duplicate_time_count"] == 0 for case in data["runs"][0]["cases"])
    parser_history, = data["history"]
    assert parser_history["kind"] == "parser_only" and parser_history["public_service_executed"] is False
    assert parser_history["actual_git_revision"] != data["runs"][0]["actual_git_revision"]


def test_resource_and_compact_identity_contract_is_separate_from_large_real_capture():
    data = record()
    contract = data["publication_source_contract"]
    assert contract["origin"] == "post_capture_source_contract_metadata_not_new_execution"
    assert contract["parser_max_input_bytes"] == 256 * 1024**2
    assert contract["parser_max_record_chars"] == 16384 and contract["parser_max_rows"] == 1_000_000
    encoding = data["synthetic_response_encoding"]
    assert encoding["inline_limit"] == 10000 and encoding["large_encoding"] == "contiguous_ranges_v1"
    assert encoding["recovery"] == "first + offset * step for offsets 0..count-1"
    assert encoding["samples_truncated"] is False
    assert contract["large_response_evidence"] == "synthetic fixtures at lowered threshold; not a >10000-row public capture"
    assert all(case["rows"] < encoding["inline_limit"] for case in data["runs"][0]["cases"])
    assert contract["all_identities_validated_before_compaction"] is True
    assert contract["numeric_CSV_rows_truncated"] is False


def test_current_csv_report_is_lf_sealed_and_contains_no_private_path_or_input_rows():
    data = record()
    context = json.loads((ROOT / "docs/decisions/evidence/q06-current.json").read_text(encoding="utf8"))
    path = ROOT / context["current"]["rbdout_csv"]["path"]
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    report = path.with_name("report.md").read_bytes().replace(b"\r\n", b"\n")
    assert len(raw) < 512 * 1024 and hashlib.sha256(report).hexdigest() == data["report_sha256_lf"]
    assert re.search(rb"[A-Za-z]:[\\/]|\\\\[^\\]+\\", raw) is None
    assert b"no historical per-input stat/namespace record" in raw


def test_csv_replay_checks_same_members_with_new_manifests_and_retains_earlier_guard_limit():
    previous = read_historical_ascii_evidence(ROOT, "rbdout_csv_before_abcf220")
    old, = previous["runs"]
    run, = record()["runs"]
    assert old["actual_git_revision"] == "26dc4eaff90f7409a2a01b53ffdade7920154c47"
    assert old["complete_source_files"] == 728
    assert "aggregate guard only" in old["negative_cases"][0]["captured_stat_namespace_detail"]
    for group in ("cases", "negative_cases"):
        assert {(c["member"], c["size_bytes"], c["sha256"]) for c in old[group]} == {
            (c["member"], c["size_bytes"], c["sha256"]) for c in run[group]
        }
    assert run["source_catalog_sha256"] != old["source_catalog_sha256"]
    assert run["capture_receipt_sha256"] != old["capture_receipt_sha256"]
    for key in ("job_id", "manifest_sha256"):
        prior = {row[key] for case in old["cases"] for row in case["curves"]} | {old["negative_cases"][0][key]}
        replay = {row[key] for case in run["cases"] for row in case["curves"]} | {run["negative_cases"][0][key]}
        assert len(prior) == len(replay) == 55 and prior.isdisjoint(replay)


def test_csv_and_rotation_share_one_isolated_audit_without_double_counting_jobs():
    data = record()
    run, = data["runs"]
    rotation = read_current_ascii_evidence(ROOT, "nodout_rotation")
    assert data["shared_capture"] == rotation["shared_capture"]
    assert data["source_guard"] == rotation["source_guard"]
    assert data["native_entry_guard"] == rotation["native_entry_guard"]
    assert run["complete_source_snapshot_sha256"] == rotation["source_snapshot_sha256"]
    assert run["source_catalog_sha256"] == data["shared_capture"]["source_catalog_sha256"]
    assert run["capture_receipt_sha256"] == data["raw_capture_proof_sha256"] == rotation["raw_capture_proof_sha256"]
    audit = data["independent_consumer"]
    assert audit["status"] == "passed" and audit["new_service_jobs"] == 0
    assert audit["project_imported"] is False and audit["producer_imported"] is False
    assert audit["all_source_values_reread"] is True and audit["every_csv_and_manifest_rechecked"] is True
    assert run["consumer_audit_sha256"] == audit["readback_sha256"] == rotation["independent_consumer"]["readback_sha256"]
    jobs = rotation["positive_host_jobs"] + [row for case in run["cases"] for row in case["curves"]]
    assert len(jobs) == data["shared_capture"]["artifacts"] == 108
    all_ids = {job["job_id"] for job in jobs + run["negative_cases"]}
    assert len(all_ids) == data["shared_capture"]["host_jobs"] == 109
