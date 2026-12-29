"""P11: let a real second LS-PrePost process read an empty copy of a nonempty model."""

import asyncio
import hashlib
import json
from pathlib import Path

import pytest

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.server import build_server
from ls_prepost_mcp.service import Service


@pytest.mark.native
@pytest.mark.parametrize("profile", ["full", "compact"])
def test_failed_empty_reopen_reports_zero_nodes(pytestconfig, monkeypatch, profile):
    if not pytestconfig.getoption("--run-native"):
        pytest.skip("Explicit serial LS-PrePost run required")
    executable = pytestconfig.getoption("--native-executable")
    if not executable:
        pytest.fail("Set --native-executable")
    root = pytestconfig._native_root / profile
    source = root / "source"
    source.mkdir(parents=True)
    model = source / "main.k"
    original = b"*KEYWORD\r\n*NODE\r\n11,0,0,0\r\n12,1,0,0\r\n*END\r\n"
    empty = b"*KEYWORD\r\n*TITLE\r\nNo nodes in the saved copy\r\n*END\r\n"
    model.write_bytes(original)
    work = root / "work"
    server = build_server(Settings(work, Path(executable), (source,), timeout=120), tool_profile=profile)
    native = Service._native
    calls = []

    def inspect(service, action, parameters, model, raw_keyword_tree=False):
        path = Path(model)
        assert action == "inspect_model" and path.read_bytes() == original
        calls.append(raw_keyword_tree)
        if not raw_keyword_tree:
            assert path == source / "main.k"
            return native(service, action, parameters, model=model)
        assert path.resolve(strict=True) == path and path.is_relative_to((work / "jobs").resolve())
        assert path.stat().st_nlink == 1 and path.parent.name == "deck"
        # Restore the saved file before the service checks its hash, without altering either native reply.
        try:
            path.write_bytes(empty)
            return native(service, action, parameters, model=model, raw_keyword_tree=True)
        finally:
            path.write_bytes(original)

    monkeypatch.setattr(Service, "_native", inspect)
    inputs = dict(model=str(model), expected_counts={"nodes": 2, "elements": 0}, expected_part_ids=[])
    tool, args = "save_model", inputs
    if profile == "compact":
        tool = "lspp_run_operation"
        args = dict(operation="save_model", arguments=inputs, execution="direct")
    message, = asyncio.run(server.call_tool(tool, args))
    (root / "reply.json").write_text(message.text, encoding="utf8")
    result = json.loads(message.text)
    assert calls == [False, True]
    assert result["operation"] == "save_model" and result["status"] == "failed" and not result["artifacts"]
    job = work / "jobs" / result["job_id"]
    assert json.loads((job / "job.json").read_bytes())["result"] == result
    data = result["data"]
    saved = job / "deck" / "main.k"
    assert Path(data["main"]) == saved and saved.read_bytes() == model.read_bytes() == original
    assert data["differences"] == [{"phase": "after_reopen", "field": "nodes", "expected": 2, "actual": 0}]
    first, second = (data["observations"][key] for key in ("before_save", "after_reopen"))
    assert first["status"] == "succeeded" and first["counts"]["nodes"] == 2
    assert second["status"] == "failed" and second["counts"] == {"nodes": 0}
    assert second["input_open"]["normalized"] is False
    assert Path(second["input_open"]["resolved_main"]) == saved
    assert len({result["job_id"], first["job_id"], second["job_id"]}) == 3
    for record, raw in ((first, original), (second, empty)):
        folder = work / "jobs" / record["job_id"]
        child = json.loads((folder / "job.json").read_bytes())
        assert child["status"] == record["status"]
        assert child["process"]["pid"] > 0 and not child["process"]["graphics"]
        assert not child["process"]["timed_out"]
        if record is first:
            item, = child["inputs"]
            assert item == child["input"] and Path(item["path"]) == model
        else:
            item, = child["input_tree"]["files"]
            assert item["relative"] == saved.name
        assert item["sha256"] == hashlib.sha256(raw).hexdigest()
