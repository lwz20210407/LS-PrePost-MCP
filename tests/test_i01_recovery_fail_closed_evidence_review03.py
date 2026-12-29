"""Portable I01 capture metadata; this file was added after the actual runs."""
import hashlib
import json
import re
import subprocess
from pathlib import Path

import pytest

from tests.export_notice_evidence import SERVICE_NAME, check_nonexport_service, service_before_notice
from tests.version_policy_evidence import assert_version_extension, before_binout_policy

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / "docs/decisions/evidence/i01-recovery-fail-closed-review03"
CAPTURE_HEAD = "70aa9bc2efaca351b834bd132ca83ee1e82474e7"
CAPTURE_SNAPSHOT = "95e201fb34e37eace28514db682ba3bb1847bdd271f90597013bead46a313297"
REPLAY = ROOT / "docs/decisions/evidence/i01-recovery-profile-refresh"
REPLAY_HEAD = "abcf22023311222e9d8dcf0f75d475f5fe6831ae"
REPLAY_SNAPSHOT = "dcc4c8b6f8e1c2170039b92489b64cb3e8e3f96e56380502656da7c39b4ff2dd"
CURRENT = ROOT / "docs/decisions/evidence/i01-dialog-path-refresh"
CURRENT_HEAD = "8f30959435b045a3f30a8037e7ccd7a3be440b50"
CURRENT_SNAPSHOT = "a2e1b731ec2e67a3a7f317e9085d0de5b9c8e721d3a33033115b07b94f08b171"
SESSION = ROOT / "docs/decisions/evidence/i01-session-receipt-refresh"
SESSION_HEAD = "28a911eff61df31a071fc56dd2dd4b21bf409e97"
SESSION_SNAPSHOT = "e8a0121c55aeeca91a478c6f019a9cd41edbdf454276e2679780366fdef11ef6"
READY = ROOT / "docs/decisions/evidence/i01-atomic-ready-refresh"
READY_HEAD = "455b0de94d1d8b710aef1577393015beb697bf86"
READY_SNAPSHOT = "c9a6b6f4de43fd7fbea1c81c4049471a59d369533c34d4936c09a2b40ef5d277"
POLICY = ROOT / "docs/decisions/evidence/i01-view-policy-refresh"
POLICY_HEAD = "4d79ca460f6dce8b0ed78c5a3ecfb5897a417864"
POLICY_SNAPSHOT = "91aa7c3cf63053c8399747cf163605b68cd9b92b2e2e391ca94871cc0a426ba0"
SERVICE = ROOT / "docs/decisions/evidence/i01-service-refresh"
SERVICE_HEAD = "ee5d35c810e1eec60c47a9795940f082dfe33741"
SERVICE_SNAPSHOT = "ed28089a392dc5788946f3130206c792a36ac8d4b289a4563983f5d060fa86e1"
CAPTURES = [
    (FOLDER, CAPTURE_HEAD, CAPTURE_SNAPSHOT, 733),
    (REPLAY, REPLAY_HEAD, REPLAY_SNAPSHOT, 741),
    (CURRENT, CURRENT_HEAD, CURRENT_SNAPSHOT, 1060),
    (SESSION, SESSION_HEAD, SESSION_SNAPSHOT, 1122),
    (READY, READY_HEAD, READY_SNAPSHOT, 1187),
    (POLICY, POLICY_HEAD, POLICY_SNAPSHOT, 1234),
    (SERVICE, SERVICE_HEAD, SERVICE_SNAPSHOT, 1333),
]
PRODUCTS = {"src/ls_prepost_mcp/" + name for name in (
    "sessions.py", "windows_transport.py", "engine/session.py")}
TESTS = {"tests/" + name for name in (
    "test_recovery_fail_closed_review03.py", "test_recovery_idle_gate_review02.py",
    "test_readonly_recovery_probe.py", "test_sessions_workflows.py",
    "test_host_preparation_identity_review02.py", "test_engines.py", "test_recovery_probe_native.py")}


def evidence(folder=FOLDER):
    return json.loads((folder / "evidence.json").read_text(encoding="utf8"))


