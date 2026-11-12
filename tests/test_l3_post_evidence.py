"""I09 reference records remain finite, source-bound and explicitly non-agent runs."""
import hashlib
import json
import stat
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]


def regular(relative):
    path = PurePosixPath(relative)
    assert not path.is_absolute() and ".." not in path.parts
    cursor = ROOT
    for part in path.parts:
        cursor /= part
        info = cursor.lstat()
        assert not stat.S_ISLNK(info.st_mode) and not getattr(info, "st_file_attributes", 0) & 0x400
    assert stat.S_ISREG(info.st_mode)
    return cursor


def evidence():
    context = json.loads(regular("docs/decisions/evidence/i09-current.json").read_text(encoding="utf8"))
    assert type(context["schema_version"]) is int and context["schema_version"] == 1
    item = context["current"]
    relative = PurePosixPath(item["path"])
    assert not relative.is_absolute() and ".." not in relative.parts
    assert relative.parts[:3] == ("docs", "decisions", "evidence")
    target = regular(item["path"])
    raw = target.read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == item["evidence_sha256_lf"]
    result = json.loads(raw)
    report = regular((relative.parent / "report.md").as_posix()).read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(report).hexdigest() == item["report_sha256_lf"] == result["report_sha256_lf"]
    assert len(raw) <= 512 * 1024
    return result


def test_current_i09_references_bind_all_captured_python_scenarios_and_fixtures():
    record = evidence()
    product = {row["path"] for row in record["product_source_identity"]}
    current = {p.relative_to(ROOT).as_posix() for p in (ROOT / "src").rglob("*.py")}
    current |= {p.relative_to(ROOT).as_posix() for p in (ROOT / "tools/l3").glob("*.py")}
    current.add("tools/run_l3.py")
    assert product == current, "Refresh the eight post references after product source changes"
    for group in ("product_source_identity", "scenario_source_identity", "fixture_source_identity", "test_source_identity"):
        for item in record[group]:
            path = PurePosixPath(item["path"])
            assert not path.is_absolute() and ".." not in path.parts
            raw = regular(path.as_posix()).read_bytes().replace(b"\r\n", b"\n")
            assert hashlib.sha256(raw).hexdigest() == item["sha256_lf"], item["path"]
            assert len(item["git_blob_id"]) == 40


def test_i09_eight_reference_runs_do_not_claim_autonomous_or_complete_l3():
    record = evidence()
    capture = record["current_capture"]
    assert record["task_status"] == "partial" and record["verification_level"] == "L1"
    assert capture["working_tree_dirty"] is False and capture["source_matches_root"] is True
    assert capture["agent"] == "oracle" and capture["external_ai_executed"] is False
    assert capture["native_executed"] is False
    assert capture["complete_relevant_source_before_after_equal"] is True
    assert capture["capture_before_sha256_raw"] == capture["capture_after_sha256_raw"]
    assert capture["git_diff_sha256"] == hashlib.sha256(b"").hexdigest()
    assert capture["captured_relevant_file_count"] == (
        len(record["product_source_identity"]) + len(record["scenario_source_identity"]) + len(record["fixture_source_identity"]))
    assert len(record["cases"]) == 8 and len({row["scenario"] for row in record["cases"]}) == 8
    assert [row["tool"] for row in record["cases"]].count("extract_field") == 2
    for row in record["cases"]:
        assert row["agent"] == "oracle" and row["evaluation_level"] == "L1 offline reference"
        assert row["success"] is True and all(check["ok"] for check in row["checks"])
        assert row["mcp_tool_calls"] == 1 and row["other_tool_calls"] == 0
        assert row["actual_git_revision"] == capture["actual_git_revision"]
        assert row["input_hashes"] and row["artifacts"] and row["job_manifest"]["sha256_raw"]
    invariants = record["invariants"] if "invariants" in record else record
    assert record["outstanding"] and invariants["acceptance_changed"] is False
    assert invariants["release_changed"] is False
