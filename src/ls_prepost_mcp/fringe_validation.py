"""Shared checks for raw field records, render commands and native echoes."""
import csv
import hashlib
import json
import math
import re
from pathlib import Path

import numpy as np

from .core.contracts import JobResult
from .core.native_log import decode_with_info
from .field_contracts import SamplingSpec
from .fringe_diagnostics import check_values
from .fringe_presentation import WINDOW_FIELDS, result_name, window_field_id
from .gui_fringe import field_fringe_script
from .native import commands as nc

QUANTITY = "von_mises"
READERS = {
    "stress_x": "sxx", "stress_y": "syy", "stress_z": "szz",
    "stress_xy": "sxy", "stress_yz": "syz", "stress_zx": "szx",
    "mean_stress": "mean_stress", "pressure": "pressure",
    "effective_plastic_strain": "effective_plastic_strain", "von_mises": "von_mises",
}
LAYERS = ("mid", "inner", "outer")
OUTPUTS = {"field-ready.txt": "text", "native.csv": "csv", "fringe.png": "png"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def selector(family, quantity, stored_point, layer):
    require(isinstance(quantity, str) and quantity in READERS, "Unknown field quantity")
    if family == "solid":
        require(stored_point is None and layer is None, "Solids require the single stored point and default selector")
        return "0"
    require(family == "shell", "Unsupported field family")
    require(type(stored_point) is int and stored_point > 0, "Shells require a positive stored point")
    require(layer in LAYERS, "Shells require an explicit native layer")
    return SamplingSpec.native_fields(family, layer, [quantity]).native_selector


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def artifact_paths(result, workspace, expected):
    require(result.status == "succeeded" and re.fullmatch("[0-9a-f]{32}", result.job_id or ""),
            f"Unsuccessful {result.operation} job: {result.error}")
    folder = workspace / "jobs" / result.job_id
    found = {}
    for artifact in result.artifacts:
        path = Path(artifact.path)
        require(path.name not in found and artifact.kind == expected.get(path.name)
                and artifact.verification == "verified" and path.resolve(strict=True) == folder / path.name
                and path.stat().st_size == artifact.size_bytes and digest(path) == artifact.sha256,
                "Unexpected artifact identity")
        found[path.name] = path
    require(found.keys() == expected.keys(), "Incomplete job outputs")
    return found


def submit_render(service, source, snapshot, script, scl, commands, outputs, jobs, *, private):
    """Execute exactly one staged native program, without changing the requested desktop."""
    nc.write_scl(script, scl)
    snapshot.verify()
    bundle = dict(dependencies=[dict(name=script.name, path=str(script))],
                  outputs=[dict(name=k, kind=v) for k, v in outputs.items()])
    if private:
        from .outcomes import normalize_outcome

        prepared = service.prepare_native_program("cfile", code=commands, **bundle)
        result = service.execute_native_program(
            prepared["job_id"], prepared["data"]["sha256"], model=str(source), file_type="d3plot",
            graphics=True, private_desktop=True)
        job = normalize_outcome("execute_native_program", result)
    else:
        job = JobResult.model_validate(service.run_script(
            "cfile", commands, model=str(source), file_type="d3plot", **bundle))
    jobs["render"] = job.job_id
    files = artifact_paths(job, service.settings.workspace, outputs)
    if not private:
        require(job.data["rendered_source"] == commands, "Unexpected rendered source")
    return job, files


def field_commands(family, quantity, builtin):
    commands = [nc.run_script("field.scl", "scl")]
    if builtin is not None:
        require(type(builtin) is int and window_field_id(family, quantity) == builtin,
                "Unexpected built-in fringe field")
        commands.append(nc.fringe(builtin))
    return commands


def verify_batch(folder, scl, commands=None, *, exe=None, private_desktop=False, builtin=None):
    """Bind the requested program to the launched C-file, SCL dependency and native command echo."""
    def evidence(name):
        path = folder / name
        require(path.resolve(strict=True) == path, f"Redirected batch evidence: {name}")
        return path

    record = json.loads(evidence("job.json").read_bytes())
    proc = record["process"]
    cfile = evidence("commands.cfile")
    if private_desktop:
        require(private_desktop is True and commands is not None and proc.get("process_isolation") == "windows_job"
                and proc["capabilities"]["file_version"] == "4.14.0.1", "Unexpected private desktop profile")
    require(record["job_id"] == folder.name and record["status"] == "succeeded"
            and proc.get("private_desktop", False) is private_desktop
            and proc["graphics"] is private_desktop and proc["launch_mode"] == "c" and not proc["timed_out"]
            and not proc["diagnostics"] and proc["returncode"] == 0 and Path(proc["cwd"]) == folder
            and proc["argv"][1:] == [f"c={cfile}", "w=1024x768" if private_desktop else "-nographics"]
            and (exe is None or Path(proc["argv"][0]).resolve(strict=True) == exe), "Unexpected native process")
    if commands is None:
        script = "extract.scl"
        body = [nc.run_script(script, "scl")]
    else:
        script = "field.scl"
        require(evidence("program.cfile").read_text(encoding="utf8") == commands, "Changed program source")
        body = [*commands.splitlines(), nc.run_script("complete.scl", "scl")]
    expected = ["new", nc.open_model("d3plot", "d3plot", openc=True), *body, "exit"]
    require(evidence(script).read_text(encoding="utf8") == scl
            and cfile.read_text(encoding="utf8").splitlines() == expected, "Changed staged native program")
    text, encoding = decode_with_info(evidence("lspost.msg").read_bytes())
    lines = text.splitlines()
    require(not encoding["lossy"] and lines and lines[0] == nc.run_script(cfile, "cfile", style="native"),
            "Missing native command echo")
    # 4.14.0.1 opens the plot without the automatic 'ac' seen on 4.10–4.13.
    # An explicit 'ac' in the submitted program is still required in both cases.
    commands_seen = [line for line in lines[1:] if line == "exit" or line == "new"
                     or line in ("ac", "right", "front", "top", nc.plot_fringe())
                     or line.startswith(("openc ", "state ", "m ", "isometric ", "zoom ", "runscript ",
                                         "fringe ", "range ", "showlegend ", "timestamp ", "print "))]
    version = proc["capabilities"]["file_version"]
    echoed = list(expected) if version == "4.14.0.1" else [*expected[:2], "ac", *expected[2:]]
    if builtin is not None:
        require(private_desktop and type(builtin) is int and builtin in {v[0] for v in WINDOW_FIELDS.values()}
                and "SCLFringeDCToModel" not in scl
                and [line for line in body if line.startswith("fringe ")] == [nc.fringe(builtin)]
                and body.count(nc.run_script("field.scl", "scl")) == 1
                and body.index(nc.fringe(builtin)) == body.index(nc.run_script("field.scl", "scl")) + 1,
                "Unexpected built-in fringe program")
    elif commands is not None:
        index = echoed.index(nc.run_script("field.scl", "scl")) + 1
        imports = re.findall(r"^SCLFringeDCToModel\((NODE|SHELL|SOLID),([01]),n,v,", scl, re.MULTILINE)
        require(len(imports) == 1, "Ambiguous custom fringe import")
        domain, avg_opt = imports[0]
        field_id = 5101 if domain == "NODE" else 5100
        initial = nc.averaging("nodal" if avg_opt == "1" else "none")
        echoed[index:index] = [";".join((body[0], nc.fringe(field_id), nc.plot_fringe(), "")), initial]
    require(commands_seen == echoed, "Native command echo differs from the staged program")
    return version


def stored_layout(arrays, family, quantity, state, time, part_id, point_count, population):
    """Check the actual stored dimensions and mask before accepting a reader's sampling label."""
    key = f"element_{family}_"
    scalar = quantity == "effective_plastic_strain"
    field = arrays[key + ("effective_plastic_strain" if scalar else "stress")]
    ids, times = arrays[key + "ids"], arrays["timesteps"]
    shape = (len(times), len(ids))
    expected = shape + (() if scalar else (6,))
    with_points = shape + (point_count,) + (() if scalar else (6,))
    require(type(point_count) is int and point_count >= 1 and (family != "solid" or point_count == 1)
            and (field.shape == with_points or (point_count == 1 and field.shape == expected)),
            "Stored tensor or scalar dimensions disagree with sampling")
    flags = arrays[key + "is_alive"]
    require(times.ndim == ids.ndim == 1 and 1 <= state <= len(times) and float(times[state-1]) == time
            and np.issubdtype(ids.dtype, np.integer) and len(np.unique(ids)) == len(ids)
            and flags.shape == shape, "Unaligned times, user IDs or deletion flags")
    mask = flags[state-1]
    require(np.isfinite(mask).all() and np.all(mask >= 0) and np.all(mask == np.floor(mask)),
            "Invalid stored material codes")
    if part_id is not None:
        parts, owners = arrays["part_ids"], arrays[key + "part_indexes"]
        require(np.count_nonzero(parts == part_id) == 1 and owners.shape == ids.shape
                and np.issubdtype(owners.dtype, np.integer) and owners.min() >= 0
                and owners.max() < len(parts), "Invalid stored element ownership")
        keep = parts[owners] == part_id
        ids, mask = ids[keep], mask[keep]
    require({int(k): bool(v) for k, v in zip(ids, mask, strict=True)}
            == {k: value is not None for k, value in population.items()}, "Stored element population differs")


def time_at(overview, state, part_id):
    missing = {c.name for c in overview.checks if c.status in ("failed", "missing")}
    require(overview.operation == "result_info" and not overview.error
            and ((overview.status == "succeeded" and not missing) or
                 (overview.status == "partial" and part_id is None and missing == {"part_identity"}))
            and any(c.name == "backends_agree" and c.status == "passed" for c in overview.checks),
            f"Unconfirmed native time axis or identity: {overview.error or missing}")
    data = overview.data
    times = data["times"]
    require(isinstance(times, list), "A complete inline time axis is required")
    require(data["state_index_base"] == 1 and type(state) is int
            and 1 <= state <= len(times) == data["states"] and math.isfinite(times[state - 1]),
            "Request an existing 1-based state")
    if part_id is not None:
        require(type(part_id) is int and 1 <= part_id <= 2_000_000_000
                and data["part_id_scope"] == "stored_user_ids"
                and sum(p["id"] == part_id for p in data["parts"]) == 1,
                "A unique stored user Part ID is required")
    return times[state - 1]


def resolve_frame(overview, state, requested_time, part_id):
    """Match within the stored time span. Equidistant frames choose the earlier one."""
    require((state is None) != (requested_time is None), "Specify exactly one of state and time")
    if requested_time is None:
        return state, time_at(overview, state, part_id)
    require(type(requested_time) in (int, float) and math.isfinite(requested_time),
            "Use a finite time in stored model units")
    time_at(overview, 1, part_id)
    return nearest_frame(overview.data["times"], requested_time)


def nearest_frame(times, requested_time):
    """Require an ordered time span. Prefer the earlier stored frame on exact ties."""
    require(type(requested_time) in (int, float) and math.isfinite(requested_time) and len(times),
            "Use a finite time in stored model units")
    require(all(type(t) in (int, float) and math.isfinite(t) for t in times)
            and all(a < b for a, b in zip(times, times[1:], strict=False)),
            "A strictly increasing finite time axis is required for time matching")
    require(times[0] <= requested_time <= times[-1], "Time outside the stored interval")
    index = min(range(len(times)), key=lambda i: abs(times[i] - requested_time))
    return index + 1, times[index]


def reader_values(data, path, state, time, part_ids, mask, *, family="solid", quantity=QUANTITY,
                  stored_point=None, layer=None):
    selector(family, quantity, stored_point, layer)
    sampling = data["sampling"]
    count, index = sampling.get("count"), sampling.get("index")
    if family == "solid":
        require(type(count) is int and count == 1 and index is None
                and sampling["kind"] == "mean_stored_points", "Solids need exactly one stored point")
    else:
        require(sampling["kind"] == "stored_point" and type(index) is int and index == stored_point
                and type(count) is int and count >= index, "Unexpected shell sampling")
    require(data["state"] == state and data["time"] == time and data["family"] == family
            and data["quantity"] == READERS[quantity] and data["units"] == "as_stored"
            and data["part_ids"] == part_ids and mask in ("alive", "all") and data["mask"] == mask
            and data["mask_policy"]["deletion_status"] == "stored", "Unconfirmed field scope or mask")
    rows = {}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(line for line in stream if not line.startswith("#"))
        require(reader.fieldnames == ["id", "value", "alive"], "Unexpected field columns")
        for row, uid, value, alive in zip(reader, data["ids"], data["values"], data["alive"], strict=True):
            require(type(uid) is int and uid > 0 and uid not in rows and row["id"] == str(uid)
                    and type(alive) is bool and row["alive"] == str(int(alive)) and None not in row
                    and (mask == "all" or alive), "Duplicate, deleted or incorrect element")
            if alive:
                require(type(value) in (int, float) and math.isfinite(value)
                        and (quantity != QUANTITY or value >= 0)
                        and math.isclose(float(row["value"]), value, rel_tol=1e-8),
                        "Invalid or inconsistent live value")
            rows[uid] = value if alive else None
    require((mask != "all" or data["excluded_by_mask"] == 0)
            and 0 < len(rows) == data["row_count"] == data["element_count"] - data["excluded_by_mask"],
            "Incomplete field or missing IDs")
    return rows


def check_population(live, population, quantity=QUANTITY):
    require(live == {uid: v for uid, v in population.items() if v is not None},
            "Stored deletion flags disagree with alive selection")
    require(quantity in READERS and live and min(live.values()) < max(live.values())
            and (quantity != QUANTITY or min(live.values()) >= 0), "Constant or invalid field")


def compare_rows(rows, population):
    # Some builds report current visibility even for deleted elements. Never use
    # nonzero stress or the native visibility flag as a physical deletion mask.
    live = {uid: value for uid, value in population.items() if value is not None}
    native = {}
    for _, _, uid, _, value in rows:
        require(type(uid) is int and uid not in native and uid in population and math.isfinite(value),
                "Unexpected native ID or row")
        native[uid] = value
    require(native.keys() == live.keys() or native.keys() == population.keys(),
            "Native population is incomplete or mixes deletion policies")
    active = {uid: native[uid] for uid in live}
    return active, check_values(live, active)


def all_visible(scl, family):
    # The GUI generator currently emits an empty PID expression for an empty list.
    # Only accept the exact element loop we know, preserving the native visibility check.
    kind = family.upper()
    prefix = (f"for(j=0;j<n;j=j+1){{uid=SCLGetUserId(j,{kind});"
              f"pid=SCLGetUserPartIDFromUserElementID(uid,{kind});if(")
    suffix = f"SCLCheckIfElementisActiveI(j,{kind}))mask[j]=1;}}\n"
    loop = prefix + "() && " + suffix
    lines = scl.splitlines(keepends=True)
    require(lines.count(loop) == 1 and scl.count("if(()") == 1
            and scl.count("SCLCheckIfElementisActiveI(") == 1, "Unexpected native selection code")
    lines[lines.index(loop)] = prefix + suffix
    return "".join(lines)


def make_program(state, time, part_id, low, high, view, *, family="solid", quantity=QUANTITY,
                 stored_point=None, layer=None, zoom=None, builtin=None):
    ipt = selector(family, quantity, stored_point, layer)
    require(type(state) is int and state > 0 and type(time) in (float, int) and math.isfinite(time),
            "Invalid native state or time")
    require(view in ("right", "isometric", "isometric-fit", "top", "front"), "Unknown camera")
    require(part_id is None or type(part_id) is int and 1 <= part_id <= 2_000_000_000, "Invalid Part")
    scl = field_fringe_script(family, quantity, state, time, ipt, [part_id] if part_id else [],
                              Path("native.csv"), result_name(quantity), Path("field-ready.txt"), True,
                              export_only=builtin is not None)
    if part_id is None:
        scl = all_visible(scl, family)
    commands = [nc.state(state)]
    if part_id is not None:
        commands.append(f"m {part_id}")
    commands += ["isometric x" if view.startswith("isometric") else view, "ac"]
    if view == "isometric-fit":
        require(zoom is None, "isometric-fit already sets zoom")
        zoom = 1.0
    if zoom is not None:
        require(type(zoom) in (int, float) and 0.1 <= zoom <= 10, "Invalid zoom factor")
        commands.append(f"zoom {float(zoom)}")
    commands += [*field_commands(family, quantity, builtin), nc.averaging("none"), nc.reverse_signs(False),
                 nc.fringe_bounds(low, high), "showlegend 1", "timestamp 1", nc.print_png("fringe.png")]
    return scl, "\n".join(commands)


def confirm_staging(folder, snapshot):
    """The exact input family must have been copied under its native d3plot names."""
    base = snapshot.plan.source.name
    expected = {"d3plot" + Path(row["path"]).name[len(base):]: row["sha256"] for row in snapshot.records}
    actual = {p.name for p in folder.iterdir() if re.fullmatch("d3plot[0-9]*", p.name, re.I)}
    require(actual == expected.keys(), "Native input family members differ")
    for name, checksum in expected.items():
        path = folder / name
        require(path.resolve(strict=True) == path and digest(path) == checksum, "Native input bytes differ")
