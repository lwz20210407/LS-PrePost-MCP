"""Session-scoped LS-PrePost orientation bookmarks with exact snapshot comparison."""

import hashlib
import re
import uuid
from pathlib import Path

from .jobs import check_artifact, fingerprint
from .native.versions import require_capability
from .view_state import canonical, compare_png_pixels, preset_path


def _binding(meta, session_id):
    if (meta.get("engine_transport") != "win32" or meta.get("state") != "ready"
            or meta.get("active_request") or meta.get("process_alive") is not True
            or meta.get("session_id") != session_id or not meta.get("model_generation")):
        raise ValueError("Native views require a ready, owned Win32 session with a loaded model")
    executable = meta["executable"]
    path = Path(executable["path"])
    if fingerprint(path) != executable:
        raise ValueError("Session executable changed")
    build = require_capability(path, "visible_graphics")
    if build["file_version"] != "4.13.0.1" or build["version_source"] != "file_version_resource" or build["resource_conflict"]:
        raise ValueError("Native view recall requires the verified 4.13.0.1 Win32 build")
    return {key: meta[key] for key in ("session_id", "model_generation", "model_kind", "executable", "process")}


def _digest(value):
    return hashlib.sha256(canonical(value).encode("utf8")).hexdigest()


def _snapshot(root, job_id, sha):
    if not isinstance(job_id, str) or not re.fullmatch("[a-f0-9]{32}", job_id):
        raise ValueError("Invalid native view request identity")
    path = root / "requests" / job_id / "snapshot.png"
    if path.resolve() != path or not sha or check_artifact(path, "png")["sha256"] != sha:
        raise ValueError("Native view snapshot changed or escaped its request")
    return path


def _check_record(root, record, name, binding):
    if not isinstance(record, dict):
        raise ValueError("Unknown native view")
    body = dict(record)
    digest = body.pop("payload_sha256", None)
    if digest != _digest(body) or body.get("binding") != binding or body.get("name") != name:
        raise ValueError("Native view was edited or belongs to a different model, session or build")
    if not isinstance(body.get("token"), str) or not re.fullmatch("V[0-9a-f]{20}", body["token"]):
        raise ValueError("Invalid native view token")
    return _snapshot(root, body["request_id"], body["png_sha256"])


def named_view(manager, session_id, name, *, save):
    """Run under the session lock. Only an internal identifier enters the native command."""
    root = manager.directory(session_id)
    key = preset_path(root / "native_views", name).stem
    meta = manager.read(session_id)
    binding = _binding(meta, session_id)
    views = meta.get("native_views", {})
    if save:
        if key in views and views[key]["binding"]["model_generation"] == binding["model_generation"]:
            raise ValueError("Native view name already exists")
        token = "V" + uuid.uuid4().hex[:20]
        command = "view create " + token
    else:
        record = views.get(key)
        original = _check_record(root, record, name, binding)
        command = "view select " + record["token"] + " 0 0 1"
    args = dict(commands=[command], state=None, capture=True)
    reply = manager.dispatch(session_id, "gui_display", args, artifacts=(("snapshot.png", "png"),))
    data = dict(context="session", session_id=session_id, name=name, commands=[command],
                operation="create" if save else "select", native_camera_readback=False,
                camera_state="unverified", restore_color=False, restore_appearance=False)
    if reply["status"] != "succeeded":
        return reply, data
    try:
        if reply["session_id"] != session_id or reply["data"]["applied_commands"] != [command]:
            raise ValueError("Wrong native view receipt")
        item, = reply["artifacts"]
        path = _snapshot(root, reply["request_id"], item["sha256"])
        if item["kind"] != "png" or Path(item["path"]) != path or item["size"] != path.stat().st_size:
            raise ValueError("Unexpected native view artifact")
        current = manager.read(session_id)
        if _binding(current, session_id) != binding:
            raise ValueError("Session identity changed during native view operation")
        if save:
            body = dict(binding=binding, name=name, token=token, request_id=reply["request_id"],
                        png_sha256=item["sha256"])
            current.setdefault("native_views", {})[key] = dict(body, payload_sha256=_digest(body))
            manager.save(session_id, current)
            data.update(camera_state="create_submitted", reference_request_id=reply["request_id"])
        else:
            comparison = compare_png_pixels(original, path)
            if [i["file_sha256"] for i in comparison["images"]] != [record["png_sha256"], item["sha256"]]:
                raise ValueError("View image changed during comparison")
            data.update(reference_request_id=record["request_id"], comparison=comparison)
            if not comparison["identical"]:
                raise ValueError("View image differs. Check scene visibility, state, appearance and viewport size")
            data["camera_state"] = "matching_snapshot"
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return dict(reply, status="failed", error=dict(type="native_view_verification", message=str(exc))), data
    return reply, data