def digest(raw):
    return hashlib.sha256(raw.replace(b"\r\n", b"\n")).hexdigest()


@pytest.mark.parametrize("folder,head,snapshot,count", CAPTURES)
def test_capture_preserves_partial_scope_and_actual_clean_source(folder, head, snapshot, count):
    data = evidence(folder)
    assert data["task_id"] == "I01"
    if folder == FOLDER:
        assert data["pr_number"] == 151
    assert data["task_status"] == "partial" and data["verification_level"] == "L1"
    assert all(data[key] is False for key in ("acceptance_changed", "release_changed", "milestone_changed"))
    current = data["current"]
    assert current["actual_git_revision"] == head and current["working_tree_dirty"] is False
    assert current["source_snapshot_sha256"] == snapshot and current["source_file_count"] == count
    assert current["source_clean_at_curation_start"] and current["source_clean_at_curation_end"]
    assert current["git_diff_sha256"] == hashlib.sha256(b"").hexdigest()
    run = data["l1_run"]
    assert run["actual_git_revision"] == head and run["working_tree_dirty"] is False
    expected = (80, 1, 0) if folder in (CURRENT, SESSION, READY, POLICY, SERVICE) else (78, 1, 0)
    assert (run["passed"], run["skipped"], run["failed"]) == expected
    assert run["source_before_after_equal"] and run["source_snapshot_sha256"] == snapshot
    assert run["source_file_count"] == count and not run["native_executed"] and not run["gui_executed"]
    assert set(run["test_files"]) == TESTS
    assert "tests/" + Path(__file__).name not in TESTS, "Post-capture metadata tests were not run during capture"


@pytest.mark.parametrize("folder", [FOLDER, REPLAY, CURRENT, SESSION, READY, POLICY, SERVICE])
def test_live_host_failure_refusal_does_not_certify_native_quiescence(folder):
    data = evidence(folder)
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


@pytest.mark.parametrize("folder,head,snapshot,count", CAPTURES)
def test_real_gui_capture_keeps_owned_identity_and_configuration_guards(folder, head, snapshot, count):
    gui = evidence(folder)["gui_run"]
    assert gui["actual_git_revision"] == head and gui["working_tree_dirty"] is False
    assert gui["source_snapshot_sha256"] == snapshot and gui["source_file_count"] == count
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


@pytest.mark.parametrize("folder,head", [(folder, head) for folder, head, _, _ in CAPTURES])
def test_current_product_and_actual_run_tests_bind_git_and_portable_lf_sources(folder, head):
    current = evidence(folder)["current"]
    assert {item["path"] for item in current["product_source_identity"]} == PRODUCTS
    assert {item["path"] for item in current["test_source_identity"]} == TESTS
    rows = current["product_source_identity"] + current["test_source_identity"]
    if folder in (REPLAY, CURRENT, SESSION, READY, POLICY, SERVICE):
        assert len(current["supporting_source_identity"]) == (8 if folder == REPLAY else 11)
        rows += current["supporting_source_identity"]
    assert len(rows) == len({row["path"] for row in rows})

    def live_identity(item):
        if folder == SERVICE:
            if item["path"] == SERVICE_NAME:
                check_nonexport_service(ROOT / item["path"], item["sha256_lf"])
                return False
            return True
        if folder in (SESSION, READY, POLICY) and item["path"] == "src/ls_prepost_mcp/service.py":
            assert item["sha256_lf"] == "28666dc3e52db0a12b3bc72e27eabd1a0300614863149292aaf7160e4487bc6b"
            return False
        if folder == POLICY:
            return True
        if folder not in (SESSION, READY) or (folder == SESSION and item["path"] == "src/ls_prepost_mcp/sessions.py"):
            return False
        return item["path"] != "src/ls_prepost_mcp/native/versions.py"

    for item in rows:
        if folder in (SESSION, READY) and item["path"] == "src/ls_prepost_mcp/native/versions.py":
            assert_version_extension(ROOT / item["path"], item["sha256_lf"])
        if live_identity(item):
            assert digest(before_binout_policy(ROOT / item["path"])) == item["sha256_lf"], item["path"]
        assert re.fullmatch(r"[a-f0-9]{64}", item["sha256_raw"]) and item["bytes"] > 0
    shallow = subprocess.run(["git", "rev-parse", "--is-shallow-repository"], cwd=ROOT, capture_output=True, text=True)
    if shallow.returncode or shallow.stdout.strip() == "true":
        pytest.skip("Actual capture product provenance needs complete Git history")
    for item in rows:
        recorded = subprocess.check_output(["git", "rev-parse", head + ":" + item["path"]], cwd=ROOT, text=True).strip()
        assert recorded == item["git_blob_id"], item["path"]
        if folder == SERVICE and item["path"] == SERVICE_NAME:
            original = subprocess.check_output(["git", "cat-file", "blob", recorded], cwd=ROOT)
            assert original == service_before_notice(ROOT / item["path"])
        if live_identity(item):
            if item["path"] == "src/ls_prepost_mcp/native/versions.py":
                expected = subprocess.check_output(["git", "cat-file", "blob", recorded], cwd=ROOT)
                assert expected == before_binout_policy(ROOT / item["path"])
            else:
                current_blob = subprocess.check_output(
                    ["git", "hash-object", item["path"]], cwd=ROOT, text=True,
                ).strip()
                assert recorded == current_blob, item["path"]
        blob = subprocess.check_output(["git", "cat-file", "blob", recorded], cwd=ROOT)
        assert digest(blob) == item["sha256_lf"]


