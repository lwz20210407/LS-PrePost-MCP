"""G01 set_view target tool over the existing gui_display session route and prepared batch programs."""

import hashlib
from typing import Literal

from pydantic import StrictFloat

from .core.contracts import Artifact, CheckResult, JobResult
from .fringe_tools import FringeTools
from .jobs import fingerprint, now
from .movie_tools import MovieTools
from .native import commands as nc
from .view_state import VIEW_FRAME, PresetBinding, ViewRequest, load_preset, preset_path, save_preset

BACKEND = "lsprepost"
SELECTOR_CENTERING_GAP = ("Selector centering requires a batch keyword model, parallel projection without pan, "
                          "and a reference Selector with validity=all. Node, shell and solid selections require "
                          "the optional PyDYNA reader and exact coverage of complete shell or solid parts. "
                          "Existing sessions are never isolated.")


def _complete_parts(deck, entity, selected, elements, families):
    """A part visibility command must never enlarge an entity selection."""
    import numpy as np

    if not selected.size or any(b.name.startswith("*ELEMENT") and b.name not in {"*ELEMENT_SHELL", "*ELEMENT_SOLID"}
                                for b in deck.iter_blocks()):
        return []
    # Keep only parts whose every element belongs to the selection. For nodes
    # another part may share a boundary without belonging to the selection.
    candidate, excluded, rows = set(), set(), []
    for family, (keyword, width) in families.items():
        ids, pids, corners = elements(deck, keyword, width)
        if entity == "node":
            belongs = np.isin(corners, selected)
            if family == "shell" and len(corners):
                belongs[:, 3] |= corners[:, 3] == 0
            keep = belongs.all(axis=1)
            members = corners
        else:
            keep = np.isin(ids, selected) if family == entity else np.zeros(len(ids), dtype=bool)
            members = ids
        candidate.update(np.unique(pids[keep]).tolist())
        excluded.update(np.unique(pids[~keep]).tolist())
        rows.append((pids, members))
    parts = sorted(candidate - excluded)
    if not 1 <= len(parts) <= 16:
        return []
    actual = np.unique(np.concatenate([members[np.isin(pids, parts)].ravel() for pids, members in rows]))
    if entity == "node":
        actual = actual[actual != 0]
    return parts if np.array_equal(selected, actual) else []


def _center_parts(source, sha256, selector):
    """Resolve visible geometry in exactly the flattened bytes bound to this view."""
    from .domain.model import KeywordDeck, SourceFile
    from .domain.model.basic_elements import named_elements_available, read_standard_elements
    from .domain.model.geometry import elements
    from .domain.model.selectors import ELEMENTS, resolve

    deck = KeywordDeck(SourceFile.read(source), [], max_files=1, network=False, max_references=0)
    if deck.includes or hashlib.sha256(deck.main.original).hexdigest() != sha256:
        raise ValueError("Selector centering requires one unchanged flattened keyword file")
    refs = deck.references(False)
    if refs.duplicates():
        raise ValueError("Duplicate definitions prevent unambiguous part centering")
    if selector.entity_type == "part":
        parts = resolve(deck, selector).tolist()
    else:
        if not named_elements_available():
            return []
        parts = _complete_parts(deck, selector.entity_type, resolve(deck, selector), elements, ELEMENTS)
        if not parts:
            return []
        if not set(parts) <= refs.defined.get("part", set()):
            raise ValueError("Selected geometry must belong to defined parts")
        return parts
    if not 1 <= len(parts) <= 16 or not set(parts) <= refs.defined.get("part", set()):
        raise ValueError("Selector must identify 1 to 16 defined parts")
    read_elements = elements if named_elements_available() else read_standard_elements
    missing = set(parts)
    for keyword, width in ELEMENTS.values():
        missing.difference_update(read_elements(deck, keyword, width)[1])
    if missing:
        raise ValueError(f"Centering requires shell or solid elements in each selected part: {sorted(missing)}")
    return parts


def _result(status, data, **fields):
    return JobResult(operation="set_view", status=status, backend=BACKEND, data=data, **fields).model_dump(mode="json")


