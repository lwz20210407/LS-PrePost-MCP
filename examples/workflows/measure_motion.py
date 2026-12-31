"""Run one checked d3plot motion measurement via the full or compact stdio MCP profile."""
import argparse
import asyncio
import json
import re
from pathlib import Path

from examples.workflows import motion_reference as motion
from examples.workflows.engineering_request import call, require
from examples.workflows.macro_pick import digest
from examples.workflows.measure_mesh import checked_inputs, discover, mesh_session
from ls_prepost_mcp.automation.recipes import ROOT, load_recipe
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.domain.model.access import root_guard
from ls_prepost_mcp.domain.results.family import plan_family
from ls_prepost_mcp.programs import numeric_parameters, render


def verify_job(raw, work, source, snapshot, recipe, params, identity, mode, exe):
    result = JobResult.model_validate(raw)
    require(result.operation == "run_recipe" and result.status == "succeeded"
            and result.backend == "lsprepost" and result.stage == "execution"
            and re.fullmatch("[0-9a-f]{32}", result.job_id or ""), f"Unverified recipe: {result.error}")
    job = work / "jobs" / result.job_id
    guard = root_guard((work,))

    def local(name):
        file = job / name
        guard(file)
        require(file.is_file() and file.parent == job and file.resolve(strict=True) == file,
                "Unexpected job file")
        return file

    request = result.data["recipe"]
    _, template, _, current = load_recipe(ROOT / recipe / "recipe.yaml")
    require(identity == current and request["id"] == recipe and request["origin"] == "bundled"
            and request["parameters"] == params and all(type(v) is int for v in request["parameters"].values())
            and request["source"]["sha256"] == identity["definition"]["sha256"]
            and request["template_sha256"] == identity["template"]["sha256"]
            and result.data["language"] == "scl" and result.data["context"] == "batch"
            and local("program.scl").read_text(encoding="utf8") == render(template, numeric_parameters(params)),
            "Recipe or executed script differs from the request")
    manifest = json.loads(local("job.json").read_bytes())
    proc = manifest["process"]
    argv = proc["argv"]
    require(manifest["job_id"] == result.job_id and manifest["status"] == "succeeded"
            and proc["launch_mode"] == mode and not proc["graphics"] and not proc["timed_out"]
            and proc["returncode"] == 0 and not proc["diagnostics"]
            and Path(argv[0]).resolve(strict=True) == exe.resolve(strict=True)
            and argv[1:] == [mode + "=" + str(local("commands.cfile"))] + (["-nographics"] if mode == "c" else []),
            "Unexpected native launcher or diagnostics")
    expected = {Path(r["path"]): r["sha256"] for r in snapshot.records}
    require(len(expected) == len(manifest["inputs"]) and
            expected == {Path(r["path"]): r["sha256"] for r in manifest["inputs"]},
            "The job used a different result family")
    staged = [p.name for p in job.iterdir() if re.fullmatch(r"d3plot[0-9]*", p.name, re.I)]
    require(set(staged) == {file.name for file in expected}
            and all(digest(local(file.name)) == sha for file, sha in expected.items()),
            "Staged result family differs from the request")
    item, = result.artifacts
    path = local(recipe + ".csv")
    require(Path(item.path) == path and item.verification == "verified" and item.kind == "csv"
            and item.size_bytes == path.stat().st_size and item.sha256 == digest(path),
            "CSV identity differs")
    snapshot.verify()
    data = motion.validate(source, recipe, params, {path.name: path})[path.name]
    require(data["family_sha256"] == motion.family_hash(snapshot) and digest(path) == item.sha256,
            "Input or output changed during comparison")
    snapshot.verify()
    return dict(status="succeeded", recipe=recipe, parameters=params, job_id=result.job_id, mode=mode,
                file_version=proc["capabilities"]["file_version"], csv=path.relative_to(work.parent).as_posix(),
                csv_sha256=item.sha256, **data)


async def run(source, recipe, ids, start_state, end_state, output, executable,
              profile="compact", launch_mode="c"):
    source, output = checked_inputs(source, output, profile, executable)
    require(source.name == "d3plot" and not output.is_relative_to(source.parent),
            "Select the d3plot root and a fresh output outside its family folder")
    require(recipe in motion.INPUTS and launch_mode in ("c", "runc"), "Unknown recipe or launch mode")
    params = dict(zip(motion.INPUTS[recipe], [*ids, start_state, end_state], strict=True))
    snapshot = plan_family(source, root_guard((source.parent,))).capture()
    reference = motion.reference(source, recipe, params)
    require(reference["family_sha256"] == motion.family_hash(snapshot), "Source family changed")
    async with mesh_session(source, output, profile, executable) as (session, work):
        definitions = await discover(session, profile, {recipe: params})
        snapshot.verify()
        raw = await call(session, profile, "run_recipe", recipe=recipe, parameters=params,
                         model=str(source), file_type="d3plot", launch_mode=launch_mode)
        checked = verify_job(raw, work, source, snapshot, recipe, params, definitions[recipe],
                             launch_mode, executable)
    require(checked["expected"] == reference["expected"], "Motion changed across the run")
    checked["profile"] = profile
    with (output / "summary.json").open("x", encoding="utf8") as stream:
        json.dump(checked, stream, indent=2, allow_nan=False)
    return checked


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("source", "output"):
        parser.add_argument("--" + arg, type=Path, required=True)
    parser.add_argument("--recipe", choices=tuple(motion.INPUTS), required=True)
    parser.add_argument("--ids", type=int, nargs="+", required=True)
    parser.add_argument("--start-state", type=int, required=True)
    parser.add_argument("--end-state", type=int, required=True)
    parser.add_argument("--profile", choices=("compact", "full"), default="compact")
    parser.add_argument("--launch-mode", choices=("c", "runc"), default="c")
    parser.add_argument("--native-executable", type=Path, required=True, dest="executable")
    print(json.dumps(asyncio.run(run(**vars(parser.parse_args()))), indent=2, allow_nan=False))
