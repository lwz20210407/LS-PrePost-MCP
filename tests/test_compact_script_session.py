"""A05. Compact GUI routing must use the requested session and keep raw scripts explicit."""

from functools import wraps
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from ls_prepost_mcp.compact_server import CompactTools
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.operation_registry import WORKFLOW_ACTIONS
from ls_prepost_mcp.service import Service
from ls_prepost_mcp.workflow_runtime import operation_route

SCRIPT = {"language": "macro", "macro_name": "Inspect", "parameters": {"mstart": 53, "mend": 41},
          "code": (Path(__file__).parents[1] / "examples/native/part_sets/panel.mac").read_text(encoding="utf8")}


def setup_tools(tmp_path, monkeypatch, **state):
    calls = []
    metadata = dict(process_alive=True, state="ready", active_request=None)
    metadata.update(state)
    service = Service(Settings(tmp_path))

    def read(sid):
        calls.append(("read", sid))
        return metadata

    @wraps(service.run_script)
    def run(**arguments):
        calls.append(("script", arguments))
        return {"selected_session": arguments.get("session_id")}

    monkeypatch.setattr(service, "run_script", run)
    monkeypatch.setattr(service, "_session_manager", lambda: SimpleNamespace(read=read))
    return CompactTools(service), calls


@pytest.mark.parametrize("name", ["run_script", "script.run_script"])
def test_gui_schema_and_preview_are_side_effect_free(tmp_path, monkeypatch, name):
    tools, calls = setup_tools(tmp_path, monkeypatch)
    schema = tools.lspp_describe_operation(name, "gui", "sid")
    assert schema["route"] == "session" and schema["method"] == "run_script"
    fields = schema["input_schema"]["properties"]
    assert {"language", "code", "parameters", "macro_name", "outputs", "expected_counts"} <= fields.keys()
    assert {"context", "session_id", "launch_mode", "macro_pick_jobs", "model", "file_type"}.isdisjoint(fields)
    result = tools.lspp_run_operation(name, SCRIPT, "gui", "sid", preview=True)
    assert not result["executed"] and result["route"] == "session"
    assert not calls and not list(tmp_path.iterdir())


@pytest.mark.parametrize("forbidden", [
    {"session_id": "other"}, {"context": "batch"}, {"context": "session"}, {"model": "alt.k"},
    {"launch_mode": "runc"}, {"macro_pick_jobs": {"N1": "a" * 32}}, {"language": "other"},
])
def test_gui_does_not_accept_duplicate_or_batch_arguments(tmp_path, monkeypatch, forbidden):
    tools, calls = setup_tools(tmp_path, monkeypatch)
    with pytest.raises(ValidationError):
        tools.lspp_run_operation("run_script", {**SCRIPT, **forbidden}, "gui", "sid")
    assert not calls


@pytest.mark.parametrize("metadata", [
    {"process_alive": False}, {"state": "closed"}, {"active_request": {"job_id": "busy"}},
])
def test_dead_closed_and_busy_sessions_never_fall_back_to_batch(tmp_path, monkeypatch, metadata):
    tools, calls = setup_tools(tmp_path, monkeypatch, **metadata)
    with pytest.raises(RuntimeError, match="no batch fallback"):
        tools.lspp_run_operation("run_script", SCRIPT, "gui", "sid")
    assert calls == [("read", "sid")]


def test_single_session_dispatch_does_not_change_direct_or_workflow_policy(tmp_path, monkeypatch):
    tools, calls = setup_tools(tmp_path, monkeypatch)
    assert "run_script" not in WORKFLOW_ACTIONS
    with pytest.raises(ValueError, match="Unsupported workflow action"):
        operation_route(tools.service, "run_script", "sid")
    with pytest.raises(ValueError, match="explicit session_id"):
        tools.lspp_run_operation("run_script", SCRIPT, "gui")
    explicit = dict(SCRIPT, session_id="sid", context="session")
    assert tools.lspp_run_operation("run_script", SCRIPT, "gui", "sid") == {"selected_session": "sid"}
    assert calls == [("read", "sid"), ("script", explicit)]
    direct = tools.lspp_describe_operation("run_script")["input_schema"]["properties"]
    assert {"session_id", "context", "model", "launch_mode", "macro_pick_jobs"} <= direct.keys()
    assert tools.lspp_run_operation("run_script", explicit, "direct") == {"selected_session": "sid"}
    assert tools.lspp_run_operation("run_script", SCRIPT, "direct") == {"selected_session": None}
    assert calls[2:] == [("script", explicit), ("script", SCRIPT)]


def test_real_service_rejects_macro_before_native_dispatch(tmp_path, monkeypatch):
    service = Service(Settings(tmp_path))
    monkeypatch.setattr(service, "_session_manager", lambda: SimpleNamespace(
        read=lambda sid: dict(process_alive=True, state="ready")))
    monkeypatch.setattr(service, "execute_native_program", lambda *a, **kw: pytest.fail("unexpected native request"))
    with pytest.raises(ValueError, match="(?i)line"):
        CompactTools(service).lspp_run_operation(
            "run_script", dict(SCRIPT, code="*macro begin Inspect\npause\n*macro end"), "gui", "sid",
        )
