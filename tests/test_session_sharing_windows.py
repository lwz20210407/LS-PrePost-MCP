"""G03.5 exercise Windows sharing violations against an actual published GUI receipt."""

import ctypes
import json
import sys
import time
from types import SimpleNamespace

import pytest

from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.engine import SessionEngine, SessionJob
from ls_prepost_mcp.engine import session as session_module


@pytest.mark.skipif(sys.platform != "win32", reason="Requires Windows file sharing modes")
@pytest.mark.parametrize("release_on", [1, 4, None])
def test_denied_completion_read_never_reissues_the_native_selection(tmp_path, monkeypatch, release_on):
    from ctypes import wintypes as w

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, w.LPVOID, w.DWORD, w.DWORD, w.HANDLE]
    kernel.CreateFileW.restype = w.HANDLE
    kernel.CloseHandle.argtypes = [w.HANDLE]
    kernel.CloseHandle.restype = w.BOOL
    receipt = tmp_path / "complete.json"
    payload = dict(job_id=tmp_path.name, ok=True, data=dict(selected=[101], visible=[101, 104, 105]))
    events = []
    handle = None

    def release():
        nonlocal handle
        assert handle is not None and kernel.CloseHandle(handle)
        handle = None

    def submit():
        nonlocal handle
        events.append("submit")
        pending = receipt.with_suffix(".tmp")
        pending.write_text(json.dumps(payload), encoding="utf8")
        pending.replace(receipt)
        # GENERIC_READ, no sharing, OPEN_EXISTING. Only this test's own file is locked.
        value = kernel.CreateFileW(str(receipt), 0x80000000, 0, None, 3, 0, None)
        if value == w.HANDLE(-1).value:
            raise ctypes.WinError(ctypes.get_last_error())
        handle = value
        with pytest.raises(PermissionError) as denied:
            receipt.read_text(encoding="utf8")
        assert denied.value.errno == 13

    def retry(delay):
        assert 0 < delay <= .05 and handle is not None
        events.append("retry")
        if events.count("retry") == release_on:
            release()
        time.sleep(delay)

    def verify(reply):
        events.append("verify")
        assert reply == payload
        return JobResult(operation="gui_selection", job_id=tmp_path.name, status="succeeded")

    monkeypatch.setattr(session_module, "time", SimpleNamespace(monotonic=time.monotonic, sleep=retry))
    try:
        outcome = SessionEngine().run(SessionJob("gui_selection", tmp_path, 10., submit, lambda: True, verify))
        if release_on is None:
            assert events == ["submit"] + ["retry"] * 4
            assert outcome.status == "unverified" and outcome.error["type"] == "PermissionError"
            assert outcome.data["replayed"] is False
        else:
            assert events == ["submit"] + ["retry"] * release_on + ["verify"]
            assert outcome.status == "succeeded"
    finally:
        if handle is not None:
            release()
    assert json.loads(receipt.read_bytes()) == payload
