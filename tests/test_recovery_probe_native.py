"""Real owned Renumber Apply followed by conservative recovery and fresh reopen.

The injected error occurs after BM_CLICK returns. This does not observe an
Apply-busy interval or certify that native background work has finished.
"""
import hashlib
import json
import os
import time
from pathlib import Path

import pytest

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.service import Service
from ls_prepost_mcp.sessions import alive
from ls_prepost_mcp.windows_transport import WindowsCommandTransport
from tests.test_save_model_native import installation as installation

pytestmark = [pytest.mark.native, pytest.mark.gui]


def test_owned_gui_apply_failure_stays_blocked_then_fresh_checkpoint_reopens(installation, pytestconfig, monkeypatch):
    if not pytestconfig.getoption("--native-gui") or os.environ.get("LSPP_ALLOW_GUI") != "1":
        pytest.skip("Requires a new authorized unlocked GUI window; --native-gui and LSPP_ALLOW_GUI=1")
    executable, binary, config_sha = installation
    root = pytestconfig._native_root / "apply-failure-recovery"
    root.mkdir()
    service = Service(Settings(root / "work", executable, (root,), timeout=90))
    model = root / "source.k"
    model.write_bytes(b"*KEYWORD\n*NODE\n1,0,0,0\n2,1,0,0\n3,1,1,0\n4,0,1,0\n"
                      b"*ELEMENT_SHELL\n1,1,1,2,3,4\n*PART\nplate\n1,1,1\n"
                      b"*SECTION_SHELL\n1,2\n1,1,1,1\n*MAT_ELASTIC\n1,1,100,0.3\n*END\n")
    started = service.start_gui_session()
    sid = started["session_id"]
    owned = [sid]
    events = []
    real_click = WindowsCommandTransport._click_panel_control

    def fail_after_real_apply(transport, title, control_id, caption=None):
        real_click(transport, title, control_id, caption)
        if (title, control_id, caption) == ("Renumber", 10041, "Apply"):
            events.append(dict(actual_apply_bm_click_returned=True, monotonic=time.monotonic()))
            raise RuntimeError("Owned diagnostic after actual Renumber Apply returned")

    try:
        opened = service.open_in_gui_session(sid, str(model))
        assert opened["status"] == "succeeded", opened
        before = service.inspect_gui_mesh(sid, include_entities=True)
        assert before["status"] == "succeeded", before
        manager = service._session_manager()
        monkeypatch.setattr(WindowsCommandTransport, "_click_panel_control", fail_after_real_apply)
        failed = service.renumber_gui_entities(sid, "node", 101, check_references=False)
        assert failed["status"] == "uncertain" and len(events) == 1, failed
        request_id = manager.read(sid)["active_request"]
        checkpoint = Path(manager.read(sid)["last_checkpoint"])
        checkpoint_sha = hashlib.sha256(checkpoint.read_bytes()).hexdigest()
        request_dir = manager.directory(sid) / "requests" / request_id
        marker = (request_dir / "host-preparation-failed.json").read_bytes()
        assert not (request_dir / "complete.json").exists()
        recovered = service.recover_gui_session(sid)
        assert recovered["active_request"] == request_id and recovered["state"] == "uncertain"
        assert recovered["requires_host_validation"] and recovered["dispatch_submitted"] is False
        assert recovered["recovery_probe"]["status"] == "blocked"
        assert (request_dir / "host-preparation-failed.json").read_bytes() == marker
        assert hashlib.sha256(checkpoint.read_bytes()).hexdigest() == checkpoint_sha
        assert not (request_dir / "complete.json").exists()
        closed = service.close_gui_session(sid, save_checkpoint=False)
        assert closed["state"] == "closed" and not alive(started["process"]), closed
        fresh = service.start_gui_session()
        owned.append(fresh["session_id"])
        assert fresh["process"] != started["process"]
        reopened = service.open_in_gui_session(fresh["session_id"], str(checkpoint))
        assert reopened["status"] == "succeeded", reopened
        after = service.inspect_gui_mesh(fresh["session_id"], include_entities=True)
        assert after["status"] == "succeeded", after
        for key in ("nodes", "elements", "part_ids"):
            assert after["data"][key] == before["data"][key], key
        context = pytestconfig._native_identity
        (root / "verified.json").write_text(json.dumps(dict(actual_git_revision=context["actual_git_head"],
            working_tree_dirty=context["working_tree_dirty"], git_diff_sha256=context["git_diff_sha256"],
            executable=binary, source_config_sha256=config_sha, events=events,
            original_process=started["process"], fresh_process=fresh["process"],
            checkpoint_sha256=checkpoint_sha,
            recovery_probe=recovered["recovery_probe"], model_state=recovered["state"],
            busy_apply_observed=False,
            scope="Actual panel Apply returned, host failure retained, explicit owned close and fresh trusted reopen; Apply-busy interval unobserved"),separators=(",", ":"))+"\n",encoding="utf8")
    finally:
        for owned_sid in reversed(owned):
            assert service.close_gui_session(owned_sid, save_checkpoint=False)["state"] == "closed"
