"""A responsive window cannot certify that a failed panel action has stopped."""
import json

import pytest

import ls_prepost_mcp.sessions as sessions
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.jobs import atomic_json
from ls_prepost_mcp.service import Service


def pending_failure(tmp_path, monkeypatch):
    manager = sessions.Sessions(Settings(tmp_path, timeout=0.01))
    sid, rid = "a" * 32, "b" * 32
    directory = manager.directory(sid) / "requests" / rid
    directory.mkdir(parents=True)
    checkpoint = tmp_path / "trusted.k"
    checkpoint.write_bytes(b"*KEYWORD\n*END\n")
    manager.save(sid, dict(session_id=sid, process=dict(pid=123, create_time=1, exe="owned"),
        state="uncertain", dirty=True, model_kind="keyword", active_request=rid,
        last_checkpoint=str(checkpoint), engine_transport="win32"))
    atomic_json(directory / "request.json", dict(job_id=rid, action="gui_mesh_state", host_preparation=True))
    atomic_json(directory / "host-preparation-failed.json", dict(job_id=rid, phase="host_preparation",
        dispatch_submitted=False, error=dict(type="RuntimeError", message="Apply outcome is unknown")))
    monkeypatch.setattr(sessions, "alive", lambda identity: True)
    return manager, sid, rid, directory, checkpoint


def test_responsive_gui_cannot_release_live_host_failure(tmp_path, monkeypatch):
    manager, sid, rid, directory, checkpoint = pending_failure(tmp_path, monkeypatch)
    calls = []

    class ResponsiveTransport:
        def __init__(self, pid):
            calls.append("transport")

        def probe_idle(self):
            calls.append("WM_NULL")
            return dict(pid=123, responsive=True, enabled=True, probe="WM_NULL")

        def submit(self, command):
            pytest.fail("Recovery must never dispatch or replay a command")

    monkeypatch.setattr(sessions, "WindowsCommandTransport", ResponsiveTransport)
    result = Service(manager.settings).recover_gui_session(sid)
    assert result["active_request"] == rid, "A window response is not an Apply completion receipt"
    assert result["state"] == "uncertain" and result["dirty"] and result["requires_host_validation"]
    assert result["recovery_probe"]["status"] == "blocked" and result["recovery_probe"]["reason"]
    assert result["host_error"]["message"] == "Apply outcome is unknown"
    assert result["last_checkpoint"] == str(checkpoint)
    assert calls == [], "The conservative recovery gate needs no Windows interaction"
    assert not (directory / "complete.json").exists() and not (directory / "recovery.json").exists()


def test_live_failure_retry_never_replays_or_replaces_checkpoint(tmp_path, monkeypatch):
    manager, sid, rid, directory, checkpoint = pending_failure(tmp_path, monkeypatch)
    original = {path: path.read_bytes() for path in
        (directory / "request.json", directory / "host-preparation-failed.json", checkpoint)}
    monkeypatch.setattr(sessions, "WindowsCommandTransport", lambda pid: pytest.fail("No Windows interaction"))
    service = Service(manager.settings)
    for _ in range(2):
        result = service.recover_gui_session(sid)
        assert result["active_request"] == rid and result["recovery_probe"]["status"] == "blocked"
        assert result["dispatch_submitted"] is False and result["requires_host_validation"]
        assert manager.read(sid)["last_checkpoint"] == str(checkpoint)
        with pytest.raises(RuntimeError, match="outstanding request"):
            manager.dispatch(sid, "gui_mesh_state", {})
    assert all(path.read_bytes() == content for path, content in original.items())
    assert json.loads((directory / "recovery-probe.json").read_text())["status"] == "blocked"
    assert not (directory / "complete.json").exists() and not (directory / "recovery.json").exists()


def test_exited_host_failure_clears_without_win32(tmp_path, monkeypatch):
    manager, sid, _, directory, checkpoint = pending_failure(tmp_path, monkeypatch)
    monkeypatch.setattr(sessions, "alive", lambda identity: False)
    monkeypatch.setattr(sessions, "WindowsCommandTransport", lambda pid: pytest.fail("Exited identity probe"))
    result = Service(manager.settings).recover_gui_session(sid)
    assert result["active_request"] is None and result["state"] == "exited"
    assert result["last_checkpoint"] == str(checkpoint) and result["requires_host_validation"]
    assert json.loads((directory / "recovery.json").read_text())["replayed"] is False
    assert not (directory / "complete.json").exists()
