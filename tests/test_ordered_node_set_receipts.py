"""P04.4. The ADD counterexample and the LIST result must both survive archive replay."""

import hashlib
import json
import re
from datetime import datetime
from pathlib import Path

import pytest

from tools import verify_node_set_user_ids as fixture

ROOT = Path(__file__).resolve().parents[1]
PATH = ROOT / "docs/decisions/evidence/p04-ordered-node-snapshot/observations.json"
OBS = json.loads(PATH.read_bytes())


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def test_pinned_build_and_source_identity():
    assert digest(PATH) == "ee92624270cf6c0a4a3e83af939812a60d9cf65007ad55e3739a95adc72af16e"
    assert OBS["solver_executed"] is False and OBS["task"] == "P04.4" and OBS["profile"] == "full"
    source = OBS["source"]
    assert source["revision"] == "066e31846bfa2294fa32413b4b6578201219ce8b"
    assert source["tree"] == "cbecbe96a730210e8060ad41b3f01305dfa90961"
    assert source["source_snapshot_sha256"] == "ae1550002f6d4893cab44afbcb2b442a8727bb4f46112bcb7ea3693874a91e64"
    assert source["snapshot_time"] == "startup" and not source["working_tree_dirty"] and source["source_files_count"] == 1134
    assert source["git_diff_sha256"] == hashlib.sha256(b"").hexdigest()
    assert source["pytest_case"] == "tests/test_ordered_node_sets.py::test_pinned_node_set_order_roundtrip"
    for path in ("examples/workflows/ordered_node_sets.py", "tests/test_ordered_node_sets.py",
                 "tools/verify_node_set_user_ids.py"):
        assert digest(ROOT / path) == source["source_lf_sha256"][path]
    assert OBS["initial_model_sha256"] == hashlib.sha256(fixture.SOURCE.encode("ascii")).hexdigest()
    assert OBS["program_lf_sha256"] == hashlib.sha256(fixture.PROGRAM.encode()).hexdigest()
    assert OBS["bundle_sha256"] == "196cf5fc467351823b6309d2558c0f25446b9c13ed2d28fa940d1dddce6f3e58"
    add, snapshot = OBS["cases"]
    assert add["kind"] == "*SET_NODE_ADD" and add["operation"] == fixture.OPERATIONS[2]
    assert snapshot["kind"] == "list" and snapshot["operation"] == dict(op="create_set", kind="node", sid=303,
                                                                       ids=[121, 37, 11, 89])
    assert snapshot["edit"]["input_sha256"] == OBS["operands"]["sha256"]
    assert snapshot["edit"]["set_ids"] == [101, 202] and not snapshot["edit"]["updates_with_operands"]
    assert len({c["edit"]["sha256"] for c in OBS["cases"]}) == len({c["save"]["save_job"] for c in OBS["cases"]}) == 2
    runs = [r for c in OBS["cases"] for r in c["native"]]
    assert len({r["job_id"] for r in runs}) == len(runs) == 8
    assert all(datetime.fromisoformat(a["finished_at"]) <= datetime.fromisoformat(b["started_at"])
               for a, b in zip(runs, runs[1:]))


@pytest.mark.parametrize("case", OBS["cases"], ids=lambda row: row["kind"])
def test_before_after_membership_and_order_are_independent(case):
    rows = case["native"]
    assert [j["phase"] for j in rows] == ["before", "before_save", "after_reopen", "after"]
    assert [j["action"] for j in rows] == [
        "execute_native_program", "inspect_model", "inspect_model", "execute_native_program"]
    assert case["save"]["native_jobs"] == [rows[1]["job_id"], rows[2]["job_id"]]
    assert rows[2]["raw_reopen"] and case["save"]["raw_reopen"] and not case["save"]["part_ids"]
    for job in rows:
        assert job["counts"] == {"nodes": 4, "elements": 0, "states": 1}
        assert job["file_version"] == "4.13.0.1" and job["executable_sha256"] == fixture.VERIFIED_BINARY_SHA256
        assert job["isolation"] == "windows_job" and job["arguments"] == ["c=commands.cfile", "-nographics"]
        assert job["input_sha256"] == case["edit"]["sha256"]
        assert job["config_unchanged"] and not job["diagnostics"]
        assert job["pid"] > 0 and job["returncode"] == 0 and job["graphics"] is job["timed_out"] is False
        assert all(re.fullmatch("[0-9a-f]{64}", job[k]) for k in (
            "commands_sha256", "engine_receipt_sha256", "manifest_sha256", "config_sha256"))
    first, last = rows[0], rows[-1]
    assert first["observed"] == last["observed"]
    assert first["raw_sha256"] == last["raw_sha256"]
    explicit = case["kind"] == "list"
    for captured in (first, last):
        raw = captured["observed"]
        assert hashlib.sha256(json.dumps(raw).encode("ascii")).hexdigest() == captured["raw_sha256"]
        checked = fixture.validate(raw)
        assert checked["registry_user_ids"] == [11, 37, 89, 121]
        s1, s2, union = checked["sets"]
        assert [s["sid"] for s in (s1, s2, union)] == [101, 202, 303]
        assert all(s["membership_equal"] for s in (s1, s2, union))
        assert s1["native_user_ids"] == [121, 37] and s2["native_user_ids"] == [11, 37, 89]
        assert union["definition_order_equal"] is explicit
        assert union["raw_ids_inset"] == ([4, 2, 1, 3] if explicit else [1, 2, 3, 4])
        assert union["native_user_ids"] == ([121, 37, 11, 89] if explicit else [11, 37, 89, 121])
