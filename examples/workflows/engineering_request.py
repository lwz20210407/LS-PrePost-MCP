"""Discover a bilingual engineering workflow via MCP. Execution requires an explicit plan ID."""

import argparse
import asyncio
import itertools
import json
import math
import os
import re
import sys
import unicodedata
from contextlib import asynccontextmanager
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from examples.workflows import force_history, macro_pick, solid_peak_history
from ls_prepost_mcp.automation.recipes import ROOT as RECIPES
from ls_prepost_mcp.automation.recipes import load_recipe, validate_parameters
from ls_prepost_mcp.automation.workflow_plans import PLANS, workflow_plan
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.domain.model import KeywordDeck, geometry
from ls_prepost_mcp.domain.model.access import root_guard

ROOT = Path(__file__).resolve().parents[2]
DATABASES = {"contact_force_history": "rcforc", "section_force_history": "secforc"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


@asynccontextmanager
async def connect(work, profile, executable=None):
    env = dict(os.environ, LSPP_WORKSPACE=str(work), LSPP_TOOL_PROFILE=profile,
               PYTHONPATH=os.pathsep.join((str(ROOT / "src"), str(ROOT))))
    for key in ("LSPP_ALLOWED_ROOTS", "LSPP_EXECUTABLE", "LSPP_EXECUTABLES"):
        env.pop(key, None)
    if executable:
        env["LSPP_EXECUTABLE"] = str(executable.resolve(strict=True))
    host = StdioServerParameters(command=sys.executable, args=["-B", "-m", "ls_prepost_mcp.server"],
                                 cwd=str(work.parent), env=env)
    async with stdio_client(host) as (reader, writer), ClientSession(reader, writer) as session:
        await session.initialize()
        yield session


async def call(session, profile, operation, /, **arguments):
    tool = operation
    if profile == "compact" and not operation.startswith("lspp_"):
        tool = "lspp_run_operation"
        arguments = dict(operation=operation, arguments=arguments, execution="direct")
    response = await session.call_tool(tool, arguments)
    require(not response.isError, f"{operation} failed: {str(response.content)[:300]}")
    if response.structuredContent is not None:
        data = response.structuredContent
        return data.get("result", data)
    rows = [json.loads(item.text) for item in response.content]
    if operation in ("search_workflows", "find_recipe"):
        return rows
    require(len(rows) == 1, "Expected one operation response")
    return rows[0]


async def discover(session, profile, query):
    """Check the actual advertised schemas before dispatching any local example."""
    tools = {t.name: t.inputSchema for t in (await session.list_tools()).tools}
    if profile == "compact":
        hits = await call(session, profile, "lspp_find_operations", query="search_workflows")
        require(any(r["name"] == "search_workflows" for r in hits["operations"]), "Missing search_workflows")
    else:
        require("search_workflows" in tools, "Missing search_workflows")
    rows = await call(session, profile, "search_workflows", query=query, limit=1)
    if not rows or rows[0].get("kind") != "workflow_plan":
        return dict(profile=profile, plan=None, executed=False, tutorials=rows)
    plan = rows[0]
    require(plan == workflow_plan(query), "Server guide differs from the reviewed local example")
    schemas = {}
    for name in plan["operations"]:
        if profile == "compact":
            row = await call(session, profile, "lspp_describe_operation", operation=name, execution="direct")
            require(row["operation"] == name and row["route"] == "direct", "Unexpected operation route")
            schema = row["input_schema"]
        else:
            schema = tools[name]
        require(schema["type"] == "object" and schema["properties"], f"Missing input schema for {name}")
        schemas[name] = schema.get("required", [])
    result = dict(profile=profile, plan=plan, executed=False, operation_required_arguments=schemas)
    if plan["id"] == "box_mesh":
        hits = await call(session, profile, "find_recipe", query="Block Mesher", task_id="A08", channel="cfile")
        recipe, = [row for row in hits if row["id"] == "box_mesh"]
        spec, _, _, identity = load_recipe(RECIPES / "box_mesh/recipe.yaml")
        require(recipe == dict(spec.model_dump(mode="json"), reference="box_mesh", tier="T2"),
                "Discovered recipe differs from the bundled contract")
        result.update(recipe=recipe, recipe_sha256={k: v["sha256"] for k, v in identity.items()})
    return result


def check_box(path, dimensions):
    deck = KeywordDeck.load(path)
    ids, coords = geometry.nodes(deck)
    eids, _, conn = geometry.elements(deck, "*ELEMENT_SOLID", 8)
    require(not deck.warnings and len(ids) == len(set(ids)) == 8 and len(eids) == 1
            and set(conn[0]) == set(ids), "Invalid solid or connectivity")
    corners = list(itertools.product(*[(0., size) for size in dimensions]))
    for point in coords:
        match = next((p for p in corners if all(math.isclose(a, b, rel_tol=1e-6)
                                                for a, b in zip(point, p, strict=True))), None)
        require(match is not None, "Unexpected box corner or dimensions")
        corners.remove(match)


async def mesh(args, discovery):
    params = dict(zip(("width", "height", "depth"), args.dimensions, strict=True))
    validate_parameters(discovery["recipe"]["parameters"], params)
    try:
        available = find_spec("ansys.dyna.core") is not None
    except ModuleNotFoundError:
        available = False
    require(available, "Install the pydyna extra before meshing to verify solid connectivity")
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    work = output / "work"
    async with connect(work, args.profile, args.native_executable) as session:
        data = await call(session, args.profile, "run_recipe", recipe="box_mesh", parameters=params)
    result = JobResult.model_validate(data)
    require(result.status == "succeeded" and result.operation == "run_recipe", f"Mesh failed: {result.error}")
    recipe = result.data["recipe"]
    digests = discovery["recipe_sha256"]
    require(recipe["origin"] == "bundled" and recipe["id"] == "box_mesh" and recipe["parameters"] == params
            and recipe["source"]["sha256"] == digests["definition"]
            and recipe["template_sha256"] == digests["template"], "Changed mesh recipe")
    artifact, = result.artifacts
    path = Path(artifact.path)
    root_guard((work,))(path)
    require(path.name == "box.k" and artifact.kind == "keyword" and artifact.verification == "verified"
            and macro_pick.digest(path) == artifact.sha256, "Unverified mesh artifact")
    check_box(path, args.dimensions)
    summary = dict(profile=args.profile, job_id=result.job_id, recipe=recipe["id"], parameters=params,
                   nodes=8, solids=1, path=str(path), sha256=artifact.sha256)
    (output / "summary.json").write_text(json.dumps(summary, indent=2, allow_nan=False), encoding="utf8")
    return summary


def validate_request(args, discovery):
    plan = discovery["plan"]
    require(plan and plan["id"] == args.execute, "No matching guide. Preview the request and confirm its ID")
    require(args.profile == discovery["profile"] and plan == workflow_plan(args.query), "Discovery mismatch")
    words = unicodedata.normalize("NFKC", args.query).casefold()
    require(not re.search(r"\d", words.replace("d3plot", "")),
            "Pass numeric parameters separately. Remove numbers from the discovery query")
    for field in plan["required_inputs"]:
        require(getattr(args, field) is not None, "Missing --" + field.replace("_", "-"))
    if args.execute in DATABASES:
        require(args.entity_id > 0, "Select a positive stored entity ID")
        require(all(u is None or u.strip() for u in (args.force_unit, args.time_unit)), "Empty unit")
        require(args.source.name == DATABASES[args.execute] or force_history.SHARD.fullmatch(args.source.name),
                "Source name does not match the selected database")
        require(not args.native_executable or args.source.name == DATABASES[args.execute],
                "Native comparison needs an ASCII file")
    else:
        require(args.entity_id is None and args.force_unit is None and args.time_unit is None,
                "Force parameters apply to force requests only")
    require(args.selector_file is None or args.execute == "macro_pick", "Unexpected node selector")
    require(args.dimensions is None or args.execute == "box_mesh", "Unexpected box dimensions")
    require(args.source is None or args.execute != "box_mesh", "Box Mesher does not accept a source model")
    if args.native_executable:
        require(args.native_executable.is_file(), "Missing native executable")
    if args.source:
        root_guard((args.source.absolute().parent,))(args.source.absolute())
        require(args.source.is_file(), "Missing input file")
    require(not args.output.exists(), "Choose a new output directory")


async def dispatch(args, discovery):
    """Only call fixed, reviewed clients. No code, paths or IDs come from the question."""
    validate_request(args, discovery)
    options = dict(profile=args.profile, executable=args.native_executable)
    if args.execute in DATABASES:
        summary = await force_history.run(args.source, args.output, DATABASES[args.execute], args.entity_id,
                                          args.force_unit or "as_stored", args.time_unit or "as_stored", **options)
    elif args.execute == "solid_peak_history":
        summary = await solid_peak_history.run(args.source, args.output, **options)
    elif args.execute == "macro_pick":
        summary = await macro_pick.run(args.source, args.selector_file, args.output, **options)
    elif args.execute == "box_mesh":
        summary = await mesh(args, discovery)
    else:
        raise ValueError("No reviewed client for this plan")
    path = args.output / ("report/summary.json" if args.execute in DATABASES else "summary.json")
    receipt = dict(discovery, executed=summary.get("status") != "prepared", outcome=summary.get("status", "succeeded"),
                   native_requested=bool(args.native_executable), summary=path.relative_to(args.output).as_posix(),
                   summary_sha256=macro_pick.digest(path))
    with (args.output / "request.json").open("x", encoding="utf8") as stream:
        json.dump(receipt, stream, ensure_ascii=False, indent=2, allow_nan=False)
    return receipt


async def request(args):
    with TemporaryDirectory(prefix="lspp-discover-") as directory:
        async with connect(Path(directory) / "work", args.profile) as session:
            discovery = await discover(session, args.profile, args.query)
    if args.execute is None:
        return discovery
    return await dispatch(args, discovery)


def parse(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("query", help="Discovery terms only. Pass all parameters separately")
    parser.add_argument("--profile", choices=["compact", "full"], default="compact")
    parser.add_argument("--execute", choices=sorted(PLANS), help="Explicitly select the suggested plan ID")
    parser.add_argument("--source", type=Path)
    parser.add_argument("--entity-id", type=int)
    parser.add_argument("--force-unit")
    parser.add_argument("--time-unit")
    parser.add_argument("--selector-file", type=Path)
    parser.add_argument("--dimensions", nargs=3, type=float, metavar=("WIDTH", "HEIGHT", "DEPTH"))
    parser.add_argument("--output", type=Path)
    parser.add_argument("--native-executable", type=Path, help="Explicit opt-in to headless LS-PrePost")
    return parser.parse_args(argv)


if __name__ == "__main__":
    print(json.dumps(asyncio.run(request(parse())), indent=2, ensure_ascii=False, allow_nan=False))
