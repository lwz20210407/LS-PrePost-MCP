"""Run and independently check a shell, part, set or ordered node measurement over full or compact MCP.

Only flat keyword inputs with ordinary node, shell and solid cards are supported.
Example: python -m examples.workflows.measure_selection --model panels.k --recipe
node_set_overlap --ids 31 35 --native-executable <exe> --output <new-directory>
"""
import argparse
import asyncio
import json
import re
from pathlib import Path

from examples.workflows import geometry_reference, shell_quality_reference
from examples.workflows.engineering_request import call, require
from examples.workflows.macro_pick import digest
from examples.workflows.measure_mesh import checked_inputs, discover, mesh_session
from examples.workflows.mesh_reference import reference, validate
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.domain.model.access import root_guard

INPUTS = {
    **geometry_reference.INPUTS,
    **{key: ("part_id",) for key in shell_quality_reference.HEADERS},
    "part_joint_nodes": ("first_id", "second_id"),
    "node_part_nearest": ("node_id", "part_id"),
    "shell_edge_metrics": ("part_id",),
    "part_node_valence": ("part_id",),
    "part_bounds": ("part_id",),
    "part_connectivity": ("part_id",),
    "part_set_summary": ("set_id",),
    "node_set_stats": ("set_id",),
    "shell_set_members": ("set_id",),
    "node_set_overlap": ("first_id", "second_id"),
}


def measurement_functions(recipe):
    if recipe in shell_quality_reference.HEADERS:
        return shell_quality_reference.reference, shell_quality_reference.validate
    if recipe in geometry_reference.INPUTS:
        return geometry_reference.reference, geometry_reference.validate
    return reference, validate


def check_job(raw, work, model, checksum, name, parameters, identity, mode, executable):
    result = JobResult.model_validate(raw)
    require(result.operation == "run_recipe" and result.stage == "execution"
            and result.backend == "lsprepost" and result.status == "succeeded"
            and re.fullmatch("[a-f0-9]{32}", result.job_id or ""), f"{name} failed: {result.error}")
    spec = result.data["recipe"]
    require(spec["id"] == name and spec["origin"] == "bundled" and spec["parameters"] == parameters
            and all(type(x) is int for x in spec["parameters"].values())
            and spec["template_sha256"] == identity["template"]["sha256"]
            and spec["source"]["sha256"] == identity["definition"]["sha256"]
            and result.data["context"] == "batch" and result.data["language"] == "scl",
            "Execution differs from discovered recipe")
    job = work / "jobs" / result.job_id
    guard = root_guard((work,))

    def checked(path):
        guard(path)
        require(path.is_file() and path.resolve(strict=True) == path and path.parent == job,
                "Unexpected job file")
        return path

    require(digest(checked(job / "input_data")) == checksum == digest(model), "Keyword model changed")
    record = json.loads(checked(job / "job.json").read_bytes())
    process = record["process"]
    require(record["job_id"] == result.job_id and process["launch_mode"] == mode
            and Path(process["argv"][0]).resolve(strict=True) == executable.resolve(strict=True)
            and process["returncode"] == 0 and not process["graphics"] and not process["timed_out"]
            and not process["diagnostics"], "Unexpected native execution")
    files = {}
    hashes = {}
    for artifact in result.artifacts:
        path = checked(Path(artifact.path))
        require(path.name not in files and artifact.kind == "csv" and artifact.verification == "verified"
                and path.stat().st_size == artifact.size_bytes and digest(path) == artifact.sha256,
                "Duplicate or invalid CSV")
        files[path.name] = path
        hashes[path.name] = artifact.sha256
    _, verify = measurement_functions(name)
    checks = verify(model, name, parameters, files)
    require(all(digest(f) == hashes[k] for k, f in files.items()) and digest(model) == checksum,
            "Source or report changed during comparison")
    return dict(status="succeeded", recipe=name, parameters=parameters, job_id=result.job_id,
                model_sha256=checksum, file_version=process["capabilities"]["file_version"],
                mode=mode, units="as_stored", checks=checks, sha256=hashes)


def separate_part_set(raw, sid):
    """Insert one blank record only at the verified two-line coupling boundary."""
    lines = raw.splitlines(keepends=True)
    hits = []
    for index in range(3, len(lines) - 1):
        if (lines[index].strip().upper() != b"*SET_PART_LIST"
                or lines[index-3].strip().upper() != b"*CONSTRAINED_LAGRANGE_IN_SOLID"):
            continue
        records = lines[index-2:index]
        if any(not row.strip() or row.lstrip().startswith((b"$", b"*")) for row in records):
            continue
        if lines[index+1].strip() == str(sid).encode("ascii"):
            hits.append(index)
    require(len(hits) == 1, "Need one unambiguous part set after two coupling records")
    index, = hits
    newline = b"\r\n" if lines[index-1].endswith(b"\r\n") else b"\n"
    require(lines[index-1].endswith(newline), "Expected LF or CRLF")
    return b"".join(lines[:index] + [newline] + lines[index:]), index + 1


async def run(model, recipe, ids, output, executable, profile="compact", launch_mode="c",
              *, diagnose_part_set=False):
    model, output = checked_inputs(model, output, profile, executable)
    require(recipe in INPUTS and launch_mode in ("c", "runc"), "Unsupported recipe or launch mode")
    parameters = dict(zip(INPUTS[recipe], ids, strict=True))
    checksum = digest(model)
    read, _ = measurement_functions(recipe)
    original = read(model, recipe, parameters)
    require(not diagnose_part_set or recipe == "part_set_summary", "Diagnostic applies only to part sets")
    async with mesh_session(model, output, profile, executable) as (session, work):
        identities = await discover(session, profile, {recipe: parameters})
        require(digest(model) == checksum, "Model changed during discovery")
        submitted, submitted_hash = model, checksum
        if diagnose_part_set:
            revised, line = separate_part_set(model.read_bytes(), parameters["set_id"])
            work.mkdir(exist_ok=True)
            submitted = work / "part-set-diagnostic.k"
            with submitted.open("xb") as stream:
                stream.write(revised)
            submitted_hash = digest(submitted)
            require(reference(submitted, recipe, parameters) == original, "Part membership or counts changed")
        raw = await call(session, profile, "run_recipe", recipe=recipe, parameters=parameters,
                         model=str(submitted), file_type="keyword", launch_mode=launch_mode)
        result = check_job(raw, work, submitted, submitted_hash, recipe, parameters, identities[recipe],
                           launch_mode, executable)
    require(digest(model) == checksum, "Source changed during measurement")
    if diagnose_part_set:
        result.update(status="diagnostic_only", original_sha256=checksum, blank_record_line=line,
                      scope="Counts on a modified copy only. No solver or full-deck equivalence check.")
    result["profile"] = profile
    with (output / "summary.json").open("x", encoding="utf8") as stream:
        json.dump(result, stream, allow_nan=False, indent=2)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--recipe", choices=tuple(INPUTS), required=True)
    parser.add_argument("--ids", type=int, nargs="+", required=True, help="Ordered user IDs, e.g. A B C for the angle at B")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--native-executable", dest="executable", type=Path, required=True)
    parser.add_argument("--profile", choices=("compact", "full"), default="compact")
    parser.add_argument("--launch-mode", choices=("c", "runc"), default="c")
    parser.add_argument("--diagnose-part-set", action="store_true",
                        help="Measure an explicitly separated copy after a two-record coupling card")
    print(json.dumps(asyncio.run(run(**vars(parser.parse_args()))), allow_nan=False, indent=2))
