"""Compare stored and native solid or shell scalars by user ID, then read the actual PNG.

Requires Lasso, an explicit batch executable and a fresh external output directory.
Solids require one stored point. Shells require an independent stored point and native
layer. Agreement applies only to the requested field, elements and state. Values use
as-stored units, including the material-dependent effective plastic strain channel.
"""
import argparse
import csv
import hashlib
import json
import math
import re
from pathlib import Path

import numpy as np

from examples.workflows.fringe_readback import compare, read_fringe
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.core.native_log import decode_with_info
from ls_prepost_mcp.domain.model.access import root_guard
from ls_prepost_mcp.domain.results.family import plan_family, reading_family
from ls_prepost_mcp.field_contracts import SamplingSpec
from ls_prepost_mcp.fringe_presentation import result_name
from ls_prepost_mcp.gui_fringe import field_fringe_script, parse_field
from ls_prepost_mcp.native import commands as nc
from ls_prepost_mcp.service import Service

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


def verify_batch(folder, scl, commands=None, *, exe=None):
    """Bind the requested program to the launched C-file, SCL dependency and native command echo."""
    def evidence(name):
        path = folder / name
        require(path.resolve(strict=True) == path, f"Redirected batch evidence: {name}")
        return path

    record = json.loads(evidence("job.json").read_bytes())
    proc = record["process"]
    cfile = evidence("commands.cfile")
    require(record["job_id"] == folder.name and record["status"] == "succeeded"
            and proc["graphics"] is False and proc["launch_mode"] == "c" and not proc["timed_out"]
            and not proc["diagnostics"] and proc["returncode"] == 0 and Path(proc["cwd"]) == folder
            and proc["argv"][1:] == [f"c={cfile}", "-nographics"]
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
    require(not encoding["lossy"] and lines and lines[0] == f'openc command "{cfile}" nodialog',
            "Missing native command echo")
    # Native initialization adds an automatic 'ac'. The field SCL invocation also
    # echoes the current frame and its own averaging command before control returns.
    commands_seen = [line for line in lines[1:] if line == "exit" or line == "new"
                     or line in ("ac", "right", "front", "top")
                     or line.startswith(("openc ", "state ", "m ", "isometric ", "zoom ", "runscript ",
                                         "range ", "showlegend ", "timestamp ", "print "))]
    echoed = [*expected[:2], "ac", *expected[2:]]
    if commands is not None:
        index = echoed.index(nc.run_script("field.scl", "scl")) + 1
        imports = re.findall(r"^SCLFringeDCToModel\((NODE|SHELL|SOLID),([01]),n,v,", scl, re.MULTILINE)
        require(len(imports) == 1, "Ambiguous custom fringe import")
        domain, avg_opt = imports[0]
        field_id = 5101 if domain == "NODE" else 5100
        initial = "range avgfrng node" if avg_opt == "1" else nc.averaging("none")
        echoed[index:index] = [f"{body[0]};fringe {field_id};pfringe;", initial]
    require(commands_seen == echoed, "Native command echo differs from the staged program")
    return proc["capabilities"]["file_version"]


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
    for uid, value in active.items():
        require(math.isclose(value, live[uid], rel_tol=1e-6), f"Native field differs at element {uid}")
    return active, max(abs(value - live[uid]) for uid, value in active.items())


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
                 stored_point=None, layer=None, zoom=None):
    ipt = selector(family, quantity, stored_point, layer)
    require(type(state) is int and state > 0 and type(time) in (float, int) and math.isfinite(time),
            "Invalid native state or time")
    require(view in ("right", "isometric", "isometric-fit", "top", "front"), "Unknown camera")
    require(part_id is None or type(part_id) is int and 1 <= part_id <= 2_000_000_000, "Invalid Part")
    scl = field_fringe_script(family, quantity, state, time, ipt, [part_id] if part_id else [],
                              Path("native.csv"), result_name(quantity), Path("field-ready.txt"), True)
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
    commands += [nc.run_script("field.scl", "scl"), nc.averaging("none"), nc.reverse_signs(False),
                 nc.fringe_bounds(low, high), "showlegend 1", "timestamp 1", nc.print_png("fringe.png")]
    return scl, "\n".join(commands)


