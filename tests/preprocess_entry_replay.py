"""Join the original unchanged stdio records to a second pair of isolated MCP workspaces."""

import hashlib
import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HEAD = "e2d2d955d80acf9cccbd96d9871aa30ef209c9cc"
TREE = "576dbf519536ddabd1978c8104509c5c2a1095e9"
SNAPSHOT = "161e6cceee604cae07299cf59851a2c5bffb7addd3d077eb8d6e87eafa89b5a8"


def _digest(data):
    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()


def _sources(revision, files):
    """Resolve all recorded bytes from the measured revision in a single Git subprocess."""
    names = list(files)
    requests = "".join(f"{revision}:{path}\n" for path in names).encode()
    blobs = subprocess.check_output(["git", "cat-file", "--batch"], input=requests, cwd=ROOT, timeout=30)
    for name in names:
        header, blobs = blobs.split(b"\n", 1)
        _, kind, size = header.split()
        assert kind == b"blob"
        end = int(size)
        assert _digest(blobs[:end]) == files[name] and blobs[end:end + 1] == b"\n", name
        blobs = blobs[end + 1:]
    assert blobs == b""


def check_host_replay(path, expected, original, category):
    raw = path.read_bytes()
    assert _digest(raw) == expected
    new = json.loads(raw)
    assert new["schema"] == original["schema"] == 1
    assert category in ("profiles", "runs")
    loads = category == "profiles"
    if loads:
        prior, current = original["source_files"], new["source_files"]
        previous_head = original["head"]
        assert (new["head"], new["tree"], new["snapshot"], new["source_count"]) == (HEAD, TREE, SNAPSHOT, 1240)
        assert len(current) == 10
        variable = {"head", "tree", "snapshot", "source_files", "source_count", "drivers",
                    "context_sha256", "completion_sha256", "profiles"}
        manifest_key, response_key = "job_sha256", "reply_sha256"
    else:
        prior, current = original["source"]["files"], new["source"]["files"]
        previous_head = original["source"]["head"]
        assert new["source"] == dict(head=HEAD, tree=TREE, snapshot=SNAPSHOT, count=1240, dirty=False, files=current)
        assert len(current) == 12
        variable = {"source", "completion_sha256", "runs"}
        manifest_key, response_key = "manifest_sha256", "response_sha256"
    assert original.keys() == new.keys()
    assert {key for key in new if new[key] != original[key]} == variable
    assert current.keys() == prior.keys()
    assert {k for k in current if current[k] != prior[k]} == {
        "src/ls_prepost_mcp/domain/model/operations.py", "src/ls_prepost_mcp/model_target_tools.py"}
    _sources(previous_head, prior)
    _sources(HEAD, current)
    if loads:
        _load_reference_replay(path.with_name("reference-replay.json"), new, original)
    else:
        for name, value in current.items():
            assert _digest((ROOT / name).read_bytes()) == value, name

    assert set(new[category]) == {"full", "compact"}
    assert new["native"] is False and new["transport"] == "stdio"
    fields = {"request_sha256", response_key, "job_id", manifest_key}
    ids, jobs, requests = set(), set(), set()
    for profile, run in new[category].items():
        old = original[category][profile]
        assert {**run, "calls": old["calls"], "summary_sha256": old["summary_sha256"]} == old
        assert run["summary_sha256"] != old["summary_sha256"]
        assert run["calls"].keys() == old["calls"].keys()
        for label, call in run["calls"].items():
            before = old["calls"][label]
            assert call.keys() == before.keys()
            # Saved jobs have new UUIDs. For direct checks only diagnostics with
            # absolute deck locations change after relocating the workspace.
            changed = {"request_sha256"}
            if "job_id" in call:
                changed = fields
            elif loads and label in {"collision", "unresolved"}:
                changed.add(response_key)
            assert {k for k in call if call[k] != before[k]} == changed, label
            for key in ("request_sha256", response_key):
                assert re.fullmatch("[0-9a-f]{64}", call[key])
            requests.update((call["request_sha256"], before["request_sha256"]))
            if "job_id" in call:
                assert re.fullmatch("[0-9a-f]{32}", call["job_id"])
                assert re.fullmatch("[0-9a-f]{64}", call[manifest_key])
                jobs.update((call[manifest_key], before[manifest_key]))
                ids.update((call["job_id"], before["job_id"]))
    assert len(requests) == (76 if loads else 340)
    assert len(ids) == len(jobs) == (60 if loads else 204)


