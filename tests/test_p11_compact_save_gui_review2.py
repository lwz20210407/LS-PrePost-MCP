"""Offline review2 tests: compact save_model (and service-only workflow ops) must reject execution='gui'."""
from __future__ import annotations

from functools import wraps
from types import SimpleNamespace

import pytest

from ls_prepost_mcp.compact_server import CompactTools
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.operation_registry import resolve_operation
from ls_prepost_mcp.service import Service


def _stub_service(tmp_path, monkeypatch, *, session_ready: bool = True):
    service = Service(Settings(tmp_path))
    calls: dict[str, list] = {
        "save_model": [],
        "native": [],
        "session_read": [],
        "gui_session_action": [],
        "set_gui_display": [],
        "extract_native_binout_curve": [],
        "validate_model_references": [],
    }

    def fail_native(*args, **kwargs):
        calls["native"].append((args, kwargs))
        raise AssertionError("Offline compact test must never invoke native execution")

    @wraps(service.save_model)
    def stub_save_model(model: str, expected_counts=None, expected_part_ids=None):
        calls["save_model"].append((model, expected_counts, expected_part_ids))
        return {"status": "succeeded", "operation": "save_model", "model": model}

    def stub_session_read(sid: str):
        calls["session_read"].append(sid)
        return dict(process_alive=session_ready, state="ready" if session_ready else "closed")

    def stub_gui_action(sid: str, action: str, arguments: dict):
        calls["gui_session_action"].append((sid, action, arguments))
        return {"status": "succeeded", "route": "session_native", "action": action}

    @wraps(service.set_gui_display)
    def stub_set_gui_display(session_id: str, **kwargs):
        calls["set_gui_display"].append((session_id, kwargs))
        return {"status": "succeeded", "route": "session", "session_id": session_id}

    @wraps(service.extract_native_binout_curve)
    def stub_binout_curve(path: str, branch: str, quantity: str, units: str,
                          entity_id=None, session_id=None):
        calls["extract_native_binout_curve"].append(
            (path, branch, quantity, units, entity_id, session_id)
        )
        return {"status": "succeeded", "route": "optional", "session_id": session_id}

    @wraps(service.validate_model_references)
    def stub_validate_refs(model: str):
        calls["validate_model_references"].append(model)
        return {"status": "succeeded", "operation": "validate_model_references", "model": model}

    monkeypatch.setattr(service, "_native", fail_native)
    monkeypatch.setattr(service, "save_model", stub_save_model)
    monkeypatch.setattr(service, "_session_manager", lambda: SimpleNamespace(read=stub_session_read))
    monkeypatch.setattr(service, "gui_session_action", stub_gui_action)
    monkeypatch.setattr(service, "set_gui_display", stub_set_gui_display)
    monkeypatch.setattr(service, "extract_native_binout_curve", stub_binout_curve)
    monkeypatch.setattr(service, "validate_model_references", stub_validate_refs)
    return service, CompactTools(service), calls


@pytest.mark.parametrize("operation", ["save_model", "model.save_model"])
def test_compact_save_model_rejects_gui_describe_and_run_before_batch_fallback(
    tmp_path, monkeypatch, operation
):
    record = resolve_operation(operation)
    assert record.name == "save_model" and record.session_route is None

    _, compact, calls = _stub_service(tmp_path, monkeypatch, session_ready=True)
    args = {"model": "deck.k"}

    with pytest.raises(ValueError, match="(?i)gui"):
        compact.lspp_describe_operation(operation, execution="gui", session_id="live-gui")

    with pytest.raises(ValueError, match="(?i)gui"):
        compact.lspp_run_operation(operation, args, execution="gui", session_id="live-gui", preview=True)

    with pytest.raises(ValueError, match="(?i)gui"):
        compact.lspp_run_operation(operation, args, execution="gui", session_id="live-gui", preview=False)

    with pytest.raises(ValueError, match="session_id"):
        compact.lspp_run_operation(operation, args, execution="gui", session_id=None, preview=False)

    assert not calls["save_model"], f"Silent batch fallback invoked save_model: {calls['save_model']}"
    assert not calls["native"]
    assert not calls["session_read"]
    assert not calls["gui_session_action"]
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("operation", ["save_model", "model.save_model"])
def test_compact_save_model_direct_route_remains_unaffected(tmp_path, monkeypatch, operation):
    _, compact, calls = _stub_service(tmp_path, monkeypatch)
    args = {"model": "deck.k"}

    described = compact.lspp_describe_operation(operation, execution="direct")
    assert described["execution"] == "direct"
    assert described["route"] == "direct"
    assert described["method"] == "save_model"
    assert "model" in described["input_schema"]["properties"]

    planned = compact.lspp_run_operation(operation, args, execution="direct", preview=True)
    assert planned["status"] == "planned"
    assert planned["executed"] is False
    assert planned["route"] == "direct"
    assert not calls["save_model"]

    with pytest.raises(ValueError, match="context session_id"):
        compact.lspp_run_operation(operation, args, execution="direct", session_id="live-gui")

    executed = compact.lspp_run_operation(operation, args, execution="direct", preview=False)
    assert executed["status"] == "succeeded"
    assert calls["save_model"] == [("deck.k", None, None)]
    assert not calls["native"]
    assert not calls["session_read"]
    assert not list(tmp_path.iterdir())


