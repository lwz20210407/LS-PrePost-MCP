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

from examples.workflows.fringe_readback import compare, read_fringe
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.domain.model.access import root_guard
from ls_prepost_mcp.domain.results.family import plan_family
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
    times = overview.data["times"]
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
        family="solid", quantity=QUANTITY, stored_point=None, layer=None, requested_time=None, zoom=None):
    request = dict(family=family, quantity=quantity, stored_point=stored_point, layer=layer)
    ipt = selector(**request)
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
    low, high = min(live.values()), max(live.values())
    for name, expected in (("min", low), ("max", high)):
        point = reader.data["extrema"][name]
        require(point["state"] == state and live.get(point["id"]) == point["value"] == expected,
                "Inconsistent reported field extrema")
    scl, commands = make_program(state, time, part_id, low, high, view, zoom=zoom, **request)
    script = output / "field.scl"
    nc.write_scl(script, scl)
    snapshot.verify()
    job = JobResult.model_validate(service.run_script(
        "cfile", commands, model=str(source), file_type="d3plot",
        dependencies=[dict(name=script.name, path=str(script))],
        outputs=[dict(name=k, kind=v) for k, v in OUTPUTS.items()]))
    files = artifact_paths(job, work, OUTPUTS)
    folder = files["native.csv"].parent
    native_job = json.loads((folder / "job.json").read_bytes())
    proc = native_job["process"]
    require(native_job["job_id"] == job.job_id and job.data["rendered_source"] == commands
            and digest(folder / "field.scl") == digest(script) and not proc["diagnostics"]
            and Path(proc["argv"][0]).resolve(strict=True) == exe and proc["graphics"] is False
            and proc["launch_mode"] == "c" and proc["argv"][2:] == ["-nographics"]
            and not proc["timed_out"] and proc["returncode"] == 0, "Unexpected native execution")
    rows, total = parse_field(files["native.csv"], files["field-ready.txt"], family, quantity,
                              state, time, parts or range(1, 2_000_000_001))
    require(total >= len(population) and (parts or total == len(population)), "Unexpected element count")
    active, difference = compare_rows(rows, population)
    image = read_fringe(files["fringe.png"], quantity=quantity)
    for source_name, values in (("reader", live), ("native", active)):
        errors = compare(image, time=time, values=values, quantity=quantity)
        require(not errors, f"Image disagrees with {source_name}: {errors}")
    snapshot.verify()
    records = sorted((Path(r["path"]).name, r["sha256"]) for r in snapshot.records)
    fingerprint = hashlib.sha256("".join(f"{name}\t{sha}\n" for name, sha in records).encode()).hexdigest()
    summary = dict(
        status="succeeded", file_version=proc["capabilities"]["file_version"], family_sha256=fingerprint,
        requested_time=requested_time, time_offset=None if requested_time is None else time-requested_time,
        zoom=1.0 if view == "isometric-fit" else zoom,
        family_files=len(records), state=state, time=time, part_id=part_id, view=view, units="as_stored",
        family=family, quantity=quantity, reader_quantity=reader_quantity, mask="stored_alive",
        stored_points=reader.data["sampling"]["count"], stored_point=stored_point,
        layer=layer, native_selector=ipt, averaging="none",
        total_in_scope=len(population), alive=len(live), deleted=len(population)-len(live),
        native_rows=len(rows), extrema=reader.data["extrema"], max_abs_error=difference, image=image,
        jobs=dict(overview=overview.job_id, reader=reader.job_id, population=population_job.job_id,
                  render=job.job_id),
        sha256=dict(live_csv=reader.artifacts[0].sha256, all_csv=population_job.artifacts[0].sha256,
                    **{key: digest(path) for key, path in files.items()}),
        scope="IDs and active values plus PNG labels, scale and nonempty color region. No pixel-to-ID mapping.",
    )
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
