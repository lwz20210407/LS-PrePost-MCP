"""Active P05/P12 evidence binds captured Git objects; old runs remain historical."""
import hashlib
import json
import re
import subprocess
from functools import lru_cache
from pathlib import Path

import pytest

from tests import test_joint_readback_evidence as joint_gate
from tools import verify_p05_boundary_roundtrip as verifier
from tools.contact_geometry_evidence import INDEX, read_evidence

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / "docs/decisions/evidence/p05-boundary-readback"
EVIDENCE = FOLDER / "evidence.json"
P12 = ROOT / "docs/decisions/evidence/p12-joint-readback/evidence.json"


@lru_cache(maxsize=None)
def _tree(revision):
    text = subprocess.check_output(["git", "ls-tree", "-r", revision, "--", *verifier.CAPTURE_SOURCE_PATHS],
                                   cwd=ROOT, text=True, timeout=10)
    return {line.split("\t", 1)[1]: line.split("\t", 1)[0].split()[2] for line in text.splitlines()}


def _blob(revision, path):
    return _tree(revision)[path]


def _source_identity(checkpoint, *, current=True):
    sources = checkpoint["capture_source_identity"]
    declared = set(joint_gate._declared_capture_paths(checkpoint["actual_git_revision"], "tools/verify_p05_boundary_roundtrip.py"))
    assert set(sources) == declared
    if current:
        assert declared == set(verifier.CAPTURE_SOURCE_PATHS) and len(declared) == 43
        assert "post_capture_dependency_identity" not in checkpoint
    else:
        assert len(declared) == 41
    for path, item in sources.items():
        assert re.fullmatch(r"[0-9a-f]{64}", item["captured_file_sha256"])
        assert _blob(checkpoint["actual_git_revision"], path) == item["git_blob_id"]
        if current:
            assert _blob("HEAD", path) == item["git_blob_id"], path
    return sources


def _active(data, *, current=True):
    assert data["status"] == "partial" and data["verification_level"] == "L2"
    checkpoint = data["source_checkpoints"][data["active_source_checkpoint"]]
    assert checkpoint["id"] == data["active_source_checkpoint"] and checkpoint["working_tree_dirty"] is False
    sources = _source_identity(checkpoint, current=current)
    selected = [row for row in data["native_captures"] if row["id"] in data["active_run_ids"]]
    assert len(selected) == len(set(data["active_run_ids"])) == 2
    assert {row["profile"]["version"] for row in selected} == {"4.13", "4.10"}
    for row in selected:
        assert row["actual_git_revision"] == checkpoint["actual_git_revision"]
        assert row["capture_source_identity"] == sources and row["source_snapshot_sha256"] == checkpoint["source_snapshot_sha256"]
        assert row["working_tree_dirty"] is False and row["status"] == "passed" and row["native_executed"] is True
        assert row["boundary_count"] == 9 and row["semantic_differences"] == []
        assert row["typed_boundary_recognition"] == "unverified" and row["physical_response"] == "not_run"
        assert row["general_ITS_semantics"] == "unverified"
        assert all(value is True for value in row["identity_guards"].values())
        assert row["saved_and_staged_bytes_equal"] and row["single_file_saved_tree_reopen"]
        assert row["saved_sha256"] == row["staged_input_sha256"]
        assert row["native_export_bytes_equal_to_saved_claimed"] is False
        assert len(row["processes"]) == len({p["job_id"] for p in row["processes"]}) == 3
        for process in row["processes"]:
            assert type(process["pid"]) is int and process["pid"] > 0
            assert process["returncode"] == 0 and process["timed_out"] is False and process["graphics"] is False
            assert process["nographics"] and process["process_isolation"] == "windows_job"
        joint_gate._configuration(row)
        replay = verifier.native_projection_comparison(row["native_definition_projection"], verifier.fixture(),
                                                       row["native_metadata"], row["executable_sha256"])
        assert replay["differences"] == []
        for key in ("strict_card_differences", "documented_default_writes", "observed_representation",
                    "source_definition_projection", "native_expected_projection"):
            assert row[key] == replay[key]
        assert len(row["strict_card_differences"]) == 59
        assert len(row["documented_default_writes"]) == 37 and len(row["observed_representation"]) == 6
        if row["profile"]["version"] == "4.10":
            assert row["profile"]["resource_conflict"] is True and row["profile"]["policy"] == "regression_subset"
            assert row["profile"]["fixed_file_version"] == "4.9.0.1"
    return selected


