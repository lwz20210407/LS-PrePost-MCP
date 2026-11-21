"""Portable I01 capture metadata; this file was added after the actual runs."""
import hashlib
import json
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / "docs/decisions/evidence/i01-recovery-fail-closed-review03"
CAPTURE_HEAD = "70aa9bc2efaca351b834bd132ca83ee1e82474e7"
CAPTURE_SNAPSHOT = "95e201fb34e37eace28514db682ba3bb1847bdd271f90597013bead46a313297"
PRODUCTS = {"src/ls_prepost_mcp/" + name for name in (
    "sessions.py", "windows_transport.py", "engine/session.py")}
TESTS = {"tests/" + name for name in (
    "test_recovery_fail_closed_review03.py", "test_recovery_idle_gate_review02.py",
    "test_readonly_recovery_probe.py", "test_sessions_workflows.py",
    "test_host_preparation_identity_review02.py", "test_engines.py", "test_recovery_probe_native.py")}


def evidence():
    return json.loads((FOLDER / "evidence.json").read_text(encoding="utf8"))


def digest(raw):
    return hashlib.sha256(raw.replace(b"\r\n", b"\n")).hexdigest()


def test_new_capture_preserves_partial_scope_and_actual_clean_source():
    data = evidence()
    assert data["task_id"] == "I01" and data["pr_number"] == 151
    assert data["task_status"] == "partial" and data["verification_level"] == "L1"
    assert all(data[key] is False for key in ("acceptance_changed", "release_changed", "milestone_changed"))
    current = data["current"]
    assert current["actual_git_revision"] == CAPTURE_HEAD and current["working_tree_dirty"] is False
    assert current["source_snapshot_sha256"] == CAPTURE_SNAPSHOT and current["source_file_count"] == 733
    assert current["source_clean_at_curation_start"] and current["source_clean_at_curation_end"]
    assert current["git_diff_sha256"] == hashlib.sha256(b"").hexdigest()
    run = data["l1_run"]
    assert run["actual_git_revision"] == CAPTURE_HEAD and run["working_tree_dirty"] is False
    assert (run["passed"], run["skipped"], run["failed"]) == (78, 1, 0)
    assert run["source_before_after_equal"] and run["source_snapshot_sha256"] == CAPTURE_SNAPSHOT
    assert run["source_file_count"] == 733 and not run["native_executed"] and not run["gui_executed"]
    assert set(run["test_files"]) == TESTS
    assert "tests/" + Path(__file__).name not in TESTS, "Post-capture metadata tests were not run during capture"


def test_live_host_failure_refusal_does_not_certify_native_quiescence():
    data = evidence()
    behavior = data["behavior"]
    assert behavior["live_host_failure"] == "blocked"
    assert behavior["reason"] == "live_host_preparation_outcome_unconfirmed"
    assert behavior["diagnostic_error_type"] == "NativeCompletionUnconfirmed"
    for key in ("original_host_error_preserved", "active_request_retained", "trusted_checkpoint_preserved",
                "failed_marker_preserved", "keyword_dirty", "requires_host_validation"):
        assert behavior[key] is True
    assert behavior["state"] == "uncertain" and behavior["recovery_win32_calls"] == 0
    assert not behavior["command_replayed"] and not behavior["implicit_close_or_reopen"]
    assert "no longer alive" in behavior["terminal_release"]
    assert data["gui_run"]["busy_apply_observed"] is False
    assert any("quiescence" in item for item in data["outstanding"])
    assert any("Automatic recovery" in item and "blocked" in item for item in data["outstanding"])


def test_real_gui_capture_keeps_owned_identity_and_configuration_guards():
    gui = evidence()["gui_run"]
    assert gui["actual_git_revision"] == CAPTURE_HEAD and gui["working_tree_dirty"] is False
    assert gui["source_snapshot_sha256"] == CAPTURE_SNAPSHOT and gui["source_file_count"] == 733
    assert (gui["passed"], gui["failed"]) == (1, 0) and not gui["retried"]
    assert gui["native_executed"] and gui["gui_executed"]
    assert gui["actual_apply_bm_click_returned"] and gui["apply_event_count"] == 1
    assert gui["busy_apply_observed"] is False and gui["recovery_probe"]["status"] == "blocked"
    assert gui["checkpoint_unchanged"] and set(gui["reopen_equal_fields"]) == {"nodes", "elements", "part_ids"}
    assert gui["original_owned_process_confirmed_exited_before_fresh_session"]
    owned = gui["owned_processes"]
    assert len(owned) == len({item["session_id"] for item in owned}) == 2
    assert len({(item["pid"], item["create_time"]) for item in owned}) == 2
    assert all(item["state"] == "closed" and item["identity_alive"] is False for item in owned)
    assert gui["native_inventory_after"] == [] and gui["cleanup_required"] is False
    assert all(gui["identity_guards"][key] for key in ("source_unchanged", "inputs_unchanged", "global_preferences_unchanged"))
    assert gui["private_configuration_modified"] is False
    assert re.fullmatch(r"[a-f0-9]{64}", gui["private_configuration_source_sha256"])
    assert re.fullmatch(r"[a-f0-9]{64}", gui["executable"]["sha256"])
    observation = gui["global_preferences_observation"]
    assert observation["mode"] == "passive_read_only_fingerprint" and observation["isolation_proven"] is False
    assert {item["kind"] for item in observation["trees"]} == {"roaming_lstc", "local_lstc"}
    assert all(item["equal"] and item["before_sha256"] == item["after_sha256"] for item in observation["trees"])


