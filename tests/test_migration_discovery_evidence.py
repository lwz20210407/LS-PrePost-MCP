"""Client metadata evidence binds code/data and preserves actual prior host contexts."""
import hashlib
import json
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/decisions/evidence/i08-client-migration/evidence.json"
FRINGE = ROOT / "docs/decisions/evidence/i08-render-fringe/evidence.json"
AUTOMATION = ROOT / "docs/decisions/evidence/i08-automation-movie/evidence.json"
RECORDED = ROOT / "docs/decisions/evidence/i08-recorded-fringe/evidence.json"
VELOCITY = ROOT / "docs/decisions/evidence/i08-velocity-sweep/evidence.json"
SELECTOR = ROOT / "docs/decisions/evidence/i08-selector-discovery/evidence.json"
STRICT = ROOT / "docs/decisions/evidence/i08-strict-discovery/evidence.json"
RESULTS = ROOT / "docs/decisions/evidence/i08-result-selector-discovery/evidence.json"
RECIPE_SWEEP = ROOT / "docs/decisions/evidence/i08-recipe-sweep-discovery/evidence.json"
KEYWORD_VIEW = ROOT / "docs/decisions/evidence/i08-keyword-view-discovery/evidence.json"
MESH = ROOT / "docs/decisions/evidence/i08-compact-mesh-discovery/evidence.json"
CONTACT_FIELD = ROOT / "docs/decisions/evidence/i08-contact-field-discovery/evidence.json"
PID = ROOT / "docs/decisions/evidence/i08-pid-discovery/evidence.json"
QUALITY = ROOT / "docs/decisions/evidence/i08-quality-discovery/evidence.json"
EROSION = ROOT / "docs/decisions/evidence/i08-erosion-discovery/evidence.json"
GUIDANCE = ROOT / "docs/decisions/evidence/i08-contact-guidance/evidence.json"
FIELD_RECORDING = ROOT / "docs/decisions/evidence/i08-field-recording/evidence.json"
COMMAND_HELP = ROOT / "docs/decisions/evidence/i08-command-help/evidence.json"
SCRIPT_SESSION = ROOT / "docs/decisions/evidence/i08-script-session/evidence.json"
SAVE_CONTRACT = ROOT / "docs/decisions/evidence/i08-save-contract/evidence.json"
LEGACY = ROOT / "docs/decisions/evidence/i08-legacy-validation/evidence.json"
HISTORY_COLUMNS = ROOT / "docs/decisions/evidence/i08-history-columns/evidence.json"
RECORDER_SWEEP = ROOT / "docs/decisions/evidence/i08-recorder-sweep/evidence.json"
PART_VIEW = ROOT / "docs/decisions/evidence/i08-complete-part-view/evidence.json"
SPCFORC_HELP = ROOT / "docs/decisions/evidence/i08-spcforc-description/evidence.json"
FRAME_HELP = ROOT / "docs/decisions/evidence/i08-view-frame-help/evidence.json"
BLANK_VIEW = ROOT / "docs/decisions/evidence/i08-blank-view/evidence.json"
RCFORC_HELP = ROOT / "docs/decisions/evidence/i08-rcforc-description/evidence.json"
ELOUT_HELP = ROOT / "docs/decisions/evidence/i08-elout-description/evidence.json"
RBDOUT_HELP = ROOT / "docs/decisions/evidence/i08-rbdout-description/evidence.json"
CURRENT = ROOT / "docs/decisions/evidence/i08-rbdout-414-description/evidence.json"
RESULT_SOURCES = {"src/ls_prepost_mcp/" + name for name in (
    "field_metrics_tools.py", "history_tools.py", "result_selector.py", "post_tools.py", "automation/sweeps.py"
)}
STRICT_SOURCES = {"src/ls_prepost_mcp/" + name for name in (
    "model_target_tools.py", "automation/recipes.py", "model_recipes.py", "script_tools.py"
)}
SCHEMA_SOURCES = {"src/ls_prepost_mcp/core/contracts.py", "src/ls_prepost_mcp/results_target_tools.py"}
ADDED = {"record_to_recipe", "run_sweep", "export_movie"}
PRODUCTS = {
    "src/ls_prepost_mcp/operation_registry.py", "src/ls_prepost_mcp/data/operations.json",
    "src/ls_prepost_mcp/server.py", "src/ls_prepost_mcp/compact_server.py",
}


def read():
    return json.loads(EVIDENCE.read_text(encoding="utf8"))


def test_migration_evidence_has_current_code_and_registry_data_identities():
    data = json.loads(CURRENT.read_bytes())
    assert PRODUCTS <= {item["path"] for item in data["product_source_identity"]}
    for item in data["product_source_identity"] + data["test_source_identity"]:
        content = (ROOT / item["path"]).read_bytes().replace(b"\r\n", b"\n")
        assert hashlib.sha256(content).hexdigest() == item["sha256_lf"], item["path"]
    shallow = subprocess.check_output(["git", "rev-parse", "--is-shallow-repository"], cwd=ROOT, text=True).strip()
    if shallow == "true":
        pytest.skip("Historical evidence requires full Git objects")
    for item in data["product_source_identity"]:
        recorded = subprocess.check_output(["git", "rev-parse", data["actual_git_revision"] + ":" + item["path"]], cwd=ROOT, text=True).strip()
        current = subprocess.check_output(["git", "hash-object", item["path"]], cwd=ROOT, text=True).strip()
        assert recorded == current == item["git_blob_id"], "Client metadata evidence source drift: " + item["path"]
    for item in data["test_source_identity"]:
        recorded = subprocess.check_output(["git", "rev-parse", data["actual_git_revision"] + ":" + item["path"]], cwd=ROOT, text=True).strip()
        assert recorded == item["git_blob_id"]


def test_migration_evidence_keeps_profile_native_and_archival_scope_honest():
    data = read()
    assert data["working_tree_dirty"] is False and data["source_unchanged"] is True
    assert data["native_executed"] is False and data["verification_level"] == "L1"
    assert data["task_status_changed"] is False and data["catalog"]["profiles_changed"] is False
    assert data["catalog"]["full_default"] == data["catalog"]["registered"] == 163
    assert data["catalog"]["compact_entrypoints"] == 3
    assert data["catalog"]["compatibility_names"] + data["catalog"]["canonical"] == data["catalog"]["registered"]
    assert data["optional_sdk_absence"]["deselected"] == 2
    assert data["original_98_questions_replayed"] is False and data["full_index_rebuilt"] is False
    archive = data["additional_dependency_identity"]
    assert archive["new_execution_performed"] is False
    assert archive["captured_raw_sha256_before"] == archive["captured_raw_sha256_after"]
    assert archive["original_selected_product_files"] == 21
    assert archive["source_scope"] == "explicit21+archived_data1=22"
    assert not any(prefix in json.dumps(data) for prefix in ("F:\\", "D:\\", "C:\\"))


def test_new_host_context_keeps_previous_active_typed_write_artifacts_unchanged():
    report = ROOT / read()["p03_refresh"]["report"]
    host = json.loads(report.with_name("evidence.json").read_text(encoding="utf8"))
    previous = host["previous_active_evidence"]
    assert previous["original_objects_rewritten"] is False
    for name, expected in previous["repository_lf_sha256"].items():
        raw = (ROOT / previous["directory"] / name).read_bytes()
        assert hashlib.sha256(raw.replace(b"\r\n", b"\n")).hexdigest() == expected
    assert host["source_scope"]["explicitly_selected"] == 21 and host["source_scope"]["archived_data_dependencies"] == 1
    assert len(host["product_source_identity"]) == 22
    assert host["wheel"]["source_document_pin_accepted"] is True
    assert len(host["wheel"]["source_member_identity"]) == 21
    assert host["wheel"]["additional_archived_member_identity"]["path"] == "ls_prepost_mcp/data/operations.json"


