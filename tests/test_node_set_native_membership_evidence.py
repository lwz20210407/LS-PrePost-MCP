"""P04 finite native claims bind the actual producer, inputs and consumer blobs."""
import ast
import copy
import hashlib
import json
import re
import subprocess
from pathlib import Path

import pytest

from tools.contact_geometry_evidence import INDEX, read_evidence
from tools.verify_node_set_user_ids import PRODUCT_PATHS

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/decisions/evidence/p04-typed-writes-refresh/evidence.json"
BINARY = "ce76fdf75a2f14c0a3e94964809ddd178934d04381f7f31e1e1eb05592bd5414"
REQUIRED_PRODUCTS = set(PRODUCT_PATHS)


def evidence(*, current=False):
    return read_evidence("P04", historical=not current)


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, timeout=20)


def _configuration_scope(data):
    if data.get("configuration_source_kind") != "immutable_private_snapshot":
        monitor = data["cross_profile_configuration_monitor"]
        assert monitor["native_lease_released"] and monitor["no_native_processes_remain"]
        assert monitor["both_config_bytes_unchanged"]
        assert monitor["other_version_native_executed"] is False
        assert monitor["generalized_global_write_protection_proven"] is False
        assert {item["version"] for item in monitor["profiles"]} == {"4.13", "4.10"}
        for profile in monitor["profiles"]:
            assert profile["source_config_sha_size_mtime_unchanged"] is True
            assert {k: profile["before"][k] for k in ("sha256", "size", "mtime_ns")} == {
                k: profile["after"][k] for k in ("sha256", "size", "mtime_ns")}
        return
    guard = data["configuration_input_guards"]
    assert guard["source_kind"] == "immutable_private_snapshot" and guard["selected_version"] == "4.13"
    assert guard["source_and_public_tree_unchanged"] and guard["executable_fingerprints_unchanged"]
    assert guard["no_native_processes_after_step"]
    assert set(guard["inputs"]) == {"4.13", "4.10"}
    for version, item in guard["inputs"].items():
        assert item["source_kind"] == "immutable_private_snapshot" and item["version"] == version
        assert item["readonly_origin"] and item["full_before_after_bytes_identity_verified"]
        assert set(item["before"]) == set(item["after"]) == {"sha256", "bytes", "mtime_ns", "device", "inode"}
        assert item["before"] == item["after"]
    process_input = data["native_run"]["process"]["configuration_input"]
    assert process_input["source_kind"] == "immutable_private_snapshot" and process_input["version"] == "4.13"
    assert process_input["input_id"] == guard["selected_input_id"] == guard["inputs"]["4.13"]["input_id"]
    assert process_input["manifest_source_matches_selected_snapshot"] and process_input["source_modified"] is False
    assert process_input["source_sha256"] == guard["inputs"]["4.13"]["before"]["sha256"]
    observation = data["cross_profile_configuration_monitor"]
    assert observation["source_kind"] == "passive_environment_observation"
    assert observation["required_input"] is False and observation["isolation_proven"] is False


