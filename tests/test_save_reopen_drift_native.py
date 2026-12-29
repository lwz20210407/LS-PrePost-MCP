"""P11. Change only an owned INCLUDE while the real reopen reads it."""

import asyncio
import hashlib
import json
from pathlib import Path

import pytest

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.server import build_server
from ls_prepost_mcp.service import Service
from tests.test_save_model import deck

COUNTS = {"nodes": 4, "elements": 1}


def _different(name, files):
    if name == "nodes":
        return "nodes.k", files["nodes.k"] + b"5,2,2,0\r\n"
    lines = files["mesh.k"].decode("ascii").splitlines()
    assert lines[1] == "1,1,1,2,3,4" and lines[2:5] == ["*PART", "plate", "1,1,1"]
    if name == "elements":
        lines.insert(2, "2,1,1,3,4,4")
    else:
        assert name == "part_ids"
        lines[1], lines[4] = "1,7,1,2,3,4", "7,1,1"
    return "mesh.k", ("\n".join(lines) + "\n").encode("ascii")


def _read(folder):
    return {p.name: p.read_bytes() for p in folder.iterdir()}


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


@pytest.mark.native
@pytest.mark.parametrize("profile", ["full", "compact"])
@pytest.mark.parametrize("change", ["nodes", "elements", "part_ids"])
def test_save_reopen_detects_drift_in_the_written_include(pytestconfig, monkeypatch, profile, change):
    if not pytestconfig.getoption("--run-native"):
        pytest.skip("Explicit serial LS-PrePost run required")
    executable = pytestconfig.getoption("--native-executable")
    if not executable:
        pytest.fail("Set --native-executable")
    root = pytestconfig._native_root / f"{profile}-{change}"
    main = deck(root / "source")
    original = _read(main.parent)
    work = root / "work"
    server = build_server(Settings(work, Path(executable), (main.parent,), timeout=120), tool_profile=profile)
    native = Service._native
    calls = []
    name, altered = _different(change, original)
    assert altered != original[name]

    def reopen(service, action, parameters, model, raw_keyword_tree=False):
        assert action == "inspect_model"
        calls.append(raw_keyword_tree)
        if not raw_keyword_tree:
            assert Path(model) == main
            return native(service, action, parameters, model=model)
        copy = Path(model).parent
        assert copy.resolve().is_relative_to((work / "jobs").resolve())
        assert _read(copy) == original
        target = copy / name
        assert not target.is_symlink() and target.stat().st_nlink == 1
        assert target.resolve().parent == copy.resolve()
        # Restore the saved bytes before the final digest checks. The discrepancy
        # must come from the second process, with both native replies untouched.
        try:
            target.write_bytes(altered)
            return native(service, action, parameters, model=model, raw_keyword_tree=True)
        finally:
            target.write_bytes(original[name])

    monkeypatch.setattr(Service, "_native", reopen)
    args = dict(model=str(main), expected_counts=COUNTS, expected_part_ids=[1])
    tool = "save_model"
    if profile == "compact":
        args = dict(operation=tool, execution="direct", arguments=args)
        tool = "lspp_run_operation"
    message, = asyncio.run(server.call_tool(tool, args))
    result = json.loads(message.text)
    (root / "reply.json").write_text(message.text, encoding="utf8")
    (root / "change.json").write_text(json.dumps({
        "file": name, "before": _sha(original[name]), "during": _sha(altered),
        "restored": _sha((Path(result["data"]["main"]).parent / name).read_bytes()),
    }), encoding="utf8")
    assert calls == [False, True]
    assert result["operation"] == "save_model" and result["status"] == "failed"
    assert result["error"]["type"] == "ValueError" and not result["artifacts"]
    job = work / "jobs" / result["job_id"]
    assert json.loads((job / "job.json").read_bytes())["result"] == result
    data = result["data"]
    saved = Path(data["main"])
    assert saved == job / "deck" / "main.k"
    assert original == _read(main.parent) == _read(saved.parent)
    field = "part_ids" if change == "part_ids" else "counts"
    before_value = [1] if field == "part_ids" else COUNTS
    after_value = [7] if field == "part_ids" else {**COUNTS, change: COUNTS[change] + 1}
    assert data["differences"] == [dict(phase="after_reopen", field=field, expected=before_value, actual=after_value)]
    left, right = (data["observations"][k] for k in ("before_save", "after_reopen"))
    assert left["status"] == right["status"] == "succeeded"
    assert left["job_id"] != right["job_id"]
    assert right["input_open"]["normalized"] is False
    assert Path(right["input_open"]["resolved_main"]) == saved
    for obs, expected in ((left, before_value), (right, after_value)):
        assert obs["part_ids"] == (expected if field == "part_ids" else [1])
        assert {k: obs["counts"][k] for k in COUNTS} == (expected if field == "counts" else COUNTS)
