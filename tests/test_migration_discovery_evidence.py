"""Client metadata evidence binds code/data and preserves actual prior host contexts."""
import hashlib
import json
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/decisions/evidence/i08-client-migration/evidence.json"
CURRENT = ROOT / "docs/decisions/evidence/i08-render-fringe/evidence.json"
PRODUCTS = {
    "src/ls_prepost_mcp/operation_registry.py", "src/ls_prepost_mcp/data/operations.json",
    "src/ls_prepost_mcp/server.py", "src/ls_prepost_mcp/compact_server.py",
}


def read():
    return json.loads(EVIDENCE.read_text(encoding="utf8"))


def test_migration_evidence_has_current_code_and_registry_data_identities():
    data = json.loads(CURRENT.read_bytes())
    assert PRODUCTS <= {item["path"] for item in data["product_source_identity"]}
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
    source = CURRENT.read_bytes().replace(b"\r\n", b"\n")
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
        if group == "test_source_identity":
            continue  # Test blobs are bound to their actual captured revision above.
        for row in data[group]:
            raw = (ROOT / row["path"]).read_bytes().replace(b"\r\n", b"\n")
            assert hashlib.sha256(raw).hexdigest() == row["sha256_lf"]
    catalog = data["catalog"]
    assert catalog["full_default"] == catalog["full_explicit"] == catalog["registered"] == 164
    assert (catalog["compatibility_names"], catalog["canonical"]) == (142, 22)
    assert (catalog["compact_entrypoints"], catalog["compact_pages"], catalog["compact_descriptions"]) == (3, 4, 328)
    assert catalog["profiles_changed"] is False and catalog["compatibility_period"] == "v0.6"
    assert catalog["registration_implies_equivalent_call"] is False
    assert catalog["registration_implies_native_support"] is False
    assert catalog["aliases_with_newly_registered_target"] == ["render_gui_field", "render_snapshot"]
    operations = json.loads((ROOT / "src/ls_prepost_mcp/data/operations.json").read_bytes())["operations"]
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
    data = json.loads(CURRENT.read_bytes())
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
    after = json.loads((ROOT / name).read_bytes())
    revision = data["actual_git_revision"]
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
