"""G04 host evidence stays tied to its recorded product code and scope."""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIRECTORY = ROOT / "docs/decisions/evidence/g04-entity-query-refresh"


def record():
    return json.loads((DIRECTORY / "evidence.json").read_text(encoding="utf8"))


def test_triangle_replay_preserves_original_baseline_and_clean_source():
    old = DIRECTORY.parent / "g04-keyword-triangles"
    raw = (old / "evidence.json").read_bytes().replace(b"\r\n", b"\n")
    report = (old / "report.md").read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == "ffe631a2bc0da86ba8f73083c007279506226cb2e3d51d1d5d1719b59e731d17"
    assert hashlib.sha256(report).hexdigest() == "8f7f32e3f41caabc8f715d1b9178235f8ff559e60062e533fbd59dbf24b4c088"
    current = record()
    assert current["baseline"] == json.loads(raw)["baseline"]
    for group, passed, skipped in (("clean_run", 46, 1), ("sdk_absence_simulation", 1, 30)):
        run = current[group]
        assert run["actual_git_revision"] == current["actual_git_revision"]
        assert run["before_manifest_sha256"] == run["after_manifest_sha256"]
        assert (run["passed"], run["skipped"], run["errors"], run["failed"]) == (passed, skipped, 0, 0)


def test_triangle_host_record_has_current_portable_product_and_test_sources():
    evidence = record()
    assert evidence["newline_identity"].startswith("Git blob ID")
    for group in ("product_source_identity", "test_source_identity"):
        assert evidence[group]
        for path, identity in evidence[group].items():
            assert not Path(path).is_absolute() and ".." not in Path(path).parts
            raw = (ROOT / path).read_bytes().replace(b"\r\n", b"\n")
            assert hashlib.sha256(raw).hexdigest() == identity["sha256_lf"], path
            assert len(identity["git_blob_id"]) == 40


def test_triangle_host_record_preserves_failure_and_does_not_claim_native_acceptance():
    evidence = record()
    assert evidence["status"] == "partial" and evidence["verification_level"] == "L1"
    assert evidence["working_tree_dirty"] is False
    assert evidence["git_diff_sha256"] == hashlib.sha256(b"").hexdigest()
    assert evidence["baseline"]["selected"] == evidence["baseline"]["failed"] + evidence["baseline"]["passed"]
    assert evidence["baseline"]["failed"] > 0 and evidence["baseline"]["deselected"] > 0
    assert evidence["clean_run"]["source_before_after_equal"] is True
    assert evidence["sdk_absence_simulation"]["complete_minimal_environment"] is False
    assert evidence["sdk_absence_simulation"]["data_empty"] is True
    assert evidence["native_jobs"] == 0 and evidence["native_verified"] is False
    assert evidence["solver_verified"] is False
    report = (DIRECTORY / evidence["report"]).read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(report).hexdigest() == evidence["report_sha256_lf"]
    assert evidence["actual_git_revision"].encode() in report
    assert (DIRECTORY / "evidence.json").stat().st_size <= 512 * 1024


def test_triangle_entity_query_replay_keeps_include_compatibility_capture():
    evidence = record()
    previous, original = evidence["historical_evidence"]
    assert previous["path"] == "docs/decisions/evidence/g04-include-compatibility-refresh/evidence.json"
    old_raw = (ROOT / previous["path"]).read_bytes().replace(b"\r\n", b"\n")
    old_report = (ROOT / previous["report_path"]).read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(old_raw).hexdigest() == previous["sha256_lf"] == "5d828879137f8ac217240bd2bb6a47822e172f1920b14017a60cf73294cac990"
    assert hashlib.sha256(old_report).hexdigest() == previous["report_sha256_lf"]
    old = json.loads(old_raw)
    assert old["historical_evidence"] == [original] and old["baseline"] == evidence["baseline"]
    assert old["actual_git_revision"] == previous["actual_git_revision"] == "abcf22023311222e9d8dcf0f75d475f5fe6831ae"
    assert old["source_files_count"] == 741
    assert evidence["actual_git_revision"] == "82a17e5e5614b0d562a32cee0574d9772ae04c2a"
    assert evidence["source_files_count"] == 970
    assert evidence["source_snapshot_sha256"] == "08dad24aa53d43a7e913d7eb53745861023c8dc50691dfca5274b8835e162f5d"
    assert previous["current"] is False and original["current"] is False
    for group, size in (("product_source_identity", 9), ("test_source_identity", 3)):
        prior = old[group]
        current = evidence[group]
        assert current.keys() == prior.keys() and len(current) == size
        expected = {"src/ls_prepost_mcp/entity_query.py"} if group == "product_source_identity" else set()
        assert {p for p in current if current[p]["git_blob_id"] != prior[p]["git_blob_id"]} == expected
        assert {p for p in current if current[p]["sha256_lf"] != prior[p]["sha256_lf"]} == expected
    assert evidence["changed_product_paths_since_previous"] == ["src/ls_prepost_mcp/entity_query.py"]
