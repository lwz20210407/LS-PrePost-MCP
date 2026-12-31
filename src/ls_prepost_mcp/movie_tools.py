"""Q09 direct movie export from verified per-state render_fringe jobs."""

import hashlib
import math
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal

from pydantic import validate_call

from .core.contracts import Artifact, CheckResult, Identifier, JobResult, Number, Text
from .core.validation import unit_label
from .jobs import atomic_json, now
from .media_validation import movie_validators


def _timeline(service, source, snapshot, params):
    from .fringe_validation import nearest_frame, require
    from .movie_media import validate_size

    overview = JobResult.model_validate(service.result_info(str(source)))
    missing = {c.name for c in overview.checks if c.status in ("failed", "missing", "invalid")}
    require(overview.operation == "result_info" and not overview.error and (
        (overview.status == "succeeded" and not missing) or
        (overview.status == "partial" and params["part_id"] is None and missing == {"part_identity"})),
        f"Could not read the d3plot timeline: {overview.error or missing}")
    require(service.jobs.get(overview.job_id)["inputs"] == list(snapshot.records), "Timeline input changed")
    times = overview.data["times"]
    require(isinstance(times, list) and times and overview.data["state_index_base"] == 1
            and len(times) == overview.data["states"], "A complete 1-based inline time axis is required")
    first, last = params["first_state"], params["last_state"]
    if first is None:
        first, _ = nearest_frame(times, params["start_time"])
        last, _ = nearest_frame(times, params["end_time"])
    require(1 <= first < last <= len(times), "Choose increasing states within the stored time axis")
    states = range(first, last + 1, params["step"])
    validate_size(len(states), params["width"], params["height"], params["fps"], params["format"])
    selected = [(state, times[state - 1]) for state in states]
    require(all(type(t) in (int, float) and math.isfinite(t) for _, t in selected)
            and all(a[1] < b[1] for a, b in zip(selected, selected[1:], strict=False)),
            "Selected model times must be finite and strictly increasing")
    return overview.job_id, selected


def _capture(service, options, state, time, manifest, common):
    from .fringe_validation import artifact_paths, require

    job = JobResult.model_validate(service.render_fringe(**options, state=state))
    require(job.operation == "render_fringe" and job.stage == "execution" and job.backend == "lsprepost"
            and job.status == "succeeded", f"Q02 failed at state {state}: {job.error or job.status}")
    expected = {"fringe.png": "png"}
    if options["family"] == "node":
        expected["nodes.csv"] = "csv"
    if options["quantity"] == "thickness":
        expected["thickness.csv"] = "csv"
    png = artifact_paths(job, service.settings.workspace, expected)["fringe.png"]
    evidence = service.jobs.get(job.job_id)
    require(evidence["job_id"] == job.job_id and evidence["action"] == job.operation
            and evidence["status"] == job.status and evidence["result"] == job.model_dump(mode="json")
            and evidence["inputs"] == manifest["inputs"]
            and evidence["executable_sha256"] == manifest["executable_sha256"],
            "Q02 job, d3plot or executable identity changed")
    data = job.data
    mode = options.get("render_mode", "headless")
    required = {"native_time_axis", "stored_population", "field_values_by_user_id",
                "image_titles", "legend_and_extrema", "input_and_output_identity"}
    if mode == "private_desktop":
        required.add("private_desktop_process")
    if data["averaging"] != "none":
        required.add("display_averaging")
    if options["stored_point"] == "auto":
        required.add("unique_shell_tensor_match")
        require(data["requested_stored_point"] == "auto" and type(data["stored_point"]) is int
                and data["stored_point"] > 0, "Unresolved automatic shell layer")
    else:
        require(data["stored_point"] == options["stored_point"], "Q02 stored point changed")
    require(required <= {check.name for check in job.checks if check.status == "passed"} and
            job.check_status == "passed", "Missing Q02 verification")
    require(data["status"] == "succeeded" and data["reader_backend"] == "lasso"
            and data["conversion"] == "none" and data["units_source"] == "caller"
            and data["family_sha256"] == manifest["family_sha256"]
            and data["sha256"]["fringe.png"] == next(a.sha256 for a in job.artifacts if a.kind == "png")
            and type(data["state"]) is int and data["state"] == state == data["requested_state"]
            and type(data["time"]) in (int, float) and data["time"] == time
            and data.get("render_mode", "headless") == mode
            and all(options[key] == data[key] for key in ("family", "quantity", "part_id", "view", "layer",
                                                          "units", "time_units"))
            and all(options[key] is None or options[key] == data[key] for key in ("zoom", "averaging")),
            "Q02 field, state, time, units or scope changed")
    identity = {key: data[key] for key in ("file_version", "averaging", "zoom", "mask", "stored_points",
                                          "stored_point", "native_selector")}
    require(not common or common == identity, "Q02 display, renderer or sampling changed between frames")
    common.update(identity)
    return dict(state=state, time=time, job_id=job.job_id, png=str(png),
                png_sha256=data["sha256"]["fringe.png"], extrema=data["extrema"])


