"""Finite R54 evidence is source-bound and distinct from translation and CSV modes."""
import hashlib
import re
import subprocess
from pathlib import Path

from tests.results_help_evidence import checked_source
from tools.current_ascii_evidence import read_current_ascii_evidence, read_historical_ascii_evidence

ROOT = Path(__file__).resolve().parents[1]
PRODUCTS = {"src/ls_prepost_mcp/" + name for name in (
    "domain/results/ascii_nodout.py", "results_target_tools.py", "domain/results/ascii_records.py",
    "domain/results/lasso_backend.py", "domain/results/mpp_shards.py", "service.py", "config.py", "jobs.py", "core/contracts.py")}
TESTS = {"tests/" + name for name in (
    "test_ascii_nodout_rotations.py", "test_ascii_nodout_parser.py", "test_ascii_nodout_database.py",
    "test_ascii_nodout_corpus.py", "test_nodout_oracle_numbers.py")}
TESTS |= {"tools/" + name for name in (
    "verify_ascii_nodout_corpus.py", "fetch_corpus.py", "public_corpus_preflight.py", "native_regression.py")}
COMPONENTS = {axis + "_" + quantity for axis in "xyz" for quantity in ("rotation", "angular_velocity", "angular_acceleration")}


def record():
    return read_current_ascii_evidence(ROOT, "nodout_rotation")


def test_rotation_current_record_keeps_all_nine_products_and_nine_test_oracle_identities():
    data = record()
    assert data["evidence_role"] == "nodout_rotation" and data["table_kind"] == "rotation"
    assert data["task_status"] == "partial" and data["verification_level"] == "L1"
    assert data["working_tree_dirty"] is False and data["full_source_file_count"] == 1349
    assert data["actual_git_revision"] == "b4574709761d16d133ba3e86a6c622023f97fef5"
    assert data["source_snapshot_sha256"] == "bb9d725108414d83cd733c236b443380390426ddadc17d2e7907bbae0ee21496"
    assert data["git_diff_sha256"] == hashlib.sha256(b"").hexdigest()
    for group, expected in (("product_source_identity", PRODUCTS), ("test_source_identity", TESTS)):
        rows = data[group]
        assert len(rows) == len({row["path"] for row in rows}) == 9
        assert {row["path"] for row in rows} == expected
        for row in rows:
            path = Path(row["path"])
            assert not path.is_absolute() and ".." not in path.parts
            raw = checked_source(ROOT / path)
            assert hashlib.sha256(raw).hexdigest() == row["sha256_lf"], row["path"]
            blob = subprocess.check_output(["git", "rev-parse", data["actual_git_revision"] + ":" + row["path"]],
                                           cwd=ROOT, text=True, timeout=15).strip()
            assert blob == row["git_blob_id"] and re.fullmatch(r"[a-f0-9]{40}", blob)
    assert "tools/current_ascii_evidence.py" not in PRODUCTS | TESTS


def test_real_rotation_population_is54_complete_requests_with_signed_nonzero_values():
    data = record()
    run, = data["runs"]
    assert run["table_kind"] == "rotation" and run["source_count"] == len(run["cases"]) == 6
    assert run["curve_count"] == run["unique_host_jobs"] == len(data["positive_host_jobs"]) == 54
    rows = [row for case in run["cases"] for row in case["components"]]
    assert len(rows) == 54 and set(data["components"]) == COMPONENTS
    assert sum(row["values"] for row in rows) == run["compared_values"] == 231147
    assert sum(row["nonzero_values"] for row in rows) == run["nonzero_values"] == 22500
    assert all(row["positive_values"] + row["negative_values"] == row["nonzero_values"] for row in rows)
    distinguishing = [case for case in run["cases"] if any(name in case["corpus_id"] for name in ("Bolt_B_Explicit", "run0.drop", "run0.pendulum"))]
    assert len(distinguishing) == 3
    for case in distinguishing:
        assert any(row["positive_values"] > 0 for row in case["components"])
        assert any(row["negative_values"] > 0 for row in case["components"])
    assert all({row["component"] for row in case["components"]} == COMPONENTS for case in run["cases"])
    identifiers = [row["job_id"] for row in data["positive_host_jobs"]]
    assert len(identifiers) == len(set(identifiers)) == 54
    for job in data["positive_host_jobs"]:
        assert job["exact"] is True
        assert job["stored_columns"] == list(range(len(job["stored_ids"])))
        meta = job["entity_metadata"]
        assert meta["id_source"] == "printed nodal point ID" and meta["rotation_exported"] is True
        assert meta["frame"] == "as written; no transform" and meta["deletion_validity"] == "unknown"
        assert meta["alive_mask_available"] is False
        assert job["source_column_names"]["value"] == [data["components"][job["component"]]]
        assert len(meta["solver_step_range"]) == 2
    assert any(job["entity_metadata"]["solver_step_range"][-1] > job["entity_metadata"]["rotation_tables_validated"]
               for job in data["positive_host_jobs"])