def _load_reference_replay(path, previous, original):
    """Check the later duplicate diagnostics on the same 38 host requests."""
    raw = path.read_bytes()
    assert _digest(raw) == "66a1fe1f22da3c93a6455058fa597718ecd6758166e8b6827c7e05ce8e8a1dfe"
    new = json.loads(raw)
    assert new["schema"] == 2 and new["source_count"] == 1282
    assert new["head"] == "a443cb2110d84ec6e51b8ea3cbd551f17d9368cd"
    assert new["tree"] == "44c2ceabddab922de1da85e5093cf109f612443e"
    assert new["snapshot"] == "c1d1535d233ce516cdb6c4f7da41403715ca8322be6e16b8d8b1044e1c5c260e"
    assert new.keys() == previous.keys()
    assert {k for k in new if new[k] != previous[k]} == {
        "schema", "head", "tree", "snapshot", "source_count", "source_files", "drivers",
        "context_sha256", "completion_sha256", "profiles",
    }
    measured = new["source_files"]
    assert measured.keys() == previous["source_files"].keys()
    assert {k for k in measured if measured[k] != previous["source_files"][k]} == {
        "src/ls_prepost_mcp/domain/model/operations.py",
        "src/ls_prepost_mcp/domain/model/references.py",
        "src/ls_prepost_mcp/model_target_tools.py",
        "src/ls_prepost_mcp/server.py",
    }
    _sources(new["head"], measured)
    for name, value in measured.items():
        assert _digest((ROOT / name).read_bytes()) == value, name

    other = json.dumps([previous, original])
    ids, jobs, requests = set(), set(), set()
    assert new["profiles"].keys() == previous["profiles"].keys()
    for label, run in new["profiles"].items():
        older = previous["profiles"][label]
        assert {**run, "calls": older["calls"], "summary_sha256": older["summary_sha256"]} == older
        assert run["summary_sha256"] != older["summary_sha256"]
        assert run["calls"].keys() == older["calls"].keys()
        for key, item in run["calls"].items():
            old = older["calls"][key]
            assert old.keys() <= item.keys()
            for name in ("request_sha256", "reply_sha256"):
                assert re.fullmatch("[0-9a-f]{64}", item[name])
            assert item["request_sha256"] not in other
            requests.add(item["request_sha256"])
            changed = {"request_sha256", "reply_sha256"}
            if "job_id" in old:
                assert item.keys() == old.keys()
                changed.update(("job_id", "job_sha256"))
                assert re.fullmatch("[0-9a-f]{32}", item["job_id"])
                assert re.fullmatch("[0-9a-f]{64}", item["job_sha256"])
                assert item["job_id"] not in other and item["job_sha256"] not in other
                ids.add(item["job_id"])
                jobs.add(item["job_sha256"])
            else:
                # A curve becomes used once the valid load is added. The initial
                # unused-curve check now fails without an objective input defect.
                assert item.keys() - old.keys() == {"complete", "unused", "failed_checks"}
                assert item["complete"] is True and item["ok"] == (key in ("input", "readback"))
                assert item["unused"] == dict(section=[], material=[], eos=[], hourglass=[],
                                              curve=[] if key == "readback" else [1])
                assert item["failed_checks"] == {
                    "input": ["unused_definitions"], "readback": [],
                    "collision": ["objective_defects", "unused_definitions", "defect:duplicate_ids"],
                    "unresolved": ["objective_defects", "unused_definitions", "defect:dangling_references"],
                }[key]
                assert item["check_status"] == ("failed" if item["failed_checks"] else "passed")
                if key == "input":
                    changed.add("check_status")
            assert {k for k in old if old[k] != item[k]} == changed, key
    assert len(ids) == len(jobs) == 30 and len(requests) == 38
