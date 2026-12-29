"""Direct batch rendering with native and reader agreement before publishing an image."""
import hashlib
import re
from pathlib import Path

from . import fringe_shell
from .core.contracts import Artifact, CheckResult, JobResult
from .domain.results.family import reading_family
from .fringe_diagnostics import FieldMismatch, check_legend
from .fringe_image import read_fringe, verify_titles
from .fringe_presentation import window_field_id
from .fringe_validation import (
    OUTPUTS,
    QUANTITY,
    READERS,
    artifact_paths,
    check_population,
    compare_rows,
    confirm_staging,
    digest,
    make_program,
    reader_values,
    require,
    resolve_frame,
    selector,
    stored_layout,
    submit_render,
    verify_batch,
)
from .gui_fringe import parse_field
from .jobs import atomic_json, now


def capture(service, source, snapshot, output, exe, state, requested_time, part_id, view, *,
            expected_version=None, jobs=None, family="solid", quantity=QUANTITY, stored_point=None,
            layer=None, averaging="none", zoom=None, averaged=None, render_mode="headless"):
    """Produce comparable observations. Public tool calls additionally require verified titles."""
    jobs = {} if jobs is None else jobs
    work = service.settings.workspace
    private = render_mode == "private_desktop"
    require(render_mode in ("headless", "private_desktop") and (not private or expected_version == "4.14.0.1"),
            "Invalid render mode or version")
    automatic = stored_point == "auto"
    if automatic:
        require(family == "shell" and quantity in READERS and quantity != "effective_plastic_strain"
                and layer is not None, "Automatic matching requires shell stress and a layer")
    else:
        ipt = selector(family, quantity, stored_point, layer)
    reader_quantity = READERS[quantity]
    overview = JobResult.model_validate(service.result_info(str(source), native_check=True))
    jobs["overview"] = overview.job_id
    state, time = resolve_frame(overview, state, requested_time, part_id)
    parts = None if part_id is None else [part_id]
    if automatic:
        from .fringe_sampling import resolve

        point = resolve(service, snapshot, exe, expected_version, state, time, part_id, layer, jobs,
                        averaged=averaging != "none")
        stored_point = point.proof["point"]
        ipt = selector(family, quantity, stored_point, layer)
    request = dict(family=family, quantity=quantity, stored_point=stored_point, layer=layer)

    def field(mask):
        job = JobResult.model_validate(service.extract_field(
            str(source), family, reader_quantity, state=state, mask=mask, units="as_stored", part_ids=parts,
            stored_point=stored_point,
        ))
        jobs["reader" if mask == "alive" else "population"] = job.job_id
        filename = f"{family}_{reader_quantity}_state_{state}.csv"
        path = artifact_paths(job, work, {filename: "csv"})[filename]
        return job, reader_values(job.data, path, state, time, parts, mask, **request)

    reader, live = field("alive")
    population_job, population = field("all")
    check_population(live, population, quantity)
    require(reader.data["sampling"] == population_job.data["sampling"]
            and reader.data["element_count"] == len(population)
            and reader.data["extrema"]["count"] == len(live), "Inconsistent population or sampling")
    if automatic:
        point.verify(live, population, reader.data["sampling"]["count"], quantity)
    key = f"element_{family}_"
    field_key = key + ("effective_plastic_strain" if quantity == "effective_plastic_strain" else "stress")
    with reading_family(source, snapshot=snapshot) as family_reader:
        fields = ["timesteps", key + "is_alive", field_key]
        project = averaging != "none" or (private and family == "shell" and part_id is None
                                          and view == "isometric" and zoom == 1.0)
        if project:
            fields.append("node_displacement")
        db = family_reader.open(state_array_filter=fields)
        arrays = {str(getattr(k, "value", k)): v for k, v in db.arrays.items()}
        stored_layout(arrays, family, quantity, state, time, part_id, reader.data["sampling"]["count"], population)
        # stored_layout has already matched the complete Part population to the stored owners.
        selected_ids = population if part_id is not None else None
        mesh = fringe_shell.geometry(arrays, state, selected_ids=selected_ids) if project else None
        header = db.header
        del db, arrays
    low, high = min(live.values()), max(live.values())
    for name, expected in (("min", low), ("max", high)):
        extreme = reader.data["extrema"][name]
        require(extreme["state"] == state and live.get(extreme["id"]) == extreme["value"] == expected,
                "Inconsistent reported field extrema")
    builtin = window_field_id(family, quantity) if private else None
    if averaging == "none":
        scl, commands = make_program(state, time, part_id, low, high, view, zoom=zoom, builtin=builtin, **request)
    else:
        require(len(live) == len(population), "Cannot check averaging across deleted shells")
        scl, commands = averaged(state, time, [low, high], quantity, layer, stored_point, averaging,
                                 part_id=part_id, zoom=zoom)
    job, files = submit_render(service, source, snapshot, output / "field.scl", scl, commands,
                               OUTPUTS, jobs, private=private)
    folder = files["native.csv"].parent
    version = verify_batch(folder, scl, commands, exe=exe, private_desktop=private, builtin=builtin)
    rows, total = parse_field(files["native.csv"], files["field-ready.txt"], family, quantity,
                              state, time, parts or range(1, 2_000_000_001))
    require(total >= len(population) and (parts or total == len(population)), "Unexpected element count")
    active, difference = compare_rows(rows, population)
    if expected_version is None:
        image = read_fringe(files["fringe.png"], quantity=quantity)
        labels = None
    else:
        require(version == expected_version, "Renderer version changed")
        confirm_staging(folder, snapshot)
        if private:
            from .fringe_window_image import verify_titles as read_titles

            labels, image = read_titles(header, files["fringe.png"], version, quantity, state, family,
                                        scl, builtin=builtin)
        else:
            labels, image = verify_titles(header, files["fringe.png"], version, quantity, state, family, scl)
    check_legend(image, time=time, quantity=quantity, reader=live, native=active)
    snapshot.verify()
    artifact_paths(job, work, OUTPUTS)
    for completed in (reader, population_job):
        artifact_paths(completed, work, {f"{family}_{reader_quantity}_state_{state}.csv": "csv"})
    records = sorted((Path(r["path"]).name, r["sha256"]) for r in snapshot.records)
    fingerprint = hashlib.sha256("".join(f"{name}\t{sha}\n" for name, sha in records).encode()).hexdigest()
    summary = dict(
        status="succeeded", file_version=version, family_sha256=fingerprint,
        requested_time=requested_time, time_offset=None if requested_time is None else time-requested_time,
        zoom=1.0 if view == "isometric-fit" else zoom,
        family_files=len(records), state=state, time=time, part_id=part_id, view=view, units="as_stored",
        family=family, quantity=quantity, reader_quantity=reader_quantity, mask="stored_alive",
        stored_points=reader.data["sampling"]["count"], stored_point=stored_point,
        layer=layer, native_selector=ipt, averaging=averaging,
        total_in_scope=len(population), alive=len(live), deleted=len(population)-len(live),
        native_rows=len(rows), extrema=reader.data["extrema"], max_abs_error=difference, image=image,
        jobs=jobs,
        sha256=dict(live_csv=reader.artifacts[0].sha256, all_csv=population_job.artifacts[0].sha256,
                    **{key: digest(path) for key, path in files.items()}),
        scope="IDs and active values plus PNG labels, scale and nonempty color region. No pixel-to-ID mapping.",
    )
    if labels is not None:
        summary["titles"] = labels
        if mesh is not None:
            if private:
                from .fringe_window_shell import inspect_display
            else:
                inspect_display = fringe_shell.inspect_display
            if private and part_id is not None and averaging != "none":
                from .fringe_dense_control import inspect_part

                display = inspect_part(service, snapshot, output, exe, summary, files["fringe.png"], mesh, live, active)
            else:
                display = inspect_display(files["fringe.png"], image, version, averaging, mesh, live, active)
            require(display["status"] == "succeeded" and display["observed"] == averaging,
                    "Image does not confirm requested display averaging")
            summary["display"] = display
            summary["scope"] = "Raw values by ID and display averaging on visible interior patches."
            artifact_paths(job, work, OUTPUTS)
    if private:
        summary.update(render_mode=render_mode, image_size=[1657, 767],
                       fringe_method="builtin" if builtin is not None else "data_center", fringe_code=builtin)
    if automatic:
        point.verify(active, population, summary["stored_points"], quantity, plotted=True)
        summary.update(requested_stored_point="auto", point_resolution=point.proof)
    return summary


