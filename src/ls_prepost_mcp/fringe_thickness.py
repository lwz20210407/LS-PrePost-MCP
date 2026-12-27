"""Verify live shell thickness and its change from the first saved state.

Requires Lasso and an explicit LS-PrePost executable. This checks a single
stored user Part, not a through-thickness integration point. The PNG shows current
thickness. Signed thinning in the CSV is relative to each shell's first saved value.
"""
import csv
import hashlib
import math
import re
from pathlib import Path

import numpy as np

from .core.contracts import JobResult
from .domain.results.family import reading_family
from .field_contracts import SamplingSpec
from .fringe_image import compare, read_fringe, verify_titles
from .fringe_presentation import result_name, window_field_id
from .fringe_validation import (
    OUTPUTS,
    artifact_paths,
    confirm_staging,
    digest,
    field_commands,
    require,
    resolve_frame,
    submit_render,
    time_at,
    verify_batch,
)
from .gui_fringe import field_fringe_script, parse_field
from .native import commands as nc
from .native_results import field_script


def reference(arrays, state, part_id):
    """Pair live shells by stored user ID, never by their offset or a section nominal."""
    times = arrays["timesteps"]
    require(type(state) is int and 1 < state <= len(times) and np.isfinite(times).all()
            and np.all(np.diff(times) > 0), "Expected a later state on an increasing time axis")
    parts, ids = arrays["part_ids"], arrays["element_shell_ids"]
    require(type(part_id) is int and 1 <= part_id <= 2_000_000_000
            and np.issubdtype(parts.dtype, np.integer) and np.count_nonzero(parts == part_id) == 1,
            "No unique stored user Part")
    require(ids.ndim == 1 and len(ids) > 0 and np.issubdtype(ids.dtype, np.integer)
            and ids.min() > 0 and ids.max() <= 2_000_000_000 and len(np.unique(ids)) == len(ids),
            "Invalid shell IDs")
    index = int(np.flatnonzero(parts == part_id)[0])
    for family in ("solid", "beam", "tshell"):
        require(not np.any(np.asarray(arrays.get(f"element_{family}_part_indexes", [])) == index),
                "Requested Part is not shell-only")
    local = arrays["element_shell_part_indexes"]
    require(local.shape == ids.shape and np.issubdtype(local.dtype, np.integer)
            and local.min() >= 0 and local.max() < len(parts), "Invalid shell ownership")
    chosen = local == index
    require(1 <= np.count_nonzero(chosen) <= 1000, "Expected 1 to 1000 shells in this Part")
    h, alive = arrays["element_shell_thickness"], arrays["element_shell_is_alive"]
    require(h.shape == alive.shape == (len(times), len(ids)), "Unaligned thickness or deletion array")
    rows = {}
    for s in (1, state):
        mask = alive[s - 1]
        require(np.isfinite(mask).all() and np.all(mask >= 0) and np.all(mask == np.floor(mask)),
                "Expected nonnegative material codes in the stored deletion mask")
        keep = chosen & (mask > 0)
        live = {int(i): float(v) for i, v in zip(ids[keep], h[s - 1, keep], strict=True)}
        require(live and all(math.isfinite(v) and v > 0 for v in live.values()),
                "Expected positive finite thickness on live shells")
        rows[s] = live
    require(rows[state].keys() <= rows[1].keys(), "An active shell has no first-state thickness")
    require(min(rows[state].values()) < max(rows[state].values()), "Constant target thickness")
    return sorted(map(int, ids[chosen])), rows


def table_values(path, times, expected):
    values = {s: {} for s in expected}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        require(reader.fieldnames == ["state", "time", "entity_id", "thickness"],
                "Unexpected thickness columns")
        for row in reader:
            require(None not in row and None not in row.values(), "Malformed thickness row")
            s, eid, h = int(row["state"]), int(row["entity_id"]), float(row["thickness"])
            require(s in expected and eid in expected[s] and eid not in values[s]
                    and float(row["time"]) == times[s], "Duplicate, unknown shell or incorrect time")
            require(math.isfinite(h) and h > 0 and math.isclose(h, expected[s][eid], rel_tol=1e-6),
                    f"Thickness mismatch at state {s}, shell {eid}")
            values[s][eid] = h
    require(all(values[s].keys() == expected[s].keys() for s in expected), "Incomplete live thickness grid")
    return values