def test_rotation_scope_preserves_unknown_semantics_and_independent_consumer_limits():
    data = record()
    assert data["native_executed"] is False and data["native_entry_guard"]["attempts"] == 0
    assert data["native_entry_guard"]["cpp_jobs_started_in_this_capture"] == 0
    for name in ("rotation_parameterization", "angular_units", "coordinate_basis", "deletion_validity"):
        assert data["semantics"][name] == "unknown"
    assert data["semantics"]["physical_conversion"] is False
    consumer = data["independent_consumer"]
    assert consumer["status"] == "passed" and consumer["project_imported"] is False and consumer["producer_imported"] is False
    assert consumer["new_service_jobs"] == 0 and consumer["all_source_values_reread"] is True
    assert consumer["every_csv_and_manifest_rechecked"] is True and consumer["step_metadata_rechecked_against_source"] is True
    assert consumer["per_component_sign_and_nonzero_counts_recomputed"] is True


def test_rotation_does_not_relabel_translation_csv_or_historical_regressions():
    data = record()
    translation = read_current_ascii_evidence(ROOT, "nodout")
    csv = read_current_ascii_evidence(ROOT, "rbdout_csv")
    assert len(translation["positive_host_jobs"]) == 54 and len(translation["negative_limits"]) == 2
    assert not set(translation["components"]) & COMPONENTS
    assert csv["source_kind"] == "lspp_csv_export" and csv["source_format"] == "rbdout"
    assert set(row["job_id"] for row in data["positive_host_jobs"]).isdisjoint(row["job_id"] for row in translation["positive_host_jobs"])
    history = data["local_regression_context"]
    assert history["feature_red"]["failed"] == 9 and history["oracle_red"]["failed"] == 2
    assert history["translation_equivalence"]["complete_payloads"] == 18
    assert history["translation_equivalence"]["full_payload_byte_equal"] is True
    assert history["post_merge_related"]["passed"] == 401 and history["oracle_green"]["related_passed"] == 540
    assert history["external_acceptance_review_claimed"] is False


def test_rotation_replay_preserves_historical_inputs_and_checks_new_host_jobs():
    current = record()
    previous = read_historical_ascii_evidence(ROOT, "nodout_rotation_before_abcf220")
    assert previous["actual_git_revision"] == "26dc4eaff90f7409a2a01b53ffdade7920154c47"
    assert previous["full_source_file_count"] == 728
    assert current["local_regression_context"] == previous["local_regression_context"]
    old_run, = previous["runs"]
    run, = current["runs"]
    assert run["actual_git_revision"] == current["actual_git_revision"]
    assert run["exact"] is True and run["native_executed"] is False
    assert {c["corpus_id"]: c for c in run["cases"]} == {c["corpus_id"]: c for c in old_run["cases"]}
    old_ids = {job["job_id"] for job in previous["positive_host_jobs"]}
    assert len(old_ids) == 54 and old_ids.isdisjoint(job["job_id"] for job in current["positive_host_jobs"])
    assert current["raw_capture_proof_sha256"] != previous["raw_capture_proof_sha256"]
    assert current["source_guard"] == {
        "source_sha_stat_exact_parent_unchanged": True,
        "inputs_catalogs_sha_stat_exact_parent_unchanged": True,
        "frozen_scripts_unchanged": True,
        "checkpoint_count": 3,
    }


def test_database_refresh_retains_the_previous_rotation_run_and_separates_all_job_receipts():
    previous = read_historical_ascii_evidence(ROOT, "nodout_rotation_before_96193f8")
    current = read_historical_ascii_evidence(ROOT, "nodout_rotation_before_8efc07c")
    assert previous["actual_git_revision"] == "abcf22023311222e9d8dcf0f75d475f5fe6831ae"
    assert previous["full_source_file_count"] == 741
    assert previous["source_snapshot_sha256"] == "dcc4c8b6f8e1c2170039b92489b64cb3e8e3f96e56380502656da7c39b4ff2dd"
    assert previous["raw_capture_proof_sha256"] != current["raw_capture_proof_sha256"]
    assert previous["runs"][0]["cases"] == current["runs"][0]["cases"]
    assert previous["local_regression_context"] == current["local_regression_context"]
    for field, changed in (("product_source_identity", {"src/ls_prepost_mcp/results_target_tools.py"}),
                           ("test_source_identity", set())):
        before = {row["path"]: row for row in previous[field]}
        after = {row["path"]: row for row in current[field]}
        assert before.keys() == after.keys()
        for key in ("git_blob_id", "sha256_lf"):
            assert {p for p in before if before[p][key] != after[p][key]} == changed
    for key in ("job_id", "manifest_sha256"):
        before = {row[key] for row in previous["positive_host_jobs"]}
        after = {row[key] for row in current["positive_host_jobs"]}
        assert len(before) == len(after) == 54 and before.isdisjoint(after)