def publish(directory, summary):
    """Only release the same PNG bytes that passed the numeric and image checks."""
    ident = summary["jobs"]["render"]
    require(re.fullmatch(r"[0-9a-f]{32}", ident), "Invalid render job")
    src = directory.parent / ident / "fringe.png"
    require(src.resolve(strict=True) == src, "Redirected render")
    content = src.read_bytes()
    checksum = hashlib.sha256(content).hexdigest()
    require(checksum == summary["sha256"]["fringe.png"], "Changed render")
    target = directory / "fringe.png"
    with target.open("xb") as stream:
        stream.write(content)
    require(target.resolve(strict=True) == target and digest(target) == checksum, "Changed output")
    return Artifact(path=str(target), kind="png", size_bytes=len(content), sha256=checksum,
                    verification="verified")


def part_field(service, request, snapshot, directory, executable, jobs):
    """One shell part, with either nodal vectors or first-state thickness as a second record."""
    from . import fringe_nodes, fringe_thickness

    node = request.family == "node"
    runner = fringe_nodes.run_frame if node else fringe_thickness.run_frame
    extra = {"quantity": request.quantity} if node else {}
    summary = runner(service, snapshot, directory, executable, request.state, request.part_id, request.zoom,
                     jobs=jobs, requested_time=request.time, expected_version=request.file_version,
                     render_mode=request.render_mode, **extra)
    if request.render_mode == "private_desktop":
        summary.update(render_mode=request.render_mode, image_size=[1657, 767],
                       fringe_method="builtin", fringe_code=window_field_id(request.family, request.quantity))
    require(summary["family"] == request.family and summary["quantity"] == request.quantity
            and summary["part_id"] == request.part_id and summary["titles"]["quantity"] == request.quantity,
            "Unexpected part field")
    summary.update(stored_point=None, layer=None, stored_points=None,
                   extrema=dict(count=summary["native_rows"], **{
                       key: dict(id=summary[key + "_id"], value=summary[key], state=summary["state"])
                       for key in ("min", "max")}), view=request.view)
    return summary