def _source_binding(data, *, current):
    assert data["task_status"] == "partial" and data["validity"] == "current_for_recorded_product_blobs"
    assert data["working_tree_dirty"] is False
    assert data["git_diff_sha256"] == hashlib.sha256(b"").hexdigest()
    products = data["product_source_identity"]
    if current:
        assert len(products) == len(REQUIRED_PRODUCTS) == 13
        assert {item["path"] for item in products} == REQUIRED_PRODUCTS
        assert all(re.fullmatch(r"[0-9a-f]{64}", item["captured_file_sha256"]) for item in products)
    assert data["producer_source_identity"]["path"] == "tools/verify_node_set_user_ids.py"
    assert data["test_source_identity"]["path"] == "tests/test_node_set_native_identity.py"
    if git("rev-parse", "--is-shallow-repository").strip() == b"true":
        pytest.skip("Source-bound historical proof requires complete Git history")
    for item in [*products, data["producer_source_identity"], data["test_source_identity"]]:
        actual = git("rev-parse", data["actual_git_revision"] + ":" + item["path"]).decode().strip()
        assert actual == item["git_blob_id"], "Recorded membership source identity changed: " + item["path"]
        if current:
            assert actual == git("rev-parse", "HEAD:" + item["path"]).decode().strip(), "Native membership evidence is stale: " + item["path"]
            assert actual == git("hash-object", "--", item["path"]).decode().strip(), "Uncommitted source drift: " + item["path"]
        if "repository_lf_sha256" in item:
            source = git("show", data["actual_git_revision"] + ":" + item["path"])
            assert hashlib.sha256(source.replace(b"\r\n", b"\n")).hexdigest() == item["repository_lf_sha256"]
    producer = git("show", data["actual_git_revision"] + ":" + data["producer_source_identity"]["path"]).decode("utf8")
    constants = {}
    for node in ast.parse(producer).body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id in ("PROGRAM", "SOURCE", "PRODUCT_PATHS") for t in node.targets):
            constants[node.targets[0].id] = ast.literal_eval(node.value)
    assert {item["path"] for item in products} == set(constants["PRODUCT_PATHS"])
    assert len(constants["PRODUCT_PATHS"]) == (13 if current else 10)
    assert hashlib.sha256(constants["PROGRAM"].encode()).hexdigest() == data["native_run"]["script_sha256"]
    assert hashlib.sha256(constants["SOURCE"].encode("ascii")).hexdigest() == data["fixture"]["source_sha256"]
    from tools.contact_geometry_evidence import evidence_path

    report = evidence_path("P04", historical=not current).with_name(data["report"]).read_text(encoding="utf8")
    assert hashlib.sha256(report.encode()).hexdigest() == data["report_sha256_lf"]


def test_current_membership_evidence_binds_consumer_producer_and_test_sources():
    data = evidence(current=True)
    _source_binding(data, current=True)
    _finite_membership(data)


def test_membership_refresh_seals_the_selected_and_previous_captures_separately():
    context = json.loads(INDEX.read_text(encoding="utf8"))
    previous = context["previous_current_before_include_transform_native"]["P04"]
    selected = context["current"]["P04"]
    assert previous["path"] == "docs/decisions/evidence/spc-policy-source-refresh/p04-membership/evidence.json"
    assert previous["path"] != selected["path"]
    jobs = set()
    for entry in (previous, selected):
        path = ROOT / entry["path"]
        assert path.resolve().is_relative_to((ROOT / "docs/decisions/evidence").resolve())
        raw = path.read_bytes().replace(b"\r\n", b"\n")
        assert hashlib.sha256(raw).hexdigest() == entry["sha256_lf"]
        data = json.loads(raw)
        report = path.with_name("report.md").read_bytes().replace(b"\r\n", b"\n")
        assert hashlib.sha256(report).hexdigest() == entry["report_sha256_lf"] == data["report_sha256_lf"]
        assert data["actual_git_revision"] == entry["actual_git_revision"]
        assert data["source_snapshot_sha256"] == entry["source_snapshot_sha256"]
        assert len(data["product_source_identity"]) == entry["product_sources"] == 13
        assert data["task_status"] == "partial" and data["task_acceptance_complete"] is False
        jobs.add(data["native_run"]["job_id"])
    assert len(jobs) == 2


def test_historical10_keeps_its_actual_sources_without_certifying_current13():
    data = evidence()
    _source_binding(data, current=False)
    with pytest.raises(AssertionError):
        _source_binding(data, current=True)


