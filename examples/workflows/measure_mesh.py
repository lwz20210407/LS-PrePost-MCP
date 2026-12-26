"""A08. Verify a flat keyword mesh and two node user IDs via two headless SCL jobs.

The built-in *NODE reader independently checks coordinates. Signed differences
(end minus start) and distance retain their original model units.
"""
import argparse
import asyncio
import csv
import hashlib
import json
import math
import os
import re
import sys
from contextlib import asynccontextmanager
from pathlib import Path

import numpy as np
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from examples.workflows.engineering_request import ROOT, call, require
from examples.workflows.macro_pick import digest
from ls_prepost_mcp.automation.recipes import ROOT as RECIPES
from ls_prepost_mcp.automation.recipes import load_recipe, validate_parameters
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.domain.model import KeywordDeck, geometry
from ls_prepost_mcp.domain.model.access import confined, root_guard

HEADERS = {
    "mesh_bounds": "node_count,x_min,y_min,z_min,x_max,y_max,z_max",
    "node_distance": "start_id,end_id,dx,dy,dz,distance",
}


def reference(model, start_id, end_id):
    """Require complete, unambiguous user IDs across all plain *NODE blocks."""
    require(start_id != end_id and all(type(i) is int and 1 <= i <= 2_000_000_000
                                       for i in (start_id, end_id)), "Expected two distinct node user IDs")
    with confined(root_guard((model.parent,))):
        deck = KeywordDeck.load(model, max_references=0)
        require(not deck.includes and not deck.warnings and len(deck.files) == 1,
                "Expected a flat keyword model without warnings")
        blocks = deck.blocks("*NODE*")
        require(all(b.name == "*NODE" for b in blocks),
                "Expected only plain *NODE blocks")
        count = sum(bool(line.strip()) for b in blocks for _, line in b.data())
        require(2 <= count <= 1_000_000, "Expected 2 to 1,000,000 nodes")
        ids, xyz = geometry.nodes(deck)
    require(count == len(ids) == len(np.unique(ids))
            and np.all(ids > 0) and np.isfinite(xyz).all(), "Invalid, duplicate or skipped nodes")
    require(start_id in ids and end_id in ids, "Unknown node user ID")
    start, end = (xyz[ids == i][0].tolist() for i in (start_id, end_id))
    return dict(model_sha256=hashlib.sha256(deck.main.original).hexdigest(), node_count=count,
                bounds=dict(min=xyz.min(axis=0).tolist(), max=xyz.max(axis=0).tolist()),
                start_id=start_id, start_xyz=start, end_id=end_id, end_xyz=end,
                delta=[b-a for a, b in zip(start, end, strict=True)], distance=math.dist(start, end))


async def discover(session, profile, params):
    hits = await call(session, profile, "find_recipe", task_id="A08", channel="scl", limit=50)
    identities = {}
    for name in params:
        require(re.fullmatch(r"[a-z][a-z0-9_]{0,79}", name), "Expected a bundled recipe ID")
        spec, _, _, identity = load_recipe(RECIPES / name / "recipe.yaml")
        match, = [row for row in hits if row["id"] == name]
        require(match == dict(spec.model_dump(mode="json"), reference=name, tier="T2"),
                f"Unexpected recipe for {name}")
        validate_parameters(spec.parameters, params[name])
        identities[name] = identity
    return identities


def check_csv(name, raw, ref):
    header, row = csv.reader(raw.decode("ascii").splitlines(), strict=True)
    require(header == HEADERS[name].split(",") and len(row) == len(header), "Invalid CSV columns")
    if name == "mesh_bounds":
        keys = [ref["node_count"]]
        expected = ref["bounds"]["min"] + ref["bounds"]["max"]
    else:
        keys = [ref["start_id"], ref["end_id"]]
        expected = [*ref["delta"], ref["distance"]]
    require(row[:len(keys)] == list(map(str, keys)), "Unexpected CSV node count or IDs")
    measured = list(map(float, row[len(keys):]))
    # SCL reads single-precision coordinates. No absolute tolerance that hides tiny spans or wrong zeros.
    require(all(math.isfinite(value) and math.isclose(value, target, rel_tol=1e-6)
                for value, target in zip(measured, expected, strict=True)), "CSV differs from keyword geometry")
    return dict(zip(header, keys + measured, strict=True))


