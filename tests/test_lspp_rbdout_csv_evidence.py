"""The selected finite CSV Service capture stays distinct from native RBDOUT."""
import hashlib
import json
import re
import subprocess
from pathlib import Path

from tests.results_help_evidence import checked_source
from tests.server_policy_evidence import assert_server_extension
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
    assert run["working_tree_dirty"] is False and run["complete_source_files"] == 1349
    assert run["actual_git_revision"] == "b4574709761d16d133ba3e86a6c622023f97fef5"
    assert run["git_diff_sha256"] == hashlib.sha256(b"").hexdigest()
    for group, expected in (("product_source_identity", PRODUCTS), ("test_source_identity", TESTS)):
        items = data[group]
        assert len(items) == len({row["path"] for row in items}) == len(expected)
        assert {row["path"] for row in items} == expected
        for row in items:
            path = Path(row["path"])
            assert not path.is_absolute() and ".." not in path.parts
            raw = checked_source(ROOT / path)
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


def test_previous_csv_and_rotation_share_one_isolated_audit_without_double_counting_jobs():
    data = read_historical_ascii_evidence(ROOT, "rbdout_csv_before_a67a31d")
    rotation = read_historical_ascii_evidence(ROOT, "nodout_rotation_before_96193f8")
    _assert_shared_capture(data, rotation)


def _assert_shared_capture(data, rotation):
    run, = data["runs"]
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


def test_q02_registration_replays_only_rbdout_and_keeps_abcf220_untouched():
    prior = read_historical_ascii_evidence(ROOT, "rbdout_csv_before_a67a31d")
    old, = prior["runs"]
    data = read_historical_ascii_evidence(ROOT, "rbdout_csv_before_82a17e5")
    run, = data["runs"]
    assert old["actual_git_revision"] == "abcf22023311222e9d8dcf0f75d475f5fe6831ae"
    assert old["working_tree_dirty"] is False and old["complete_source_files"] == 741
    assert old["complete_source_snapshot_sha256"] == "dcc4c8b6f8e1c2170039b92489b64cb3e8e3f96e56380502656da7c39b4ff2dd"
    assert run["complete_source_snapshot_sha256"] == "f40f5a88a734c62f2cb5df37d32774f886e0e83131570a8485c0d1642000d39b"
    context = json.loads((ROOT / "docs/decisions/evidence/q06-current.json").read_bytes())
    assert context["history"]["rbdout_csv_before_a67a31d"]["evidence_sha256_lf"] == "5055b7b2cc956a1bd9182e5b8a13fd773ecc178cdacc6bbb0ecc0b8033e676b2"
    assert context["history"]["rbdout_csv_before_82a17e5"]["evidence_sha256_lf"] == "ab1e280ede0310fdc865c28cb19216e2be8f5265cafebfcdfe76d81829f572f2"
    assert prior["shared_capture"]["roles"] == ["nodout_rotation", "rbdout_csv"]

    assert run["actual_git_revision"] == "a67a31de85ef87a8a75208967d5b7c5092e7c799"
    assert run["working_tree_dirty"] is False and run["complete_source_files"] == 876
    _assert_rbdout_replay(prior, data)


def test_replay_after_server_change_preserves_every_q02_csv_export_and_rejects_the_same_stub():
    prior = read_historical_ascii_evidence(ROOT, "rbdout_csv_before_82a17e5")
    data = read_historical_ascii_evidence(ROOT, "rbdout_csv_before_96193f8")
    assert data["runs"][0]["actual_git_revision"] == "82a17e5e5614b0d562a32cee0574d9772ae04c2a"
    assert data["runs"][0]["complete_source_files"] == 970
    run, = data["runs"]
    assert run["complete_source_snapshot_sha256"] == "08dad24aa53d43a7e913d7eb53745861023c8dc50691dfca5274b8835e162f5d"
    for field, count in (("product_source_identity", 12), ("test_source_identity", 6)):
        previous = {row["path"]: row for row in prior[field]}
        current = {row["path"]: row for row in data[field]}
        assert previous.keys() == current.keys() and len(previous) == count
        changed = {"src/ls_prepost_mcp/server.py"} if field == "product_source_identity" else set()
        for key in ("git_blob_id", "sha256_lf"):
            assert {path for path in current if current[path][key] != previous[path][key]} == changed
    _assert_rbdout_replay(prior, data)
    _assert_rbdout_replay(read_historical_ascii_evidence(ROOT, "rbdout_csv_before_a67a31d"), data)


