"""Compare stored and native solid von Mises by user ID, then read the actual PNG.

Requires Lasso, an explicit batch executable and a fresh external output directory.
Only a single stored point, as-stored units and the two tested PNG layouts are supported.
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
from ls_prepost_mcp.fringe_presentation import result_name
from ls_prepost_mcp.gui_fringe import field_fringe_script, parse_field
from ls_prepost_mcp.native import commands as nc
from ls_prepost_mcp.service import Service

QUANTITY = "von_mises"
OUTPUTS = {"field-ready.txt": "text", "native.csv": "csv", "fringe.png": "png"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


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


def reader_values(data, path, state, time, part_ids, mask):
    require(data["state"] == state and data["time"] == time and data["family"] == "solid"
            and data["quantity"] == QUANTITY and data["units"] == "as_stored"
            and data["part_ids"] == part_ids and data["mask"] == mask
            and data["sampling"]["kind"] == "mean_stored_points" and data["sampling"]["count"] == 1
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
                require(value is not None and math.isfinite(value) and value >= 0
                        and math.isclose(float(row["value"]), value, rel_tol=1e-8),
                        "Invalid or inconsistent live value")
            rows[uid] = value if alive else None
    require(0 < len(rows) == data["row_count"] == data["element_count"] - data["excluded_by_mask"],
            "Incomplete field or missing IDs")
    return rows


def check_population(live, population):
    require(live == {uid: v for uid, v in population.items() if v is not None},
            "Stored deletion flags disagree with alive selection")
    require(0 <= min(live.values()) < max(live.values()), "Constant or invalid field")


def compare_rows(rows, population):
    # Some builds report current visibility even for deleted elements. Never use
    # nonzero stress or the native visibility flag as a physical deletion mask.
    live = {uid: value for uid, value in population.items() if value is not None}
    native = {}
    for _, _, uid, _, value in rows:
        require(uid not in native and uid in population and math.isfinite(value), "Unexpected native ID or row")
        native[uid] = value
    require(native.keys() == live.keys() or native.keys() == population.keys(),
            "Native population is incomplete or mixes deletion policies")
    active = {uid: native[uid] for uid in live}
    for uid, value in active.items():
        require(math.isclose(value, live[uid], rel_tol=1e-6), f"Native field differs at element {uid}")
    return active, max(abs(value - live[uid]) for uid, value in active.items())


def make_program(state, time, part_id, low, high, view):
    require(view in ("right", "isometric"), "Unknown camera")
    require(part_id is None or type(part_id) is int and 1 <= part_id <= 2_000_000_000, "Invalid Part")
    scl = field_fringe_script("solid", QUANTITY, state, time, "0", [part_id] if part_id else [],
                              Path("native.csv"), result_name(QUANTITY), Path("field-ready.txt"), True)
    if part_id is None:
        # The existing GUI generator expects a nonempty list of selected parts.
        # Select all natively without inferring user Part IDs from title records.
        token = "if(() && SCLCheckIfElementisActiveI(j,SOLID))"
        require(scl.count(token) == 1, "Unexpected native selection code")
        scl = scl.replace(token, "if(SCLCheckIfElementisActiveI(j,SOLID))")
    commands = [nc.state(state)]
    if part_id is not None:
        commands.append(f"m {part_id}")
    commands += ["right" if view == "right" else "isometric x", "ac",
                 nc.run_script("field.scl", "scl"), nc.averaging("none"), nc.reverse_signs(False),
                 nc.fringe_bounds(low, high), "showlegend 1", "timestamp 1", nc.print_png("fringe.png")]
    return scl, "\n".join(commands)


def run(source, state, output, native_executable, *, part_id=None, view="isometric"):
    plan = plan_family(source, guard=root_guard((source.absolute().parent,)))
    source, output = source.resolve(strict=True), output.resolve()
    exe = native_executable.resolve(strict=True)
    require(not output.is_relative_to(source.parent), "Choose a fresh directory outside the result folder")
    snapshot = plan.capture()
    output.mkdir(parents=True, exist_ok=False)
    work = output / "work"
    service = Service(Settings(work, exe, allowed_roots=(source.parent, output)))
    overview = JobResult.model_validate(service.result_info(str(source), native_check=True))
    time = time_at(overview, state, part_id)
    parts = None if part_id is None else [part_id]

    def field(mask):
        job = JobResult.model_validate(service.extract_field(str(source), "solid", QUANTITY, state=state,
                                       mask=mask, units="as_stored", part_ids=parts))
        filename = f"solid_von_mises_state_{state}.csv"
        path = artifact_paths(job, work, {filename: "csv"})[filename]
        return job, reader_values(job.data, path, state, time, parts, mask)

    reader, live = field("alive")
    population_job, population = field("all")
    check_population(live, population)
    low, high = min(live.values()), max(live.values())
    for name, expected in (("min", low), ("max", high)):
        point = reader.data["extrema"][name]
        require(point["state"] == state and live.get(point["id"]) == point["value"] == expected,
                "Inconsistent reported field extrema")
    scl, commands = make_program(state, time, part_id, low, high, view)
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
    rows, total = parse_field(files["native.csv"], files["field-ready.txt"], "solid", QUANTITY,
                              state, time, parts or range(1, 2_000_000_001))
    require(total >= len(population) and (parts or total == len(population)), "Unexpected solid count")
    active, difference = compare_rows(rows, population)
    image = read_fringe(files["fringe.png"])
    for source_name, values in (("reader", live), ("native", active)):
        errors = compare(image, time=time, values=values)
        require(not errors, f"Image disagrees with {source_name}: {errors}")
    snapshot.verify()
    family = sorted((Path(r["path"]).name, r["sha256"]) for r in snapshot.records)
    fingerprint = hashlib.sha256("".join(f"{name}\t{sha}\n" for name, sha in family).encode()).hexdigest()
    summary = dict(
        status="succeeded", file_version=proc["capabilities"]["file_version"], family_sha256=fingerprint,
        family_files=len(family), state=state, time=time, part_id=part_id, view=view, units="as_stored",
        family="solid", quantity=QUANTITY, mask="stored_alive", stored_points=1, averaging="none",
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
    parser.add_argument("--state", type=int, required=True)
    parser.add_argument("--part-id", type=int)
    parser.add_argument("--view", choices=["isometric", "right"], default="isometric")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--native-executable", type=Path, required=True)
    print(json.dumps(run(**vars(parser.parse_args())), indent=2, allow_nan=False))