def test_baseline_failures_and_old_capture_are_preserved_as_history():
    data = evidence()
    baseline = data["baseline_regressions"]
    assert len(baseline) == 2
    assert {item["actual_git_revision"] for item in baseline} == {
        "a1f9c196583d689674bbb27d8b8d5e197c2d7e8b", "4a6db68ae896fc2b6cd6aa73110e5b22b887652a"}
    assert all((item["failed"], item["passed"]) == (2, 1) and not item["working_tree_dirty"] for item in baseline)
    assert len({item["test_sha256_raw"] for item in baseline}) == 1
    history = data["history"]
    old = history["unchanged_probe_only_evidence"]
    assert old["actual_git_revision"] == "34221ef954fd2947addcf69e6aea5ca0c3e29d08"
    assert old["unchanged"] and not old["rebound_to_current"] and not old["native_executed"]
    original = ROOT / old["path"]
    assert digest(original.read_bytes()) == old["identity"]["sha256_lf"]
    assert digest(original.with_name("report.md").read_bytes()) == old["report_identity"]["sha256_lf"]
    assert history["precommit_l1"]["working_tree_dirty"] and not history["precommit_l1"]["rebound_to_current"]
    assert history["intermediate_failure"]["failed"] == 1 and not history["intermediate_failure"]["current_pass_evidence"]


def test_current_product_and_actual_run_tests_bind_git_and_portable_lf_sources():
    current = evidence()["current"]
    assert {item["path"] for item in current["product_source_identity"]} == PRODUCTS
    assert {item["path"] for item in current["test_source_identity"]} == TESTS
    rows = current["product_source_identity"] + current["test_source_identity"]
    for item in rows:
        assert digest((ROOT / item["path"]).read_bytes()) == item["sha256_lf"], item["path"]
        assert re.fullmatch(r"[a-f0-9]{64}", item["sha256_raw"]) and item["bytes"] > 0
    shallow = subprocess.run(["git", "rev-parse", "--is-shallow-repository"], cwd=ROOT, capture_output=True, text=True)
    if shallow.returncode or shallow.stdout.strip() == "true":
        pytest.skip("Actual capture product provenance needs complete Git history")
    for item in rows:
        recorded = subprocess.check_output(["git", "rev-parse", CAPTURE_HEAD + ":" + item["path"]], cwd=ROOT, text=True).strip()
        current_blob = subprocess.check_output(["git", "hash-object", item["path"]], cwd=ROOT, text=True).strip()
        assert recorded == current_blob == item["git_blob_id"], item["path"]
        blob = subprocess.check_output(["git", "cat-file", "blob", recorded], cwd=ROOT)
        assert digest(blob) == item["sha256_lf"]


def test_portable_report_and_private_proof_identities_are_separate_from_raw_files():
    data = evidence()
    assert digest((FOLDER / data["report"]).read_bytes()) == data["report_sha256_lf"]
    identities = data["private_artifacts"]["identities"]
    required = {"red-main.txt", "red-old-pr.txt", "clean-host.txt", "clean-host-before.json", "clean-host-after.json",
                "gui-001/owned-postflight.json", "gui-001/native/report.json",
                "gui-001/native/apply-failure-recovery/verified.json"}
    assert required <= identities.keys()
    for name, item in identities.items():
        assert not Path(name).is_absolute() and ".." not in Path(name).parts
        assert item["bytes"] > 0 and all(re.fullmatch(r"[a-f0-9]{64}", item[key]) for key in ("sha256_raw", "sha256_lf"))
    public = (FOLDER / "evidence.json").read_text(encoding="utf8") + (FOLDER / "report.md").read_text(encoding="utf8")
    assert re.search(r"[A-Za-z]:[\\/]|\\\\[^\\]+\\", public) is None


def test_i09_current_refresh_names_the_same_actual_source_without_rebinding_history():
    index = json.loads((ROOT / "docs/decisions/evidence/i09-current.json").read_text(encoding="utf8"))
    item = index["current"]
    assert item["path"] == "docs/decisions/evidence/i09-pr151-recovery-refresh/evidence.json"
    path = ROOT / item["path"]
    assert digest(path.read_bytes()) == item["evidence_sha256_lf"]
    assert digest(path.with_name("report.md").read_bytes()) == item["report_sha256_lf"]
    data = json.loads(path.read_text(encoding="utf8"))
    assert data["task_status"] == "partial" and data["verification_level"] == "L1"
    capture = data["current_capture"]
    assert capture["actual_git_revision"] == CAPTURE_HEAD and capture["working_tree_dirty"] is False
    assert capture["actual_full_source_snapshot_sha256"] == CAPTURE_SNAPSHOT and capture["full_source_file_count"] == 733
    assert data["current_run_counts"] == dict(scenarios=8, real_mcp_calls=8, other_tool_calls=0, jobs=8,
                                             artifacts=18, autonomous_ai_runs=0, native_runs=0)
    assert len({case["job_id"] for case in data["cases"]}) == 8
    assert sum(case["artifact_count"] for case in data["cases"]) == 18
    old = [row for row in index["history"] if row["path"] == "docs/decisions/evidence/i09-nodout-rotation-refresh/evidence.json"]
    assert len(old) == 1
    historical = ROOT / old[0]["path"]
    assert digest(historical.read_bytes()) == old[0]["evidence_sha256_lf"]
    assert digest(historical.with_name("report.md").read_bytes()) == old[0]["report_sha256_lf"]
