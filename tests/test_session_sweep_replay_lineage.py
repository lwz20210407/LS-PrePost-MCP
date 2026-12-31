"""Check the separate I09 run shipped with the GUI and sweep publication batch."""

import hashlib
import json

from tests.test_l3_post_evidence import regular


def test_session_sweep_offline_run_is_a_sibling_of_the_selector_run():
    # Both branches ran independently from the same previous record. Preserve
    # their original hashes and predecessor links instead of rewriting history.
    index = json.loads(regular("docs/decisions/evidence/i09-current.json").read_bytes())
    parent_path = "docs/decisions/evidence/i09-basic-elements-refresh/evidence.json"
    parent, = (row for row in index["history"] if row["path"] == parent_path)
    i = index["history"].index(parent)
    assert index["history"][i + 1]["path"].endswith("/i09-result-selector-refresh/evidence.json")
    folder = "docs/decisions/evidence/i09-session-sweep-refresh/"
    raw = regular(folder + "evidence.json").read_bytes().replace(b"\r\n", b"\n")
    report = regular(folder + "report.md").read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == "a3647f7c0a8f13f7d3770eeab701bf269f567ddc1a42328907491990b9686721"
    record = json.loads(raw)
    link, = record["historical_evidence"]
    assert link["path"] == parent_path
    assert link["sha256_lf"] == parent["evidence_sha256_lf"]
    assert link["report_sha256_lf"] == parent["report_sha256_lf"]
    assert hashlib.sha256(report).hexdigest() == record["report_sha256_lf"]
    capture = record["current_capture"]
    assert capture["actual_git_revision"] == "e4a759614b7c245a4ab585e2f3783d4b28644208"
    assert not capture["working_tree_dirty"] and not capture["native_executed"]
    assert capture["agent"] == "oracle" and not capture["external_ai_executed"]
    assert len(record["cases"]) == len({r["scenario"] for r in record["cases"]}) == 8
    assert sum(r["artifact_count"] for r in record["cases"]) == 18
    for row in record["cases"]:
        assert row["actual_git_revision"] == capture["actual_git_revision"]
        assert row["mcp_tool_calls"] == 1 and row["other_tool_calls"] == 0
        assert row["success"] and row["checks"] and all(c["ok"] for c in row["checks"])
