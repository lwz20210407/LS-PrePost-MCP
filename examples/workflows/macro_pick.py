"""A05. Preview a node pick from a Selector JSON, or verify it with an explicit headless executable.

Example selector for one corner of Part 7 in reference coordinates:
{"entity_type":"node","predicate":{"kind":"boolean","operator":"intersection","operands":[
  {"kind":"parts","ids":[7]}, {"kind":"sphere","center":[1,2,3],"radius":0.01}]}}
The fixed macro exports the whole model. The native selection readback identifies the picked node.
"""
import argparse
import asyncio
import hashlib
import json
import os
import re
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from ls_prepost_mcp.core.contracts import JobResult, Selector
from ls_prepost_mcp.domain.model.access import root_guard

ROOT = Path(__file__).resolve().parents[2]
MACRO = """*macro begin pick_node
genselect clear
genselect target node
genselect node add node &N1(n)
save keyword "picked.k"
*macro end
"""


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def single_node(result):
    query = JobResult.model_validate(result)
    require(query.operation == "query_entities" and query.status == "succeeded" and query.job_id
            and query.backend == "keyword-engine" and not query.warnings
            and {c.name for c in query.checks if c.status == "passed"} >=
            {"input_bytes_unchanged", "requested_properties"},
            f"Unverified keyword query: {query.error or query.warnings}")
    data = query.data
    require(data["source_kind"] == "keyword" and data["configuration"] == "reference"
            and data["validity"] == "all" and data["state"] is None and data["entity_type"] == "node",
            "Expected a reference node query")
    require(type(data["count"]) is int and data["count"] == len(data["entities"]) == 1,
            f"Pick requires exactly one node, got {data['count']}. Refine the selector.")
    row = data["entities"][0]
    uid = row["entity_id"]
    require(row["entity_type"] == "node" and type(uid) is int and 1 <= uid <= 2_000_000_000,
            "Invalid node user ID")
    return query.job_id, uid


async def pick(call, model, selector, work, *, native=False):
    """Request one model-bound pick and check the prepared cfile before any execution."""
    chosen = Selector.model_validate(selector)
    require(chosen.entity_type == "node" and chosen.configuration == "reference" and chosen.validity == "all",
            "Use a reference node Selector with validity=all")
    selector = chosen.model_dump(mode="json")
    sha = digest(model)
    query = await call("query_entities", path=str(model), source_kind="keyword", selector=selector)
    job, uid = single_node(query)
    require(digest(model) == sha, "Model changed during selection")
    prepared = await call("prepare_native_program", language="macro", macro_name="pick_node", code=MACRO,
                          macro_pick_jobs={"N1": job}, outputs=[{"name": "picked.k", "kind": "keyword"}])
    require(prepared["status"] == "prepared" and prepared["action"] == "prepare_native_program",
            "Macro preparation failed")
    data = prepared["data"]
    binding = data["macro_pick_binding"]
    record = binding["picks"]["N1"]
    require(binding["model"]["path"] == str(model) and binding["model"]["sha256"] == sha
            and record["job_id"] == job and record["entity_type"] == "node"
            and type(record["entity_id"]) is int and record["entity_id"] == uid,
            "Macro pick differs from the source query")
    macro = data["native_macro"]
    require(macro["pick_domains"] == {"N1": "node"} and macro["parameters"] == {"N1": uid}
            and data["rendered_source"].splitlines() == [
                f"parameter N1 {uid}", "genselect clear", "genselect target node",
                f"genselect node add node {uid}", 'save keyword "picked.k"'],
            "Unexpected rendered pick command")
    token = data["sha256"]
    require(re.fullmatch("[a-f0-9]{64}", token) and digest(model) == sha, "Invalid bundle or changed model")
    summary = dict(status="prepared", model_sha256=sha, selector=selector, node_user_id=uid,
                   query_job_id=job, prepared_job_id=prepared["job_id"], bundle_sha256=token,
                   rendered_source=data["rendered_source"])
    if not native:
        return summary

    run = await call("execute_native_program", prepared_job_id=prepared["job_id"], expected_sha256=token,
                     model=str(model), file_type="keyword", graphics=False, inspect_selection=True)
    require(run["action"] == "execute_native_program" and run["status"] == "succeeded"
            and run["backend"] == "lsprepost" and run["process"]["graphics"] is False
            and run["parameters"]["prepared_job_id"] == prepared["job_id"]
            and run["data"]["macro_pick_binding"] == binding
            and run["data"]["bundle_sha256"] == token, f"Unverified native execution: {run.get('error')}")
    require(re.fullmatch("[a-f0-9]{32}", run["job_id"]), "Invalid native job ID")
    folder = work / "jobs" / run["job_id"]
    for name in ("input_data", "selection.txt", "picked.k"):
        root_guard((folder,))(folder / name)
    require(Path(run["job_directory"]).resolve(strict=True) == folder
            and digest(model) == digest(folder / "input_data") == sha, "Native input differs from the query")
    picked = run["data"]["selection"]
    require(type(picked["count"]) is int and picked["count"] == 1 and picked["user_ids"] == [uid]
            and type(picked["user_ids"][0]) is int
            and (folder / "selection.txt").read_text(encoding="utf8").split() == ["1", str(uid)],
            "Native selection disagrees with the queried node")
    artifact, = run["artifacts"]
    export = folder / "picked.k"
    require(artifact["kind"] == "keyword" and artifact["validated"] is True
            and Path(artifact["path"]).resolve(strict=True) == export and digest(export) == artifact["sha256"],
            "Unverified whole-model keyword export")
    return dict(summary, status="succeeded", native_job_id=run["job_id"], selection=picked,
                whole_model_export=dict(path=str(export), sha256=artifact["sha256"]))


