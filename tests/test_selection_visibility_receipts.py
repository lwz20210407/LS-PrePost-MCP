"""G03. Verify every before/after binary digest and keep both failed sessions separate."""

import hashlib
import json
import re
import struct
from pathlib import Path

from examples.workflows import selection_visibility as workflow
from tests.embedded_registry_evidence import before_registry_guards
from tests.version_policy_evidence import assert_version_extension

ROOT = Path(__file__).resolve().parents[1]
FILE = ROOT / "docs/decisions/evidence/g03-selection-visibility/observations.json"
DATA = json.loads(FILE.read_bytes())
RUNS = DATA["runs"]
REPLAY_FILE = ROOT / "docs/decisions/evidence/g03-selection-visibility-replay/observations.json"
REPLAY = json.loads(REPLAY_FILE.read_bytes())
FRESH = REPLAY["runs"]
UPDATED_FILE = REPLAY_FILE.with_name("commands-68.json")
UPDATED = json.loads(UPDATED_FILE.read_bytes())
LATEST = UPDATED["runs"]
ALL_RUNS = RUNS + FRESH + LATEST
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
    fresh = REPLAY_FILE.read_bytes()
    assert h(fresh.replace(b"\r\n", b"\n")) == "498a79bf426fd58d0ef3d4f2d6491db3c944132b20ceced8d8a4f1afac1aa855"
    assert not re.search(rb"[A-Za-z]:[\\/]|\\\\|/Users/|/home/", fresh)
    assert REPLAY["prior_sha256_lf"] == h(raw.replace(b"\r\n", b"\n"))
    assert REPLAY["schema"] == 2 and REPLAY["task"] == "G03"
    assert REPLAY["solver"] is False and REPLAY["acceptance_changed"] is False
    source, = REPLAY["sources"]
    assert source["head"] == "2a91a89bf9e564de1b195dd596504977e2ff23c8"
    assert source["tree"] == "bd1e41974920e775540117d5e71dfe08d2fd0cd9"
    assert source["snapshot"] == "73fee832ebf9d0da33d45e742324b205d192739b3e9d9381b0d41f87367272bd"
    assert source["source_files"] == 1202
    current = source["modules_sha256_lf"]
    assert last.keys() == current.keys()
    changed = "src/ls_prepost_mcp/sessions.py"
    assert {name for name in last if last[name] != current[name]} == {changed}
    assert last[changed] == "3efa073e68a257564272e73f7686794dccaa9085d073edff99eadbdee3d4e0c3"
    assert current[changed] == "03051d1097a07393307904a9e85f824e582eb59f2081cd2021da0256a797b91a"
    # Bind the recorded build policy and the subsequent GUI-only addition separately.
    assert "src/ls_prepost_mcp/native/versions.py" in current
    raw_update = UPDATED_FILE.read_bytes()
    assert h(raw_update.replace(b"\r\n", b"\n")) == "1c7530227b0f91116389674bacd7456491fa3985b0be0b92191cd32223a00578"
    assert not re.search(rb"[A-Za-z]:[\\/]|\\\\|/Users/|/home/", raw_update)
    assert UPDATED["prior_sha256_lf"] == h(fresh.replace(b"\r\n", b"\n"))
    assert UPDATED["schema"] == 2 and UPDATED["task"] == "G03"
    assert UPDATED["solver"] is False and UPDATED["acceptance_changed"] is False
    latest, = UPDATED["sources"]
    assert latest["head"] == "ee5d35c810e1eec60c47a9795940f082dfe33741"
    assert latest["tree"] == "887b47436ef1bd6127a2e9150dc469e8d9575bd4"
    assert latest["snapshot"] == "ed28089a392dc5788946f3130206c792a36ac8d4b289a4563983f5d060fa86e1"
    assert latest["source_files"] == 1333
    modules = latest["modules_sha256_lf"]
    assert current.keys() == modules.keys()
    assert {k for k in modules if current[k] != modules[k]} == {
        "src/ls_prepost_mcp/embedded.py", "src/ls_prepost_mcp/native/commands.py",
        "src/ls_prepost_mcp/native/versions.py",
    }
    policy = "src/ls_prepost_mcp/native/versions.py"
    assert_version_extension(ROOT / policy, current[policy])
    for name, token in modules.items():
        assert token == h(before_registry_guards(ROOT / name))
    assert [r["source_index"] for r in LATEST] == [0, 0]
    assert [r["status"] for r in LATEST] == ["passed", "passed"]
    assert [r["profile"] for r in LATEST] == ["full", "compact"]
    assert [r["source_index"] for r in RUNS] == [0, 1, 1, 2]
    assert [r["status"] for r in RUNS] == ["failed", "passed", "failed", "passed"]
    assert [r["profile"] for r in RUNS] == ["full", "full", "compact", "compact"]
    assert [r["source_index"] for r in FRESH] == [0, 0]
    assert [r["status"] for r in FRESH] == ["passed", "passed"]
    assert [r["profile"] for r in FRESH] == ["full", "compact"]
    assert len({r["configuration_sha256"] for r in ALL_RUNS}) == 1
    assert all(len({r[k] for r in ALL_RUNS}) == 8 for k in ("private_desktop_sha256", "session", "runner_sha256"))
    assert {r["executable_sha256"] for r in ALL_RUNS} == {
        "ce76fdf75a2f14c0a3e94964809ddd178934d04381f7f31e1e1eb05592bd5414"}
    for r in ALL_RUNS:
        assert r["private_desktop"] and r["closed"] and r["configuration_source_unchanged"]
        assert r["process_pid"] > 0 and r["duration_seconds"] > 0
        assert r["version"] == "4.13" and r["file_version"] == r["fixed_file_version"] == "4.13.0.1"
        assert r["pytest_case"].endswith("::test_selection_keeps_blank_and_hidden_part_in_private_gui[" +
                                          r["profile"] + "]")
    jobs = [j["job"] for r in ALL_RUNS for j in r["native_requests"]]
    assert len(jobs) == len(set(jobs)) == 16 + 37 + 2 + 37 + 4 * 37