@pytest.mark.parametrize("folder", [FOLDER, REPLAY, CURRENT, SESSION, READY, POLICY, SERVICE])
def test_portable_report_and_private_proof_identities_are_separate_from_raw_files(folder):
    data = evidence(folder)
    assert digest((folder / data["report"]).read_bytes()) == data["report_sha256_lf"]
    identities = data["private_artifacts"]["identities"]
    required = {"clean-host.txt", "clean-host-before.json", "clean-host-after.json",
                "gui-001/native/report.json",
                "gui-001/native/apply-failure-recovery/verified.json"}
    required.add("owned-postflight.json" if folder == CURRENT else "gui-001/owned-postflight.json")
    if folder == FOLDER:
        required |= {"red-main.txt", "red-old-pr.txt"}
    else:
        required |= {"host-junit.xml", "gui-001/guard-before.json", "gui-001/guard-after.json", "gui-001/gui.log"}
    if folder == CURRENT:
        required |= {"host-ruff-all.txt", "run_gui.py", "gui-001/private-desktop.json", "i01-red.log",
                     "native-run.log", "readback_independent.py", "independent-readback.log", "publish_final.py"}
    if folder == SESSION:
        required |= {"host-ruff-all.txt", "run_gui.py", "gui-001/private-desktop.json",
                     "native-run.log", "readback.py", "gui-001/gui.exit", "publish32.py"}
    if folder == READY:
        required |= {"host-ruff-all.txt", "run_gui.py", "gui-001/private-desktop.json", "offline.py",
                     "native-run.log", "readback.py", "gui-001/gui.exit", "publish35.py", "independent-host.log"}
    if folder == POLICY:
        required |= {"host-ruff-all.txt", "run_gui.py", "gui-001/private-desktop.json", "offline.py",
                     "native-run.log", "readback.py", "gui-001/gui.exit", "publish47.py", "independent-host.log",
                     "prepare.log", "check-only01.log"}
    if folder == SERVICE:
        required |= {"host-ruff-all.txt", "run_gui.py", "gui-001/private-desktop.json", "offline.py",
                     "native-run.log", "readback.py", "gui-001/gui.exit", "publish68.py", "independent-host.log",
                     "prepare.log", "check-only01.log", "check-only02.log"}
        assert data["preflight"] == dict(blocked_before_launch=True, native_launches_at_block=0, followup_clean=True)
        assert identities["check-only01.log"]["sha256_raw"] != identities["check-only02.log"]["sha256_raw"]
    assert required <= identities.keys()
    for name, item in identities.items():
        assert not Path(name).is_absolute() and ".." not in Path(name).parts
        assert item["bytes"] > 0 and all(re.fullmatch(r"[a-f0-9]{64}", item[key]) for key in ("sha256_raw", "sha256_lf"))
    public = (folder / "evidence.json").read_text(encoding="utf8") + (folder / "report.md").read_text(encoding="utf8")
    assert re.search(r"[A-Za-z]:[\\/]|\\\\[^\\]+\\", public) is None