def test_force_motion_refresh_retains_the_previous_rotation_run_and_separates_all_job_receipts():
    previous = read_historical_ascii_evidence(ROOT, "nodout_rotation_before_8efc07c")
    current = read_historical_ascii_evidence(ROOT, "nodout_rotation_before_b946e7b")
    assert previous["actual_git_revision"] == "96193f8e751803798e18cda395880a4608af084b"
    assert previous["full_source_file_count"] == 1049
    assert previous["source_snapshot_sha256"] == "ed08ff321a57eb7c93a89650eaaa1a4977bca536499a5934aacf1e2fb02b2327"
    assert previous["raw_capture_proof_sha256"] != current["raw_capture_proof_sha256"]
    assert previous["runs"][0]["cases"] == current["runs"][0]["cases"]
    assert previous["local_regression_context"] == current["local_regression_context"]
    for field, changed in (("product_source_identity", {"src/ls_prepost_mcp/results_target_tools.py",
                                                        "src/ls_prepost_mcp/domain/results/mpp_shards.py",
                                                        "src/ls_prepost_mcp/core/contracts.py"}),
                           ("test_source_identity", set())):
        before = {row["path"]: row for row in previous[field]}
        after = {row["path"]: row for row in current[field]}
        assert before.keys() == after.keys()
        for key in ("git_blob_id", "sha256_lf"):
            assert {p for p in before if before[p][key] != after[p][key]} == changed
    for key in ("job_id", "manifest_sha256"):
        before = {row[key] for row in previous["positive_host_jobs"]}
        after = {row[key] for row in current["positive_host_jobs"]}
        assert len(before) == len(after) == 54 and before.isdisjoint(after)


def test_route_contract_refresh_retains_the_previous_rotation_run_and_separates_all_job_receipts():
    previous = read_historical_ascii_evidence(ROOT, "nodout_rotation_before_b946e7b")
    current = read_historical_ascii_evidence(ROOT, "nodout_rotation_before_4c01270")
    assert previous["actual_git_revision"] == "8efc07c5290709cfabffbe11b0b29e7fccf75ac0"
    assert previous["full_source_file_count"] == 1143
    assert previous["source_snapshot_sha256"] == "1669a0fcb2cbe0920f6168fcc19581925b271e0d70bd0d6f9d7e634be4d6423a"
    assert previous["raw_capture_proof_sha256"] != current["raw_capture_proof_sha256"]
    assert previous["runs"][0]["cases"] == current["runs"][0]["cases"]
    assert previous["local_regression_context"] == current["local_regression_context"]
    for field, changed in (("product_source_identity", {"src/ls_prepost_mcp/domain/results/lasso_backend.py",
                                                        "src/ls_prepost_mcp/domain/results/mpp_shards.py",
                                                        "src/ls_prepost_mcp/core/contracts.py"}),
                           ("test_source_identity", set())):
        before = {row["path"]: row for row in previous[field]}
        after = {row["path"]: row for row in current[field]}
        assert before.keys() == after.keys()
        for key in ("git_blob_id", "sha256_lf"):
            assert {p for p in before if before[p][key] != after[p][key]} == changed
    for key in ("job_id", "manifest_sha256"):
        before = {row[key] for row in previous["positive_host_jobs"]}
        after = {row[key] for row in current["positive_host_jobs"]}
        assert len(before) == len(after) == 54 and before.isdisjoint(after)


def test_shard_inventory_refresh_retains_the_previous_rotation_run_and_separates_all_job_receipts():
    previous = read_historical_ascii_evidence(ROOT, "nodout_rotation_before_4c01270")
    current = read_historical_ascii_evidence(ROOT, "nodout_rotation_before_a443cb2")
    assert previous["actual_git_revision"] == "b946e7b515ffe656b47f4b25f36d8f148b241640"
    assert previous["full_source_file_count"] == 1181
    assert previous["source_snapshot_sha256"] == "56e84cec7e53f2d1d6753b0d173b2165d2ae8b1bf536475063dc1daefbe1212b"
    assert previous["raw_capture_proof_sha256"] != current["raw_capture_proof_sha256"]
    assert previous["runs"][0]["cases"] == current["runs"][0]["cases"]
    assert previous["local_regression_context"] == current["local_regression_context"]
    for field, changed in (("product_source_identity", {"src/ls_prepost_mcp/domain/results/mpp_shards.py"}),
                           ("test_source_identity", set())):
        before = {row["path"]: row for row in previous[field]}
        after = {row["path"]: row for row in current[field]}
        assert before.keys() == after.keys()
        for key in ("git_blob_id", "sha256_lf"):
            assert {p for p in before if before[p][key] != after[p][key]} == changed
    for key in ("job_id", "manifest_sha256"):
        before = {row[key] for row in previous["positive_host_jobs"]}
        after = {row[key] for row in current["positive_host_jobs"]}
        assert len(before) == len(after) == 54 and before.isdisjoint(after)