def test_replayed_rbdout_and_rotation_share_one_audit_after_the_database_wrapper_change():
    prior = read_historical_ascii_evidence(ROOT, "rbdout_csv_before_96193f8")
    data = read_historical_ascii_evidence(ROOT, "rbdout_csv_before_8efc07c")
    run, = data["runs"]
    assert run["complete_source_snapshot_sha256"] == "ed08ff321a57eb7c93a89650eaaa1a4977bca536499a5934aacf1e2fb02b2327"
    ctx = json.loads((ROOT / "docs/decisions/evidence/q06-current.json").read_bytes())
    assert ctx["history"]["rbdout_csv_before_96193f8"]["evidence_sha256_lf"] == (
        "b0c778cf95cd4e57b9f81a5602f6a3f82cc392c385e1eac20ac6903ebde3c706"
    )
    products = {"src/ls_prepost_mcp/server.py", "src/ls_prepost_mcp/results_target_tools.py"}
    for field, expected in (("product_source_identity", products), ("test_source_identity", set())):
        before = {item["path"]: item for item in prior[field]}
        after = {item["path"]: item for item in data[field]}
        assert before.keys() == after.keys()
        for key in ("git_blob_id", "sha256_lf"):
            assert {p for p in before if before[p][key] != after[p][key]} == expected
    rotation = read_historical_ascii_evidence(ROOT, "nodout_rotation_before_8efc07c")
    _assert_shared_capture(data, rotation)
    for earlier in ("rbdout_csv_before_96193f8", "rbdout_csv_before_82a17e5", "rbdout_csv_before_a67a31d"):
        _assert_rbdout_replay(read_historical_ascii_evidence(ROOT, earlier), data, paired=True, rotation=rotation)


def test_replayed_rbdout_and_rotation_share_one_audit_after_the_force_motion_change():
    prior = read_historical_ascii_evidence(ROOT, "rbdout_csv_before_8efc07c")
    data = read_historical_ascii_evidence(ROOT, "rbdout_csv_before_b946e7b")
    assert prior["runs"][0]["actual_git_revision"] == "96193f8e751803798e18cda395880a4608af084b"
    assert prior["runs"][0]["complete_source_files"] == 1049
    assert data["native_ascii_rbdout_scope"].startswith("explicit lspp_csv_export route only")
    run, = data["runs"]
    assert run["complete_source_snapshot_sha256"] == "1669a0fcb2cbe0920f6168fcc19581925b271e0d70bd0d6f9d7e634be4d6423a"
    ctx = json.loads((ROOT / "docs/decisions/evidence/q06-current.json").read_bytes())
    assert ctx["history"]["rbdout_csv_before_8efc07c"]["evidence_sha256_lf"] == (
        "dfab0789ac0c78632a650157ba759cd0d564db93a783fc4bc4a4518326ba3e54"
    )
    products = {"src/ls_prepost_mcp/results_target_tools.py", "src/ls_prepost_mcp/core/contracts.py"}
    for field, expected in (("product_source_identity", products), ("test_source_identity", set())):
        before = {item["path"]: item for item in prior[field]}
        after = {item["path"]: item for item in data[field]}
        assert before.keys() == after.keys()
        for key in ("git_blob_id", "sha256_lf"):
            assert {p for p in before if before[p][key] != after[p][key]} == expected
    rotation = read_historical_ascii_evidence(ROOT, "nodout_rotation_before_b946e7b")
    _assert_shared_capture(data, rotation)
    for earlier in ("rbdout_csv_before_8efc07c", "rbdout_csv_before_96193f8", "rbdout_csv_before_82a17e5", "rbdout_csv_before_a67a31d"):
        _assert_rbdout_replay(read_historical_ascii_evidence(ROOT, earlier), data, paired=True, rotation=rotation)