@pytest.mark.parametrize("previous,head,current", [
    (FOLDER, CAPTURE_HEAD, REPLAY), (REPLAY, REPLAY_HEAD, CURRENT), (CURRENT, CURRENT_HEAD, SESSION),
    (SESSION, SESSION_HEAD, READY), (READY, READY_HEAD, POLICY), (POLICY, POLICY_HEAD, SERVICE)])
def test_replay_refers_to_prior_gui_capture_without_reusing_its_results(previous, head, current):
    prior = evidence(previous)
    replay = evidence(current)
    history = replay["history"]
    assert history["actual_git_revision"] == head and history["contributes_to_current_counts"] is False
    assert ROOT / history["previous_evidence"] == previous / "evidence.json"
    assert history["evidence_sha256_lf"] == digest((previous / "evidence.json").read_bytes())
    assert history["report_sha256_lf"] == digest((previous / "report.md").read_bytes())
    assert replay["l1_run"]["skipped_case"] == replay["gui_run"]["test"] == prior["gui_run"]["test"]
    previous_ids = {item["session_id"] for item in prior["gui_run"]["owned_processes"]}
    assert previous_ids.isdisjoint(item["session_id"] for item in replay["gui_run"]["owned_processes"])
    assert replay["gui_run"]["executable"]["version"] == "4.13"
    assert replay["gui_run"]["recovery_probe"]["reason"] == replay["behavior"]["reason"]
    audit = replay["independent_readback"]
    assert audit["project_imported"] is False and audit["started_new_native_processes"] == 0
    for key in ("original_marker_sha256", "probe_sha256"):
        assert re.fullmatch(r"[a-f0-9]{64}", audit[key])


def test_dialog_path_replay_keeps_both_archives_and_rechecks_changed_sources():
    assert digest((FOLDER / "evidence.json").read_bytes()) == (
        "5e01b25f6e9c90b095aa0105e4c3d8b2c6ea40e19730258b1525be480699e53d"
    )
    assert digest((REPLAY / "evidence.json").read_bytes()) == (
        "b537ba76400ad8d16d863d48ae597f54f059f437436f54f3df38ea0fa34cdc4f"
    )
    assert digest((CURRENT / "evidence.json").read_bytes()) == (
        "0f57249163696d63b9873fce67f4f2df9f08895a049cad281b33789e5022c26f"
    )

    def sources(capture):
        return {row["path"]: row["sha256_lf"] for kind in ("test", "product", "supporting")
                for row in capture["current"][kind + "_source_identity"]}

    previous, current = evidence(REPLAY), evidence(CURRENT)
    earlier, fresh = sources(previous), sources(current)
    refresh = current["refresh"]
    assert len(earlier) == 18 and len(fresh) == 21 and earlier.keys() <= fresh.keys()
    assert fresh.keys() - earlier.keys() == {"src/ls_prepost_mcp/engine/" + name for name in
                                              ("desktop.py", "processes.py", "windows_job.py")}
    changed = sorted(path for path in earlier if earlier[path] != fresh[path])
    assert changed == refresh["changed_sources"] == ["src/ls_prepost_mcp/engine/environment.py", "tests/test_engines.py"]
    assert sorted(fresh) == current["lint"]["scope"] and current["lint"]["result"] == "passed"
    assert refresh["first_metadata_regression"] == {"failed": 1, "passed": 12}
    assert refresh["previous_cases_all_present"] and not refresh["historical_counts_reused"]
    assert (refresh["previous_host_cases"], refresh["current_host_cases"]) == (79, 81)
    assert refresh["added_passing_tests"] == [
        f"tests.test_engines.test_native_file_dialog_paths_do_not_follow_previous_session[{batch}]"
        for batch in (False, True)
    ]
    assert refresh["previous_junit_sha256"] == previous["private_artifacts"]["identities"]["host-junit.xml"]["sha256_raw"]
    previous_ids = {item["session_id"] for folder, *_ in CAPTURES if folder not in (POLICY, SERVICE)
                    for item in evidence(folder)["gui_run"]["owned_processes"]}
    new_ids = {item["session_id"] for item in evidence(POLICY)["gui_run"]["owned_processes"]}
    assert len(previous_ids) == 10 and len(new_ids) == 2
    assert len(previous_ids | new_ids) == 12
    service_ids = {item["session_id"] for item in evidence(SERVICE)["gui_run"]["owned_processes"]}
    assert len(service_ids) == 2 and len(previous_ids | new_ids | service_ids) == 14


