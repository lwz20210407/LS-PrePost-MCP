"""G03. Verify every before/after binary digest and keep both failed sessions separate."""

import hashlib
import json
import re
import struct
from pathlib import Path

from examples.workflows import selection_visibility as workflow

ROOT = Path(__file__).resolve().parents[1]
FILE = ROOT / "docs/decisions/evidence/g03-selection-visibility/observations.json"
DATA = json.loads(FILE.read_bytes())
RUNS = DATA["runs"]
SHELLS = [101, 102, 103, 104, 105, 106]
HIDDEN = {102, 103, 106}
SELECTED = {
    "disk": [4, 8, 12], "plane": [4, 8, 12], "part": [101, 102, 104, 105], "hidden": [103, 106],
    "active": [101, 102, 104, 105], "intersection": [102, 103], "save": [101, 105], "empty": [],
    "load": [101, 105], "set": [101, 102, 103], "topology": [101, 104, 105], "restored": [],
}


def h(raw):
    return hashlib.sha256(raw).hexdigest()


def flags(hidden):
    return h(b"".join(struct.pack("!BqB", 2, i, int(i not in hidden)) for i in SHELLS))


def test_413_build_source_changes_and_separate_closed_sessions():
    raw = FILE.read_bytes()
    assert h(raw.replace(b"\r\n", b"\n")) == "f05edf76eab1ea219b21553517aedf22d7f141f1c8ccb20ea86d13ff158c9db2"
    assert not re.search(rb"[A-Za-z]:[\\/]|\\\\|/Users/|/home/", raw)
    assert DATA["schema"] == 1 and DATA["task"] == "G03" and DATA["acceptance_changed"] is False
    assert [s["head"] for s in DATA["sources"]] == [
        "deaef99a682c7651efaa8f4e4de002248aa2d487", "612b716bdc6fc79ab7f228a440b8d74fa89a3c64",
        "28a911eff61df31a071fc56dd2dd4b21bf409e97"]
    assert [s["source_files"] for s in DATA["sources"]] == [1110, 1116, 1122]
    first, middle, last = [s["modules_sha256_lf"] for s in DATA["sources"]]
    assert first.keys() == middle.keys() == last.keys() and len(last) == 16
    assert {k for k in first if first[k] != middle[k]} == {
        "tests/test_selection_visibility_native.py", "examples/workflows/selection_visibility.py"}
    assert {k for k in middle if middle[k] != last[k]} == {
        "src/ls_prepost_mcp/engine/session.py", "src/ls_prepost_mcp/native/versions.py"}
    for name, token in last.items():
        assert token == h((ROOT / name).read_bytes().replace(b"\r\n", b"\n"))
    assert [r["source_index"] for r in RUNS] == [0, 1, 1, 2]
    assert [r["status"] for r in RUNS] == ["failed", "passed", "failed", "passed"]
    assert [r["profile"] for r in RUNS] == ["full", "full", "compact", "compact"]
    assert len({r["configuration_sha256"] for r in RUNS}) == 1
    assert all(len({r[k] for r in RUNS}) == 4 for k in ("private_desktop_sha256", "session", "runner_sha256"))
    assert {r["executable_sha256"] for r in RUNS} == {
        "ce76fdf75a2f14c0a3e94964809ddd178934d04381f7f31e1e1eb05592bd5414"}
    for r in RUNS:
        assert r["private_desktop"] and r["closed"] and r["configuration_source_unchanged"]
        assert r["process_pid"] > 0 and r["duration_seconds"] > 0
        assert r["version"] == "4.13" and r["file_version"] == r["fixed_file_version"] == "4.13.0.1"
        assert r["pytest_case"].endswith("::test_selection_keeps_blank_and_hidden_part_in_private_gui[" +
                                          r["profile"] + "]")
    jobs = [j["job"] for r in RUNS for j in r["native_requests"]]
    assert len(jobs) == len(set(jobs)) == 16 + 37 + 2 + 37


def test_embedded_selection_does_not_reveal_blank_shell_or_hidden_part():
    full, compact = RUNS[1::2]
    assert full["mesh_sha256"] == compact["mesh_sha256"]
    for run in (full, compact):
        assert run["host_query"]["model_sha256"] == h(workflow.fixture())
        assert run["host_query"]["selected_ids"] == SELECTED["disk"]
        assert run["readback_order"] == SHELLS and run["current_state"] == 1
        operations = {r["step"]: r for r in run["native_requests"]}
        assert len(operations) == 37
        measured = {s: r["visibility_sha256"] for s, r in operations.items() if "visibility_sha256" in r}
        assert len(measured) * len(SHELLS) == run["flags_collected"] == 180
        assert measured["blank-reveal"] == measured["unblank"] == flags(set())
        assert measured["blank"] == measured["unblank-reveal"] == flags({102})
        assert measured["set-inspect"] == measured["set-export"] == flags(HIDDEN)
        assert [r["step"] for r in run["selections"]] == list(SELECTED)
        for item in run["selections"]:
            name = item["step"]
            expected = flags(set() if name == "restored" else HIDDEN)
            assert item["selected_ids"] == SELECTED[name]
            assert item["job"] == operations[name]["job"]
            assert expected == measured[name + "-baseline"] == measured[name] == item["visibility_sha256"]
            assert item["command_sha256"] == operations[name]["command_sha256"]


def test_historical_client_argument_and_completion_read_failures_are_not_passes():
    first, blocked = RUNS[::2]
    assert first["failure"] == "TypeError" and first["argument"] == "operation"
    assert first["step"] == "intersection" and first["prior_operations"] == 8
    assert [q["step"] for q in first["selections"]] == list(SELECTED)[:5]
    assert all(q["visibility_sha256"] == flags(HIDDEN) for q in first["selections"])
    assert blocked["failure"] == "PermissionError" and blocked["errno"] == 13
    assert blocked["receipt"] == "complete.json" and blocked["engine_status"] == "unverified"
    assert blocked["prior_operations"] == 1 and blocked["selections"] == []
    assert blocked["submitted"] is True and blocked["replayed"] is False
    assert [q["step"] for q in blocked["native_requests"]] == ["open", "hide"]
    uid = blocked["native_requests"][-1]["job"]
    assert blocked["active_request"] == uid == "aa38b94116be4428871a866ab0f46dcb"
    assert blocked["readable_at_audit"] == dict(
        job_id=uid, ok=True, data=dict(visibility={"11": True, "22": False}, mode="hide", verified=True))