def _finite_membership(data):
    native = data["native_run"]
    assert native["native_executed"] is True and native["actual_native_processes"] == 1
    assert native["status"] == native["domain_proof_status"] == "passed" and native["engine_api_status"] == "succeeded"
    process = native["process"]
    assert type(process["pid"]) is int and process["pid"] > 0 and process["returncode"] == 0
    assert process["nographics"] is True and process["graphics"] is False and process["timed_out"] is False
    assert native["executable_sha256"] == BINARY
    profile = native["executable_profile"]
    assert profile["version"] == "4.13" and profile["version_source"] == "file_version_resource"
    assert profile["resource_conflict"] is False
    assert all(native["identity_guards"].values()) and len(native["identity_guards"]) == 6
    assert data["fixture"]["node_ids"] == [11, 37, 89, 121] and data["fixture"]["node_count"] == 4
    assert data["fixture"]["source_files"] == 1
    result = native["comparison"]
    assert result["registry_user_ids"] == [11, 37, 89, 121]
    assert [(row["user_id"], row["internal_id"], row["roundtrip_user_id"]) for row in result["mapping"]] == [
        (11, 0, 11), (37, 1, 37), (89, 2, 89), (121, 3, 121)]
    sets = {item["sid"]: item for item in result["sets"]}
    assert set(sets) == {101, 202, 303}
    assert [sets[sid]["raw_ids_inset"] for sid in (101, 202, 303)] == [[4, 2], [1, 2, 3], [1, 2, 3, 4]]
    expected = {101: [121, 37], 202: [11, 37, 89], 303: [121, 37, 11, 89]}
    for sid, written in expected.items():
        assert sets[sid]["expected_user_ids"] == written
        assert sorted(sets[sid]["native_user_ids"]) == sorted(written)
        assert sets[sid]["membership_equal"] is True
    assert [sets[sid]["definition_order_equal"] for sid in (101, 202, 303)] == [True, True, False]
    assert native["saved_tree_path_reopen_or_native_export_claim"] is False
    _configuration_scope(data)


def test_native_membership_is_finite_and_does_not_claim_add_definition_order():
    _finite_membership(evidence())


def test_static_provenance_does_not_publish_vendor_code_or_hide_old_refusal():
    data = evidence()
    static = data["static_evidence"]
    assert static["target_source_sha256"] == BINARY
    assert static["original_source_recovered"] is False and static["global_analysis_complete"] is False
    assert static["new_provider_or_decompiler_run"] is False and static["vendor_code_published"] is False
    assert static["sufficient_conditions"] and static["remaining_unknowns"]
    allowed = {"index", "entry", "bundle", "bundle_sha256", "jsonl_row_1based", "pseudocode_sha256",
               "global_analysis_complete", "original_source_recovered"}
    assert static["retained_function_entries"]
    for item in static["retained_function_entries"]:
        assert set(item) <= allowed and item["entry"]
        assert item["global_analysis_complete"] is False and item["original_source_recovered"] is False
        for name in ("bundle_sha256", "pseudocode_sha256"):
            assert len(item[name]) == 64 and int(item[name], 16) >= 0
    historical = data["historical_observations"]
    assert historical["d139"]["rewritten"] is False and historical["d139"]["expected_user_id_matches"] == [False] * 3
    old = historical["source950"]
    assert old["rewritten"] is False and old["native_executed"] is True
    assert old["engine_api_status"] == "succeeded" and old["domain_proof_status"] == "failed"
    replay = historical["policy_only_replay"]
    assert replay["new_native_execution"] is False and replay["counts_as_fresh_native_evidence"] is False
    assert replay["original_capture_status"] == replay["old_policy_status"] == "failed"
    assert replay["original_report_sha256"] == old["private_report_raw_sha256"]


def test_private_input_validation_does_not_mistake_global_observation_for_its_source():
    data = copy.deepcopy(evidence())
    data["cross_profile_configuration_monitor"]["after"]["4.10"]["sha256"] = "0" * 64
    _configuration_scope(data)  # global files are observed, not these immutable inputs
    data["configuration_input_guards"]["inputs"]["4.13"]["after"]["sha256"] = "1" * 64
    with pytest.raises(AssertionError):
        _configuration_scope(data)


def test_original_live_configuration_contract_remains_strict_and_original_evidence_is_retained():
    original_path = ROOT / "docs/decisions/evidence/p04-native-membership/evidence.json"
    original = json.loads(original_path.read_text(encoding="utf8"))
    _configuration_scope(original)
    archived = evidence()["historical_observations"]["source01a"]
    payload = original_path.read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(payload).hexdigest() == archived["original_evidence_repository_lf_sha256"]
    original["cross_profile_configuration_monitor"]["profiles"][0]["after"]["sha256"] = "2" * 64
    with pytest.raises(AssertionError):
        _configuration_scope(original)