def verify(data, name, params, identity, work, ref):
    result = JobResult.model_validate(data)
    require(result.operation == "run_recipe" and result.status == "succeeded" and result.stage == "execution"
            and result.backend == "lsprepost" and re.fullmatch("[a-f0-9]{32}", result.job_id or ""),
            f"{name} failed: {result.error}")
    recipe = result.data["recipe"]
    count = result.data["counts"]["nodes"]
    require(result.data["language"] == "scl" and result.data["context"] == "batch"
            and type(count) is int and count == ref["node_count"], "Wrong native context or node count")
    require(recipe["id"] == name and recipe["origin"] == "bundled" and recipe["parameters"] == params
            and all(type(v) is int for v in recipe["parameters"].values())
            and recipe["source"]["sha256"] == identity["definition"]["sha256"]
            and recipe["template_sha256"] == identity["template"]["sha256"], "Unexpected recipe identity")
    artifact, = result.artifacts
    job = work / "jobs" / result.job_id
    path = job / ("bounds.csv" if name == "mesh_bounds" else "distance.csv")
    for source in (path, job / "input_data"):
        root_guard((work,))(source)
        require(source.resolve(strict=True) == source, "Unexpected staged path")
    require(digest(job / "input_data") == ref["model_sha256"], "Staged keyword model changed")
    require(artifact.kind == "csv" and artifact.verification == "verified" and Path(artifact.path) == path
            and path.stat().st_size == artifact.size_bytes <= 4096, "Unverified CSV artifact")
    raw = path.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == artifact.sha256, "CSV hash mismatch")
    return dict(job_id=result.job_id, path=str(path), sha256=artifact.sha256,
                file_version=recipe["installed_profile"]["file_version"], row=check_csv(name, raw, ref))


def checked_inputs(model, output, profile, executable):
    require(profile in ("full", "compact") and executable and executable.is_file(),
            "Select full or compact and provide --native-executable")
    roots = tuple(Path(v) for v in os.getenv("LSPP_ALLOWED_ROOTS", "").split(os.pathsep) if v)
    root_guard(roots or (model.absolute().parent,))(model.absolute())
    model, output = model.resolve(strict=True), output.resolve()
    require(model.is_file() and os.pathsep not in str(model.parent), "Expected one local keyword model")
    return model, output


@asynccontextmanager
async def mesh_session(model, output, profile, executable):
    output.mkdir(parents=True, exist_ok=False)
    work = output / "work"
    env = dict(os.environ, LSPP_WORKSPACE=str(work), LSPP_ALLOWED_ROOTS=str(model.parent),
               LSPP_TOOL_PROFILE=profile, LSPP_EXECUTABLE=str(executable.resolve(strict=True)),
               PYTHONPATH=os.pathsep.join((str(ROOT / "src"), str(ROOT))))
    env.pop("LSPP_EXECUTABLES", None)
    host = StdioServerParameters(command=sys.executable, args=["-B", "-m", "ls_prepost_mcp.server"],
                                 cwd=str(output), env=env)
    async with stdio_client(host) as (reader, writer), ClientSession(reader, writer) as session:
        await session.initialize()
        yield session, work


async def run(model, start_id, end_id, output, profile, executable):
    model, output = checked_inputs(model, output, profile, executable)
    ref = reference(model, start_id, end_id)
    params = dict(mesh_bounds={}, node_distance=dict(start_id=start_id, end_id=end_id))
    jobs = {}
    async with mesh_session(model, output, profile, executable) as (session, work):
        identities = await discover(session, profile, params)
        for name, values in params.items():
            require(digest(model) == ref["model_sha256"], "Keyword model changed")
            data = await call(session, profile, "run_recipe", recipe=name, parameters=values,
                              model=str(model), file_type="keyword")
            jobs[name] = verify(data, name, values, identities[name], work, ref)
    require(digest(model) == ref["model_sha256"], "Keyword model changed")
    summary = dict(status="succeeded", profile=profile, units="as_stored", reference=ref, jobs=jobs)
    with (output / "summary.json").open("x", encoding="utf8") as stream:
        json.dump(summary, stream, indent=2, allow_nan=False)
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--start-id", type=int, required=True)
    parser.add_argument("--end-id", type=int, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--profile", choices=["compact", "full"], default="compact")
    parser.add_argument("--native-executable", type=Path, required=True, dest="executable")
    print(json.dumps(asyncio.run(run(**vars(parser.parse_args()))), indent=2, allow_nan=False))
