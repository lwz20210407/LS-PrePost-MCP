"""Audit unchanged Q07/Q05 test inputs, all five product bindings and historical failures."""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / "docs/decisions/evidence/q07-validity-host-refresh"


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def test_the_same_nine_files_recheck_current_curve_and_history_validity():
    path = FOLDER / "evidence.json"
    assert digest(path) == "dded21441da7861153994e61e052e9b6192cb5c193b587be55b66476a0dba490"
    data = json.loads(path.read_bytes())
    assert digest(FOLDER / "report.md") == data["report_sha256_lf"]
    assert data["actual_git_revision"] == "8efc07c5290709cfabffbe11b0b29e7fccf75ac0" and not data["working_tree_dirty"]
    original = ROOT / data["prior"]["path"]
    assert digest(original) == data["prior"]["sha256_lf"]
    old = json.loads(original.read_bytes())
    assert old["baseline"]["failed"] == 17 and old["pre_fix_main"]["failed"] == 15
    earlier, = old["runs"]
    assert data["native_executed"] is False and data["cases"]["tests"] == earlier["tests"]
    for label, total, files in (("cases", 129, 9), ("evidence_tests", 6, 3)):
        result = data[label]
        assert result["passed"] == total == sum(result["counts"].values())
        assert result["errors"] == result["failed"] == result["skipped"] == 0
        assert set(result["tests"]) == result["counts"].keys() and len(result["tests"]) == files
    assert data["cases"]["counts"]["tests/test_curve_validity_review02.py"] == 17
    archived = {r["path"]: r["git_blob_id"] for r in earlier["product_source_identity"]}
    current = {r["path"]: r["git_blob_id"] for r in data["product_source_identity"]}
    assert current.keys() == archived.keys() and len(current) == 5
    assert {k for k in current if archived[k] == current[k]} == {"src/ls_prepost_mcp/engineering.py"}
    assert {r["path"] for r in data["test_source_identity"]} == set(earlier["tests"])
    path = FOLDER / "differentiation.json"
    assert digest(path) == "ecc00c2ab57744bd20b2b4dc2e25573fcfc34c0bba0c7db527d93c6dbba9c39b"
    fresh = json.loads(path.read_bytes())
    assert fresh["prior_sha256_lf"] == digest(FOLDER / "evidence.json")
    assert fresh["report_sha256_lf"] == digest(FOLDER / "differentiation.md")
    assert fresh["actual_git_revision"] == "c7e5663c553718f81328e42108cf388ac7cf07bf"
    assert fresh["working_tree_dirty"] is fresh["native_executed"] is False
    assert fresh["git_diff_sha256"] == hashlib.sha256(b"").hexdigest()
    assert fresh["test_source_identity"] == data["test_source_identity"]
    later = {r["path"]: r["git_blob_id"] for r in fresh["product_source_identity"]}
    assert later.keys() == current.keys()
    assert {k for k in later if later[k] != current[k]} == {
        "src/ls_prepost_mcp/domain/results/curves.py", "src/ls_prepost_mcp/core/contracts.py",
    }
    for key in ("passed", "failed", "errors", "skipped", "tests", "counts", "case_set_sha256"):
        assert fresh["cases"][key] == data["cases"][key]
    for item in fresh["product_source_identity"] + fresh["test_source_identity"]:
        assert digest(ROOT / item["path"]) == item["sha256_lf"]