@pytest.mark.parametrize("previous,current,elapsed,changed", [
    (CURRENT, SESSION, 22.46, ["src/ls_prepost_mcp/engine/session.py", "src/ls_prepost_mcp/native/versions.py"]),
    (SESSION, READY, 16.69, ["src/ls_prepost_mcp/sessions.py"]),
    (READY, POLICY, 25.32, ["src/ls_prepost_mcp/native/versions.py"]),
    (POLICY, SERVICE, 18.51, ["src/ls_prepost_mcp/service.py"]),
])
def test_session_readback_uses_separate_host_and_gui_receipts_after_contention_fix(previous, current, elapsed, changed):
    assert digest((SESSION / "evidence.json").read_bytes()) == (
        "cf33bbbdbd298d3bb3e3d44ba34a976f29b4b30cc68c6e2581990b61d89f6a9d"
    )
    prior, fresh = evidence(previous), evidence(current)
    sources = [{r["path"]: r["sha256_lf"] for k in ("product", "supporting", "test")
                for r in item["current"][k + "_source_identity"]} for item in (prior, fresh)]
    before, after = sources
    assert before.keys() == after.keys() and len(after) == 21
    refresh = fresh["refresh"]
    assert sorted(k for k in after if after[k] != before[k]) == refresh["changed_sources"] == changed
    assert sorted(after) == fresh["lint"]["scope"] and fresh["lint"]["result"] == "passed"
    assert refresh["previous_host_cases"] == refresh["current_host_cases"] == 81
    assert refresh["previous_cases_all_present"] and not refresh["historical_counts_reused"]
    assert refresh["added_passing_tests"] == []
    assert refresh["previous_junit_sha256"] == prior["private_artifacts"]["identities"]["host-junit.xml"]["sha256_raw"]
    assert fresh["gui_run"]["desktop"]["verified_private"] and fresh["gui_run"]["desktop"]["input_desktop"] == "Default"
    assert fresh["gui_run"]["desktop"]["runner_sha256"] == fresh["private_artifacts"]["identities"]["run_gui.py"]["sha256_raw"]
    assert fresh["independent_readback"]["observed_file_count"] == 140
    wrapper = fresh["runner_outcome"]
    assert wrapper["outer_success"] and wrapper["independent_readback_passed"] and wrapper["automatic_readback_started"]
    assert not wrapper["repeated_gui"] and (wrapper["pytest_exit"], wrapper["pytest_passed"], wrapper["pytest_warnings"]) == (0, 1, 0)
    assert re.fullmatch(r"[a-f0-9]{64}", wrapper["raw_gui_directory_sha256"])
    assert fresh["gui_run"]["elapsed_seconds"] == elapsed
    assert fresh["gui_run"]["recovery_probe"] == prior["gui_run"]["recovery_probe"]
    assert fresh["gui_run"]["executable"]["sha256"] == prior["gui_run"]["executable"]["sha256"]
    assert fresh["gui_run"]["owned_processes"] != prior["gui_run"]["owned_processes"]