def _export(service, params, options):
    from .fringe_validation import digest, require
    from .movie_media import encode_verified

    directory, manifest = service.jobs.create("export_movie", params)
    result_fields = dict(operation="export_movie", job_id=directory.name, backend="lsprepost",
                         scope="Silent Q02 sequence. Raw legend limits are independent for each state.")
    phase = "input_identity"
    frames, common = [], {}
    try:
        tools = movie_validators() if params["format"] == "mp4" else None
        plan = service._result_plan(options["path"])
        options["path"] = str(plan.source)
        snapshot = plan.capture()
        files = sorted((Path(r["path"]).name, r["sha256"]) for r in snapshot.records)
        family_hash = hashlib.sha256("".join(f"{name}\t{sha}\n" for name, sha in files).encode()).hexdigest()
        manifest.update(inputs=list(snapshot.records), family_sha256=family_hash)
        phase = "state_sequence"
        manifest["overview"], sequence = _timeline(service, plan.source, snapshot, params)
        executable = service.settings.native_executable().resolve(strict=True)
        manifest["executable_sha256"] = digest(executable)
        phase = "verified_fringe_frames"
        for state, time in sequence:
            frames.append(_capture(service, options, state, time, manifest, common))
        phase = "encode_and_decode"
        size = params["width"], params["height"]
        with TemporaryDirectory(dir=directory) as scratch:
            checked, sha = encode_verified(Path(scratch), frames, params["format"], size, params["fps"],
                                           tools, service.settings.timeout)
            phase = "output_identity"
            snapshot.verify()
            for frame in frames:
                png = Path(frame["png"])
                require(png.resolve(strict=True) == png and digest(png) == frame["png_sha256"], "Q02 image changed")
            require(digest(executable) == manifest["executable_sha256"] and digest(checked) == sha
                    and checked.resolve(strict=True) == checked, "Executable or movie changed")
            movie = checked.rename(directory / checked.name)
        require(movie.resolve(strict=True) == movie and digest(movie) == sha, "Published movie changed")
        artifact = Artifact(path=str(movie), kind=params["format"], verification="verified",
                            sha256=sha, size_bytes=movie.stat().st_size)
        data = dict(**params, resolved=common, family_sha256=family_hash, overview=manifest["overview"],
                    frame_count=len(frames), duration_seconds=len(frames) / params["fps"], frames=frames,
                    state_index_base=1, padding="white, preserve aspect ratio", legend="per_state",
                    codec="gif" if not tools else "libx264rgb lossless", audio=False,
                    comparison="Full decoded RGB SHA256 against every fitted Q02 frame. GIF compares to the "
                               "indexed reference after dHash <= 8/64 and per-channel MAE <= 2.5/255.")
        checks = ("state_sequence", "verified_fringe_frames", "decoded_size_rate_and_timing",
                  "all_frame_content_and_order", "first_last_q02", "input_and_output_identity")
        result = JobResult(**result_fields, status="succeeded", data=data, artifacts=(artifact,),
                           checks=tuple(CheckResult(name=name, status="passed") for name in checks))
    except Exception as error:
        result = JobResult(**result_fields, status="failed", data={"completed_jobs": [f["job_id"] for f in frames]},
                           checks=(CheckResult(name=phase, status="failed"),),
                           error=dict(type=type(error).__name__, message=str(error).strip() or type(error).__name__))
    payload = result.model_dump(mode="json")
    manifest.update(status=result.status, result=payload, artifacts=payload["artifacts"],
                    finished_at=now(), job_directory=str(directory))
    if result.error:
        manifest["error"] = result.error
    atomic_json(directory / "job.json", manifest)
    return payload


