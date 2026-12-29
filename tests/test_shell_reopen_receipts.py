"""Compare both P04 shell profiles with the four-file deck reopened by 4.13."""
import hashlib
import json
import re
from pathlib import Path

from tests.test_shell_segment_receipts import capture

OBS = Path(__file__).resolve().parents[1] / "docs/decisions/evidence/p04-shell-reopen/observations.json"


def test_bolt_a_reopen_keeps_set_order_and_both_segment_node_queries():
    raw = OBS.read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == "3d7a391019203fcd246ec2486a40758a564acc9093504db45fedcfe54752553a"
    proof = json.loads(raw)
    prior = capture()
    assert proof["pin"] == prior["pin"] and proof["source_url"] == prior["source_url"]
    assert proof["version"] == "4.13" and not proof["solver_executed"] and not proof["internal_slots_checked"]
    assert proof["launcher"] == "717b1dacd4b014558a4e7e05504b19e79d6371e3a1b5cd3dccdfcec46ca84098"
    seen = {job["job_id"] for case in prior["cases"] for job in case["jobs"]}
    assert len(seen) == 12
    for old, new in zip(prior["cases"], proof["cases"], strict=True):
        assert new["profile"] == old["profile"] and new["parent"] == old["jobs"][1]["job_id"]
        assert new["files"] == old["outputs"] and new["orders"] == prior["orders"]
        saved, shell, positive, negative = new["host"]
        assert saved["operation"] == "save_model" and saved["status"] == "succeeded" and saved["files"] == 4
        assert all(row["operation"] == "query_entities" for row in (shell, positive, negative))
        assert shell["sid"] == 801 and shell["status"] == "partial" and shell["omitted"] == ["*ELEMENT_BEAM"]
        assert shell["count"] == 556 and shell["members"] == prior["orders"]["801"]
        for sid, node in zip((802, 803), (positive, negative), strict=True):
            assert node["sid"] == sid and node["count"] == 617 and node["members"] == prior["nodes_sha256"]
            assert node["status"] == "succeeded" and not node["omitted"]
        for raw_tree, check in zip((False, True), new["native"], strict=True):
            assert check["raw_saved_tree"] is raw_tree and check["input"] == new["files"]["mainboltaexpl.k"]
            assert (check["nodes"], check["elements"], check["part_ids"]) == (1946, 1341, [10, 20, 100])
        for row in new["host"] + new["native"]:
            assert re.fullmatch("[0-9a-f]{32}", row["job"]) and row["job"] not in seen
            assert re.fullmatch("[0-9a-f]{64}", row["manifest"])
            seen.add(row["job"])
    assert len(seen) == 24
