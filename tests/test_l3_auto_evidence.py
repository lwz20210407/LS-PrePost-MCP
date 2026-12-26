"""I09 automation traces are eight reference executions, never autonomous answers."""

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "docs/decisions/evidence/i09-automation"


def sha(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def test_automation_capture_binds_scenarios_and_grader():
    path = REPORT / "evidence.json"
    assert sha(path) == "839e58a3b7cd5622ca3a16ae0eb634437c23a33cee949d8a618fffd13e5b1c97"
    data = json.loads(path.read_bytes())
    assert sha(REPORT / "report.md") == data["report_sha256_lf"]
    assert data["source_before_after_equal"] and data["task_status"] == "partial"
    assert data["actual_git_revision"] == "29250ad5261ae9bc81ab86bbd96c95316d06a39c"
    assert not data["native_executed"] and not data["external_ai_executed"]
    sources = data["automation_source_identity"]
    assert len(sources) == 15
    for name, proof in sources.items():
        assert name == proof["path"] and sha(ROOT / name) == proof["sha256_lf"]


def test_both_profiles_bound_to_same_automation_questions_and_disk_checks():
    data = json.loads((REPORT / "evidence.json").read_bytes())
    scenarios = {p.stem for p in (ROOT / "tests/l3/scenarios/auto").glob("*.yaml")}
    rows = data["cases"]
    assert len(scenarios) == 4 and len(rows) == 8
    assert {(r["scenario"], r["profile"]) for r in rows} == {
        (name, mode) for name in scenarios for mode in ("compact", "full")
    }
    assert data["counts"]["autonomous_ai_runs"] == 0
    assert sum(r["declared_artifacts"] for r in rows) == data["counts"]["artifacts"] == 64
    assert len({r["result_sha256"] for r in rows}) == 8
    for row in rows:
        assert row["agent"] == "oracle" and row["attempt"] == 1 and row["success"] is True
        assert row["failed_tool_calls"] == row["other_tool_calls"] == 0 and row["mcp_tool_calls"] == 1
        assert row["tools"] == [row["operation"] if row["profile"] == "full" else "lspp_run_operation"]
        assert [(c["check"], c["ok"]) for c in row["checks"]] == [
            ("input_unchanged", True), ("automation_artifacts", True)
        ]