def _fit_interior(item):
    """Detect an empty perspective frame even if native axes are drawn in a corner."""
    from io import BytesIO
    from pathlib import Path

    import numpy as np
    from PIL import Image

    raw = Path(item["path"]).read_bytes()
    if len(raw) != item["size"] or hashlib.sha256(raw).hexdigest() != item["sha256"]:
        raise ValueError("Perspective view PNG changed after native validation")
    with Image.open(BytesIO(raw)) as image:
        if image.format != "PNG":
            raise ValueError("Perspective view requires a PNG")
        width, height = image.size
        # Exclude the axis legend and title. A uniform center is inconclusive,
        # even when an enlarged face may fill it. A textured center alone is
        # never evidence of a specific camera pose or part selection.
        x, y = width // 10, height // 10
        rgba = np.asarray(image.convert("RGBA"))[y:height-y, x:width-x]
        visible = rgba[:, :, 3] != 0
        for channel in range(3):
            values = rgba[:, :, channel]
            if values.min(where=visible, initial=255) < values.max(where=visible, initial=0):
                return True
        return False


def _artifact(item):
    return Artifact(path=item["path"], kind=item["kind"], sha256=item["sha256"], size_bytes=item["size"],
                    verification="verified")


class ViewTools(FringeTools, MovieTools):
    def _view_presets(self):
        return self.settings.workspace / "view_presets"

    def set_view(
        self,
        context: Literal["batch", "session"] = "batch",
        session_id: str | None = None,
        model: str | None = None,
        file_type: Literal["keyword", "d3plot"] = "keyword",
        view: Literal["isometric", "top", "bottom", "front", "back", "left", "right"] | None = None,
        projection: Literal["parallel", "perspective"] | None = None,
        rotation_xyz_degrees: list[StrictFloat] | None = None,
        zoom_scale: StrictFloat | None = None,
        pan_xy: list[StrictFloat] | None = None,
        fit: bool = False,
        center_on: dict | None = None,
        save_preset_name: str | None = None,
        restore_preset_name: str | None = None,
        capture: bool = True,
        execute: bool = False,
        save_native_view_name: str | None = None,
        restore_native_view_name: str | None = None,
    ) -> dict:
        """G01: apply a standard view, projection, incremental global XYZ rotation, fit and absolute native zoom and pan.

        In batch with explicit projection, fit or center_on defaults to native zoom 1. Larger zoom_scale
        values show a wider field of view. Explicit zoom and pan can move geometry outside the image.
        center_on fits 1–16 reference parts in a flattened keyword file (parallel projection, no pan).
        With PyDYNA, a node, shell or solid Selector can also identify complete parts in a standard
        shell/solid deck. Partial parts are rejected. Other parts are shown again and can occlude the target.
        Batch prepares a cfile by default. execute=True runs it once in an isolated headless process and
        returns a PNG. Session uses an existing GUI without starting one. Named presets store requests
        bound to model and build. In an owned 4.13.0.1 Win32 session, save_native_view_name bookmarks the
        current orientation without new camera instructions. Use restore_native_view_name on its own to
        apply that orientation and compare the PNG exactly. Leave scene, state and viewport unchanged.
        Neither command reads the camera matrix or restores color or appearance. Returns JobResult/v1.
        """
        if context not in ("batch", "session") or type(capture) is not bool or type(execute) is not bool:
            raise ValueError("context must be batch or session; capture and execute must be Boolean")
        if context == "session" and (not session_id or model is not None or execute):
            raise ValueError("Session context requires an existing session_id, no batch model and no execute flag")
        if context == "batch" and (session_id is not None or not model):
            raise ValueError("Batch context requires model and no session_id")
        if context == "batch" and not capture:
            raise ValueError("A batch view only has an effect through a captured PNG")
        if file_type not in ("keyword", "d3plot"):
            raise ValueError("file_type must be keyword or d3plot")
        camera = dict(view=view, projection=projection, rotation_xyz_degrees=rotation_xyz_degrees,
                      zoom_scale=zoom_scale, pan_xy=pan_xy, center_on=center_on)
        if save_native_view_name is not None or restore_native_view_name is not None:
            from .native_views import named_view

            save = save_native_view_name is not None
            if (context != "session" or not capture or (save and restore_native_view_name is not None)
                    or save_preset_name is not None or restore_preset_name is not None
                    or fit or any(v is not None for v in camera.values())):
                raise ValueError("Use one native view name alone in a GUI session with capture enabled")
            name = save_native_view_name if save else restore_native_view_name
            manager = self._session_manager()
            with manager.lock(session_id):
                reply, data = named_view(manager, session_id, name, save=save)
                manager.journal(session_id, dict(action="set_view", parameters=dict(
                    save_native_view_name=save_native_view_name, restore_native_view_name=restore_native_view_name,
                    capture=True), result=reply))
            if reply["status"] != "succeeded":
                return _result("failed", data, job_id=reply.get("request_id"), stage="execution",
                               error=dict(reply.get("error") or {"message": "Native view operation failed"}))
            warning = ("Confirm the bookmark by restoring it after moving the camera" if save else
                       "Equal pixels verify the image only. Symmetric or hidden geometry can mask a different orientation")
            return _result("succeeded", data, job_id=reply["request_id"], stage="execution", warnings=[warning],
                           artifacts=[_artifact(item) for item in reply["artifacts"]],
                           scope="session orientation only, without camera matrix readback")
        center_parts = ()
        if restore_preset_name is not None:
            if fit or save_preset_name is not None or any(v is not None for v in camera.values()):
                raise ValueError("Restoring a preset cannot be combined with other view changes or a save")
            preset_path(self._view_presets(), restore_preset_name)
            request = None
        else:
            # In a batch render ac alone can crop a wide assembly in either projection.
            # Record the absolute scale on new requests so old presets keep their exact commands.
            if context == "batch" and projection is not None and zoom_scale is None and (fit or center_on is not None):
                camera["zoom_scale"] = 1.0
            request = ViewRequest(fit=fit, **{k: v for k, v in camera.items() if v is not None})
            target = request.center_on
            if target is not None and (context != "batch" or file_type != "keyword" or projection != "parallel"
                                       or pan_xy is not None or target.entity_type not in ("part", "node", "shell", "solid")
                                       or target.configuration != "reference" or target.validity != "all"):
                return _result("failed", dict(request=request.model_dump(mode="json"), context=context),
                               error=dict(type="unsupported", message=SELECTOR_CENTERING_GAP),
                               checks=[CheckResult(name="selector_centering", status="missing")])
            if save_preset_name is not None:
                if preset_path(self._view_presets(), save_preset_name).exists():
                    raise ValueError("A preset with this name already exists; choose another name")
                if not request.replayable:
                    raise ValueError("Saving a preset requires an explicit standard view and projection")
        if context == "session":
            manager = self._session_manager()
            with manager.lock(session_id):
                meta = manager.read(session_id)
                binding = PresetBinding(context="session", session_id=session_id,
                                        model_generation=meta.get("model_generation"),
                                        model_kind=meta["model_kind"],
                                        executable_sha256=(meta.get("executable") or {}).get("sha256"))
                preset = None
                if request is None:
                    request, preset = load_preset(self._view_presets(), restore_preset_name, binding)
                commands = request.commands()
                reply = manager.dispatch(session_id, "gui_display", dict(commands=commands, state=None, capture=capture),
                                         artifacts=(("snapshot.png", "png"),) if capture else ())
                manager.journal(session_id, dict(action="set_view", parameters=dict(
                    request=request.model_dump(mode="json"), restore_preset=restore_preset_name,
                    save_preset=save_preset_name, capture=capture), result=reply))
            if reply["status"] != "succeeded":
                return _result("failed", dict(request=request.model_dump(mode="json"), commands=commands),
                               job_id=reply.get("request_id"),
                               error=dict(reply.get("error") or {"message": "Native view request failed"}))
            artifacts = [_artifact(item) for item in reply.get("artifacts", [])]
            job_id, stage, status = reply.get("request_id"), "execution", "succeeded"
            execution = dict(native_applied_commands=(reply.get("data") or {}).get("applied_commands"),
                             session_id=session_id, job_directory=reply.get("job_directory"))
        else:
            source = self.settings.input_path(model)
            identity = fingerprint(source)
            if identity["sha256"] is None:
                raise ValueError("Batch view presets and programs need a hashable input (64 MiB or less)")
            executable = None
            if save_preset_name is not None or restore_preset_name is not None:
                try:
                    binary = self.settings.native_executable()
                except ValueError:
                    # Preparation without an installation remains an offline-only binding.
                    binary = None
                if binary is not None:
                    # Most builds exceed the general job fingerprint's 64 MiB limit.
                    with binary.open("rb") as stream:
                        executable = hashlib.file_digest(stream, "sha256").hexdigest()
            binding = PresetBinding(context="batch", model_kind=file_type, model_sha256=identity["sha256"],
                                    executable_sha256=executable)

            def resolve_center(target):
                return _center_parts(source, identity["sha256"], target)

            preset = None
            if request is None:
                request, preset = load_preset(self._view_presets(), restore_preset_name, binding,
                                              resolve_center=resolve_center)
                center_parts = preset.get("center_part_ids", ())
            elif request.center_on is not None:
                center_parts = resolve_center(request.center_on)
                if not center_parts:
                    return _result("failed", dict(request=request.model_dump(mode="json"), context=context),
                                   error=dict(type="unsupported", message=SELECTOR_CENTERING_GAP),
                                   checks=[CheckResult(name="selector_centering", status="missing")])
            commands = request.commands(center_parts=center_parts)
            prepared = self.prepare_native_program("cfile", code="\n".join([*commands, nc.print_png("view.png")]),
                                                   outputs=[dict(name="view.png", kind="png")])
            artifacts, job_id, stage, status = [], prepared["job_id"], "preparation", "unverified"
            execution = dict(prepared_job_id=prepared["job_id"], prepared_sha256=prepared["data"]["sha256"],
                             model=identity, file_type=file_type, native_started=False,
                             next_step="set_view(..., execute=True) or execute_native_program with this job and "
                                       "SHA256, graphics=False")
            if execute:
                ran = self.execute_native_program(prepared["job_id"], prepared["data"]["sha256"], model=model,
                                                  file_type=file_type, graphics=False, launch_mode="c")
                process = ran.get("process") or {}
                execution.update(native_started=process.get("pid") is not None, next_step=None,
                                 executed_job_id=ran["job_id"], graphics=False, launch_mode="c",
                                 native_returncode=process.get("returncode"),
                                 native_elapsed_seconds=process.get("elapsed_seconds"),
                                 executable=ran.get("executable"))
                png = [item for item in ran.get("artifacts") or [] if item["kind"] == "png"]
                staged = [item.get("sha256") for item in ran.get("inputs") or []]
                failure = None
                if ran["status"] != "succeeded":
                    failure = ran.get("error") or dict(message="Native batch view execution failed")
                elif len(png) != 1:
                    failure = dict(message="Batch view produced no verified PNG")
                elif staged[:1] != [identity["sha256"]]:
                    failure = dict(message="Executed input differs from the prepared model")
                elif request.fit and request.projection == "perspective":
                    try:
                        if not _fit_interior(png[0]):
                            return _result(
                                "unverified",
                                dict(context=context, request=request.model_dump(mode="json"), commands=commands,
                                     execution=execution, saved_preset=None, native_camera_readback=False,
                                     camera_state="applied_unverified"),
                                job_id=ran["job_id"], stage="execution", artifacts=[_artifact(png[0])],
                                checks=[CheckResult(name="fit_image_content", status="missing")],
                                warnings=["No visible color variation in the central 80% of the perspective PNG. "
                                          "Check the model with parallel projection. No preset was written."],
                            )
                    except (OSError, ValueError, KeyError) as exc:
                        failure = dict(type="invalid_view_image", message=str(exc))
                if failure is not None:
                    return _result("failed", dict(context=context, request=request.model_dump(mode="json"),
                                                  commands=commands, execution=execution),
                                   job_id=ran["job_id"], stage="execution", error=dict(failure))
                artifacts, job_id, stage, status = [_artifact(png[0])], ran["job_id"], "execution", "succeeded"
        saved = None
        if save_preset_name is not None:
            path, body = save_preset(self._view_presets(), save_preset_name, request, binding, now(),
                                     center_parts=center_parts)
            saved = dict(name=save_preset_name, path=str(path), payload_sha256=body["payload_sha256"])
        data = dict(context=context, request=request.model_dump(mode="json"), commands=commands, frame=VIEW_FRAME,
                    replayable=request.replayable, content_dependent=request.content_dependent,
                    camera_state="applied_unverified" if stage == "execution" else "not_applied",
                    native_camera_readback=False, execution=execution, saved_preset=saved,
                    restored_preset=None if preset is None else dict(
                        name=restore_preset_name, kind=preset["kind"], payload_sha256=preset["payload_sha256"]))
        warnings = ["Native camera state is not read back; the request is applied, not verified"]
        if center_parts:
            data["center_part_ids"] = list(center_parts)
            warnings.append("All parts are shown again after fitting. Occlusion and clipping remain possible.")
        if stage == "preparation":
            warnings.append("Batch rendering was prepared only; no native process was started")
        elif context == "batch":
            warnings.append("Each batch execution is a fresh process; the view starts from the opened model, "
                            "not from a previous call")
        return _result(status, data, job_id=job_id, stage=stage, artifacts=artifacts, warnings=warnings,
                       scope="native view request without camera matrix readback or named native views")