def test_actual_active_boundary_evidence_matches_all_current_portable_source_blobs():
    _active(read_evidence("P05"))


def test_current_boundary_capture_excludes_all_six_pre_calibration_jobs():
    index = json.loads(INDEX.read_text(encoding="utf8"))
    previous = index["previous_current_before_include_transform_native"]["P05"]
    current = index["current"]["P05"]
    assert previous["path"] == "docs/decisions/evidence/spc-policy-source-refresh/p05-boundary/evidence.json"
    assert current["path"] != previous["path"]
    jobs = set()
    calibrated = index["previous_current_before_node_display"]["P05"]
    assert calibrated["path"] == "docs/decisions/evidence/include-transform-source-refresh/p05-boundary/evidence.json"
    assert current["path"] != calibrated["path"]
    prior = index["previous_current_before_automation_batch"]["P05"]
    assert prior["path"] == "docs/decisions/evidence/include-transform-source-refresh/p05-boundary-node-display/evidence.json"
    assert current["path"] != prior["path"]
    automation = index["previous_current_before_native_log"]["P05"]
    assert automation["path"] == "docs/decisions/evidence/include-transform-source-refresh/p05-boundary-automation-batch/evidence.json"
    assert current["path"] != automation["path"]
    native_log = index["previous_current_before_mesh_identity"]["P05"]
    assert native_log["path"] == "docs/decisions/evidence/include-transform-source-refresh/p05-boundary-native-log/evidence.json"
    assert current["path"] != native_log["path"]
    mesh = index["previous_current_before_native_contact"]["P05"]
    assert mesh["path"] == "docs/decisions/evidence/include-transform-source-refresh/p05-boundary-mesh-identity/evidence.json"
    assert current["path"] != mesh["path"]
    contact = index["previous_current_before_set_inventory"]["P05"]
    assert contact["path"] == "docs/decisions/evidence/include-transform-source-refresh/p05-boundary-native-contact/evidence.json"
    assert current["path"] != contact["path"]
    sets = index["previous_current_before_contact_parts"]["P05"]
    assert sets["path"] == "docs/decisions/evidence/include-transform-source-refresh/p05-boundary-set-inventory/evidence.json"
    assert current["path"] != sets["path"]
    parts = index["previous_current_before_feature_angle"]["P05"]
    assert parts["path"] == "docs/decisions/evidence/include-transform-source-refresh/p05-boundary-contact-parts/evidence.json"
    assert current["path"] != parts["path"]
    angle = index["previous_current_before_segment_scope"]["P05"]
    assert angle["path"] == "docs/decisions/evidence/include-transform-source-refresh/p05-boundary-feature-angle/evidence.json"
    assert current["path"] != angle["path"]
    segment = index["previous_current_before_paired_sets"]["P05"]
    assert segment["path"] == "docs/decisions/evidence/include-transform-source-refresh/p05-boundary-segment-scope/evidence.json"
    assert current["path"] != segment["path"]
    paired = index["previous_current_before_version_policy"]["P05"]
    assert paired["path"] == "docs/decisions/evidence/include-transform-source-refresh/p05-boundary-paired-sets/evidence.json"
    policy = index["previous_current_before_node_tolerance"]["P05"]
    assert policy["path"] == "docs/decisions/evidence/include-transform-source-refresh/p05-boundary-version-policy/evidence.json"
    assert current["path"] != policy["path"] != paired["path"]
    tolerance = index["previous_current_before_safe_save"]["P05"]
    assert tolerance["path"] == "docs/decisions/evidence/include-transform-source-refresh/p05-boundary-node-tolerance/evidence.json"
    safe_save = index["previous_current_before_argument_validation"]["P05"]
    assert safe_save["path"] == "docs/decisions/evidence/include-transform-source-refresh/p05-boundary-safe-save/evidence.json"
    assert current["path"] != safe_save["path"] != tolerance["path"]
    argument = index["previous_current_before_card_edits"]["P05"]
    assert argument["path"] == "docs/decisions/evidence/include-transform-source-refresh/p05-boundary-argument-validation/evidence.json"
    assert current["path"] != argument["path"]
    cards = index["previous_current_before_set_edits"]["P05"]
    assert cards["path"] == "docs/decisions/evidence/include-transform-source-refresh/p05-boundary-card-edits/evidence.json"
    assert current["path"] != cards["path"] != argument["path"]
    set_edits = index["previous_current_before_control_fields"]["P05"]
    assert set_edits["path"] == "docs/decisions/evidence/include-transform-source-refresh/p05-boundary-set-edits/evidence.json"
    assert current["path"] != set_edits["path"] != cards["path"]
    controls = index["previous_current_before_save_output"]["P05"]
    assert controls["path"] == "docs/decisions/evidence/include-transform-source-refresh/p05-boundary-control-fields/evidence.json"
    assert current["path"] != controls["path"] != set_edits["path"]
    saved = index["previous_current_before_assembly_guard"]["P05"]
    assert saved["path"] == "docs/decisions/evidence/include-transform-source-refresh/p05-boundary-save-output/evidence.json"
    assert current["path"] != saved["path"] != controls["path"]
    assembly = index["previous_current_before_shell_segments"]["P05"]
    assert assembly["path"] == "docs/decisions/evidence/include-transform-source-refresh/p05-boundary-assembly-guard/evidence.json"
    assert current["path"] != assembly["path"] != saved["path"]
    shells = index["previous_current_before_card_validation"]["P05"]
    assert shells["path"] == "docs/decisions/evidence/include-transform-source-refresh/p05-boundary-shell-segments/evidence.json"
    assert current["path"] != shells["path"] != assembly["path"]
    validated = index["previous_current_before_rbdout_order"]["P05"]
    assert validated["path"] == "docs/decisions/evidence/include-transform-source-refresh/p05-boundary-card-validation/evidence.json"
    assert current["path"] != validated["path"] != shells["path"]
    for selection in (previous, calibrated, prior, automation, native_log, mesh, contact, sets, parts, angle, segment,
                      paired, policy, tolerance, safe_save, argument, cards, set_edits, controls, saved, assembly, shells, validated, current):
        path = ROOT / selection["path"]
        assert path.resolve().is_relative_to((ROOT / "docs/decisions/evidence").resolve())
        raw = path.read_bytes().replace(b"\r\n", b"\n")
        assert hashlib.sha256(raw).hexdigest() == selection["sha256_lf"]
        data = json.loads(raw)
        report = path.with_name("report.md").read_bytes().replace(b"\r\n", b"\n")
        assert hashlib.sha256(report).hexdigest() == selection["report_sha256_lf"] == data["report_sha256_lf"]
        assert data["actual_git_revision"] == selection["actual_git_revision"]
        assert data["source_snapshot_sha256"] == selection["source_snapshot_sha256"]
        identifiers = {p["job_id"] for r in data["native_captures"] if r["id"] in data["active_run_ids"]
                       for p in r["processes"]}
        assert len(identifiers) == data["current_context_native_jobs"] == 6
        assert jobs.isdisjoint(identifiers)
        jobs.update(identifiers)
        if selection == calibrated:
            assert data["previous_current"] == previous
            prior_calibration = data["calibration_history"]
        if selection == prior:
            assert data["previous_current"] == calibrated
            assert data["calibration_history"] == prior_calibration
        if selection == automation:
            assert data["previous_current"] == prior
            assert data["calibration_history"] == prior_calibration
        if selection == native_log:
            assert data["previous_current"] == automation
            assert data["calibration_history"] == prior_calibration
        if selection == mesh:
            assert data["previous_current"] == native_log
            assert data["calibration_history"] == prior_calibration
        if selection == contact:
            assert data["previous_current"] == mesh
            assert data["calibration_history"] == prior_calibration
        if selection == sets:
            assert data["previous_current"] == contact
            assert data["calibration_history"] == prior_calibration
        if selection == parts:
            assert data["previous_current"] == sets
            assert data["calibration_history"] == prior_calibration
        if selection == angle:
            assert data["previous_current"] == parts
            assert data["calibration_history"] == prior_calibration
        if selection == segment:
            assert data["previous_current"] == angle
            assert data["calibration_history"] == prior_calibration
        if selection == paired:
            assert data["previous_current"] == segment
            assert data["calibration_history"] == prior_calibration
        if selection == policy:
            assert data["previous_current"] == paired
            assert data["calibration_history"] == prior_calibration
        if selection == tolerance:
            assert data["previous_current"] == policy
            assert data["calibration_history"] == prior_calibration
        if selection == safe_save:
            assert data["previous_current"] == tolerance
            assert data["calibration_history"] == prior_calibration
        # Safe-save and argument validation both used the archived tolerance baseline.
        if selection == argument:
            assert data["previous_current"] == tolerance
            assert data["calibration_history"] == prior_calibration
        if selection == cards:
            assert data["previous_current"] == argument
            assert data["calibration_history"] == prior_calibration
        if selection == set_edits:
            assert data["previous_current"] == cards
            assert data["calibration_history"] == prior_calibration
        if selection == controls:
            assert data["previous_current"] == set_edits
            assert data["calibration_history"] == prior_calibration
        if selection == saved:
            # These captures shared the same source before the control changes were integrated.
            assert data["previous_current"] == set_edits
            assert data["calibration_history"] == prior_calibration
        if selection == assembly:
            assert data["previous_current"] == saved
            assert data["calibration_history"] == prior_calibration
        if selection == shells:
            assert data["previous_current"] == assembly
            assert data["calibration_history"] == prior_calibration
        if selection == validated:
            assert data["previous_current"] == shells
            assert data["calibration_history"] == prior_calibration
    assert data["previous_current"] == validated
    assert data["calibration_history"] == prior_calibration
    history = data["calibration_history"]
    assert history["status"] == "failed" and history["current_context_native_jobs"] == 0
    assert history["actual_git_revision"] != data["actual_git_revision"]
    attempts = history["attempts"]
    assert len(attempts) == 2 and {row["profile"] for row in attempts} == {"4.10", "4.13"}
    for row in attempts:
        assert row["id"] not in data["active_run_ids"]
        assert len(set(row["native_job_ids"])) == len(row["native_job_ids"]) == 3
        assert jobs.isdisjoint(row["native_job_ids"])
        jobs.update(row["native_job_ids"])
    failed, = (row for row in attempts if row["profile"] == "4.10")
    assert failed["status"] == "failed" and failed["uncalibrated"] and failed["observed_forms"] == 0
    assert failed["comparison_report_sha256"] == "06a73579df13a1a69e35bc29ccc635d391f93f0e6b074c94c397a4fb181a37d3"
    active, = (row for row in data["native_captures"] if row["profile"]["version"] == "4.10")
    assert active["executable_sha256"] == failed["executable_sha256"]
    assert active["selected_configuration_sha256"] == failed["selected_configuration_sha256"]
    replay = verifier.native_projection_comparison(active["native_definition_projection"], verifier.fixture(),
                                                   active["native_metadata"], failed["executable_sha256"][:-1] + "5")
    assert replay["differences"] == failed["semantic_differences"] and len(replay["differences"]) == 22


