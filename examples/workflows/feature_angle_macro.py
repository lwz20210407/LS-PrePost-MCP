"""Read one selected, live shell on the same d3plot via A05. Preview by default.

Supply the original keyword, d3plot, and a reviewed feature_angle_states summary.
A state-specific selection identifies the user ID. The fixed macro picks this ID
on the original result family, not on a keyword copy created after the analysis.
Only --native-executable starts a serial, headless LS-PrePost batch.
"""

import argparse
import asyncio
import json
import os
import re
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from examples.workflows import feature_angle_edit as checked
from examples.workflows import feature_angle_states as states
from examples.workflows.engineering_request import ROOT, call, require
from examples.workflows.macro_pick import digest
from examples.workflows.mcp_macro_replay import checked_path, parameter_object, sha
from examples.workflows.native_macro_replay import verify_selection
from ls_prepost_mcp.core.contracts import Selector
from ls_prepost_mcp.domain.model.access import confined, root_guard
from ls_prepost_mcp.domain.results import lasso_backend as lb
from ls_prepost_mcp.domain.results.family import plan_family, reading_family
from ls_prepost_mcp.native import commands as nc
from ls_prepost_mcp.native.versions import require_capability
from ls_prepost_mcp.post_backend import selected_database
from ls_prepost_mcp.program_bundle import identity


def selected_shell(ids, requested):
    require(ids and all(type(i) is int and 0 < i <= 2_000_000_000 for i in ids)
            and ids == sorted(set(ids)), "Expected a nonempty set of selected shell user IDs")
    if requested is None:
        require(len(ids) == 1, "Specify --pick-shell for a multi-shell selection")
        return ids[0]
    require(type(requested) is int and requested in ids, "The requested shell is outside the deformed selection")
    return requested


def checked_inputs(model, plot, selection, selection_sha256, profile, guard):
    raw = selection.read_bytes()
    require(sha(raw) == selection_sha256, "Reviewed feature selection changed")
    report = parameter_object(raw.decode("utf8"))
    require(report["profile"] == profile, "Use the reviewed MCP profile")
    with confined(guard):
        deck = checked.load_deck(model)
        family = plan_family(plot, guard).capture()
        with reading_family(plot, snapshot=family):
            arrays = lb._arrays(plot, ["timesteps", "node_displacement"])
            state = report["state"]
            frames, mesh = states.plan(deck, arrays, state, report["seed_id"], report["feature_angle_degrees"],
                                       report["part_ids"], report["centroid_box"])
            require(frames["deformed"]["shell_ids"], "Empty deformed selection")
            db, _ = selected_database(plot, [state], ["element_shell_stress", "element_shell_is_alive"])
            stored = states.stored_values(frames["deformed"], arrays, lb._reader_arrays(db),
                                          report["requested_quantity"], report["requested_point"])
    checked.check_selection(selection.parent, report, deck, plot, family, frames, mesh, stored)
    return report, frames, family


async def prepare(session, profile, plot, family, reference, uid, node_count):
    """Use the saved user ID only after a fresh reference query and complete family binding."""
    selector = Selector(entity_type="shell", predicate=dict(kind="ids", ids=[uid]))
    frame = dict(reference, selector=selector.model_dump(mode="json"), shell_ids=[uid])
    query = await states.identify(session, profile, plot, "d3plot", frame)
    counts = {"nodes": node_count}
    reply = await call(session, profile, "prepare_native_program", language="macro", code=checked.PICK,
                       macro_pick_jobs={"E1": query["job_id"]}, expected_counts=counts)
    members = [dict(suffix=r["path"][len(str(plot)):], sha256=r["sha256"]) for r in family.records]
    binding = dict(model=dict(source_kind="d3plot", path=str(plot), family=members),
                   picks=dict(E1=dict(job_id=query["job_id"], entity_type="shell", entity_id=uid,
                                      query_status=query["status"], warnings=query["warnings"])))
    code = "\n".join((f"parameter E1 {uid}", nc.selection("clear"), nc.selection_target("shell"),
                      nc.selection_add("shell", uid), ""))
    data = reply["data"]
    require(reply["status"] == "prepared" and reply["action"] == "prepare_native_program"
            and re.fullmatch("[0-9a-f]{32}", reply["job_id"]) and data["macro_pick_binding"] == binding
            and data["native_macro"]["source_text_sha256"] == sha(checked.PICK.encode())
            and data["native_macro"]["parameters"] == {"E1": uid}
            and data["native_macro"]["pick_domains"] == {"E1": "element"}
            and not data["dependencies"] and not data["outputs"] and data["expected_counts"] == counts
            and data["language"] == "cfile" and data["rendered_source"] == code
            and data["sha256"] == identity(code.encode(), data), "Unexpected A05 pick bundle")
    return dict(status="prepared", query=query, shell_id=uid, prepared_job_id=reply["job_id"],
                bundle_sha256=data["sha256"], rendered_source=code, expected_counts=counts), binding