def run(source, state, output, native_executable, *, part_id=None, view="isometric",
        family="solid", quantity=QUANTITY, stored_point=None, layer=None, requested_time=None, zoom=None,
        averaging="none"):
    request = dict(family=family, quantity=quantity, stored_point=stored_point, layer=layer)
    ipt = selector(**request)
    require(averaging in ("none", "minmax", "nodal"), "Unknown display averaging")
    if averaging != "none":
        require(family == "shell" and part_id is None and view == "isometric-fit" and zoom is None,
                "Averaged readback requires the complete visible shell sheet in isometric-fit")
    reader_quantity = READERS[quantity]
    plan = plan_family(source, guard=root_guard((source.absolute().parent,)))
    source, output = source.resolve(strict=True), output.resolve()
    exe = native_executable.resolve(strict=True)
    require(not output.is_relative_to(source.parent), "Choose a fresh directory outside the result folder")
    snapshot = plan.capture()
    output.mkdir(parents=True, exist_ok=False)
    work = output / "work"
    service = Service(Settings(work, exe, allowed_roots=(source.parent, output)))
    overview = JobResult.model_validate(service.result_info(str(source), native_check=True))
    state, time = resolve_frame(overview, state, requested_time, part_id)
    parts = None if part_id is None else [part_id]

    def field(mask):
        job = JobResult.model_validate(service.extract_field(
            str(source), family, reader_quantity, state=state, mask=mask, units="as_stored", part_ids=parts,
            stored_point=stored_point,
        ))
        filename = f"{family}_{reader_quantity}_state_{state}.csv"
        path = artifact_paths(job, work, {filename: "csv"})[filename]
        return job, reader_values(job.data, path, state, time, parts, mask, **request)

    reader, live = field("alive")
    population_job, population = field("all")
    check_population(live, population, quantity)
    require(reader.data["sampling"] == population_job.data["sampling"]
            and reader.data["element_count"] == len(population)
            and reader.data["extrema"]["count"] == len(live), "Inconsistent population or sampling")
    key = f"element_{family}_"
    field_key = key + ("effective_plastic_strain" if quantity == "effective_plastic_strain" else "stress")
    with reading_family(source, snapshot=snapshot) as family_reader:
        db = family_reader.open(state_array_filter=["timesteps", key + "is_alive", field_key])
        arrays = {str(getattr(k, "value", k)): v for k, v in db.arrays.items()}
        stored_layout(arrays, family, quantity, state, time, part_id, reader.data["sampling"]["count"], population)
        del db, arrays
    low, high = min(live.values()), max(live.values())
    for name, expected in (("min", low), ("max", high)):
        point = reader.data["extrema"][name]
        require(point["state"] == state and live.get(point["id"]) == point["value"] == expected,
                "Inconsistent reported field extrema")
    if averaging == "none":
        scl, commands = make_program(state, time, part_id, low, high, view, zoom=zoom, **request)
    else:
        from examples.workflows.fringe_averaging import averaging_program

        require(len(live) == len(population), "Cannot check averaging across deleted shells")
        scl, commands = averaging_program(state, time, [low, high], quantity, layer, stored_point, averaging)
    script = output / "field.scl"
    nc.write_scl(script, scl)
    snapshot.verify()
    job = JobResult.model_validate(service.run_script(
        "cfile", commands, model=str(source), file_type="d3plot",
        dependencies=[dict(name=script.name, path=str(script))],
        outputs=[dict(name=k, kind=v) for k, v in OUTPUTS.items()]))
    files = artifact_paths(job, work, OUTPUTS)
    folder = files["native.csv"].parent
    require(job.data["rendered_source"] == commands, "Unexpected rendered source")
    version = verify_batch(folder, scl, commands, exe=exe)
    rows, total = parse_field(files["native.csv"], files["field-ready.txt"], family, quantity,
                              state, time, parts or range(1, 2_000_000_001))
    require(total >= len(population) and (parts or total == len(population)), "Unexpected element count")
    active, difference = compare_rows(rows, population)
    image = read_fringe(files["fringe.png"], quantity=quantity)
    for source_name, values in (("reader", live), ("native", active)):
        errors = compare(image, time=time, values=values, quantity=quantity)
        require(not errors, f"Image disagrees with {source_name}: {errors}")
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
        jobs=dict(overview=overview.job_id, reader=reader.job_id, population=population_job.job_id,
                  render=job.job_id),
        sha256=dict(live_csv=reader.artifacts[0].sha256, all_csv=population_job.artifacts[0].sha256,
                    **{key: digest(path) for key, path in files.items()}),
        scope="IDs and active values plus PNG labels, scale and nonempty color region. No pixel-to-ID mapping.",
    )
    if averaging != "none":
        from examples.workflows.fringe_averaging import check

        raw = dict(status="raw_verified", avg_opt=0, averaging=averaging, legacy_spelling=False,
                   source_sha256=fingerprint, job_id=job.job_id, file_version=version,
                   quantity=quantity, state=state, time=time, range=[low, high], layer=layer,
                   stored_point=stored_point, hashes={name: summary["sha256"][name] for name in files})
        capture = output / "probe.json"
        with capture.open("x", encoding="utf8") as stream:
            json.dump(raw, stream, indent=2, allow_nan=False)
        inspection = check(source, capture)
        require(json.loads(capture.read_bytes()) == raw and inspection["status"] == "succeeded"
                and inspection["observed"] == averaging and inspection["job_id"] == job.job_id,
                "Image does not confirm requested display averaging")
        summary["display"] = inspection
        summary["scope"] = "Raw values by ID, PNG labels and averaging at distinct interior patches."
        snapshot.verify()
        artifact_paths(job, work, OUTPUTS)
    (output / "summary.json").write_text(json.dumps(summary, indent=2, allow_nan=False), encoding="utf8")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    frame = parser.add_mutually_exclusive_group(required=True)
    frame.add_argument("--state", type=int)
    frame.add_argument("--time", type=float, dest="requested_time",
                       help="Nearest stored frame in model units. The earlier frame wins ties.")
    parser.add_argument("--zoom", type=float, help="Explicit camera zoom after auto-centering")
    parser.add_argument("--part-id", type=int)
    parser.add_argument("--family", choices=("solid", "shell"), default="solid")
    parser.add_argument("--quantity", choices=sorted(READERS), default=QUANTITY)
    parser.add_argument("--stored-point", type=int, help="Shell storage index, 1-based")
    parser.add_argument("--layer", choices=LAYERS, help="Shell SCL layer, verified for these rows only")
    parser.add_argument("--view", choices=["isometric", "right", "isometric-fit", "top", "front"], default="isometric")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--native-executable", type=Path, required=True)
    print(json.dumps(run(**vars(parser.parse_args())), indent=2, allow_nan=False))