@pytest.mark.parametrize("path", verifier.CAPTURE_SOURCE_PATHS)
def test_boundary_current43_source_drift_is_rejected(current43_checkpoint, monkeypatch, path):
    checkpoint, blobs = current43_checkpoint
    monkeypatch.setattr(__import__(__name__, fromlist=["_blob"]), "_blob",
                        lambda revision, item: "0" * 40 if revision == "HEAD" and item == path else blobs[item])
    with pytest.raises(AssertionError):
        _source_identity(checkpoint)


@pytest.mark.parametrize("fault", ["private_bytes", "process_source", "passive_as_input", "semantic", "observed_ITS", "wall_id"])
def test_boundary_evidence_cannot_hide_input_or_definition_changes(fault):
    data = json.loads(EVIDENCE.read_text(encoding="utf8"))
    row = data["native_captures"][0]
    if fault == "private_bytes":
        row["private_configuration_input_guards"]["inputs"]["4.13"]["after"]["sha256"] = "0" * 64
    elif fault == "process_source":
        row["processes"][0]["configuration_input"]["source_sha256"] = "0" * 64
    elif fault == "passive_as_input":
        row["global_environment_observation"]["required_input"] = True
    elif fault == "semantic":
        row["semantic_differences"] = [dict(field="unexpected", actual=1)]
    elif fault == "observed_ITS":
        row["native_metadata"]["set_its"]["definition.node_sets.101.header.its"]["raw_token"] = "+1"
    else:
        row["native_definition_projection"]["boundaries"]["*RIGIDWALL_PLANAR_ID"]["id"] = 2
    with pytest.raises(AssertionError):
        _active(data, current=False)