def verify_native(result, summary, work, binding, exe):
    require(result["action"] == "execute_native_program" and result["status"] == "succeeded"
            and result["backend"] == "lsprepost" and not result.get("error"),
            f"Native selection did not complete: {result.get('error')}")
    process = result["process"]
    require(process["graphics"] is False and process["launch_mode"] == "c"
            and process["argv"][1].startswith("c=") and process["argv"][2:] == ["-nographics"]
            and process["returncode"] == 0 and process["timed_out"] is False and not process["diagnostics"]
            and Path(process["argv"][0]).resolve(strict=True) == exe, "Unexpected native process")
    job = result["job_id"]
    data = result["data"]
    require(re.fullmatch("[0-9a-f]{32}", job) and job not in {summary["prepared_job_id"], summary["query"]["job_id"]}
            and result["parameters"]["prepared_job_id"] == summary["prepared_job_id"]
            and result["macro_pick_binding"] == data["macro_pick_binding"] == binding
            and data["declared_contract_verified"] is True and data["bundle_sha256"] == summary["bundle_sha256"]
            and data["counts"]["nodes"] == summary["expected_counts"]["nodes"], "Wrong job, binding or model")
    folder = work / "jobs" / job
    require(Path(result["job_directory"]).resolve(strict=True) == folder, "Unexpected execution folder")
    verify_selection(data["selection"], (folder / "selection.txt").read_text("ascii"), [summary["shell_id"]])
    require((folder / "program.cfile").read_bytes() == summary["rendered_source"].encode("ascii"),
            "Staged macro source changed")
    for member in binding["model"]["family"]:
        require(digest(folder / ("d3plot" + member["suffix"])) == member["sha256"], "Staged d3plot differs")
    return dict(job_id=job, selection=data["selection"], counts=data["counts"], manifest_sha256=digest(folder / "job.json"),
                selection_sha256=digest(folder / "selection.txt"), commands_sha256=digest(folder / "commands.cfile"))


async def run(*, model, d3plot, selection, selection_sha256, output, pick_shell=None, profile="compact",
              native_executable=None):
    require(profile in ("full", "compact"), "Invalid MCP profile")
    model, plot, selection = map(checked_path, (model, d3plot, selection))
    parents = (model.parent, plot.parent)
    allowed = tuple(Path(p) for p in os.getenv("LSPP_ALLOWED_ROOTS", "").split(os.pathsep) if p)
    guard = root_guard(allowed or parents)
    guard(model)
    guard(plot)
    root_guard((output.absolute().parent,))(output.absolute())
    output = output.resolve()
    require(not output.exists() and all(not output.is_relative_to(p) for p in (*parents, selection.parent))
            and os.pathsep not in str(plot.parent), "Use a fresh output folder outside the source and selection")
    report, frames, family = checked_inputs(model, plot, selection, selection_sha256, profile, guard)
    uid = selected_shell(frames["deformed"]["shell_ids"], pick_shell)
    exe = checked_path(native_executable) if native_executable else None
    version = require_capability(exe, "batch") if exe else None
    exe_hash = digest(exe) if exe else None

    def verify():
        family.verify()
        require(digest(selection) == selection_sha256 and checked.files(checked.load_deck(model)) == report["keyword_files"]
                and (not exe or digest(exe) == exe_hash), "Original inputs changed")

    verify()
    work = output / "work"
    work.mkdir(parents=True, exist_ok=False)
    env = {k: v for k, v in os.environ.items() if not k.startswith("LSPP_") or k in ("LSPP_CONFIG_SOURCE", "LSPP_TIMEOUT")}
    env.update(LSPP_WORKSPACE=str(work), LSPP_TOOL_PROFILE=profile, LSPP_ALLOWED_ROOTS=str(plot.parent),
               PYTHONPATH=os.pathsep.join((str(ROOT / "src"), str(ROOT))))
    if exe:
        env["LSPP_EXECUTABLE"] = str(exe)
    host = StdioServerParameters(command=sys.executable, args=["-B", "-m", "ls_prepost_mcp.server"],
                                 cwd=str(output), env=env)
    async with stdio_client(host) as streams, ClientSession(*streams) as session:
        await session.initialize()
        summary, binding = await prepare(session, profile, plot, family, frames["reference"], uid, report["mesh"]["nodes"])
        summary.update(profile=profile, state=report["state"], selection_sha256=selection_sha256,
                       selected_count=len(frames["deformed"]["shell_ids"]), results=report["results"],
                       scope="User ID from a reviewed live shell on the original result family. Reference geometry "
                             "pick via compiled command file. No interactive Macro/Exec or material validation.")
        if exe:
            verify()
            executed = await call(session, profile, "execute_native_program", prepared_job_id=summary["prepared_job_id"],
                                  expected_sha256=summary["bundle_sha256"], model=str(plot), file_type="d3plot",
                                  inspect_selection=True, graphics=False, launch_mode="c")
            proof = verify_native(executed, summary, work, binding, exe)
            summary.update(status="succeeded", native=proof, executable_sha256=exe_hash, file_version=version["file_version"])
    verify()
    with (output / "summary.json").open("x", encoding="utf8") as stream:
        json.dump(summary, stream, indent=2, allow_nan=False)
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("model", "d3plot", "selection", "output"):
        parser.add_argument("--" + name, required=True, type=Path)
    parser.add_argument("--selection-sha256", required=True)
    parser.add_argument("--pick-shell", type=int)
    parser.add_argument("--profile", choices=("full", "compact"), default="compact")
    parser.add_argument("--native-executable", type=Path)
    result = asyncio.run(run(**vars(parser.parse_args())))
    print(result["status"], result["shell_id"], result.get("native", {}).get("selection"))