@pytest.mark.parametrize("folder, expected", [
    (READY, "043eafcef01bcff86f7204804a75c32a296f7b1f064970f76511bcf2d44df8d6"),
    (POLICY, "65ed31f5097f9bb1ba5627afd2a411bc7c6fbcbb8eca202a040b197452893768"),
    (SERVICE, "028c26e77f7c9110d801edff13e207ce1b0f7c7016b9442f22f02be39d0bf96b"),
])
def test_win32_ready_markers_match_both_owned_sessions_and_no_temporary_marker_remains(folder, expected):
    assert digest((folder / "evidence.json").read_bytes()) == expected
    capture = evidence(folder)
    processes = capture["gui_run"]["owned_processes"]
    markers = capture["readiness"]
    assert len(markers) == len({row["bootstrap_sha256"] for row in markers}) == 2
    for process, marker in zip(processes, markers, strict=True):
        raw = json.dumps({"session_id": process["session_id"], "pid": process["pid"]}).encode()
        assert marker["ready_sha256"] == hashlib.sha256(raw).hexdigest()
        assert marker["session_id"] == process["session_id"] and marker["temp_absent"] is True
        assert re.fullmatch(r"[a-f0-9]{64}", marker["bootstrap_sha256"])


@pytest.mark.parametrize("previous,current", [(READY, POLICY), (POLICY, SERVICE)])
def test_policy_and_service_replays_use_new_processes_and_markers(previous, current):
    latest = evidence(current)
    captured = {p["session_id"] for p in latest["gui_run"]["owned_processes"]}
    assert len(captured) == 2 and {row["session_id"] for row in latest["readiness"]} == captured
    for folder, _, _, _ in CAPTURES:
        if folder == current:
            continue
        prior = evidence(folder)
        assert captured.isdisjoint(p["session_id"] for p in prior["gui_run"]["owned_processes"])
    for name in ("bootstrap_sha256", "ready_sha256"):
        prior = {x[name] for x in evidence(previous)["readiness"]}
        assert prior.isdisjoint(x[name] for x in latest["readiness"])
    for name in ("native-run.log", "host-junit.xml", "gui-001/gui.log", "gui-001/native/report.json"):
        old = evidence(previous)["private_artifacts"]["identities"][name]["sha256_raw"]
        assert latest["private_artifacts"]["identities"][name]["sha256_raw"] != old


def test_gui_warning_and_failed_wrapper_remain_distinct_from_independent_readback():
    current = evidence(CURRENT)
    wrapper, gui = current["runner_outcome"], current["gui_run"]
    assert wrapper["outer_success"] is False and wrapper["error"] == "AssertionError"
    assert (wrapper["pytest_exit"], wrapper["pytest_passed"], wrapper["pytest_warnings"]) == (0, 1, 1)
    assert wrapper["warning_class"] == "PytestAssertRewriteWarning"
    assert wrapper["warning_module"] == "tools.native_regression"
    assert wrapper["automatic_readback_started"] is False and not wrapper["repeated_gui"]
    assert wrapper["independent_readback_passed"] and current["independent_readback"]["observed_file_count"] == 140
    assert re.fullmatch(r"[a-f0-9]{64}", wrapper["raw_gui_directory_sha256"])
    assert gui["desktop"]["verified_private"] and gui["desktop"]["input_desktop"] == "Default"
    files = current["private_artifacts"]["identities"]
    assert gui["desktop"]["runner_sha256"] == files["run_gui.py"]["sha256_raw"]
    assert files["gui-001/gui.exit"]["sha256_raw"] == hashlib.sha256(b"0").hexdigest()


def test_i09_pr151_reference_keeps_its_actual_source_after_later_replays():
    index = json.loads((ROOT / "docs/decisions/evidence/i09-current.json").read_text(encoding="utf8"))
    pr151 = "docs/decisions/evidence/i09-pr151-recovery-refresh/evidence.json"
    item, = [row for row in index["history"] if row["path"] == pr151]
    assert index["current"]["path"] != pr151
    assert item["evidence_sha256_lf"] == "8a680c1d1b2d8359fd6b138f3c152355004f9f0b7339b71c7fd7e667480dfb0e"
    assert item["report_sha256_lf"] == "2324a0fec9a68c958fac6110f93056a3f9189811a8b85ec517570bd0ce9017c6"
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