class MovieTools:
    @validate_call
    def export_movie(
        self, path: Text, family: Literal["solid", "shell", "node"],
        quantity: Literal["von_mises", "stress_x", "stress_y", "stress_z", "stress_xy", "stress_yz",
                          "stress_zx", "pressure", "mean_stress", "effective_plastic_strain",
                          "disp_z", "disp_magnitude", "velo_z", "thickness"],
        units: Text, time_units: Text, format: Literal["mp4", "gif"],
        first_state: Identifier | None = None, last_state: Identifier | None = None,
        start_time: Number | None = None, end_time: Number | None = None,
        step: Identifier = 1, fps: Identifier = 20, width: Identifier = 1280, height: Identifier = 720,
        part_id: Identifier | None = None, view: Literal["isometric", "right"] = "isometric",
        averaging: Literal["none", "minmax", "nodal"] | None = None,
        stored_point: Identifier | Literal["auto"] | None = None, layer: Literal["mid", "inner", "outer"] | None = None,
        zoom: Number | None = None, render_mode: Literal["headless", "private_desktop"] = "headless",
    ) -> dict:
        """Export a silent verified Q02 field movie. Direct batch only. Returns JobResult/v1.
        Supply first_state and last_state (1-based inclusive bounds), or start_time and end_time in stored
        model units (nearest state, earlier on ties). Keep every step-th state from the first, stopping
        at or before the last. Requires 2..1800 frames and up to 600 million pixel-frames. Each frame runs
        render_fringe with the same field, layer and camera, with its own raw legend limits. Q02 restrictions
        apply, including explicit opt-in for 4.14 private_desktop. No interactive window fallback.
        Preserves aspect ratio with white padding. MP4 requires ffmpeg with libx264rgb and ffprobe on PATH,
        1..60 fps. GIF uses 1, 2, 4, 5, 10, 20, 25 or 50 fps. Dimensions 64x64 to 3840x2160.
        """
        from .movie_media import validate_size

        if self._native_context.executor is not None:
            raise ValueError("export_movie requires direct execution outside a GUI session")
        states = first_state is not None and last_state is not None and start_time is None and end_time is None
        times = start_time is not None and end_time is not None and first_state is None and last_state is None
        if not (states or times) or (times and start_time >= end_time):
            raise ValueError("Use exactly one increasing pair: first_state/last_state or start_time/end_time")
        count = len(range(first_state, last_state + 1, step)) if states else 2
        validate_size(count, width, height, fps, format)
        options = dict(path=path, family=family, quantity=quantity, units=unit_label(units),
                       time_units=unit_label(time_units), part_id=part_id, view=view,
                       averaging=averaging, stored_point=stored_point, layer=layer, zoom=zoom)
        params = dict(**options, first_state=first_state, last_state=last_state, start_time=start_time,
                      end_time=end_time, step=step, fps=fps, width=width, height=height, format=format,
                      render_mode=render_mode)
        if render_mode == "private_desktop":
            options["render_mode"] = render_mode
        return _export(self, params, options)