def test_embedded_selection_does_not_reveal_blank_shell_or_hidden_part():
    for run in RUNS[1::2] + FRESH + LATEST:
        assert run["mesh_sha256"] == RUNS[1]["mesh_sha256"]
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


def test_ready_notification_and_repeated_workflow_observations():
    native = {j["job"] for r in ALL_RUNS for j in r["native_requests"]}
    host = {r["host_query"]["job"] for r in RUNS[1::2] + FRESH + LATEST}
    assert len(host) == 6 and host.isdisjoint(native)
    assert set(REPLAY["scripts"]) == {"ledger.py", "ref.py", "visibility35.py"}
    assert set(UPDATED["scripts"]) == {"ledger.py", "ref.py", "visibility68.py"}
    for key in ("ready_sha256", "initialize_sha256", "capture_sha256"):
        assert len({r[key] for r in FRESH + LATEST}) == 4
        assert all(re.fullmatch("[0-9a-f]{64}", r[key]) for r in FRESH + LATEST)
    for old, new in zip(RUNS[1::2] + FRESH, FRESH + LATEST, strict=True):
        assert new["ready_pending"] is False
        ready = json.dumps({"session_id": new["session"], "pid": new["process_pid"]})
        assert h(ready.encode("ascii")) == new["ready_sha256"]
        for a, b in zip(old["native_requests"], new["native_requests"], strict=True):
            assert (a["step"], a["action"]) == (b["step"], b["action"])
            assert a.get("visibility_sha256") == b.get("visibility_sha256")
            assert a["command_sha256"] != b["command_sha256"]
            assert a["reply_sha256"] != b["reply_sha256"]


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