def test_archived_410_projection_requires_the_exact_calibrated_build():
    """Replay recorded fields offline. This does not count as another native run."""
    path = ROOT / "docs/decisions/evidence/spc-policy-source-refresh/p05-boundary/evidence.json"
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == "4d4661915982ec8893270815c684ca9eec37bdc5500e6cf3a578c2515e19639a"
    archive = json.loads(raw)
    row, = (run for run in archive["native_captures"]
            if run["id"] in archive["active_run_ids"] and run["profile"]["version"] == "4.10")
    assert row["executable_sha256"] == "e24c2d20f5ccae3b125c553f7469cffe9f910ea25a1e38abff7d940298d0087b"
    build = "063e9ea35ae44b04ff08a03f5935fd84e9a18e030fb1145909df9a0c42891c24"
    args = row["native_definition_projection"], verifier.fixture(), row["native_metadata"]
    accepted = verifier.native_projection_comparison(*args, build)
    rejected = verifier.native_projection_comparison(*args, build[:-1] + "5")
    assert accepted["differences"] == []
    assert accepted["native_expected_projection"] == row["native_expected_projection"]
    assert accepted["strict_card_differences"] == rejected["strict_card_differences"] == row["strict_card_differences"]
    assert accepted["documented_default_writes"] == rejected["documented_default_writes"] == row["documented_default_writes"]
    observed = accepted["observed_representation"]
    assert len(observed) == 6 and all(item["build_scope"] == verifier.OBSERVED_EXPORT_BUILDS[build] for item in observed)
    assert {item["field"] for item in observed} == {item["field"] for item in row["observed_representation"]}
    assert rejected["observed_representation"] == []
    fields = {item["field"] for item in rejected["differences"]}
    assert len(fields) == 22 and set(row["native_metadata"]["set_its"]) <= fields
    assert "definition.boundaries.keys" in fields