def test_replayed_rbdout_and_rotation_share_one_audit_after_the_route_contract_change():
    prior = read_historical_ascii_evidence(ROOT, "rbdout_csv_before_b946e7b")
    data = read_historical_ascii_evidence(ROOT, "rbdout_csv_before_4c01270")
    assert prior["runs"][0]["actual_git_revision"] == "8efc07c5290709cfabffbe11b0b29e7fccf75ac0"
    assert prior["runs"][0]["complete_source_files"] == 1143
    assert data["native_ascii_rbdout_scope"].startswith("explicit lspp_csv_export route only")
    run, = data["runs"]
    assert run["complete_source_snapshot_sha256"] == "56e84cec7e53f2d1d6753b0d173b2165d2ae8b1bf536475063dc1daefbe1212b"
    ctx = json.loads((ROOT / "docs/decisions/evidence/q06-current.json").read_bytes())
    assert ctx["history"]["rbdout_csv_before_b946e7b"]["evidence_sha256_lf"] == (
        "779ecb7958957da1d9b8b94354fa0d057f755aa36a642b6e1218c6e874ce0dbf"
    )
    products = {
        "src/ls_prepost_mcp/core/contracts.py", "src/ls_prepost_mcp/domain/results/lasso_backend.py",
        "src/ls_prepost_mcp/compact_server.py", "src/ls_prepost_mcp/server.py",
    }
    for field, expected in (("product_source_identity", products), ("test_source_identity", set())):
        before = {item["path"]: item for item in prior[field]}
        after = {item["path"]: item for item in data[field]}
        assert before.keys() == after.keys()
        for key in ("git_blob_id", "sha256_lf"):
            assert {p for p in before if before[p][key] != after[p][key]} == expected
    rotation = read_historical_ascii_evidence(ROOT, "nodout_rotation_before_4c01270")
    _assert_shared_capture(data, rotation)
    for earlier in ("rbdout_csv_before_b946e7b", "rbdout_csv_before_8efc07c", "rbdout_csv_before_96193f8", "rbdout_csv_before_82a17e5", "rbdout_csv_before_a67a31d"):
        _assert_rbdout_replay(read_historical_ascii_evidence(ROOT, earlier), data, paired=True, rotation=rotation)


def test_replayed_rbdout_and_rotation_share_one_audit_after_the_shard_inventory_change():
    prior = read_historical_ascii_evidence(ROOT, "rbdout_csv_before_4c01270")
    data = read_historical_ascii_evidence(ROOT, "rbdout_csv_before_a443cb2")
    assert prior["runs"][0]["actual_git_revision"] == "b946e7b515ffe656b47f4b25f36d8f148b241640"
    assert prior["runs"][0]["complete_source_files"] == 1181
    assert data["native_ascii_rbdout_scope"].startswith("explicit lspp_csv_export route only")
    run, = data["runs"]
    assert run["complete_source_snapshot_sha256"] == "b3701ed10dea9bfa74dff7ef0e65046f6b611e335f162c47b56d29c5e41c4be5"
    ctx = json.loads((ROOT / "docs/decisions/evidence/q06-current.json").read_bytes())
    assert ctx["history"]["rbdout_csv_before_4c01270"]["evidence_sha256_lf"] == (
        "a7c4f490d9cdaf861c2f5f5f9fc2726a01436a69273dd3ced3d39468c33635fb"
    )
    products = set()
    for field, expected in (("product_source_identity", products), ("test_source_identity", set())):
        before = {item["path"]: item for item in prior[field]}
        after = {item["path"]: item for item in data[field]}
        assert before.keys() == after.keys()
        for key in ("git_blob_id", "sha256_lf"):
            assert {p for p in before if before[p][key] != after[p][key]} == expected
    rotation = read_historical_ascii_evidence(ROOT, "nodout_rotation_before_a443cb2")
    _assert_shared_capture(data, rotation)
    for earlier in ("rbdout_csv_before_4c01270", "rbdout_csv_before_b946e7b", "rbdout_csv_before_8efc07c", "rbdout_csv_before_96193f8", "rbdout_csv_before_82a17e5", "rbdout_csv_before_a67a31d"):
        _assert_rbdout_replay(read_historical_ascii_evidence(ROOT, earlier), data, paired=True, rotation=rotation)