def test_compact_other_service_only_workflow_op_rejects_gui_without_fallback(tmp_path, monkeypatch):
    record = resolve_operation("validate_model_references")
    assert record.workflow is True and record.session_route is None

    _, compact, calls = _stub_service(tmp_path, monkeypatch, session_ready=True)
    args = {"model": "deck.k"}

    with pytest.raises(ValueError, match="(?i)gui"):
        compact.lspp_describe_operation("validate_model_references", execution="gui", session_id="live-gui")
    with pytest.raises(ValueError, match="(?i)gui"):
        compact.lspp_run_operation(
            "validate_model_references", args, execution="gui", session_id="live-gui", preview=True
        )
    with pytest.raises(ValueError, match="(?i)gui"):
        compact.lspp_run_operation(
            "validate_model_references", args, execution="gui", session_id="live-gui", preview=False
        )
    assert not calls["validate_model_references"]
    assert not calls["session_read"]


def test_compact_legitimate_gui_routes_remain_supported(tmp_path, monkeypatch):
    _, compact, calls = _stub_service(tmp_path, monkeypatch, session_ready=True)

    # 1. session_route == "native" -> route.kind == "session_native"
    plate_args = dict(nx=2, ny=2, size=[1.0, 1.0], units="mm")
    plate_desc = compact.lspp_describe_operation("create_shell_plate", execution="gui", session_id="sid-1")
    assert plate_desc["route"] == "session_native"
    assert compact.lspp_run_operation(
        "create_shell_plate", plate_args, execution="gui", session_id="sid-1", preview=True
    )["route"] == "session_native"
    plate_res = compact.lspp_run_operation(
        "create_shell_plate", plate_args, execution="gui", session_id="sid-1", preview=False
    )
    assert plate_res["status"] == "succeeded"
    assert calls["gui_session_action"] == [("sid-1", "create_shell_plate", plate_args)]

    # 2. session_route == "session" -> route.kind == "session"
    disp_args = dict(view="front")
    disp_desc = compact.lspp_describe_operation("set_gui_display", execution="gui", session_id="sid-2")
    assert disp_desc["route"] == "session"
    assert "session_id" not in disp_desc["input_schema"]["properties"]
    assert compact.lspp_run_operation(
        "set_gui_display", disp_args, execution="gui", session_id="sid-2", preview=True
    )["route"] == "session"
    disp_res = compact.lspp_run_operation(
        "set_gui_display", disp_args, execution="gui", session_id="sid-2", preview=False
    )
    assert disp_res["status"] == "succeeded"
    assert calls["set_gui_display"] == [("sid-2", disp_args)]

    # 3. session_route == "optional" -> route.kind == "session"
    binout_args = dict(path="binout0000", branch="glstat", quantity="total_energy", units="J")
    binout_desc = compact.lspp_describe_operation(
        "extract_native_binout_curve", execution="gui", session_id="sid-3"
    )
    assert binout_desc["route"] == "session"
    assert "session_id" not in binout_desc["input_schema"]["properties"]
    assert compact.lspp_run_operation(
        "extract_native_binout_curve", binout_args, execution="gui", session_id="sid-3", preview=True
    )["route"] == "session"
    binout_res = compact.lspp_run_operation(
        "extract_native_binout_curve", binout_args, execution="gui", session_id="sid-3", preview=False
    )
    assert binout_res["status"] == "succeeded"
    assert calls["extract_native_binout_curve"] == [
        ("binout0000", "glstat", "total_energy", "J", None, "sid-3")
    ]
    assert not calls["native"]
    assert not list(tmp_path.iterdir())