async def run(model, selector_file, output, profile="compact", executable=None):
    for path in (model, selector_file):
        root_guard((path.absolute().parent,))(path.absolute())
    model = model.resolve(strict=True)
    selector = json.loads(selector_file.read_text(encoding="utf-8-sig"))
    output = output.resolve()
    require(not output.is_relative_to(model.parent), "Choose a fresh output directory outside the model folder")
    output.mkdir(parents=True, exist_ok=False)
    work = output / "work"
    env = dict(os.environ, LSPP_WORKSPACE=str(work), LSPP_ALLOWED_ROOTS=str(model.parent),
               LSPP_TOOL_PROFILE=profile, PYTHONPATH=os.pathsep.join((str(ROOT / "src"), str(ROOT))))
    env.pop("LSPP_EXECUTABLE", None)
    if executable:
        env["LSPP_EXECUTABLE"] = str(executable.resolve(strict=True))
    host = StdioServerParameters(command=sys.executable, args=["-B", "-m", "ls_prepost_mcp.server"],
                                 cwd=str(output), env=env)
    async with stdio_client(host) as (reader, writer), ClientSession(reader, writer) as session:
        await session.initialize()

        async def invoke(name, **arguments):
            if profile == "compact":
                arguments = dict(operation=name, arguments=arguments, execution="direct")
                name = "lspp_run_operation"
            reply = await session.call_tool(name, arguments)
            require(not reply.isError, f"MCP request failed: {str(reply.content)[:350]}")
            return reply.structuredContent or json.loads(reply.content[0].text)

        summary = await pick(invoke, model, selector, work, native=executable is not None)
    summary["profile"] = profile
    (output / "summary.json").write_text(json.dumps(summary, indent=2, allow_nan=False), encoding="utf8")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("model", type=Path, help="Flat keyword model")
    parser.add_argument("selector_file", type=Path, help="Node Selector JSON")
    parser.add_argument("output", type=Path)
    parser.add_argument("--profile", choices=["compact", "full"], default="compact")
    parser.add_argument("--native-executable", type=Path, help="Opt in to one headless batch execution")
    args = parser.parse_args()
    result = asyncio.run(run(args.model, args.selector_file, args.output, args.profile, args.native_executable))
    print(result["status"], "node", result["node_user_id"], args.output / "summary.json")
    print(result["rendered_source"])