def test_replayed_rbdout_and_rotation_share_one_audit_after_the_reader_and_server_change():
    prior = read_historical_ascii_evidence(ROOT, "rbdout_csv_before_a443cb2")
    data = read_historical_ascii_evidence(ROOT, "rbdout_csv_before_ee5d35c")
    assert prior["runs"][0]["actual_git_revision"] == "4c0127043e33faf7cd5dab0c10f45aeb9de580e9"
    assert prior["runs"][0]["complete_source_files"] == 1200
    assert data["native_ascii_rbdout_scope"].startswith("explicit lspp_csv_export route only")
    run, = data["runs"]
    assert run["complete_source_snapshot_sha256"] == "c1d1535d233ce516cdb6c4f7da41403715ca8322be6e16b8d8b1044e1c5c260e"
    ctx = json.loads((ROOT / "docs/decisions/evidence/q06-current.json").read_bytes())
    assert ctx["history"]["rbdout_csv_before_a443cb2"]["evidence_sha256_lf"] == (
        "ea11ceaa1d2beae12a7f1b65bff6fc627bee6e621dfab681b792060b3c5a64c6"
    )
    products = {"src/ls_prepost_mcp/domain/results/lasso_backend.py", "src/ls_prepost_mcp/server.py"}
    for field, expected in (("product_source_identity", products), ("test_source_identity", set())):
        before = {item["path"]: item for item in prior[field]}
        after = {item["path"]: item for item in data[field]}
        assert before.keys() == after.keys()
        for key in ("git_blob_id", "sha256_lf"):
            assert {p for p in before if before[p][key] != after[p][key]} == expected
    rotation = read_historical_ascii_evidence(ROOT, "nodout_rotation_before_ee5d35c")
    _assert_shared_capture(data, rotation)
    server, = (i for i in data["product_source_identity"] if i["path"] == "src/ls_prepost_mcp/server.py")
    assert_server_extension(ROOT / server["path"], server["sha256_lf"])
    for earlier in ("rbdout_csv_before_a443cb2", "rbdout_csv_before_4c01270", "rbdout_csv_before_b946e7b", "rbdout_csv_before_8efc07c", "rbdout_csv_before_96193f8", "rbdout_csv_before_82a17e5", "rbdout_csv_before_a67a31d"):
        _assert_rbdout_replay(read_historical_ascii_evidence(ROOT, earlier), data, paired=True, rotation=rotation)


def test_field_reader_keeps_the_csv_controls_and_rotation_audit():
    prior = read_historical_ascii_evidence(ROOT, "rbdout_csv_before_ee5d35c")
    data = read_historical_ascii_evidence(ROOT, "rbdout_csv_before_b457470")
    assert prior["runs"][0]["actual_git_revision"] == "a443cb2110d84ec6e51b8ea3cbd551f17d9368cd"
    assert prior["runs"][0]["complete_source_files"] == 1282
    assert data["native_ascii_rbdout_scope"].startswith("explicit lspp_csv_export route only")
    run, = data["runs"]
    assert run["complete_source_snapshot_sha256"] == "ed28089a392dc5788946f3130206c792a36ac8d4b289a4563983f5d060fa86e1"
    ctx = json.loads((ROOT / "docs/decisions/evidence/q06-current.json").read_bytes())
    assert ctx["history"]["rbdout_csv_before_ee5d35c"]["evidence_sha256_lf"] == (
        "602c489aed5fc289aa41f7f66a41d7b09360d86a67f78421fece968bdf35ee2b"
    )
    products = {"src/ls_prepost_mcp/domain/results/lasso_backend.py", "src/ls_prepost_mcp/server.py",
                "src/ls_prepost_mcp/service.py"}
    for field, expected in (("product_source_identity", products), ("test_source_identity", set())):
        before = {item["path"]: item for item in prior[field]}
        after = {item["path"]: item for item in data[field]}
        assert before.keys() == after.keys()
        for key in ("git_blob_id", "sha256_lf"):
            assert {p for p in before if before[p][key] != after[p][key]} == expected
    rotation = read_historical_ascii_evidence(ROOT, "nodout_rotation_before_b457470")
    _assert_shared_capture(data, rotation)
    for earlier in ("rbdout_csv_before_ee5d35c", "rbdout_csv_before_a443cb2", "rbdout_csv_before_4c01270", "rbdout_csv_before_b946e7b", "rbdout_csv_before_8efc07c", "rbdout_csv_before_96193f8", "rbdout_csv_before_82a17e5", "rbdout_csv_before_a67a31d"):
        _assert_rbdout_replay(read_historical_ascii_evidence(ROOT, earlier), data, paired=True, rotation=rotation)


