"""G03/A05. Tie original state selections to the observed native shell IDs."""
import hashlib
import json
import re
from datetime import datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "docs/decisions/evidence"
DATA = EV / "g03-native-shell-pick/observations.json"
RECORD = json.loads(DATA.read_bytes())
STATES = EV / "g03-part-scope/states.json"
EDITS = EV / "g03-feature-angle-edit-part-scope/observations.json"


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def test_preserve_the_measured_revision_and_upstream_identities():
    assert digest(DATA) == "0d3943c1420b05712af464c90276905b6e2867e8b934913e384d2b599a77a59a"
    assert RECORD["task"] == "G03.4" and RECORD["consumer"] == "A05" and not RECORD["solver_executed"]
    assert RECORD["states_sha256"] == digest(STATES) and RECORD["edits_sha256"] == digest(EDITS)
    source = RECORD["source"]
    assert source["snapshot_time"] == "post-run checkout audit"
    assert source["revision"] == "303c19be0410f8d78609d80cf772659cb6cea94a" and source["working_tree_dirty"] is False
    assert source["tree"] == "e76eb8f43cfd7bb9c2b3338411002ac3f36e5663" and source["source_files_count"] == 1130
    assert source["source_snapshot_sha256"] == "dddd99d22fe91e440790233a310d75098c5948e8bea036fbba91018ebf566ca0"
    assert source["git_diff_sha256"] == hashlib.sha256(b"").hexdigest()
    for name in ("examples/workflows/feature_angle_macro.py", "tests/test_feature_angle_macro.py"):
        assert source["source_lf_sha256"][name] == digest(ROOT / name)
    assert RECORD["driver_sha256"] == "7bbd617ede41f848bb147d484af696a1e4e70fee9478bd87a66b4e58fd25c9c0"
    bolt, hat = RECORD["cases"]
    assert [(r["scenario"], r["profile"]) for r in (bolt, hat)] == [("tight", "full"), ("hat", "compact")]
    assert datetime.fromisoformat(bolt["native"]["finished_at"]) <= datetime.fromisoformat(hat["native"]["started_at"])
    jobs = {jid for r in (bolt, hat) for jid in (r["state_job"], r["query"]["job_id"],
                                               r["prepared_job"], r["native"]["job_id"])}
    assert len(jobs) == 8 and all(re.fullmatch("[0-9a-f]{32}", jid) for jid in jobs)


@pytest.mark.parametrize("case", RECORD["cases"], ids=lambda r: r["scenario"])
def test_state_reference_pick_and_raw_readback(case):
    tag, profile = case["scenario"], case["profile"]
    uid, nodes, elements, states, files = {
        "tight": (200000, 2126, 1502, 102, 103), "hat": (1000001, 18446, 16168, 3, 2),
    }[tag]
    planned, = (r for r in json.loads(STATES.read_bytes())["cases"] if r["tag"] == tag)
    edit, = (r for r in json.loads(EDITS.read_bytes())["cases"] if r["tag"] == tag)
    prior = edit["runs"][profile]
    assert planned["runs"][profile] == prior["selection_jobs"]
    assert prior["selection_jobs"]["deformed"] == case["state_job"]
    assert prior["selection_sha256"] == case["selection_sha256"] and prior["status"] == "host_verified"
    assert edit["pick_shell"] == case["shell_id"] == uid and case["selected_alive"] is True
    assert edit["state"] == case["state"] == states and case["selected_count"] == 1
    assert edit["source_macro_sha256_lf"] == case["macro_sha256"]
    assert edit["compiled_sha256"] == case["compiled_sha256"]
    assert case["query"]["status"] == "partial" and case["query"]["count"] == 1
    assert any("material" in w.lower() for w in case["query"]["warnings"])
    assert case["family_count"] == files and case["counts"] == dict(nodes=nodes, elements=elements, states=states)
    assert case["selection"] == dict(count=1, user_ids=[uid])
    assert case["selection_text"].splitlines() == ["1", str(uid)]
    assert hashlib.sha256(case["selection_text"].encode("ascii")).hexdigest() == case["raw_selection_sha256"]
    job = case["native"]
    assert job["action"] == "execute_native_program" and job["file_version"] == "4.13.0.1"
    assert job["executable_sha256"] == "ce76fdf75a2f14c0a3e94964809ddd178934d04381f7f31e1e1eb05592bd5414"
    assert job["isolation"] == "windows_job" and job["arguments"] == ["c=commands.cfile", "-nographics"]
    assert not job["diagnostics"] and job["config_unchanged"] and job["graphics"] is job["timed_out"] is False
    assert job["pid"] > 0 and job["returncode"] == 0
