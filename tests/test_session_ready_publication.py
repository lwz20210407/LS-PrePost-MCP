"""Exercise the generated GUI bootstrap with no native library, window or process."""

import builtins
import json
import os
import runpy
import sys
from types import SimpleNamespace

import pytest

from ls_prepost_mcp import sessions


def bootstrap(tmp_path, monkeypatch, transport="win32"):
    class Captured(Exception):
        pass

    def intercept(*args, **kwargs):
        raise Captured

    settings = SimpleNamespace(workspace=tmp_path, native_executable=lambda: tmp_path / "unused.exe")
    monkeypatch.setattr(sessions, "os", SimpleNamespace(name="nt"))
    monkeypatch.setattr(sessions, "subprocess", SimpleNamespace(Popen=intercept, DEVNULL=None))
    monkeypatch.setattr(sessions, "native_environment", lambda *_: ({}, {}))
    monkeypatch.setattr(sessions, "require_capability", lambda *_: None)
    monkeypatch.setattr(sessions, "WindowsCommandTransport", lambda _: SimpleNamespace(require_interactive_desktop=lambda: None))
    with pytest.raises(Captured):
        sessions.Sessions(settings).start(transport=transport)
    folder, = (tmp_path / "sessions").iterdir()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(builtins, "_lspp_mcp_session", None, raising=False)
    monkeypatch.setitem(sys.modules, "LsPrePost", SimpleNamespace(execute_command=lambda _: None))
    return folder, folder / "initialize.py"


@pytest.mark.parametrize("interrupt", [False, True], ids=["complete", "interrupted"])
def test_win32_ready_is_invisible_until_complete(tmp_path, monkeypatch, interrupt):
    folder, script = bootstrap(tmp_path, monkeypatch)
    marker = folder / "ready.json"
    original = json.dump
    observed = []

    def publish(obj, stream):
        observed.append(obj)
        assert not marker.exists()
        if interrupt:
            stream.write("{")
            stream.flush()
            assert not marker.exists()
            raise OSError("interrupted publication")
        original(obj, stream)
        stream.flush()
        assert not marker.exists()

    monkeypatch.setattr(json, "dump", publish)
    if interrupt:
        with pytest.raises(OSError, match="interrupted publication"):
            runpy.run_path(str(script))
        assert not marker.exists()
    else:
        runpy.run_path(str(script))
        assert json.loads(marker.read_bytes()) == observed[0]
        assert not (folder / "ready.json.new").exists()
    assert observed == [{"session_id": folder.name, "pid": os.getpid()}]
    assert builtins._lspp_mcp_session == folder.name


def test_queue_bridge_owns_its_readiness_marker(tmp_path, monkeypatch):
    folder, script = bootstrap(tmp_path, monkeypatch, "queue")
    calls = []
    original = runpy.run_path

    def bridge(path):
        assert path == str(folder / "queue-bridge.py")
        return {"run": lambda *args: calls.append(args)}

    monkeypatch.setattr(runpy, "run_path", bridge)
    original(str(script))
    assert len(calls) == 1 and calls[0][:2] == (str(folder), folder.name)
    assert len(calls[0][2]) == 64
    assert not list(folder.glob("ready.json*"))
