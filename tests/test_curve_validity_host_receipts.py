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
    path = FOLDER / "sweep-trace.json"
    assert digest(path) == "d76a4c9ab75131798f87fc474f933564d0fe74ea023d42ed123df6cb4c7ce228"
    current = json.loads(path.read_bytes())
    assert current["actual_git_revision"] == "b4574709761d16d133ba3e86a6c622023f97fef5"
    assert current["source_snapshot_sha256"] == "bb9d725108414d83cd733c236b443380390426ddadc17d2e7907bbae0ee21496"
    assert current["prior_sha256_lf"] == digest(FOLDER / "differentiation.json")
    assert current["working_tree_dirty"] is current["native_executed"] is False
    assert current["git_diff_sha256"] == hashlib.sha256(b"").hexdigest()
    assert current["product_source_identity"] == fresh["product_source_identity"]
    before, after = fresh["test_source_identity"], current["test_source_identity"]
    assert [x["path"] for x in before] == [x["path"] for x in after] == fresh["cases"]["tests"]
    sweep = "tests/test_workflow_sweeps.py"
    assert [a["path"] for a, b in zip(before, after, strict=True) if a != b] == [sweep]
    assert current["retained_case_set_sha256"] == fresh["cases"]["case_set_sha256"]
    assert current["additional_tests"] == [
        ["tests.test_workflow_sweeps", "test_case_trace_round_trips_nested_values_and_quoted_text"]
    ]
    result = current["cases"]
    assert result["case_set_sha256"] == "b47c35b7f79fec49d0b877a2bca583de81495e718f9e151d6cabff8219c2f362"
    assert result["tests"] == fresh["cases"]["tests"]
    counts = dict(fresh["cases"]["counts"])
    counts[sweep] += 1
    assert result["counts"] == counts and result["passed"] == sum(counts.values()) == 130
    assert result["failed"] == result["errors"] == result["skipped"] == 0
    for item in current["product_source_identity"] + after:
        assert digest(ROOT / item["path"]) == item["sha256_lf"]
