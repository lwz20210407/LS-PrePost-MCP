"""G01 session ownership, scope, exact recall and stale image refusal."""

import copy
import re
import uuid

import pytest
from PIL import Image

from ls_prepost_mcp import native_views
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.jobs import check_artifact, fingerprint
from ls_prepost_mcp.native import versions
from ls_prepost_mcp.service import Service
from ls_prepost_mcp.sessions import Sessions

SESSION = "a" * 32
SAVE = dict(save_native_view_name="Bracket_1")
RECALL = dict(restore_native_view_name="Bracket_1")


@pytest.fixture
def scene(tmp_path, monkeypatch):
    service = Service(Settings(tmp_path))
    manager = Sessions(service.settings)
    directory = manager.directory(SESSION)
    directory.mkdir(parents=True)
    exe = directory / "owned.exe"
    exe.write_bytes(b"owned")
    state = dict(session_id=SESSION, state="ready", process_alive=True, engine_transport="win32",
                 process=dict(pid=123), executable=fingerprint(exe), model_generation="first", model_kind="keyword")
    build = dict(file_version="4.13.0.1", version_source="file_version_resource", resource_conflict=False)
    def graphics(path, capability):
        assert path == exe and capability == "visible_graphics"
        return build

    monkeypatch.setattr(versions, "require_capability", graphics)
    monkeypatch.setattr(service, "_session_manager", lambda: manager)
    monkeypatch.setattr(manager, "read", lambda sid: copy.deepcopy(state))
    monkeypatch.setattr(manager, "save", lambda sid, meta: state.update(meta))
    calls = []
    options = {}

    def dispatch(sid, action, params, *, artifacts):
        assert sid == SESSION and action == "gui_display"
        assert (directory / "request.lock").is_file()
        assert params["state"] is None and params["capture"] is True
        assert artifacts == (("snapshot.png", "png"),)
        command, = params["commands"]
        calls.append(command)
        job = uuid.uuid4().hex
        if options.get("fail"):
            return dict(status="failed", request_id=job, error=dict(message="native refusal"))
        image = Image.new("RGB", (48, 48))
        image.putpixel((7, 17), (options.get("red", 100), 0, 0))
        path = directory / "requests" / job / "snapshot.png"
        path.parent.mkdir(parents=True)
        image.save(path)
        state["last_response"] = job
        return dict(session_id=sid, request_id=job, status="succeeded",
                    data=dict(applied_commands=options.get("echo", [command])),
                    artifacts=[check_artifact(path, "png")])

    monkeypatch.setattr(manager, "dispatch", dispatch)

    def invoke(**params):
        result = service.set_view(context="session", session_id=SESSION, **params)
        JobResult.model_validate(result)
        return result

    return invoke, state, calls, options, build


def test_native_bookmark_selects_only_orientation_and_compares_pixels(scene):
    invoke, state, calls, options, build = scene
    result = invoke(**SAVE)
    assert result["status"] == "succeeded" and result["data"]["camera_state"] == "create_submitted"
    assert state["last_response"] == result["job_id"]
    assert re.fullmatch(r"view create V[0-9a-f]{20}", calls[0])
    view = invoke(**RECALL)
    assert view["status"] == "succeeded" and view["data"]["native_camera_readback"] is False
    assert view["data"]["comparison"]["differing_pixels"] == 0
    assert view["data"]["reference_request_id"] == result["job_id"]
    assert calls[1] == "view select " + calls[0].split()[2] + " 0 0 1"
    assert view["artifacts"][0]["verification"] == "verified"
    options["red"] = 101
    moved = invoke(**RECALL)
    assert moved["status"] == "failed" and moved["data"]["comparison"]["differing_pixels"] == 1
    assert moved["error"]["type"] == "native_view_verification"


@pytest.mark.parametrize("kwargs", [
    RECALL, dict(save_native_view_name="../escape"), dict(save_native_view_name="name\nexit"),
    dict(save_native_view_name="con"), dict(save_native_view_name=""),
    dict(SAVE, **RECALL), dict(SAVE, capture=False), dict(SAVE, fit=True), dict(SAVE, pan_xy=[0, 0]),
    dict(SAVE, save_preset_name="a"), dict(RECALL, restore_preset_name="a"), dict(RECALL, view="front"),
])
def test_invalid_view_combination_never_reaches_gui(scene, kwargs):
    invoke, _, calls, _, _ = scene
    with pytest.raises(ValueError):
        invoke(**kwargs)
    assert not calls


def test_native_bookmarks_have_no_batch_scope(tmp_path):
    with pytest.raises(ValueError, match="GUI session"):
        Service(Settings(tmp_path)).set_view(model="fixture.k", **SAVE)


@pytest.mark.parametrize("change", [
    dict(engine_transport="queue"), dict(process_alive=False), dict(active_request="existing"),
    dict(state="uncertain"), dict(model_generation=None), dict(session_id="b" * 32),
])
def test_refuse_unowned_uncertain_or_headless_session(scene, change):
    invoke, state, calls, _, _ = scene
    state.update(change)
    with pytest.raises(ValueError):
        invoke(**SAVE)
    assert not calls


@pytest.mark.parametrize("change", [dict(file_version="4.12.0.1"), dict(resource_conflict=True),
                                     dict(file_version="4.13.0.2"), dict(file_version=None),
                                     dict(file_version="4.14.0.1"), dict(version_source="path_hint"),
                                     dict(version_source="configured_label")])
def test_refuse_unverified_build(scene, change):
    invoke, _, calls, _, build = scene
    build.update(change)
    with pytest.raises(ValueError):
        invoke(**SAVE)
    assert not calls


@pytest.mark.parametrize("change", ["process", "model", "file", "token", "digest"])
def test_changed_identity_refuses_before_dispatch(scene, change):
    invoke, state, calls, _, _ = scene
    saved = invoke(**SAVE)
    record = state["native_views"]["bracket_1"]
    if change == "model":
        state.update(model_generation="reopened")
    elif change == "process":
        state["process"]["pid"] += 1
    elif change == "token":
        record["token"] = "x\nexit"
        record.pop("payload_sha256")
        record["payload_sha256"] = native_views._digest(record)
    elif change == "file":
        from pathlib import Path

        Path(saved["artifacts"][0]["path"]).write_bytes(b"")
    else:
        record["payload_sha256"] = "0" * 64
    with pytest.raises(ValueError):
        invoke(**RECALL)
    assert len(calls) == 1


def test_save_is_exclusive_in_model_generation(scene):
    invoke, state, calls, _, _ = scene
    invoke(**SAVE)
    with pytest.raises(ValueError, match="already exists"):
        invoke(save_native_view_name="bracket_1")
    state.update(model_generation="second")
    assert invoke(**SAVE)["status"] == "succeeded"
    assert len(set(calls)) == 2


@pytest.mark.parametrize("option", [dict(fail=True), dict(echo=["view create other"])])
def test_native_failure_or_mismatched_receipt_leaves_no_bookmark(scene, option):
    invoke, state, calls, options, _ = scene
    options.update(option)
    assert invoke(**SAVE)["status"] == "failed"
    assert "native_views" not in state and len(calls) == 1
