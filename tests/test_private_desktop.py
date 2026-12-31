"""A private graphics request must never launch on the current desktop."""

import os
import subprocess
import sys
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from ls_prepost_mcp.engine import BatchEngine, BatchJob, batch, desktop, windows_job
from ls_prepost_mcp.engine.processes import OwnedProcess


@pytest.mark.parametrize("graphics, private", [(False, True), (True, 1), (True, "yes"), (True, None)])
def test_private_mode_is_explicit(tmp_path, graphics, private):
    with pytest.raises(ValueError, match="private desktop"):
        BatchJob(tmp_path / "exe", tmp_path / "c", tmp_path, 5, graphics, private_desktop=private)


@pytest.mark.parametrize("mode", ["ok", "missing", "open", "spawn", "close", "timeout", "headless", "visible"])
def test_launch_and_cleanup_order(tmp_path, monkeypatch, mode):
    events = []
    isolated = mode not in ("headless", "visible")
    name = "LSPP_" + "4" * 32

    @contextmanager
    def create():
        events.append("create")
        if mode == "open":
            raise OSError("open")
        try:
            yield None if mode == "missing" else name
        finally:
            events.append("close")
            if mode == "close":
                raise OSError("close")

    @contextmanager
    def launch(args, **options):
        events.append("launch")
        assert args[-1] == ("-nographics" if mode == "headless" else "w=1024x768")
        assert options.get("desktop") == (name if isolated else None)
        if mode == "spawn":
            raise OSError("spawn")
        proc = MagicMock(pid=101, returncode=0)
        proc.communicate.return_value = (b"", b"")
        if mode == "timeout":
            proc.communicate.side_effect = [subprocess.TimeoutExpired(args, 1), (b"", b"")]
        try:
            yield SimpleNamespace(process=proc, mechanism="test", stop=lambda: events.append("stop"))
        finally:
            events.append("reap")

    monkeypatch.setattr(batch, "private_desktop", create)
    monkeypatch.setattr(batch, "OwnedProcess", launch)
    monkeypatch.setattr(batch, "native_environment", lambda *a, **kw: ({}, {}))
    monkeypatch.setattr(batch, "require_capability", lambda *a: {})
    run = BatchEngine().run(BatchJob(tmp_path / "exe", tmp_path / "c", tmp_path, 5, mode != "headless",
                                     private_desktop=isolated))
    assert run.status == ("unverified" if mode in ("ok", "visible", "headless") else "failed")
    if mode == "open":
        assert events == ["create"]
    elif mode == "missing":
        assert events == ["create", "close"]
    elif mode == "spawn":
        assert events == ["create", "launch", "close"]
    elif not isolated:
        assert events == ["launch", "reap"] and "private_desktop" not in run.data
    else:
        assert run.data["private_desktop"] is True
        assert events == ["create", "launch", *(["stop"] if mode == "timeout" else []), "reap", "close"]


@pytest.mark.parametrize("value", ["", "default", "LSPP_" + "a" * 31, "LSPP_" + "\\" * 32, True])
def test_reject_foreign_desktop_names(value, monkeypatch):
    monkeypatch.setattr(windows_job, "_api", lambda: None)
    with pytest.raises(ValueError, match="isolated job"):
        windows_job.create_in_job(1, "never", "", None, None, 0, None, [], desktop=value)


def test_generated_desktops_are_unique_and_handles_close_on_failure(monkeypatch):
    api = MagicMock()
    api.CreateDesktopW.return_value = 77
    monkeypatch.setattr(desktop, "_api", lambda: api)
    with desktop.private_desktop() as first:
        with pytest.raises(RuntimeError, match="inner"), desktop.private_desktop() as second:
            assert first != second
            raise RuntimeError("inner")
    assert api.CloseDesktop.call_count == 2
    api.CloseDesktop.assert_called_with(77)
    for args, _ in api.CreateDesktopW.call_args_list:
        assert args[0] in (first, second) and args[1:] == (None, None, 0, 0x83, None)


@pytest.mark.skipif(os.name != "nt", reason="Windows desktop assignment")
def test_child_reports_its_own_desktop_name(tmp_path):
    # The child inspects only its own thread. No interactive windows or LS-PrePost.
    code = """
import ctypes as c
api = c.WinDLL("user32", use_last_error=True)
api.GetThreadDesktop.restype = c.c_void_p
handle = api.GetThreadDesktop(c.WinDLL("kernel32").GetCurrentThreadId())
buf = c.create_unicode_buffer(256)
n = c.c_uint32()
if not api.GetUserObjectInformationW(c.c_void_p(handle), 2, buf, c.sizeof(buf), c.byref(n)):
    raise c.WinError(c.get_last_error())
print(buf.value)
"""
    with desktop.private_desktop() as name:
        with OwnedProcess([sys.executable, "-I", "-c", code], desktop=name, cwd=tmp_path,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE) as owned:
            output, error = owned.process.communicate(timeout=15)
            assert not owned.process.returncode and not error
            assert output.decode("ascii").strip() == name
    assert owned.job.handle is None