def test_physical_reader_refresh_retains_the_previous_rotation_run_and_separates_all_job_receipts():
    previous = read_historical_ascii_evidence(ROOT, "nodout_rotation_before_a443cb2")
    current = read_historical_ascii_evidence(ROOT, "nodout_rotation_before_ee5d35c")
    assert previous["actual_git_revision"] == "4c0127043e33faf7cd5dab0c10f45aeb9de580e9"
    assert previous["full_source_file_count"] == 1200
    assert previous["source_snapshot_sha256"] == "b3701ed10dea9bfa74dff7ef0e65046f6b611e335f162c47b56d29c5e41c4be5"
    assert previous["raw_capture_proof_sha256"] != current["raw_capture_proof_sha256"]
    assert previous["runs"][0]["cases"] == current["runs"][0]["cases"]
    assert previous["local_regression_context"] == current["local_regression_context"]
    for field, changed in (("product_source_identity", {"src/ls_prepost_mcp/domain/results/lasso_backend.py"}),
                           ("test_source_identity", set())):
        before = {row["path"]: row for row in previous[field]}
        after = {row["path"]: row for row in current[field]}
        assert before.keys() == after.keys()
        for key in ("git_blob_id", "sha256_lf"):
            assert {p for p in before if before[p][key] != after[p][key]} == changed
    for key in ("job_id", "manifest_sha256"):
        before = {row[key] for row in previous["positive_host_jobs"]}
        after = {row[key] for row in current["positive_host_jobs"]}
        assert len(before) == len(after) == 54 and before.isdisjoint(after)


def test_field_reader_replay_preserves_rotation_samples_with_all_new_jobs():
    previous = read_historical_ascii_evidence(ROOT, "nodout_rotation_before_ee5d35c")
    current = read_historical_ascii_evidence(ROOT, "nodout_rotation_before_b457470")
    assert previous["actual_git_revision"] == "a443cb2110d84ec6e51b8ea3cbd551f17d9368cd"
    assert previous["full_source_file_count"] == 1282
    assert previous["source_snapshot_sha256"] == "c1d1535d233ce516cdb6c4f7da41403715ca8322be6e16b8d8b1044e1c5c260e"
    assert previous["raw_capture_proof_sha256"] != current["raw_capture_proof_sha256"]
    assert previous["runs"][0]["cases"] == current["runs"][0]["cases"]
    assert previous["local_regression_context"] == current["local_regression_context"]
    for field, changed in (("product_source_identity", {"src/ls_prepost_mcp/domain/results/lasso_backend.py",
                                        "src/ls_prepost_mcp/service.py"}),
                           ("test_source_identity", set())):
        before = {row["path"]: row for row in previous[field]}
        after = {row["path"]: row for row in current[field]}
        assert before.keys() == after.keys()
        for key in ("git_blob_id", "sha256_lf"):
            assert {p for p in before if before[p][key] != after[p][key]} == changed
    for key in ("job_id", "manifest_sha256"):
        before = {row[key] for row in previous["positive_host_jobs"]}
        after = {row[key] for row in current["positive_host_jobs"]}
        assert len(before) == len(after) == 54 and before.isdisjoint(after)


def test_script_route_refresh_repeats_rotation_without_a_change_in_parser_or_inputs():
    previous = read_historical_ascii_evidence(ROOT, "nodout_rotation_before_b457470")
    current = record()
    assert previous["actual_git_revision"] == "ee5d35c810e1eec60c47a9795940f082dfe33741"
    assert previous["full_source_file_count"] == 1333
    assert previous["source_snapshot_sha256"] == "ed28089a392dc5788946f3130206c792a36ac8d4b289a4563983f5d060fa86e1"
    assert previous["positive_host_jobs"] != current["positive_host_jobs"]
    for group in ("product_source_identity", "test_source_identity"):
        assert previous[group] == current[group]
    for key in ("job_id", "manifest_sha256"):
        before = {row[key] for row in previous["positive_host_jobs"]}
        after = {row[key] for row in current["positive_host_jobs"]}
        assert len(before) == len(after) == 54 and before.isdisjoint(after)
    assert previous["raw_capture_proof_sha256"] != current["raw_capture_proof_sha256"]
    assert previous["runs"][0]["cases"] == current["runs"][0]["cases"]
    assert previous["local_regression_context"] == current["local_regression_context"]