def program(state, time, part_id, low, high, zoom, *, builtin=None):
    require(type(part_id) is int and 1 <= part_id <= 2_000_000_000 and type(state) is int and state > 1,
            "Invalid Part or state")
    require(all(type(v) in (float, int) and math.isfinite(v) for v in (time, low, high, zoom))
            and 0 < low < high and 0.1 <= zoom <= 10, "Invalid time, thickness range or zoom")
    sample = SamplingSpec.native_fields("shell", "mid", ["thickness"])
    require(sample.kind == "native_element_scalar" and sample.native_selector == "0",
            "Expected element scalar thickness")
    scl = field_fringe_script("shell", "thickness", state, time, sample.native_selector, [part_id],
                              Path("native.csv"), result_name("thickness"), Path("field-ready.txt"), True,
                              export_only=builtin is not None)
    commands = [nc.state(state), f"m {part_id}", "isometric x", "ac", f"zoom {float(zoom)}",
                *field_commands("shell", "thickness", builtin), nc.averaging("none"), nc.reverse_signs(False),
                nc.fringe_bounds(low, high), "showlegend 1", "timestamp 1", nc.print_png("fringe.png")]
    return scl, "\n".join(commands)


def check_image(files, shell_count, state, time, part_id, expected, table, *, builtin=None):
    rows, total = parse_field(files["native.csv"], files["field-ready.txt"], "shell", "thickness",
                              state, time, [part_id])
    native = {uid: value for _, _, uid, _, value in rows}
    require(total == shell_count and expected.keys() == native.keys(), "Unexpected visible shell population")
    require(native == table and all(value > 0 and math.isclose(value, expected[uid], rel_tol=1e-6)
                                    for uid, value in native.items()),
            "Rendered array, native table and stored thickness differ")
    if builtin is None:
        image = read_fringe(files["fringe.png"], quantity="thickness")
    else:
        from .fringe_window_image import read_fringe as window_image

        image = window_image(files["fringe.png"], "thickness", builtin=builtin)
    for name, values in (("stored", expected), ("native", native)):
        errors = compare(image, time=time, values=values, quantity="thickness")
        require(not errors, f"Image disagrees with {name} thickness: {errors}")
    return image


def table_file(job, work, ids, state, count):
    require(job["status"] == "succeeded" and job["action"] == "extract_native_fields"
            and re.fullmatch("[0-9a-f]{32}", job["job_id"]), "Unverified native thickness job")
    params, data = job["parameters"], job["data"]
    sample = data["field_spec"]["sampling"]
    require(params["domain"] == "shell" and params["states"] == [1, state] and params["entity_ids"] == ids
            and params["units"] == "as_stored" and data["fields"] == ["thickness"]
            and data["physical_deletion_filter_applied"] is True and data["validity_policy"] == "alive"
            and data["validity"]["mask_field"] == "element_shell_is_alive"
            and sample["kind"] == "native_element_scalar" and sample["native_selector"] == "0"
            and data["row_count"] == count and data["excluded_deleted_count"] == 2 * len(ids) - count,
            "Unexpected sampling, population or validity")
    path = work / "jobs" / job["job_id"] / "results.csv"
    artifact, = job["artifacts"]
    require(artifact["kind"] == "csv" and artifact["validated"] and artifact["row_count"] == count
            and Path(artifact["path"]).resolve(strict=True) == path and artifact["sha256"] == digest(path),
            "Invalid thickness evidence")
    return path


def write_changes(path, state, times, part_id, first, current, native):
    """Positive means thinner than the same shell at the first saved state."""
    changes = {uid: 100 * (first[uid] - value) / first[uid] for uid, value in current.items()}
    require(all(math.isfinite(x) for x in changes.values()), "Non-finite thickness change")
    with path.open("x", encoding="utf8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["state", "time", "part_id", "element_id", "first_time", "first_thickness",
                         "thickness", "native_thickness", "thinning_percent"])
        for uid in sorted(current):
            writer.writerow([state, times[state], part_id, uid, times[1], first[uid],
                             current[uid], native[uid], changes[uid]])
    return dict(thinner=sum(v > 0 for v in changes.values()), thicker=sum(v < 0 for v in changes.values()),
                unchanged=sum(v == 0 for v in changes.values()),
                min_percent=min(changes.values()), min_percent_id=min(changes, key=changes.get),
                max_percent=max(changes.values()), max_percent_id=max(changes, key=changes.get))