def test_failed_first_native_attempt_and_analysis_are_not_promoted_to_success():
    data = json.loads(EVIDENCE.read_text(encoding="utf8"))
    failed = data["failed_history"][0]
    assert failed["status"] == "failed" and failed["strict_differences"] is None
    assert failed["actual_git_revision"] == "8e247c16c05e099b49d31fc6300789f7a4cf7807"
    assert len(failed["processes"]) == 3 and failed["error"]["type"] == "ValueError"
    assert data["analysis_only"][0]["native_execution"] is False
    assert failed["id"] not in data["active_run_ids"]


def test_report_hash_and_compact_public_metadata_have_no_private_paths():
    raw = EVIDENCE.read_text(encoding="utf8")
    data = json.loads(raw)
    report = (FOLDER / data["report"]).read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(report).hexdigest() == data["report_sha256_lf"]
    assert len(raw.encode()) < 512 * 1024 and re.search(r"[A-Za-z]:[\\/]|\\\\[^\\]+\\", raw) is None
    assert data["internal_readonly_audit"]["independent_external_review"] is False


def test_historical_joint_selection_keeps_its_actual_explicit41_without_backfill():
    data = json.loads(P12.read_text(encoding="utf8"))
    checkpoint = data["source_checkpoints"][data["active_source_checkpoint"]]
    assert checkpoint["actual_git_revision"] == "3da18f1f924ac499aa66dc49675d25280a855f54"
    assert len(checkpoint["capture_source_identity"]) == 41 and "post_capture_dependency_identity" not in checkpoint
    assert "src/ls_prepost_mcp/domain/model/loads.py" in checkpoint["capture_source_identity"]
    assert len(joint_gate._active(data, current=False)) == 6