def part_table(directory, summary):
    name = "nodes.csv" if summary["family"] == "node" else "thickness.csv"
    table = directory / name
    checksum = summary["sha256"][name]
    require(table.resolve(strict=True) == table and digest(table) == checksum, "Changed field table")
    return Artifact(path=str(table), kind="csv", size_bytes=table.stat().st_size, sha256=checksum,
                    verification="verified")


def render(service, request) -> JobResult:
    params = {name: getattr(request, name) for name in
              ("family", "quantity", "state", "time", "part_id", "view", "units", "time_units", "averaging",
               "stored_point", "layer", "zoom")}
    if request.render_mode != "headless":
        params["render_mode"] = request.render_mode
    directory, manifest = service.jobs.create("render_fringe", dict(path=str(request.path), **params))
    jobs = {}
    common = dict(operation="render_fringe", job_id=directory.name, backend="lsprepost",
                  scope="Alive elements at the selected frame. Raw legend limits. No general pixel-to-ID mapping.")
    phase = "input_identity"
    try:
        snapshot = request.plan.capture()
        executable = request.executable.resolve(strict=True)
        software = digest(executable)
        manifest.update(inputs=list(snapshot.records), executable_sha256=software)
        require(service.settings.native_executable().resolve(strict=True) == executable,
                "Native executable changed")
        phase = "field_and_image"
        if request.family == "node" or request.quantity == "thickness":
            summary = part_field(service, request, snapshot, directory, executable, jobs)
            common["scope"] = summary["scope"]
        else:
            summary = capture(service, request.path, snapshot, directory, executable, request.state, request.time,
                              request.part_id, request.view, expected_version=request.file_version, jobs=jobs,
                              family=request.family, quantity=request.quantity, averaging=request.averaging,
                              stored_point=request.stored_point, layer=request.layer, zoom=request.zoom,
                              averaged=fringe_shell.averaging_program, render_mode=request.render_mode)
        phase = "output_identity"
        require(digest(executable) == software, "Native executable changed")
        snapshot.verify()
        tables = ()
        if request.family == "node" or request.quantity == "thickness":
            tables = (part_table(directory, summary),)
        artifact = publish(directory, summary)
        summary.update(units=request.units, time_units=request.time_units, units_source="caller",
                       requested_state=request.state, conversion="none", reader_backend="lasso")
        checks = ("native_time_axis", "stored_population", "field_values_by_user_id",
                  "image_titles", "legend_and_extrema", "input_and_output_identity")
        if request.stored_point == "auto":
            checks += ("unique_shell_tensor_match",)
        if request.averaging != "none":
            checks += ("display_averaging",)
        elif "display" in summary:
            checks += ("projected_shell_colors",)
        if request.render_mode == "private_desktop":
            checks += ("private_desktop_process",)
        result = JobResult(**common, status="succeeded", data=summary, artifacts=(artifact, *tables),
                           checks=tuple(CheckResult(name=name, status="passed") for name in checks))
    except Exception as error:
        failure = {"jobs": jobs}
        if hasattr(error, "extremum_diagnostics"):
            failure["extremum_ids"] = error.extremum_diagnostics
        if isinstance(error, FieldMismatch):
            failure["field_mismatch"] = error.details
        result = JobResult(**common, status="failed", data=failure,
                           checks=(CheckResult(name=phase, status="failed"),),
                           error=dict(type=type(error).__name__, message=str(error).strip() or type(error).__name__))
    payload = result.model_dump(mode="json")
    manifest.update(status=result.status, result=payload, artifacts=payload["artifacts"],
                    finished_at=now(), job_directory=str(directory))
    if result.error:
        manifest["error"] = result.error
    atomic_json(directory / "job.json", manifest)
    return result