def test_new_wire_capture_keeps_legacy_names_and_registers_only_render_fringe():
    source = FRINGE.read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(source).hexdigest() == "a96800a848c280b4f7c6e90ed6a22977a98808a09f5166491fd69e52d78ece03"
    data = json.loads(source)
    assert data["actual_git_revision"] == "a67a31de85ef87a8a75208967d5b7c5092e7c799"
    assert data["source_snapshot_sha256"] == "f40f5a88a734c62f2cb5df37d32774f886e0e83131570a8485c0d1642000d39b"
    assert data["working_tree_dirty"] is False and data["source_unchanged"] is True
    assert data["task_status_changed"] is False and data["verification_level"] == "L1"
    assert data["native_executed"] is False and data["source_checkpoints"] == 5
    assert data["original_98_questions_replayed"] is False and data["full_index_rebuilt"] is False
    assert data["current_suite"]["passed"] == 31 and data["current_suite"]["stdio_cases"] == 6
    assert data["optional_sdk_absence"]["passed"] == 18 and data["optional_sdk_absence"]["deselected"] == 2
    assert data["readback"]["isolated_standard_library"] is True
    assert data["readback"]["imported_project"] is False and data["readback"]["imported_capture_client"] is False
    previous = data["previous_evidence"]
    assert previous["actual_git_revision"] == read()["actual_git_revision"]
    assert previous["original_objects_rewritten"] is False
    for name, expected in previous["repository_lf_sha256"].items():
        assert hashlib.sha256((EVIDENCE.parent / name).read_bytes().replace(b"\r\n", b"\n")).hexdigest() == expected
    for group in ("product_source_identity", "test_source_identity"):
        assert {r["path"] for r in data[group]} == {r["path"] for r in read()[group]}
        # The archived capture is bound to its source revision in the Git check below.
        for row in data[group]:
            assert len(row["git_blob_id"]) == 40 and len(row["sha256_lf"]) == 64
    catalog = data["catalog"]
    assert catalog["full_default"] == catalog["full_explicit"] == catalog["registered"] == 164
    assert (catalog["compatibility_names"], catalog["canonical"]) == (142, 22)
    assert (catalog["compact_entrypoints"], catalog["compact_pages"], catalog["compact_descriptions"]) == (3, 4, 328)
    assert catalog["profiles_changed"] is False and catalog["compatibility_period"] == "v0.6"
    assert catalog["registration_implies_equivalent_call"] is False
    assert catalog["registration_implies_native_support"] is False
    assert catalog["aliases_with_newly_registered_target"] == ["render_gui_field", "render_snapshot"]
    operations = json.loads((ROOT / "src/ls_prepost_mcp/data/operations.json").read_bytes())["operations"]
    operations = [row for row in operations if row["name"] not in ADDED]
    names = {row["name"] for row in operations}
    expected = {
        row["name"]: dict(
            operation_id=row["domain"] + "." + row["name"], migration_target=row["target"],
            legacy_until=row["legacy_until"], compatibility_alias=row["name"] != row["target"],
            migration_target_registered=row["target"] in names,
        ) for row in operations
    }
    assert len(expected) == 164
    assert catalog["new_operation"] == dict(name="render_fringe", **expected["render_fringe"])
    normalized = json.dumps(expected, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    assert hashlib.sha256(normalized).hexdigest() == catalog["validated_metadata_sha256"]
    assert not any(prefix in source for prefix in (b"F:\\", b"D:\\", b"C:\\"))


def test_prior_metadata_git_objects_and_original_registration_rows_are_preserved():
    original = read()
    data = json.loads(FRINGE.read_bytes())
    base = data["baseline_registration"]
    assert base["actual_git_revision"] == "2a14d590cf132060ef9278d535a6fa5f024a17b4"
    if subprocess.check_output(["git", "rev-parse", "--is-shallow-repository"], cwd=ROOT, text=True).strip() == "true":
        pytest.skip("Historical evidence requires full Git objects")
    for group in ("product_source_identity", "test_source_identity"):
        for row in original[group]:
            ref = original["actual_git_revision"] + ":" + row["path"]
            assert subprocess.check_output(["git", "rev-parse", ref], cwd=ROOT, text=True).strip() == row["git_blob_id"]
    name = "src/ls_prepost_mcp/data/operations.json"
    ref = base["actual_git_revision"] + ":" + name
    body = subprocess.check_output(["git", "show", ref], cwd=ROOT)
    assert hashlib.sha256(body).hexdigest() == base["sha256_git"]
    before = json.loads(body)
    revision = data["actual_git_revision"]
    after = json.loads(subprocess.check_output(["git", "show", revision + ":" + name], cwd=ROOT))
    for group in ("product_source_identity", "test_source_identity"):
        for row in data[group]:
            ref = revision + ":" + row["path"]
            assert subprocess.check_output(["git", "rev-parse", ref], cwd=ROOT, text=True).strip() == row["git_blob_id"]
            blob = subprocess.check_output(["git", "show", ref], cwd=ROOT)
            assert hashlib.sha256(blob.replace(b"\r\n", b"\n")).hexdigest() == row["sha256_lf"]
    changed = subprocess.check_output(["git", "diff", "--name-only", base["actual_git_revision"], revision,
                                       "--", "src/ls_prepost_mcp/"], cwd=ROOT, text=True).splitlines()
    history = data["historical_change_context"]
    assert len(history) == len(changed) == 9 and set(changed) == {r["path"] for r in history}
    for row in history:
        ref = revision + ":" + row["path"]
        assert subprocess.check_output(["git", "rev-parse", ref], cwd=ROOT, text=True).strip() == row["git_blob_id"]
    old = {row["name"]: row for row in before["operations"]}
    current = {row["name"]: row for row in after["operations"]}
    assert len(old) == 163 and set(current) - set(old) == {"render_fringe"}
    assert all(row == current[name] for name, row in old.items())
    assert before["workflow_aliases"] == after["workflow_aliases"]



def test_registered_automation_movie_metadata_and_complete_client_checks():
    raw = AUTOMATION.read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == "d4a90404237609ccda425505d3010ee6d150ba8cb913da627f46348a22b4479d"
    data = json.loads(raw)
    assert data["actual_git_revision"] == "82a17e5e5614b0d562a32cee0574d9772ae04c2a"
    assert data["git_tree"] == "22a2cf04259f352675fc523b18368d308d91ff56"
    assert data["source_kind"] == "git archive" and data["source_unchanged"] is True
    assert data["verified_archive_blobs"] == 2000 and data["complete_source_files"] == 970
    assert data["source_snapshot_sha256"] == "08dad24aa53d43a7e913d7eb53745861023c8dc50691dfca5274b8835e162f5d"
    assert data["source_checkpoints"] == 3 and data["verification_level"] == "L1"
    assert data["task_status_changed"] is False and data["native_executed"] is False
    assert data["current_suite"]["passed"] == 31 and data["current_suite"]["stdio_cases"] == 6
    assert data["optional_sdk_absence"]["passed"] == 18 and data["optional_sdk_absence"]["deselected"] == 2
    assert data["readback"]["isolated_standard_library"] is True
    assert data["readback"]["imported_project"] is False and data["readback"]["imported_capture_client"] is False
    previous = data["previous_evidence"]
    assert previous["original_objects_rewritten"] is False
    assert previous["actual_git_revision"] == json.loads(FRINGE.read_bytes())["actual_git_revision"]
    for name, expected in previous["repository_lf_sha256"].items():
        original = (FRINGE.parent / name).read_bytes().replace(b"\r\n", b"\n")
        assert hashlib.sha256(original).hexdigest() == expected
    catalog = data["catalog"]
    assert catalog["full_default"] == catalog["full_explicit"] == catalog["registered"] == 167
    assert (catalog["compatibility_names"], catalog["canonical"]) == (142, 25)
    assert catalog["compact_entrypoints"] == 3 and catalog["compact_descriptions"] == 334
    assert catalog["compact_pages"] == [50, 50, 50, 17]
    assert catalog["profiles_changed"] is False and catalog["compatibility_period"] == "v0.6"
    assert catalog["raw_sha256"]["default"] == catalog["raw_sha256"]["full"]
    assert catalog["registration_implies_equivalent_call"] is False
    assert catalog["registration_implies_native_support"] is False
    assert catalog["verified_argument_schemas"] == 167
    assert set(catalog["full_rejects_extra"]) == ADDED | {"render_fringe"}
    assert set(catalog["new_operations"]) == ADDED
    expected_inputs = {"record_to_recipe": ["recording"], "run_sweep": ["backend", "cases", "model"],
                       "export_movie": ["family", "format", "path", "quantity", "time_units", "units"]}
    for key, required in expected_inputs.items():
        assert catalog["focus"][key]["required"] == required
    rows = json.loads((ROOT / "src/ls_prepost_mcp/data/operations.json").read_bytes())["operations"]
    names = {row["name"] for row in rows}
    expected = {
        row["name"]: dict(
            operation_id=row["domain"] + "." + row["name"], migration_target=row["target"],
            legacy_until=row["legacy_until"], compatibility_alias=row["name"] != row["target"],
            migration_target_registered=row["target"] in names,
        ) for row in rows
    }
    assert len(rows) == len(expected) == 167
    changes = sorted(row["name"] for row in rows if row["name"] not in ADDED and row["target"] in ADDED)
    assert changes == catalog["aliases_with_newly_registered_target"] and len(changes) == 11
    normalized = json.dumps(expected, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    assert hashlib.sha256(normalized).hexdigest() == catalog["validated_metadata_sha256"]
    assert not any(prefix in raw for prefix in (b"F:\\", b"D:\\", b"C:\\"))


def test_automation_movie_commit_added_three_and_preserved_every_prior_declaration():
    data = json.loads(AUTOMATION.read_bytes())
    old = data["baseline_registration"]
    assert old["actual_git_revision"] == json.loads(FRINGE.read_bytes())["actual_git_revision"]
    if subprocess.check_output(["git", "rev-parse", "--is-shallow-repository"], cwd=ROOT, text=True).strip() == "true":
        pytest.skip("Historical evidence requires full Git objects")
    path = "src/ls_prepost_mcp/data/operations.json"
    body = subprocess.check_output(["git", "show", old["actual_git_revision"] + ":" + path], cwd=ROOT)
    assert hashlib.sha256(body).hexdigest() == old["sha256_git"]
    tree = subprocess.check_output(["git", "rev-parse", data["actual_git_revision"] + "^{tree}"], cwd=ROOT, text=True)
    assert tree.strip() == data["git_tree"]
    before = json.loads(body)
    archived = subprocess.check_output(["git", "show", data["actual_git_revision"] + ":" + path], cwd=ROOT)
    after = json.loads(archived)
    assert "session_route" not in next(row for row in after["operations"] if row["name"] == "run_script")
    assert json.loads((ROOT / path).read_bytes()) == dict(after, operations=[
        dict(row, session_route="script") if row["name"] == "run_script" else row for row in after["operations"]
    ])
    assert len(before["operations"]) == old["registered"] == 164
    assert before["workflow_aliases"] == after["workflow_aliases"]
    assert [r for r in after["operations"] if r["name"] not in ADDED] == before["operations"]


@pytest.mark.parametrize(
    "path", [AUTOMATION, RECORDED, VELOCITY, SELECTOR, STRICT, RESULTS, RECIPE_SWEEP, KEYWORD_VIEW,
             MESH, CONTACT_FIELD, PID, QUALITY, EROSION, GUIDANCE, FIELD_RECORDING, COMMAND_HELP, SCRIPT_SESSION, SAVE_CONTRACT, LEGACY, HISTORY_COLUMNS, RECORDER_SWEEP, PART_VIEW, SPCFORC_HELP, FRAME_HELP, BLANK_VIEW, RCFORC_HELP, ELOUT_HELP, RBDOUT_HELP, CURRENT],
    ids=["automation-movie", "recorded-fringe", "velocity-sweep", "selector-discovery", "strict-discovery",
         "result-selector", "recipe-sweep", "keyword-view", "compact-mesh", "contact-field", "pid", "quality", "erosion", "contact-guidance", "field-recording", "command-help", "script-session", "save-contract", "legacy-validation", "history-columns", "recorder-sweep", "complete-part-view", "spcforc-description", "view-frame-help", "blank-view", "rcforc-description", "elout-description", "rbdout-description", "rbdout-414-description"],
)
def test_captured_product_and_suite_bytes_are_bound_to_each_real_execution(path):
    data = json.loads(path.read_bytes())
    sources = PRODUCTS | SCHEMA_SOURCES if path in (STRICT, SELECTOR, RESULTS, RECIPE_SWEEP, KEYWORD_VIEW, MESH, CONTACT_FIELD, PID, QUALITY, EROSION, GUIDANCE, FIELD_RECORDING, COMMAND_HELP, SCRIPT_SESSION, SAVE_CONTRACT, LEGACY, HISTORY_COLUMNS, RECORDER_SWEEP, PART_VIEW, SPCFORC_HELP, FRAME_HELP, BLANK_VIEW, RCFORC_HELP, ELOUT_HELP, RBDOUT_HELP, CURRENT) else PRODUCTS
    if path in (STRICT, RESULTS, RECIPE_SWEEP, KEYWORD_VIEW, MESH, CONTACT_FIELD, PID, QUALITY, EROSION, GUIDANCE, FIELD_RECORDING, COMMAND_HELP, SCRIPT_SESSION, SAVE_CONTRACT, LEGACY, HISTORY_COLUMNS, RECORDER_SWEEP, PART_VIEW, SPCFORC_HELP, FRAME_HELP, BLANK_VIEW, RCFORC_HELP, ELOUT_HELP, RBDOUT_HELP, CURRENT):
        sources |= STRICT_SOURCES
    if path in (RESULTS, RECIPE_SWEEP, KEYWORD_VIEW, MESH, CONTACT_FIELD, PID, QUALITY, EROSION, GUIDANCE, FIELD_RECORDING, COMMAND_HELP, SCRIPT_SESSION, SAVE_CONTRACT, LEGACY, HISTORY_COLUMNS, RECORDER_SWEEP, PART_VIEW, SPCFORC_HELP, FRAME_HELP, BLANK_VIEW, RCFORC_HELP, ELOUT_HELP, RBDOUT_HELP, CURRENT):
        sources |= RESULT_SOURCES
    if path in (KEYWORD_VIEW, MESH, CONTACT_FIELD, PID, QUALITY, EROSION, GUIDANCE, FIELD_RECORDING, COMMAND_HELP, SCRIPT_SESSION, SAVE_CONTRACT, LEGACY, HISTORY_COLUMNS, RECORDER_SWEEP, PART_VIEW, SPCFORC_HELP, FRAME_HELP, BLANK_VIEW, RCFORC_HELP, ELOUT_HELP, RBDOUT_HELP, CURRENT):
        sources |= {"src/ls_prepost_mcp/view_tools.py"}
    if path in (MESH, CONTACT_FIELD, PID, QUALITY, EROSION, GUIDANCE, FIELD_RECORDING, COMMAND_HELP, SCRIPT_SESSION, SAVE_CONTRACT, LEGACY, HISTORY_COLUMNS, RECORDER_SWEEP, PART_VIEW, SPCFORC_HELP, FRAME_HELP, BLANK_VIEW, RCFORC_HELP, ELOUT_HELP, RBDOUT_HELP, CURRENT):
        sources |= {"src/ls_prepost_mcp/automation/mesh_recipes.py"}
    if path in (CONTACT_FIELD, PID, QUALITY, EROSION, GUIDANCE, FIELD_RECORDING, COMMAND_HELP, SCRIPT_SESSION, SAVE_CONTRACT, LEGACY, HISTORY_COLUMNS, RECORDER_SWEEP, PART_VIEW, SPCFORC_HELP, FRAME_HELP, BLANK_VIEW, RCFORC_HELP, ELOUT_HELP, RBDOUT_HELP, CURRENT):
        sources |= {"src/ls_prepost_mcp/automation/contact_recipes.py"}
    if path in (GUIDANCE, FIELD_RECORDING, COMMAND_HELP, SCRIPT_SESSION, SAVE_CONTRACT, LEGACY, HISTORY_COLUMNS, RECORDER_SWEEP, PART_VIEW, SPCFORC_HELP, FRAME_HELP, BLANK_VIEW, RCFORC_HELP, ELOUT_HELP, RBDOUT_HELP, CURRENT):
        sources |= {"src/ls_prepost_mcp/pre_tools.py"}
    if path in (COMMAND_HELP, SCRIPT_SESSION, SAVE_CONTRACT, LEGACY, HISTORY_COLUMNS, RECORDER_SWEEP, PART_VIEW, SPCFORC_HELP, FRAME_HELP, BLANK_VIEW, RCFORC_HELP, ELOUT_HELP, RBDOUT_HELP, CURRENT):
        sources |= {"src/ls_prepost_mcp/knowledge.py"}
    if path in (FIELD_RECORDING, COMMAND_HELP, SCRIPT_SESSION, SAVE_CONTRACT, LEGACY, HISTORY_COLUMNS, RECORDER_SWEEP, PART_VIEW, SPCFORC_HELP, FRAME_HELP, BLANK_VIEW, RCFORC_HELP, ELOUT_HELP, RBDOUT_HELP, CURRENT):
        sources |= {"src/ls_prepost_mcp/automation/recorded_recipes.py"}
    if path in (SAVE_CONTRACT, LEGACY, HISTORY_COLUMNS, RECORDER_SWEEP, PART_VIEW, SPCFORC_HELP, FRAME_HELP, BLANK_VIEW, RCFORC_HELP, ELOUT_HELP, RBDOUT_HELP, CURRENT):
        sources |= {"src/ls_prepost_mcp/fringe_tools.py"}
    assert {row["path"] for row in data["product_source_identity"]} == sources
    assert len(data["product_source_identity"]) == len(sources)
    assert len(data["test_source_identity"]) == 4
    if subprocess.check_output(["git", "rev-parse", "--is-shallow-repository"], cwd=ROOT, text=True).strip() == "true":
        pytest.skip("Historical evidence requires full Git objects")
    revision = data["actual_git_revision"]
    tree = subprocess.check_output(["git", "rev-parse", revision + "^{tree}"], cwd=ROOT, text=True)
    assert tree.strip() == data["git_tree"]
    for group in ("product_source_identity", "test_source_identity"):
        for row in data[group]:
            ref = revision + ":" + row["path"]
            assert subprocess.check_output(["git", "rev-parse", ref], cwd=ROOT, text=True).strip() == row["git_blob_id"]
            blob = subprocess.check_output(["git", "show", ref], cwd=ROOT)
            assert hashlib.sha256(blob.replace(b"\r\n", b"\n")).hexdigest() == row["sha256_lf"]


def test_recorded_fringe_wire_catalog_preserves_metadata_and_reviewed_parameter_changes():
    raw = RECORDED.read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == "229e5fbe2c97ded6e4f010ff09aebba13285a74d7c74f0f99f2581ca3ea48f10"
    assert not any(prefix in raw for prefix in (b"F:\\", b"D:\\", b"C:\\"))
    data = json.loads(raw)
    assert data["actual_git_revision"] == "96193f8e751803798e18cda395880a4608af084b"
    assert data["git_tree"] == "58ea13abfe8f2a3662adea94f87533da366a322d"
    assert data["source_kind"] == "git archive" and data["source_unchanged"] is True
    assert data["verified_archive_blobs"] == 2217 and data["complete_source_files"] == 1049
    assert data["source_snapshot_sha256"] == "ed08ff321a57eb7c93a89650eaaa1a4977bca536499a5934aacf1e2fb02b2327"
    assert data["source_checkpoints"] == 3 and data["verification_level"] == "L1"
    assert data["task_status_changed"] is False and data["native_executed"] is False
    assert data["current_suite"]["passed"] == 31 and data["current_suite"]["stdio_cases"] == 6
    assert data["optional_sdk_absence"]["passed"] == 18 and data["optional_sdk_absence"]["deselected"] == 2
    assert data["readback"]["isolated_standard_library"] is True
    assert data["readback"]["imported_project"] is False and data["readback"]["imported_capture_client"] is False
    prior = json.loads(AUTOMATION.read_bytes())
    assert data["baseline_registration"] == prior["baseline_registration"]
    assert data["test_source_identity"] == prior["test_source_identity"]
    previous = data["previous_evidence"]
    assert previous["original_objects_rewritten"] is False
    assert previous["actual_git_revision"] == prior["actual_git_revision"]
    assert ROOT / previous["directory"] == AUTOMATION.parent
    assert set(previous["repository_lf_sha256"]) == {"evidence.json", "report.md"}
    for name, expected in previous["repository_lf_sha256"].items():
        original = (AUTOMATION.parent / name).read_bytes().replace(b"\r\n", b"\n")
        assert hashlib.sha256(original).hexdigest() == expected
    # The first strict schemas changed two original products. The compact
    # entry points changed server.py again after the keyword and view replay.
    strict = json.loads(STRICT.read_bytes())
    before_compact = json.loads(KEYWORD_VIEW.read_bytes())
    active = json.loads(CURRENT.read_bytes())
    command = json.loads(COMMAND_HELP.read_bytes())
    first, second, third = set(), set(), set()
    for group in ("product_source_identity", "test_source_identity"):
        strict_files = {item["path"]: item for item in strict[group]}
        prior_files = {item["path"]: item for item in before_compact[group]}
        command_files = {item["path"]: item for item in command[group]}
        active_files = {item["path"]: item for item in active[group]}
        for row in data[group]:
            path = row["path"]
            assert strict_files[path] == prior_files[path]
            if row != strict_files[path]:
                first.add(path)
            if strict_files[path] != command_files[path]:
                second.add(path)
            if command_files[path] != active_files[path]:
                third.add(path)
            code = (ROOT / path).read_bytes().replace(b"\r\n", b"\n")
            assert hashlib.sha256(code).hexdigest() == active_files[path]["sha256_lf"]
    assert first == {"src/ls_prepost_mcp/server.py", "src/ls_prepost_mcp/compact_server.py"}
    assert second == {"src/ls_prepost_mcp/server.py"}
    assert third == PRODUCTS - {"src/ls_prepost_mcp/server.py"}
    current, old = data["catalog"], prior["catalog"]
    for key, value in old.items():
        if key not in {"focus", "raw_sha256", "full_rejects_extra", "all_parameter_tables_sha256"}:
            assert current[key] == value, key
    assert current["prior_raw_sha256"] == old["raw_sha256"]
    assert current["ordered_registry_unchanged"] is True and current["required_fields_unchanged"] is True
    assert current["raw_sha256"]["default"] == current["raw_sha256"]["full"]
    assert all(current["raw_sha256"][p] != old["raw_sha256"][p] for p in ("default", "full", "compact"))
    assert current["all_parameter_tables_sha256"] != old["all_parameter_tables_sha256"]
    assert set(current["full_rejects_extra"]) == ADDED | {"render_fringe", "run_recipe"}
    assert current["changed_schemas"] == ["record_to_recipe", "render_fringe", "run_recipe", "run_script"]
    changes = current["differences"]
    assert changes["new_quantities"] == ["disp_x", "disp_y", "velo_x", "velo_y"]
    assert changes["file_type"]["enum"] == ["keyword", "d3plot"] and changes["file_type"]["default"] == "keyword"
    assert changes["script_dependency"]["required"] == ["path", "name"]
    assert changes["script_dependency"]["additionalProperties"] is False
    for field in (changes["review_sha256"], changes["script_dependency"]["properties"]["sha256"]):
        assert field["default"] is None
        assert field["anyOf"] == [{"pattern": "^[0-9a-f]{64}$", "type": "string"}, {"type": "null"}]
    assert current["focus"].keys() == old["focus"].keys()
    extra = {"run_recipe": ["review_sha256"], "record_to_recipe": ["file_type"]}
    for name, row in current["focus"].items():
        before = old["focus"][name]
        assert row["required"] == before["required"]
        assert row["parameters"] == sorted(before["parameters"] + extra.get(name, []))


def test_velocity_sweep_wire_capture_preserves_prior_metadata_and_strictness():
    raw = VELOCITY.read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == "b4f8208fced2aa495e3048b4bef0e5ffa706079f50798f87cd84e726a797f0e0"
    assert not any(prefix in raw for prefix in (b"F:\\", b"D:\\", b"C:\\"))
    data, prior = json.loads(raw), json.loads(RECORDED.read_bytes())
    assert data["actual_git_revision"] == "28a911eff61df31a071fc56dd2dd4b21bf409e97"
    assert data["git_tree"] == "112f4b8a49984c8589b6c4d49172ceb75af18486"
    assert data["source_snapshot_sha256"] == "e8a0121c55aeeca91a478c6f019a9cd41edbdf454276e2679780366fdef11ef6"
    assert data["source_kind"] == "git archive" and data["source_unchanged"]
    assert data["complete_source_files"] == 1122 and data["verified_archive_blobs"] == 2593
    assert data["crlf_converted_files"] == 2523 and data["source_checkpoints"] == 3
    assert data["verification_level"] == "L1" and not data["task_status_changed"] and not data["native_executed"]
    assert data["readback"] == dict(imported_project=False, imported_capture_client=False,
                                   isolated_standard_library=True,
                                   receipt_sha256="61d5c28d6fed300e4f5d7ce36a5303ac254566718a8dc883ae22b6a8fc592c1c")
    for group in ("baseline_registration", "product_source_identity", "test_source_identity"):
        assert data[group] == prior[group]
    for key in ("current_suite", "optional_sdk_absence"):
        for field in ("passed", "deselected", "stdio_cases"):
            assert data[key][field] == prior[key][field]
    history = data["previous_evidence"]
    assert ROOT / history["directory"] == RECORDED.parent and not history["original_objects_rewritten"]
    assert history["actual_git_revision"] == prior["actual_git_revision"]
    assert set(history["repository_lf_sha256"]) == {"evidence.json", "report.md"}
    for name, digest in history["repository_lf_sha256"].items():
        assert hashlib.sha256((RECORDED.parent / name).read_bytes().replace(b"\r\n", b"\n")).hexdigest() == digest

    now, old = data["catalog"], prior["catalog"]
    assert now.keys() == old.keys()
    assert {k for k in now if now[k] != old[k]} == {
        "changed_schemas", "changed_descriptions", "verified_full_and_compact_schemas_sha256", "prior_raw_sha256",
        "differences", "focus", "all_parameter_tables_sha256", "raw_sha256",
    }
    assert now["prior_raw_sha256"] == old["raw_sha256"]
    assert now["raw_sha256"]["default"] == now["raw_sha256"]["full"]
    assert all(now["raw_sha256"][k] != old["raw_sha256"][k] for k in ("default", "full", "compact"))
    assert now["ordered_registry_unchanged"] and now["required_fields_unchanged"]
    assert now["changed_schemas"] == ["check_model", "result_info", "run_sweep"]
    assert now["changed_descriptions"] == ["check_energy", "check_model", "extract_field", "result_info",
                                            "run_sweep", "set_view"]
    assert now["differences"] == {
        "native_contact": dict(type="boolean", default=False, title="Native Contact"),
        "native_scope": dict(type="string", default="time", title="Native Scope", enum=["time", "inventory"]),
        "recipe": dict(type="string", default="node_distance", title="Recipe",
                       enum=["node_distance", "part_velocity_z"]),
    }
    assert set(now["focus"]) == set(old["focus"]) | {"check_model", "result_info"}
    for name, previous in old["focus"].items():
        row = now["focus"][name]
        changed = {field for field in row if row[field] != previous[field]}
        assert changed == ({"properties_sha256"} if name == "run_sweep" else set())
    assert now["focus"]["run_sweep"]["required"] == ["backend", "cases", "model"]
    assert set(now["full_rejects_extra"]) == ADDED | {"render_fringe", "run_recipe"}


def test_selector_discovery_preserves_top_level_tables_and_pins_nested_schema_delta():
    raw = SELECTOR.read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == "bb49ec8bc9131f8dd534c373b88168d3161197a4e1569646c636f718c7e7effe"
    data, prior = json.loads(raw), json.loads(VELOCITY.read_bytes())
    assert data["actual_git_revision"] == "8efc07c5290709cfabffbe11b0b29e7fccf75ac0"
    assert data["git_tree"] == "1ef73e38d2ba8f022492ed380d505181f08f9c09"
    assert data["source_snapshot_sha256"] == "1669a0fcb2cbe0920f6168fcc19581925b271e0d70bd0d6f9d7e634be4d6423a"
    assert data["source_kind"] == "git archive" and data["source_unchanged"]
    assert data["complete_source_files"] == 1143 and data["verified_archive_blobs"] == 2680
    assert data["crlf_converted_files"] == 2610 and data["source_checkpoints"] == 3
    assert data["verification_level"] == "L1" and not data["task_status_changed"] and not data["native_executed"]
    assert data["readback"] == dict(imported_project=False, imported_capture_client=False,
                                   isolated_standard_library=True,
                                   receipt_sha256="34094ba6c3885275fce96d4caab65de706b1930725457fbf4dd079ea6abbbe14")
    assert data["product_source_identity"][:-2] == prior["product_source_identity"]
    assert {row["path"] for row in data["product_source_identity"][-2:]} == SCHEMA_SOURCES
    for key in ("baseline_registration", "test_source_identity"):
        assert data[key] == prior[key]
    for key in ("current_suite", "optional_sdk_absence"):
        for field in ("passed", "deselected", "stdio_cases"):
            assert data[key][field] == prior[key][field]
    history = data["previous_evidence"]
    assert ROOT / history["directory"] == VELOCITY.parent and not history["original_objects_rewritten"]
    assert history["actual_git_revision"] == prior["actual_git_revision"]
    assert set(history["repository_lf_sha256"]) == {"evidence.json", "report.md"}
    for name, digest in history["repository_lf_sha256"].items():
        assert hashlib.sha256((VELOCITY.parent / name).read_bytes().replace(b"\r\n", b"\n")).hexdigest() == digest
    now, old = data["catalog"], prior["catalog"]
    assert now.keys() == old.keys()
    assert {key for key in now if now[key] != old[key]} == {
        "changed_schemas", "changed_descriptions", "verified_full_and_compact_schemas_sha256",
        "prior_raw_sha256", "differences", "focus", "raw_sha256",
    }
    assert now["prior_raw_sha256"] == old["raw_sha256"]
    assert now["raw_sha256"]["default"] == now["raw_sha256"]["full"]
    assert all(now["raw_sha256"][k] != old["raw_sha256"][k] for k in ("default", "full", "compact"))
    assert now["changed_descriptions"] == ["extract_database"] and now["changed_schemas"] == ["query_entities"]
    assert set(now["focus"]) == set(old["focus"]) | {"query_entities", "extract_database"}
    assert all(now["focus"][name] == row for name, row in old["focus"].items())
    assert now["focus"]["query_entities"]["required"] == ["path", "selector"]
    assert now["focus"]["extract_database"]["required"] == ["component", "database", "path", "units"]
    delta = now["differences"]
    assert delta["selector_variants"] == ["Selector.predicate", "BooleanSelection.operands.items"]
    feature = delta["feature_angle"]
    assert feature["required"] == ["part_ids", "seed_shell_ids", "feature_angle_degrees"]
    assert feature["additionalProperties"] is False and feature["properties"]["kind"]["const"] == "feature_angle"
    angle = feature["properties"]["feature_angle_degrees"]
    assert (angle["type"], angle["minimum"], angle["maximum"]) == ("number", 0, 180)
    # Preserve the observed discovery discrepancy. Runtime checks and JSON Schema are distinct.
    for key in ("part_ids", "seed_shell_ids"):
        field = feature["properties"][key]
        assert field["type"] == "array" and field["minLength"] == 1 and "minItems" not in field
    assert feature["properties"]["seed_shell_ids"]["maxLength"] == 20_000


def test_strict_discovery_preserves_prior_receipts_and_replays_two_real_wire_catalogs():
    raw = STRICT.read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == "31a00daf8d25f944f12f595dae3a7f0af37d367b4d91a93f40b8567f66fc5810"
    data, prior = json.loads(raw), json.loads(SELECTOR.read_bytes())
    assert data["schema_version"] == 6 and data["verification_level"] == "L1"
    assert not data["task_status_changed"] and not data["native_executed"]
    assert data["actual_git_revision"] == "b946e7b515ffe656b47f4b25f36d8f148b241640"
    assert data["git_tree"] == "f3fdeb79e4812d94d75025cc13fa8c25a0e22401"
    assert data["source_snapshot_sha256"] == "56e84cec7e53f2d1d6753b0d173b2165d2ae8b1bf536475063dc1daefbe1212b"
    assert data["source_kind"] == "git archive" and data["source_unchanged"]
    assert data["complete_source_files"] == 1181 and data["verified_archive_blobs"] == 2798
    initial = data["initial_capture"]
    assert initial["actual_git_revision"] == "c7e5663c553718f81328e42108cf388ac7cf07bf"
    assert initial["git_tree"] == "6b55cee8228233ee0e76b9e879975bb0a9be640d"
    assert initial["source_snapshot_sha256"] == "82ac3fe02007a027ca8170915a4d91764c22061d2d87b148f4a9a1cc0cb42067"
    assert initial["complete_source_files"] == 1180 and initial["verified_archive_blobs"] == 2797
    assert initial["same_three_wire_responses"]
    assert initial["receipt_sha256"] == "5962e4dc3dd62231141d53f7789ff86ef705fd1e60454350444498776bb11ea6"
    assert data["readback"] == dict(imported_project=False, imported_capture_client=False,
                                   isolated_standard_library=True, receipt_sha256=initial["receipt_sha256"])
    for field in ("current_suite", "optional_sdk_absence"):
        assert initial[field]["junit_sha256"] != data[field]["junit_sha256"]
        for key in ("passed", "deselected", "stdio_cases"):
            assert initial[field][key] == data[field][key] == prior[field][key]
    for field in ("baseline_registration", "test_source_identity"):
        assert data[field] == prior[field]
    history = data["previous_evidence"]
    assert ROOT / history["directory"] == SELECTOR.parent and not history["original_objects_rewritten"]
    assert history["actual_git_revision"] == prior["actual_git_revision"]
    assert set(history["repository_lf_sha256"]) == {"evidence.json", "report.md"}
    for name, digest in history["repository_lf_sha256"].items():
        assert hashlib.sha256((SELECTOR.parent / name).read_bytes().replace(b"\r\n", b"\n")).hexdigest() == digest
    now, old = data["catalog"], prior["catalog"]
    assert now.keys() == old.keys()
    assert {key for key in now if now[key] != old[key]} == {
        "changed_schemas", "changed_descriptions", "verified_full_and_compact_schemas_sha256",
        "prior_raw_sha256", "differences", "focus", "raw_sha256", "all_parameter_tables_sha256", "full_rejects_extra",
    }
    assert now["prior_raw_sha256"] == old["raw_sha256"]
    assert now["raw_sha256"]["default"] == now["raw_sha256"]["full"]
    assert all(now["raw_sha256"][k] != old["raw_sha256"][k] for k in ("default", "full", "compact"))
    assert len(now["changed_schemas"]) == 20
    assert set(now["changed_schemas"]).isdisjoint(old["full_rejects_extra"])
    assert set(now["changed_schemas"]) | set(old["full_rejects_extra"]) == set(now["full_rejects_extra"])
    assert now["changed_descriptions"] == ["check_model", "create_entities", "edit_keywords", "find_recipe", "model_info"]
    assert now["registered"] == 167 and now["compatibility_names"] == 142
    assert now["compact_descriptions"] == 334 and now["differences"]["compact_method_resolutions"] == 167
    assert now["differences"]["compact_summaries"] == ["check_model", "model_info"]
    assert now["required_fields_unchanged"] and now["ordered_registry_unchanged"]
    assert not now["registration_implies_native_support"] and not now["registration_implies_equivalent_call"]


def test_strict_discovery_execution_diff_is_confined_to_one_method_module_and_its_test():
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=ROOT, text=True, timeout=25).strip()

    data = json.loads(STRICT.read_bytes())
    initial = data["initial_capture"]
    assert initial["subsequent_changes"] == [
        "src/ls_prepost_mcp/model_target_tools.py", "tests/test_model_check_unused_tolerance.py"
    ]
    if git("rev-parse", "--is-shallow-repository") == "true":
        pytest.skip("Historical evidence requires full Git objects")
    start, end = initial["actual_git_revision"], data["actual_git_revision"]
    assert git("rev-parse", start + "^{tree}") == initial["git_tree"]
    assert git("diff", "--name-only", start, end).splitlines() == initial["subsequent_changes"]
    assert git("rev-parse", start + ":" + initial["subsequent_changes"][0]) == initial["modified_product_git_blob"]


def test_save_schema_and_fringe_description_are_the_only_wire_changes():
    result, previous = _review_refresh(
        SAVE_CONTRACT, SCRIPT_SESSION, "ca02c8e74ce38a86d7aeb8c382a9f8cf008c7e47e1026edb32c125fb45e2ce0f"
    )
    assert not any(prefix in SAVE_CONTRACT.read_bytes() for prefix in (b"F:\\", b"D:\\", b"C:\\"))
    assert result["schema_version"] == 19
    assert result["actual_git_revision"] == "5e3412a86e86a682b83b30334c798104d2e32ad5"
    assert result["source_snapshot_sha256"] == "d052d1b8054efedda0d7fae17d925ae77aa2d01fc28a3ccb81575c962405ae82"
    assert result["verified_archive_blobs"] == 3871 and result["complete_source_files"] == 1367
    prior = result["previous_evidence"]
    assert not prior["wire_identical"] and prior["added_bindings"] == ["src/ls_prepost_mcp/fringe_tools.py"]
    assert prior["changed_bound_sources"] == [
        "src/ls_prepost_mcp/model_recipes.py", "src/ls_prepost_mcp/model_target_tools.py",
    ]
    new, old = result["catalog"], previous["catalog"]
    assert new["relative_to"] == prior["actual_git_revision"] == previous["actual_git_revision"]
    assert new["raw_sha256"]["default"] == new["raw_sha256"]["full"]
    assert new["prior_raw_sha256"] == old["raw_sha256"]
    assert all(new["raw_sha256"][key] != value for key, value in old["raw_sha256"].items())
    assert new["validated_metadata_sha256"] == old["validated_metadata_sha256"]
    assert new["required_fields_unchanged"] and new["ordered_registry_unchanged"]
    assert new["changed_schemas"] == ["save_model"] and new["changed_descriptions"] == ["render_fringe"]
    assert new["differences"]["compact_method_resolutions"] == 4
    assert {k for k in old["focus"] if new["focus"][k] != old["focus"][k]} == {"save_model"}
    assert new["differences"]["description_sha256"] == dict(
        old["differences"]["description_sha256"],
        render_fringe="b6d6ea1bd8d8c2145052a3eb8a86dbbb78c63993b38b010421f3f30696a01345",
    )


def test_current_descriptions_cover_every_name_and_operation_id_without_invoking_tools(tmp_path):
    import asyncio

    from ls_prepost_mcp.compact_server import CompactTools
    from ls_prepost_mcp.config import Settings
    from ls_prepost_mcp.operation_registry import OPERATIONS
    from ls_prepost_mcp.server import build_server
    from ls_prepost_mcp.service import Service

    def sha(value):
        encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
        return hashlib.sha256(encoded).hexdigest()

    catalog = json.loads(CURRENT.read_bytes())["catalog"]
    delta = catalog["differences"]
    settings = Settings(tmp_path)
    full = {item.name: item for item in asyncio.run(build_server(settings, "full").list_tools())}
    compact = CompactTools(Service(settings))
    wrappers = asyncio.run(build_server(settings, "compact").list_tools())
    assert {t.name: sha(t.inputSchema) for t in wrappers} == catalog["strict_compact_entrypoints"]
    assert len(wrappers) == 3 and all(t.inputSchema["additionalProperties"] is False for t in wrappers)
    assert len(full) == catalog["registered"] and len(catalog["focus"]) == 25
    canonical = {op.name for op in OPERATIONS if op.name == op.target}
    assert canonical == set(catalog["full_rejects_extra"]) == set(catalog["focus"])
    tables, schemas = {}, {}
    for op in OPERATIONS:
        detail, qualified = [compact.lspp_describe_operation(key) for key in (op.name, op.operation_id)]
        assert qualified == dict(detail, operation=op.operation_id)
        assert detail["method"] == op.name and detail["route"] == "direct"
        assert detail["input_schema"]["additionalProperties"] is False
        schema = full[op.name].inputSchema
        assert schema["properties"] == detail["input_schema"]["properties"]
        assert schema.get("required", []) == detail["input_schema"].get("required", [])
        assert (schema.get("additionalProperties") is False) == (op.name in canonical)
        schemas[op.name] = {"full": schema, "compact": detail["input_schema"]}
        tables[op.name] = {
            "parameters": sorted(schema["properties"]), "required": sorted(schema.get("required", [])),
            "properties_sha256": sha(schema["properties"]),
            "full_additional_properties": schema.get("additionalProperties"),
        }
        if op.name in canonical:
            table = catalog["focus"][op.name]
            assert sorted(schema["properties"]) == table["parameters"]
            assert sorted(schema.get("required", [])) == table["required"]
        if op.name in delta["description_sha256"]:
            assert sha(full[op.name].description) == sha(detail["description"]) == delta["description_sha256"][op.name]
    options = schemas["save_model"]["full"]["properties"]
    assert options["expected_counts"]["anyOf"] == [
        {"type": "object", "propertyNames": {"enum": ["nodes", "elements"]},
         "minProperties": 1, "additionalProperties": {"type": "integer", "minimum": 0}},
        {"type": "null"},
    ]
    assert options["expected_part_ids"]["anyOf"] == [
        {"type": "array", "items": {"type": "integer", "minimum": 1}, "uniqueItems": True},
        {"type": "null"},
    ]
    assert sha(tables) == catalog["all_parameter_tables_sha256"]
    assert sha(schemas) == catalog["verified_full_and_compact_schemas_sha256"]
    assert set(delta["additional_options"]["model_info"]) == {"fields", "keyword", "match"}
    assert set(delta["additional_options"]["check_model"]) == {"native_keyword_check", "native_include_snapshot"}
    for name, options in delta["additional_options"].items():
        schema = full[name].inputSchema
        for key, value in options.items():
            assert schema["properties"][key] == value and key not in schema.get("required", ())
    definitions = full["query_entities"].inputSchema["$defs"]
    assert sorted(definitions) == delta["selector_definitions"]
    assert len(definitions) == 12 and sha(definitions) == delta["selector_definitions_sha256"]
    for name in ("extract_field", "extract_history"):
        detail = compact.lspp_describe_operation(name)
        assert full[name].inputSchema["$defs"] == detail["input_schema"]["$defs"] == definitions
    assert definitions["FeatureAngleSelection"] == delta["feature_angle"]
    assert len(delta["selector_array_limits"]) == 7
    for key, limits in delta["selector_array_limits"].items():
        typename, name = key.split(".")
        field = definitions[typename]["properties"][name]
        assert "minLength" not in field and "maxLength" not in field
        assert [field["minItems"], field.get("maxItems")] == limits
    assert not (tmp_path / "jobs").exists()


def _review_refresh(path, former, digest):
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == digest
    data, prior = json.loads(raw), json.loads(former.read_bytes())
    assert data["task_id"] == "I08" and data["verification_level"] == "L1"
    assert not data["native_executed"] and not data["task_status_changed"]
    assert data["source_unchanged"] and data["source_checkpoints"] == 3
    history = data["previous_evidence"]
    assert ROOT / history["directory"] == former.parent
    assert not history["original_objects_rewritten"]
    assert history["actual_git_revision"] == prior["actual_git_revision"]
    assert history["repository_lf_sha256"] == {
        name: hashlib.sha256((former.parent / name).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
        for name in ("evidence.json", "report.md")
    }
    assert data["readback"]["isolated_standard_library"]
    assert not data["readback"]["imported_project"] and not data["readback"]["imported_capture_client"]
    assert data["catalog"]["compact_descriptions"] == 334 and data["catalog"]["registered"] == 167
    assert data["catalog"]["raw_sha256"]["default"] == data["catalog"]["raw_sha256"]["full"]
    assert data["baseline_registration"] == prior["baseline_registration"]
    assert data["test_source_identity"] == prior["test_source_identity"]
    bound = {row["path"]: row for row in data["product_source_identity"]}
    assert sorted(row["path"] for row in prior["product_source_identity"]
                  if row != bound[row["path"]]) == history["changed_bound_sources"]
    return data, prior


def test_results_capture_adds_only_two_optional_selectors_to_the_strict_profile():
    data, previous = _review_refresh(
        RESULTS, STRICT, "3f016d8fb8acf51163dbcf48855302e3d6ad9c55cfdb2485c6b441b9c7579f2c"
    )
    assert data["actual_git_revision"] == "037bf4e6214f077456841d628237456d2977a931"
    assert data["complete_source_files"] == 1202 and data["verified_archive_blobs"] == 2959
    assert data["previous_evidence"]["changed_bound_sources"] == []
    assert not data["previous_evidence"]["wire_identical"]
    now, old = data["catalog"], previous["catalog"]
    targets = ["extract_field", "extract_history"]
    assert now["relative_to"] == previous["actual_git_revision"]
    assert now["changed_descriptions"] == now["changed_schemas"] == targets
    assert now["prior_raw_sha256"] == old["raw_sha256"] != now["raw_sha256"]
    assert now["validated_metadata_sha256"] == old["validated_metadata_sha256"]
    assert now["full_rejects_extra"] == old["full_rejects_extra"]
    assert now["differences"]["compact_summaries"] == []
    assert now["differences"]["compact_method_resolutions"] == 0
    assert set(old["focus"]) == set(now["focus"])
    for name, prior in old["focus"].items():
        table = now["focus"][name]
        if name not in targets:
            assert table == prior
            continue
        assert table["parameters"] == sorted(prior["parameters"] + ["selector"])
        assert table["required"] == prior["required"]
        assert now["differences"]["additional_options"][name] == {
            "selector": {"anyOf": [{"$ref": "#/$defs/Selector"}, {"type": "null"}], "default": None}
        }


def test_recipe_and_sweep_changes_leave_each_wire_profile_identical():
    data, prior = _review_refresh(
        RECIPE_SWEEP, RESULTS, "841fc51de0e79d283713c65a747e15bfd26623ea5104bf931e93d6832b186df5"
    )
    assert data["actual_git_revision"] == "50c24e30fc6573bd18aa3d175a760423a996d87a"
    assert data["complete_source_files"] == 1207 and data["verified_archive_blobs"] == 2973
    assert data["previous_evidence"]["changed_bound_sources"] == [
        "src/ls_prepost_mcp/automation/recipes.py", "src/ls_prepost_mcp/automation/sweeps.py"
    ]
    assert data["previous_evidence"]["wire_identical"]
    assert data["catalog"] == prior["catalog"]
    assert data["readback"] == prior["readback"]
    assert data["source_snapshot_sha256"] != prior["source_snapshot_sha256"]


def test_view_and_keyword_discovery_only_add_optional_fields_and_refresh_four_descriptions():
    data, prior = _review_refresh(
        KEYWORD_VIEW, RECIPE_SWEEP, "e52d7bcf902bb7c09cc7060a6e7a89fd3dfc1fcb12af19971c9dfafe94ed144d"
    )
    assert data["actual_git_revision"] == "565bf203fb9d52a31c2a74469a995b75749d2b52"
    assert data["complete_source_files"] == 1226 and data["verified_archive_blobs"] == 3033
    assert data["previous_evidence"]["changed_bound_sources"] == ["src/ls_prepost_mcp/model_target_tools.py"]
    assert data["previous_evidence"]["added_bindings"] == ["src/ls_prepost_mcp/view_tools.py"]
    assert not data["previous_evidence"]["wire_identical"]
    now, old = data["catalog"], prior["catalog"]
    assert now["relative_to"] == prior["actual_git_revision"]
    assert now["prior_raw_sha256"] == old["raw_sha256"]
    assert all(now["raw_sha256"][k] != old["raw_sha256"][k] for k in ("default", "full", "compact"))
    assert now["validated_metadata_sha256"] == old["validated_metadata_sha256"]
    assert now["full_rejects_extra"] == old["full_rejects_extra"]
    assert now["differences"]["compact_summaries"] == ["mesh_ops"]
    assert now["differences"]["compact_method_resolutions"] == 0
    added = {
        "check_model": ["native_include_snapshot"],
        "query_entities": ["keyword_model"],
        "set_view": ["restore_native_view_name", "save_native_view_name"],
    }
    assert now["changed_schemas"] == sorted(added)
    assert now["changed_descriptions"] == sorted(set(added) | {"mesh_ops"})
    assert set(now["focus"]) == set(old["focus"])
    for name, previous in old["focus"].items():
        current = now["focus"][name]
        if name not in added:
            assert current == previous
            continue
        assert current["parameters"] == sorted(previous["parameters"] + added[name])
        assert current["required"] == previous["required"]
        options = now["differences"]["additional_options"][name]
        for field in added[name]:
            title = field.replace("_", " ").title()
            if field == "native_include_snapshot":
                assert options[field] == {"type": "boolean", "title": title, "default": False}
            else:
                assert options[field] == {
                    "anyOf": [{"type": "string"}, {"type": "null"}], "title": title, "default": None,
                }


def test_compact_entrypoint_contract_and_recipe_descriptions_preserve_operation_arguments():
    data, prior = _review_refresh(MESH, KEYWORD_VIEW, "7cadc307639477ed1f27464c9e69706741d1fc5301234a03c571fe995e68aa05")
    assert data["actual_git_revision"] == "b01da85d37537780e38dd9ed6b0ebbef50b1a003"
    assert data["complete_source_files"] == 1254 and data["verified_archive_blobs"] == 3134
    history = data["previous_evidence"]
    assert history["changed_bound_sources"] == [
        "src/ls_prepost_mcp/automation/recipes.py", "src/ls_prepost_mcp/model_target_tools.py",
        "src/ls_prepost_mcp/server.py",
    ]
    assert history["added_bindings"] == ["src/ls_prepost_mcp/automation/mesh_recipes.py"]
    assert not history["wire_identical"]
    now, old = data["catalog"], prior["catalog"]
    assert now["relative_to"] == prior["actual_git_revision"]
    assert now["prior_raw_sha256"] == old["raw_sha256"]
    assert all(now["raw_sha256"][k] != old["raw_sha256"][k] for k in ("default", "full", "compact"))
    assert set(now["strict_compact_entrypoints"]) == {
        "lspp_find_operations", "lspp_describe_operation", "lspp_run_operation",
    }
    for key in ("all_parameter_tables_sha256", "verified_full_and_compact_schemas_sha256",
                "validated_metadata_sha256", "full_rejects_extra", "focus"):
        assert now[key] == old[key]
    assert now["changed_schemas"] == [] and now["changed_descriptions"] == ["find_recipe", "run_recipe"]
    assert now["differences"]["compact_summaries"] == ["run_recipe"]
    assert now["differences"]["compact_method_resolutions"] == 0
    descriptions = now["differences"]["description_sha256"]
    prior_descriptions = old["differences"]["description_sha256"]
    assert {k for k in descriptions if descriptions[k] != prior_descriptions.get(k)} == {"find_recipe", "run_recipe"}


def test_contact_recipe_and_field_discovery_update_only_three_descriptions():
    record, previous = _review_refresh(
        CONTACT_FIELD, MESH, "260a32efa03bb8ef6e3b5e7ac609c30ab70b60637e24347f574979b0149f3d94"
    )
    assert record["actual_git_revision"] == "9d77ff8f0070e80a7162c399969cc46dbb07ad93"
    assert record["complete_source_files"] == 1276 and record["verified_archive_blobs"] == 3262
    history = record["previous_evidence"]
    assert history["changed_bound_sources"] == [
        "src/ls_prepost_mcp/automation/recipes.py", "src/ls_prepost_mcp/automation/sweeps.py",
        "src/ls_prepost_mcp/field_metrics_tools.py", "src/ls_prepost_mcp/history_tools.py",
    ]
    assert history["added_bindings"] == ["src/ls_prepost_mcp/automation/contact_recipes.py"]
    assert history["wire_identical"] is False
    now, prior = record["catalog"], previous["catalog"]
    assert now["relative_to"] == previous["actual_git_revision"]
    assert now["prior_raw_sha256"] == prior["raw_sha256"]
    assert all(now["raw_sha256"][key] != prior["raw_sha256"][key] for key in ("default", "full", "compact"))
    changed = ["extract_field", "find_recipe", "run_recipe"]
    assert not now["changed_schemas"] and now["changed_descriptions"] == changed
    assert now["differences"]["compact_summaries"] == ["run_recipe"]
    desc, earlier = (r["differences"]["description_sha256"] for r in (now, prior))
    assert desc.keys() == earlier.keys()
    assert sorted(k for k in desc if desc[k] != earlier[k]) == changed
    assert {k for k in prior if prior[k] != now[k]} == {
        "raw_sha256", "relative_to", "prior_raw_sha256", "differences", "changed_descriptions",
    }


def test_model_id_refresh_has_unchanged_wire_bytes_and_preserves_the_contact_capture():
    record, previous = _review_refresh(
        PID, CONTACT_FIELD, "20b60c3f9d984c31da3644585ba800c48d4e798526ad122b8be6b9e595ad3596"
    )
    assert record["actual_git_revision"] == "2b639fafde8049342b796d389fd52a68b3f0bb22"
    assert record["complete_source_files"] == 1277 and record["verified_archive_blobs"] == 3263
    history = record["previous_evidence"]
    assert history["changed_bound_sources"] == ["src/ls_prepost_mcp/model_target_tools.py"]
    assert history["added_bindings"] == [] and history["wire_identical"] is True
    now, prior = record["catalog"], previous["catalog"]
    assert now == dict(
        prior, relative_to=previous["actual_git_revision"], prior_raw_sha256=prior["raw_sha256"],
        changed_descriptions=[], differences=dict(prior["differences"], compact_summaries=[]),
    )


def test_quality_coverage_update_retains_the_pid_capture_and_wire_bytes():
    record, previous = _review_refresh(
        QUALITY, PID, "cfd10fda5d2b5cefaa48c19c01cd0e63cf24f128830947c9f9b6de6e1adade48"
    )
    assert record["actual_git_revision"] == "a443cb2110d84ec6e51b8ea3cbd551f17d9368cd"
    assert record["complete_source_files"] == 1282 and record["verified_archive_blobs"] == 3297
    history = record["previous_evidence"]
    assert history["changed_bound_sources"] == ["src/ls_prepost_mcp/model_target_tools.py"]
    assert history["added_bindings"] == [] and history["wire_identical"] is True
    assert record["catalog"] == dict(previous["catalog"], relative_to=previous["actual_git_revision"])


def test_contact_switches_update_keeps_stable_tool_signatures_and_previous_discovery():
    record, previous = _review_refresh(
        EROSION, QUALITY, "219f574da81a02d898365e0ee06747d342fe32849cdbcd305e78bd4639f2ee99"
    )
    assert record["schema_version"] == 14
    assert record["actual_git_revision"] == "30f363f00baa08c38dd398f96190c5188e34c8d3"
    assert record["complete_source_files"] == 1287 and record["verified_archive_blobs"] == 3302
    history = record["previous_evidence"]
    assert history["changed_bound_sources"] == ["src/ls_prepost_mcp/automation/contact_recipes.py"]
    assert history["added_bindings"] == [] and history["wire_identical"] is True
    assert record["catalog"] == dict(previous["catalog"], relative_to=previous["actual_git_revision"])


def test_contact_guidance_changes_five_summaries_and_preserves_the_parameter_tables():
    record, previous = _review_refresh(
        GUIDANCE, EROSION, "56844d5ba323dd9b2f6dc00195cad56a6bccf37c859abaf17f275c3077c70080"
    )
    assert record["schema_version"] == 15
    assert record["actual_git_revision"] == "426616d8770b2c9db0ccd2f9e13104891230b436"
    assert record["complete_source_files"] == 1295 and record["verified_archive_blobs"] == 3310
    history = record["previous_evidence"]
    assert history["changed_bound_sources"] == [
        "src/ls_prepost_mcp/automation/recipes.py",
        "src/ls_prepost_mcp/model_target_tools.py",
        "src/ls_prepost_mcp/server.py",
    ]
    assert history["added_bindings"] == ["src/ls_prepost_mcp/pre_tools.py"]
    assert history["wire_identical"] is False
    now, old = record["catalog"], previous["catalog"]
    assert now["relative_to"] == previous["actual_git_revision"]
    assert now["prior_raw_sha256"] == old["raw_sha256"]
    assert all(now["raw_sha256"][name] != old["raw_sha256"][name] for name in ("default", "full", "compact"))
    assert {key for key in now if now[key] != old[key]} == {
        "relative_to", "raw_sha256", "changed_descriptions", "differences",
    }
    assert now["changed_descriptions"] == [
        "check_model", "create_entities", "find_recipe", "mesh_ops", "validate_model_references",
    ]
    delta, before = now["differences"], old["differences"]
    assert delta["compact_summaries"] == now["changed_descriptions"]
    assert delta["compact_method_resolutions"] == 10
    assert {key for key in delta if delta[key] != before[key]} == {
        "compact_summaries", "compact_method_resolutions", "description_sha256",
    }
    descriptions = delta["description_sha256"]
    assert set(descriptions) == set(before["description_sha256"]) | {"validate_model_references"}
    assert sorted(key for key in descriptions if descriptions[key] != before["description_sha256"].get(key)) == (
        now["changed_descriptions"]
    )


def test_field_and_recording_descriptions_change_without_altering_any_arguments():
    record, previous = _review_refresh(
        FIELD_RECORDING, GUIDANCE, "bcce63e98b19e921b0fbd200c7d4d4f51d51115ecdd592e941f7d07a9e02b090"
    )
    assert record["schema_version"] == 16
    assert record["actual_git_revision"] == "bbd99685d45173795822b1aff599f5c12858c045"
    assert record["complete_source_files"] == 1322 and record["verified_archive_blobs"] == 3526
    assert record["source_snapshot_sha256"] == "aa815b9b3e6ef36ed2d0fc44779fd6686488d71b2b8cace1011f255a2a97de48"
    history = record["previous_evidence"]
    assert history["changed_bound_sources"] == [
        "src/ls_prepost_mcp/field_metrics_tools.py",
        "src/ls_prepost_mcp/model_recipes.py",
        "src/ls_prepost_mcp/post_tools.py",
        "src/ls_prepost_mcp/result_selector.py",
    ]
    assert history["added_bindings"] == ["src/ls_prepost_mcp/automation/recorded_recipes.py"]
    assert history["wire_identical"] is False
    now, old = record["catalog"], previous["catalog"]
    assert now["relative_to"] == previous["actual_git_revision"] and now["prior_raw_sha256"] == old["raw_sha256"]
    assert all(now["raw_sha256"][name] != old["raw_sha256"][name] for name in ("default", "full", "compact"))
    assert {k for k in now if now[k] != old[k]} == {
        "relative_to", "prior_raw_sha256", "raw_sha256", "changed_descriptions", "differences",
    }
    assert now["changed_descriptions"] == ["extract_field", "record_to_recipe"]
    delta, prior = now["differences"], old["differences"]
    assert delta["compact_method_resolutions"] == 4 and delta["compact_summaries"] == []
    assert {key for key in delta if delta[key] != prior[key]} == {
        "compact_summaries", "compact_method_resolutions", "description_sha256",
    }
    current, before = delta["description_sha256"], prior["description_sha256"]
    assert set(current) == set(before) | {"record_to_recipe"}
    assert sorted(k for k in current if current[k] != before.get(k)) == now["changed_descriptions"]


def test_command_help_only_adds_opt_in_private_search_in_all_three_profiles():
    record, previous = _review_refresh(
        COMMAND_HELP, FIELD_RECORDING, "8080c4d5276d14c4349d197b45d813bdea303d175c5e154f1ba19f917d507533"
    )
    assert record["schema_version"] == 17
    assert record["actual_git_revision"] == "ee5d35c810e1eec60c47a9795940f082dfe33741"
    assert record["complete_source_files"] == 1333 and record["verified_archive_blobs"] == 3572
    assert record["source_snapshot_sha256"] == "ed28089a392dc5788946f3130206c792a36ac8d4b289a4563983f5d060fa86e1"
    history = record["previous_evidence"]
    assert history["changed_bound_sources"] == ["src/ls_prepost_mcp/script_tools.py"]
    assert history["added_bindings"] == ["src/ls_prepost_mcp/knowledge.py"]
    assert history["wire_identical"] is False
    now, old = record["catalog"], previous["catalog"]
    assert now["relative_to"] == previous["actual_git_revision"] and now["prior_raw_sha256"] == old["raw_sha256"]
    assert all(now["raw_sha256"][name] != old["raw_sha256"][name] for name in ("default", "full", "compact"))
    assert {k for k in now if now[k] != old[k]} == {
        "relative_to", "prior_raw_sha256", "raw_sha256", "changed_descriptions", "changed_schemas", "differences",
        "verified_full_and_compact_schemas_sha256", "focus", "all_parameter_tables_sha256",
    }
    assert now["changed_schemas"] == ["command_help"] and not now["changed_descriptions"]
    delta, prior = now["differences"], old["differences"]
    assert {key for key in delta if delta[key] != prior[key]} == {"additional_options", "compact_method_resolutions"}
    assert delta["compact_method_resolutions"] == 2 and delta["compact_summaries"] == []
    assert delta["additional_options"] == dict(prior["additional_options"], command_help={
        "include_private": {"type": "boolean", "title": "Include Private", "default": False},
    })
    assert {k for k in now["focus"] if now["focus"][k] != old["focus"][k]} == {"command_help"}
    tool = now["focus"]["command_help"]
    assert tool["parameters"] == ["command", "include_private", "limit"]
    assert tool["required"] == old["focus"]["command_help"]["required"] == ["command"]
    assert tool["full_additional_properties"] is False


def test_script_session_route_keeps_direct_client_metadata_and_schemas_byte_identical():
    record, previous = _review_refresh(
        SCRIPT_SESSION, COMMAND_HELP, "aea2cfde3c8dced0c5408a693fe54bb7230afbaaf1a07ff0a77a15ea8feb253b"
    )
    assert record["schema_version"] == 18
    assert record["actual_git_revision"] == "b4574709761d16d133ba3e86a6c622023f97fef5"
    assert record["complete_source_files"] == 1349 and record["verified_archive_blobs"] == 3732
    assert record["source_snapshot_sha256"] == "bb9d725108414d83cd733c236b443380390426ddadc17d2e7907bbae0ee21496"
    history = record["previous_evidence"]
    assert history["wire_identical"] is True and not history["added_bindings"]
    assert history["changed_bound_sources"] == [
        "src/ls_prepost_mcp/automation/sweeps.py",
        "src/ls_prepost_mcp/compact_server.py",
        "src/ls_prepost_mcp/data/operations.json",
        "src/ls_prepost_mcp/operation_registry.py",
    ]
    old = previous["catalog"]
    assert record["catalog"] == dict(
        old, relative_to=previous["actual_git_revision"], prior_raw_sha256=old["raw_sha256"], changed_schemas=[],
        differences=dict(old["differences"], compact_method_resolutions=0),
    )


def test_legacy_validation_preserves_the_entire_discovery_catalog():
    result, previous = _review_refresh(
        LEGACY, SAVE_CONTRACT, "89861d7e27f289ad87a91b843d9daff7c4bf67b52ecfec19d6fa823d338785c8"
    )
    assert result["schema_version"] == 20
    assert result["actual_git_revision"] == "a6dde2a55e0040b92b77af25596cbc47468134ff"
    assert result["complete_source_files"] == 1381 and result["verified_archive_blobs"] == 3946
    assert result["source_snapshot_sha256"] == "29726996091591bd0f262cab244e1126d9ae3facea7c022f40c761a635c75734"
    history = result["previous_evidence"]
    assert history["wire_identical"] and not history["added_bindings"]
    assert history["changed_bound_sources"] == ["src/ls_prepost_mcp/automation/recipes.py"]
    old = previous["catalog"]
    assert result["catalog"] == dict(
        old, relative_to=previous["actual_git_revision"], prior_raw_sha256=old["raw_sha256"],
        changed_schemas=[], changed_descriptions=[], differences=dict(old["differences"], compact_method_resolutions=0),
    )


def test_strict_history_fields_leave_discovery_identical_across_the_three_profiles():
    result, previous = _review_refresh(
        HISTORY_COLUMNS, LEGACY, "122bef0e684f215c62bfed23047181954235847caac4195564ed8b5588c81eef"
    )
    assert result["schema_version"] == 21
    assert result["actual_git_revision"] == "76d4aff0815fcca9292c0b0eeda88cc1c5389560"
    assert result["complete_source_files"] == 1416 and result["verified_archive_blobs"] == 4098
    assert result["source_snapshot_sha256"] == "61597f3e923a58ab6efbd2334ed4ba0672b389fb6824a7b3b53e0bdc37405ef4"
    history = result["previous_evidence"]
    assert history["wire_identical"] and not history["added_bindings"]
    assert history["changed_bound_sources"] == ["src/ls_prepost_mcp/history_tools.py"]
    assert len(result["product_source_identity"]) == 22
    assert result["catalog"] == dict(previous["catalog"], relative_to=previous["actual_git_revision"])


def test_recording_node_slots_and_sweep_source_checks_preserve_all_three_catalogs():
    result, previous = _review_refresh(
        RECORDER_SWEEP, HISTORY_COLUMNS, "6e00b50a14341e877708d0508d6cd779377858cd1897ee3e3644aec10b102d17"
    )
    assert result["schema_version"] == 22
    assert result["actual_git_revision"] == "6532411de3e17d30b90b076a23459323bff0e3fe"
    assert result["git_tree"] == "19a87413c51835f44cfe535880047ee735ebde49"
    assert result["complete_source_files"] == 1433 and result["verified_archive_blobs"] == 4152
    assert result["source_snapshot_sha256"] == "1393d1750c35617d66e92f61ae9dafca262246d905a074e42438c7035c5f693f"
    history = result["previous_evidence"]
    assert history["wire_identical"] and not history["added_bindings"]
    assert history["changed_bound_sources"] == [
        "src/ls_prepost_mcp/automation/recorded_recipes.py",
        "src/ls_prepost_mcp/automation/sweeps.py",
    ]
    assert len(result["product_source_identity"]) == 22
    assert result["catalog"] == dict(previous["catalog"], relative_to=previous["actual_git_revision"])


def test_complete_part_view_changes_only_the_set_view_description_in_all_profiles():
    result, previous = _review_refresh(
        PART_VIEW, RECORDER_SWEEP, "bb508f478dc104a6cfbada560043db9483036ac158bd793af7312b7817adf1a5"
    )
    assert result["schema_version"] == 23
    assert result["actual_git_revision"] == "c1ae39fcc59439969260116627242b035634da0f"
    assert result["git_tree"] == "9760cae57b9fe4c9a633e49b7cdf0643338f8c88"
    assert result["complete_source_files"] == 1451 and result["verified_archive_blobs"] == 4249
    assert result["source_snapshot_sha256"] == "dbb3388d708f0d2308b6c979446442df89b390a039677d52ebe7a3e5ac4b8f56"
    history = result["previous_evidence"]
    assert not history["wire_identical"] and not history["added_bindings"]
    assert history["changed_bound_sources"] == ["src/ls_prepost_mcp/view_tools.py"]
    assert len(result["product_source_identity"]) == 22
    before, after = previous["catalog"], result["catalog"]
    old = before["differences"]["description_sha256"]
    assert old["set_view"] == "1306bdfe9a3e9498088940bb3744b56e7ba739e1ba3087fc43479defd575dc56"
    updated = dict(old, set_view="8d33c9b2ac5f7166bc3add60e9aa67967b7538c320c64f1e6af879430ae79e9d")
    assert after["raw_sha256"].keys() == before["raw_sha256"].keys() == {"default", "full", "compact"}
    assert all(before["raw_sha256"][k] != after["raw_sha256"][k] for k in after["raw_sha256"])
    assert after == dict(
        before, relative_to=previous["actual_git_revision"], changed_descriptions=["set_view"],
        prior_raw_sha256=before["raw_sha256"], raw_sha256=after["raw_sha256"],
        differences=dict(before["differences"], description_sha256=updated, compact_method_resolutions=2),
    )


def test_spcforc_native_routes_change_only_the_database_description_in_all_profiles():
    result, previous = _review_refresh(
        SPCFORC_HELP, PART_VIEW, "0ed6a3560c6d2b0fb356ac867b13518c27cd5c33cfd034697eade3771b69147b"
    )
    assert result["schema_version"] == 24
    assert result["actual_git_revision"] == "7fd277db18e96c12f0dc126fcb75edd2b3420b36"
    assert result["git_tree"] == "4286ef76b282e1cc84ca25bc4774b75ee8ab4120"
    assert result["complete_source_files"] == 1459 and result["verified_archive_blobs"] == 4271
    assert result["source_snapshot_sha256"] == "be8531ddaadf3848329302e54a9d13321ccef4f9097d6e57372187a9532b24cc"
    history = result["previous_evidence"]
    assert not history["wire_identical"] and not history["added_bindings"]
    assert history["changed_bound_sources"] == ["src/ls_prepost_mcp/results_target_tools.py"]
    assert len(result["product_source_identity"]) == 22
    before, after = previous["catalog"], result["catalog"]
    old = before["differences"]["description_sha256"]
    assert "extract_database" not in old
    updated = dict(old, extract_database="2910fe68320f197d9e55bdf314f339c9163b701b525f2dfa50079a29642f5629")
    assert after["raw_sha256"].keys() == before["raw_sha256"].keys() == {"default", "full", "compact"}
    assert all(before["raw_sha256"][k] != after["raw_sha256"][k] for k in after["raw_sha256"])
    assert after == dict(
        before, relative_to=previous["actual_git_revision"], changed_descriptions=["extract_database"],
        prior_raw_sha256=before["raw_sha256"], raw_sha256=after["raw_sha256"],
        differences=dict(before["differences"], description_sha256=updated, compact_method_resolutions=2),
    )


def test_projection_help_changes_only_set_view_text_and_compact_summary():
    result, previous = _review_refresh(
        FRAME_HELP, SPCFORC_HELP, "e5ed9ee5d7bcdd3b7f507d6746a0bef317756a8fe1b419ca5ae8ec6988009daf"
    )
    assert result["schema_version"] == 25
    assert result["actual_git_revision"] == "e27b1d38051d41fc1ae0d2d1896f9dd2491e9eb5"
    assert result["git_tree"] == "917197fe92b0553f681fef20d0cb570258dbf09b"
    assert result["complete_source_files"] == 1466 and result["verified_archive_blobs"] == 4304
    assert result["source_snapshot_sha256"] == "0d379fa70020f64e1d58d2def179a700df27c1dd0bca2f205b3e91b586b49234"
    history = result["previous_evidence"]
    assert not history["wire_identical"] and not history["added_bindings"]
    assert history["changed_bound_sources"] == ["src/ls_prepost_mcp/view_tools.py"]
    assert len(result["product_source_identity"]) == 22
    before, after = previous["catalog"], result["catalog"]
    old = before["differences"]["description_sha256"]
    assert old["set_view"] == "8d33c9b2ac5f7166bc3add60e9aa67967b7538c320c64f1e6af879430ae79e9d"
    updated = dict(old, set_view="1b0d9832079252f6b5663a0c334ed7ad34d6e8b191db289fcaa7429f5018fed9")
    assert after["raw_sha256"].keys() == before["raw_sha256"].keys() == {"default", "full", "compact"}
    assert all(before["raw_sha256"][k] != after["raw_sha256"][k] for k in after["raw_sha256"])
    assert after == dict(
        before, relative_to=previous["actual_git_revision"], changed_descriptions=["set_view"],
        prior_raw_sha256=before["raw_sha256"], raw_sha256=after["raw_sha256"],
        differences=dict(before["differences"], description_sha256=updated, compact_method_resolutions=2,
                         compact_summaries=["set_view"]),
    )


def test_empty_perspective_guard_preserves_every_discovery_response():
    result, previous = _review_refresh(
        BLANK_VIEW, FRAME_HELP, "1d4b23cf62e68a272c98a5b3b851d7454f06b37b9b8238d6b5e183dbeb92c2ee"
    )
    assert result["schema_version"] == 26
    assert result["actual_git_revision"] == "c8bf3998b8ae968bae8eeb64727ed2dea5487edd"
    assert result["git_tree"] == "f066fa704280288667522be1322aa97fb292b895"
    assert result["complete_source_files"] == 1467 and result["verified_archive_blobs"] == 4309
    assert result["source_snapshot_sha256"] == "1e31f71b6da8722b8af26d77302b6feed91aa3bd8bf7b7dd665cdd714db6ab9e"
    history = result["previous_evidence"]
    assert history["wire_identical"] is True and not history["added_bindings"]
    assert history["changed_bound_sources"] == ["src/ls_prepost_mcp/view_tools.py"]
    assert len(result["product_source_identity"]) == 22
    before, after = previous["catalog"], result["catalog"]
    assert after["raw_sha256"].keys() == {"default", "full", "compact"}
    assert after == dict(
        before, relative_to=previous["actual_git_revision"], changed_descriptions=[],
        prior_raw_sha256=before["raw_sha256"],
        differences=dict(before["differences"], compact_method_resolutions=0, compact_summaries=[]),
    )


def test_rcforc_native_routes_change_only_the_database_description_in_all_profiles():
    result, previous = _review_refresh(
        RCFORC_HELP, BLANK_VIEW, "42036ee98884f109e531cb649103e4583a06f1b32ae6c1bc46fe6f9f615b98f0"
    )
    assert result["schema_version"] == 27
    assert result["actual_git_revision"] == "3c0f23f734e02362c47e6c15b6b65d5889f37034"
    assert result["git_tree"] == "7aac5d1fedb3d7fefd055aa31457ef2cd85eccf2"
    assert result["complete_source_files"] == 1472 and result["verified_archive_blobs"] == 4325
    assert result["source_snapshot_sha256"] == "51f316c432172443a5c86374cae6f79b4a8907047ebea280612dd954d1d229ee"
    history = result["previous_evidence"]
    assert not history["wire_identical"] and not history["added_bindings"]
    assert history["changed_bound_sources"] == ["src/ls_prepost_mcp/results_target_tools.py"]
    assert len(result["product_source_identity"]) == 22
    before, after = previous["catalog"], result["catalog"]
    old = before["differences"]["description_sha256"]
    assert old["extract_database"] == "2910fe68320f197d9e55bdf314f339c9163b701b525f2dfa50079a29642f5629"
    updated = dict(old, extract_database="adb55021e2485f37e00657460273842925d7f834c3a8e3c888896532cc1facb5")
    assert after["raw_sha256"].keys() == before["raw_sha256"].keys() == {"default", "full", "compact"}
    assert all(before["raw_sha256"][k] != after["raw_sha256"][k] for k in after["raw_sha256"])
    assert after == dict(
        before, relative_to=previous["actual_git_revision"], changed_descriptions=["extract_database"],
        prior_raw_sha256=before["raw_sha256"], raw_sha256=after["raw_sha256"],
        differences=dict(before["differences"], description_sha256=updated, compact_method_resolutions=2),
    )


def test_elout_native_routes_change_only_the_database_description_in_all_profiles():
    result, previous = _review_refresh(
        ELOUT_HELP, RCFORC_HELP, "23812d4e0917c36abf7db935672e876910449c785ab016281122e0a5240d2040"
    )
    assert result["schema_version"] == 28
    assert result["actual_git_revision"] == "00c2391e4b2ce3ef3d72e3106aa9ded392ade36f"
    assert result["git_tree"] == "76cb1c14258e7721e52a2b685f21e9e4ac0384b9"
    assert result["complete_source_files"] == 1477 and result["verified_archive_blobs"] == 4339
    assert result["source_snapshot_sha256"] == "3a6275efe72f2cb80d7b6f09b17504497ffff42263ef203148dc7d1c2c585df1"
    history = result["previous_evidence"]
    assert not history["wire_identical"] and not history["added_bindings"]
    assert history["changed_bound_sources"] == ["src/ls_prepost_mcp/results_target_tools.py"]
    assert len(result["product_source_identity"]) == 22
    before, after = previous["catalog"], result["catalog"]
    old = before["differences"]["description_sha256"]
    assert old["extract_database"] == "adb55021e2485f37e00657460273842925d7f834c3a8e3c888896532cc1facb5"
    updated = dict(old, extract_database="4da1fffcd9a4b9edf3796191621f4a54e6be7e3b05c7b72be7d3fb68dc5818e7")
    assert after["raw_sha256"].keys() == before["raw_sha256"].keys() == {"default", "full", "compact"}
    assert all(before["raw_sha256"][k] != after["raw_sha256"][k] for k in after["raw_sha256"])
    assert after == dict(
        before, relative_to=previous["actual_git_revision"], changed_descriptions=["extract_database"],
        prior_raw_sha256=before["raw_sha256"], raw_sha256=after["raw_sha256"],
        differences=dict(before["differences"], description_sha256=updated, compact_method_resolutions=2),
    )


def test_rbdout_native_routes_change_only_the_database_description_in_all_profiles():
    result, previous = _review_refresh(
        RBDOUT_HELP, ELOUT_HELP, "49daba45a442e7cf0d0cabbf46d36e7b09a72522dcfdf4caf9217aa404bf59fe"
    )
    assert result["schema_version"] == 29
    assert result["actual_git_revision"] == "0921b3a6335e1921d3d1ad03c870603c2a3d8a10"
    assert result["git_tree"] == "5684670199ae2e341219bf2c8487a5c6b11ead5a"
    assert result["complete_source_files"] == 1492 and result["verified_archive_blobs"] == 4395
    assert result["source_snapshot_sha256"] == "673c358f5bab536d77d9bc98e55e755ca965cb5bebff408233aeaa47d2c00547"
    history = result["previous_evidence"]
    assert not history["wire_identical"] and not history["added_bindings"]
    assert history["changed_bound_sources"] == ["src/ls_prepost_mcp/results_target_tools.py"]
    assert len(result["product_source_identity"]) == 22
    before, after = previous["catalog"], result["catalog"]
    old = before["differences"]["description_sha256"]
    assert old["extract_database"] == "4da1fffcd9a4b9edf3796191621f4a54e6be7e3b05c7b72be7d3fb68dc5818e7"
    updated = dict(old, extract_database="dd872f967920b6facb53c75c35761df9b118a581ccd47278ad1c807b057a3674")
    assert after["raw_sha256"].keys() == before["raw_sha256"].keys() == {"default", "full", "compact"}
    assert all(before["raw_sha256"][k] != after["raw_sha256"][k] for k in after["raw_sha256"])
    assert after == dict(
        before, relative_to=previous["actual_git_revision"], changed_descriptions=["extract_database"],
        prior_raw_sha256=before["raw_sha256"], raw_sha256=after["raw_sha256"],
        differences=dict(before["differences"], description_sha256=updated, compact_method_resolutions=2),
    )
    assert result["comparison_capture"] == dict(
        actual_git_revision="9e8f162e3f2ff48338015cde91cf2e191a518966",
        git_tree="169b89297b60b8b4b39bd617793328114528f31f",
        source_snapshot_sha256="5ca6b90fbbedac91621beb7ab5f05dc3d7b1b44883fc6e3e2263a44760c899fd",
        complete_source_files=1488, verified_archive_blobs=4377, source_checkpoints=3,
        source_kind="git archive", raw_sha256=before["raw_sha256"],
    )


def test_rbdout_control_capture_keeps_all_previous_discovery_sources():
    if subprocess.check_output(["git", "rev-parse", "--is-shallow-repository"], cwd=ROOT, text=True).strip() == "true":
        pytest.skip("Historical evidence requires full Git objects")
    control = json.loads(RBDOUT_HELP.read_bytes())["comparison_capture"]
    saved = json.loads(ELOUT_HELP.read_bytes())
    revision = control["actual_git_revision"]
    tree = subprocess.check_output(["git", "rev-parse", revision + "^{tree}"], cwd=ROOT, text=True)
    assert tree.strip() == control["git_tree"]
    raw = subprocess.check_output(["git", "ls-tree", "-rz", revision], cwd=ROOT)
    files = {row.split(b"\t", 1)[1].decode(): row.split()[2].decode() for row in raw.split(b"\0") if row}
    assert len(files) == control["verified_archive_blobs"]
    for item in saved["product_source_identity"] + saved["test_source_identity"]:
        assert files[item["path"]] == item["git_blob_id"]


def test_rbdout_414_native_routes_change_only_the_database_description_in_all_profiles():
    result, previous = _review_refresh(
        CURRENT, RBDOUT_HELP, "35dc513ef5914d2f98d574768286d4c4978ee8736e69589e4953c3a806a56318"
    )
    assert result["schema_version"] == 30
    assert result["actual_git_revision"] == "d694781810934979c9b577628a641c2eea14635c"
    assert result["git_tree"] == "46f05716af35b79d6dcf01458351269b31a83cd0"
    assert result["complete_source_files"] == 1496 and result["verified_archive_blobs"] == 4418
    assert result["source_snapshot_sha256"] == "828442cd191640049863302379cafbc2a8b9e551460b322849bf9113683279c4"
    history = result["previous_evidence"]
    assert not history["wire_identical"] and not history["added_bindings"]
    assert history["changed_bound_sources"] == ["src/ls_prepost_mcp/results_target_tools.py"]
    assert len(result["product_source_identity"]) == 22
    before, after = previous["catalog"], result["catalog"]
    old = before["differences"]["description_sha256"]
    assert old["extract_database"] == "dd872f967920b6facb53c75c35761df9b118a581ccd47278ad1c807b057a3674"
    updated = dict(old, extract_database="0c178c8411dcaaabef7820f080a9f72dd2ece4d5160ce8078fb074a49c979d69")
    assert after["raw_sha256"].keys() == before["raw_sha256"].keys() == {"default", "full", "compact"}
    assert all(before["raw_sha256"][k] != after["raw_sha256"][k] for k in after["raw_sha256"])
    assert after == dict(
        before, relative_to=previous["actual_git_revision"], changed_descriptions=["extract_database"],
        prior_raw_sha256=before["raw_sha256"], raw_sha256=after["raw_sha256"],
        differences=dict(before["differences"], description_sha256=updated, compact_method_resolutions=2),
    )