@pytest.mark.parametrize("path", ["src/ls_prepost_mcp/domain/model/loads.py", "tools/verify_p12_joint_roundtrip.py",
                                  "tests/data/p12-roundtrip-fixtures.json", "src/ls_prepost_mcp/domain/model/matching.py"])
def test_historical_joint41_rejects_changed_recorded_source(monkeypatch, path):
    original = joint_gate._blob
    monkeypatch.setattr(joint_gate, "_blob", lambda revision, item: "0" * 40
                        if revision == "3da18f1f924ac499aa66dc49675d25280a855f54" and item == path else original(revision, item))
    with pytest.raises(AssertionError):
        joint_gate._active(json.loads(P12.read_text(encoding="utf8")), current=False)


def test_joint_old_capture_objects_and_checkpoints_remain_identical_to_pre_curation_git():
    old = json.loads(subprocess.check_output(["git", "show", "3da18f1:" + str(P12.relative_to(ROOT)).replace("\\", "/")],
                                            cwd=ROOT, text=True, encoding="utf8", timeout=10))
    current = json.loads(P12.read_text(encoding="utf8"))
    runs = {row["id"]: row for row in current["native_captures"]}
    for row in old["native_captures"]:
        assert runs[row["id"]] == row
    for key, value in old["source_checkpoints"].items():
        assert current["source_checkpoints"][key] == value
    assert len(current["native_captures"]) == len(old["native_captures"]) + 6


@pytest.fixture
def current43_checkpoint(monkeypatch):
    """Source-policy unit fixture only; never published as an actual capture."""
    data = read_evidence("P05", historical=True)
    checkpoint = data["source_checkpoints"][data["active_source_checkpoint"]]
    checkpoint["actual_git_revision"] = "f" * 40
    for name in ("contact_report", "contact"):
        checkpoint["capture_source_identity"][f"src/ls_prepost_mcp/domain/model/{name}.py"] = {
            "git_blob_id": "b" * 40, "captured_file_sha256": "c" * 64}
    blobs = {path: item["git_blob_id"] for path, item in checkpoint["capture_source_identity"].items()}
    monkeypatch.setattr(__import__(__name__, fromlist=["_blob"]), "_blob", lambda revision, path: blobs[path])
    monkeypatch.setattr(joint_gate, "_declared_capture_paths", lambda *args: verifier.CAPTURE_SOURCE_PATHS)
    return checkpoint, blobs


@pytest.mark.parametrize("name", ["contact_report", "contact"])
def test_boundary_current43_cannot_omit_either_contact_helper(current43_checkpoint, name):
    checkpoint, _ = current43_checkpoint
    assert len(_source_identity(checkpoint)) == 43
    path = f"src/ls_prepost_mcp/domain/model/{name}.py"
    checkpoint["post_capture_dependency_identity"] = {path: checkpoint["capture_source_identity"].pop(path)}
    with pytest.raises(AssertionError):
        _source_identity(checkpoint)


def test_historical_boundary41_validates_but_cannot_substitute_for_current43():
    data = read_evidence("P05", historical=True)
    assert len(_active(data, current=False)) == 2
    checkpoint = data["source_checkpoints"][data["active_source_checkpoint"]]
    with pytest.raises(AssertionError):
        _source_identity(checkpoint)