def test_script_route_change_retains_all_csv_values_and_the_native_stub_refusal():
    prior = read_historical_ascii_evidence(ROOT, "rbdout_csv_before_b457470")
    old, = prior["runs"]
    assert old["actual_git_revision"] == "ee5d35c810e1eec60c47a9795940f082dfe33741"
    assert old["complete_source_files"] == 1333
    data = record()
    run, = data["runs"]
    assert run["complete_source_snapshot_sha256"] == "bb9d725108414d83cd733c236b443380390426ddadc17d2e7907bbae0ee21496"
    ctx = json.loads((ROOT / "docs/decisions/evidence/q06-current.json").read_bytes())
    assert ctx["history"]["rbdout_csv_before_b457470"]["evidence_sha256_lf"] == (
        "f8f7793bf79d432e7095235924e91c51eecfeb7def860cd11eb1159aaf1c809b"
    )
    assert ctx["current"]["rbdout_csv"]["evidence_sha256_lf"] == (
        "65d2a79ec1c363a00c7e2f3cf76fdbd92e2d746ed69735820ea0c2e654c358fc"
    )
    assert ctx["current"]["nodout_rotation"]["evidence_sha256_lf"] == (
        "47f9db17746c8cefb8e382ab41e64fde7adce06826f164bb251460068d91507d"
    )
    assert data["native_ascii_rbdout_scope"].startswith("explicit lspp_csv_export route only")
    changed = {"src/ls_prepost_mcp/operation_registry.py", "src/ls_prepost_mcp/compact_server.py"}
    for field, expected in (("product_source_identity", changed), ("test_source_identity", set())):
        before = {item["path"]: item for item in prior[field]}
        after = {item["path"]: item for item in data[field]}
        assert before.keys() == after.keys()
        for key in ("git_blob_id", "sha256_lf"):
            assert {p for p in before if before[p][key] != after[p][key]} == expected
    rotation = read_current_ascii_evidence(ROOT, "nodout_rotation")
    _assert_shared_capture(data, rotation)
    previous_keys = ("b457470", "ee5d35c", "a443cb2", "4c01270", "b946e7b", "8efc07c", "96193f8", "82a17e5", "a67a31d")
    for key in previous_keys:
        earlier = read_historical_ascii_evidence(ROOT, "rbdout_csv_before_" + key)
        _assert_rbdout_replay(earlier, data, paired=True)


def _assert_rbdout_replay(prior, data, *, paired=False, rotation=None):
    old, = prior["runs"]
    run, = data["runs"]
    capture = data["shared_capture"]
    if paired:
        assert capture["roles"] == ["nodout_rotation", "rbdout_csv"]
        assert capture["host_jobs"] == 109 and capture["artifacts"] == 108
    else:
        assert capture["roles"] == ["rbdout_csv"]
        assert capture["host_jobs"] == 55 and capture["artifacts"] == 54
    assert data["source_guard"] == prior["source_guard"]
    assert run["source_catalog_sha256"] == old["source_catalog_sha256"] == data["shared_capture"]["source_catalog_sha256"]
    assert old["capture_receipt_sha256"] != run["capture_receipt_sha256"] == data["raw_capture_proof_sha256"]
    assert data["native_entry_guard"]["attempts"] == data["native_entry_guard"]["cpp_jobs_started_in_this_capture"] == 0
    assert data["native_entry_guard"]["installed_inside_child"] is True
    audit = data["independent_consumer"]
    assert audit["status"] == "passed" and audit["new_service_jobs"] == 0
    assert audit["project_imported"] is False and audit["producer_imported"] is False
    assert audit["all_source_values_reread"] is True and audit["every_csv_and_manifest_rechecked"] is True
    assert run["consumer_audit_sha256"] == audit["readback_sha256"] != old["consumer_audit_sha256"]
    for group in ("cases", "negative_cases"):
        assert {(c["member"], c["size_bytes"], c["sha256"]) for c in old[group]} == {
            (c["member"], c["size_bytes"], c["sha256"]) for c in run[group]
        }

    def artifacts(capture):
        return {(case["member"], curve["component"]): (curve["artifact_sha256"], curve["compared_values"])
                for case in capture["cases"] for curve in case["curves"]}

    assert len(artifacts(run)) == 54 and artifacts(run) == artifacts(old)
    if rotation is None:
        rotation = (read_current_ascii_evidence(ROOT, "nodout_rotation") if paired
                    else read_historical_ascii_evidence(ROOT, "nodout_rotation_before_96193f8"))
    for key in ("job_id", "manifest_sha256"):
        previous = {r[key] for c in old["cases"] for r in c["curves"]} | {old["negative_cases"][0][key]}
        previous.update(row[key] for row in rotation["positive_host_jobs"])
        actual = {r[key] for c in run["cases"] for r in c["curves"]} | {run["negative_cases"][0][key]}
        assert len(previous) == 109 and len(actual) == 55 and actual.isdisjoint(previous)