def run_frame(service, snapshot, output, exe, state, part_id, zoom, *, jobs,
              requested_time=None, expected_version=None, render_mode="headless"):
    private = render_mode == "private_desktop"
    builtin = window_field_id("shell", "thickness") if private else None
    require(render_mode == "headless" or (private and expected_version == "4.14.0.1" and builtin == 67),
            "Invalid thickness render mode or version")
    source = snapshot.plan.source
    work = service.settings.workspace
    overview = JobResult.model_validate(service.result_info(str(source), native_check=True))
    jobs["overview"] = overview.job_id
    state, time = resolve_frame(overview, state, requested_time, part_id)
    with reading_family(source, snapshot=snapshot) as reader:
        db = reader.open(state_array_filter=["timesteps", "element_shell_thickness", "element_shell_is_alive"])
        require(db.header.has_shell_extra_variables and db.header.has_element_deletion_data,
                "Stored shell thickness and deletion data are required")
        header = db.header
        arrays = {str(getattr(k, "value", k)): v for k, v in db.arrays.items()}
        ids, values = reference(arrays, state, part_id)
        times = {s: float(arrays["timesteps"][s - 1]) for s in values}
        total = len(arrays["element_shell_ids"])
    current = values[state]
    low, high = min(current.values()), max(current.values())
    scl, commands = program(state, times[state], part_id, low, high, zoom, builtin=builtin)
    require(all(time_at(overview, s, part_id) == t for s, t in times.items()), "Unconfirmed time or Part")
    history = service.extract_native_fields(str(source), "shell", ids, [1, state], ["thickness"],
                                            "mid", "as_stored", validity_policy="alive")
    jobs["history"] = history.get("job_id")
    count = sum(map(len, values.values()))
    path = table_file(history, work, ids, state, count)
    extraction = field_script("shell", ids, [1, state], ["thickness"], "0")
    version = verify_batch(path.parent, extraction, exe=exe)
    if expected_version is not None:
        confirm_staging(path.parent, snapshot)
    table = table_values(path, times, values)
    job, files = submit_render(service, source, snapshot, output / "field.scl", scl, commands,
                               OUTPUTS, jobs, private=private)
    require(verify_batch(files["native.csv"].parent, scl, commands, exe=exe,
                         private_desktop=private, builtin=builtin) == version, "Mixed LS-PrePost versions")
    image = check_image(files, total, state, times[state], part_id, current, table[state], builtin=builtin)
    labels = None
    if expected_version is not None:
        require(version == expected_version, "Renderer version changed")
        confirm_staging(files["fringe.png"].parent, snapshot)
        if private:
            from .fringe_window_image import verify_titles as window_titles

            labels, checked = window_titles(header, files["fringe.png"], version, "thickness", state,
                                             "shell", scl, builtin=builtin)
        else:
            labels, checked = verify_titles(header, files["fringe.png"], version, "thickness", state, "shell", scl)
        require(checked == image, "Image changed during title verification")
    snapshot.verify()
    artifact_paths(job, work, OUTPUTS)
    table_file(history, work, ids, state, count)
    csv_path = output / "thickness.csv"
    changes = write_changes(csv_path, state, times, part_id, values[1], current, table[state])
    records = sorted((Path(r["path"]).name, r["sha256"]) for r in snapshot.records)
    fingerprint = hashlib.sha256("".join(f"{k}\t{v}\n" for k, v in records).encode()).hexdigest()
    summary = dict(
        status="succeeded", file_version=version, family="shell", quantity="thickness",
        family_sha256=fingerprint, family_files=len(records), part_id=part_id, units="as_stored",
        native_selector="0", averaging="none", mask="stored_alive", state=state, time=times[state],
        reference_state=1, reference_time=times[1], total_shells=total, total_in_scope=len(ids),
        live=len(current), deleted=len(ids)-len(current), native_table_rows=count, zoom=zoom, image=image,
        min=low, max=high, min_id=image["min_id"], max_id=image["max_id"],
        thinning=changes, max_abs_error=max(abs(v-table[s][k]) for s, d in values.items() for k, v in d.items()),
        jobs=jobs, alive=len(current), native_rows=len(current),
        sha256={"thickness.csv": digest(csv_path), "results.csv": digest(path),
                **{k: digest(p) for k, p in files.items()}},
        scope="Live shells only. The PNG shows thickness. Positive thinning is loss from the first saved value.",
    )
    if labels is not None:
        summary.update(titles=labels, requested_time=requested_time,
                       time_offset=None if requested_time is None else time - requested_time)
    return summary
