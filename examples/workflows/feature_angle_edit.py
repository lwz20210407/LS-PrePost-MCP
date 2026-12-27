"""Use a checked deformed shell selection on a keyword copy and preview a reference d3plot pick.

The original deck and result family must match a completed feature_angle_states run.
Only the selected IDs transfer to keyword coordinates. The original result is never
treated as a result of the edited model. This workflow does not start LS-PrePost.
"""

import argparse
import asyncio
import json
import math
import os
import re
import sys
from pathlib import Path

import numpy as np
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from examples.workflows import feature_angle_states as states
from examples.workflows.engineering_request import ROOT, call, require
from examples.workflows.macro_pick import digest
from examples.workflows.mcp_macro_replay import checked_path, parameter_object, sha
from examples.workflows.selection_macro_preview import read_receipt
from ls_prepost_mcp.core.contracts import JobResult, Selector
from ls_prepost_mcp.domain.model import KeywordDeck, geometry
from ls_prepost_mcp.domain.model.access import confined, root_guard
from ls_prepost_mcp.domain.model.fields import is_free_format
from ls_prepost_mcp.domain.model.selectors import resolve
from ls_prepost_mcp.domain.model.text import body, ending
from ls_prepost_mcp.domain.results import lasso_backend as lb
from ls_prepost_mcp.domain.results.family import plan_family, reading_family
from ls_prepost_mcp.native import commands as nc
from ls_prepost_mcp.post_backend import selected_database
from ls_prepost_mcp.program_bundle import identity

PICK = "*macro begin select\ngenselect clear\ngenselect target shell\ngenselect shell add shell &E1(e)\n*macro end"


def stable(value):
    return json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":"))


def load_deck(path):
    with confined(root_guard((path.parent,))):
        deck = KeywordDeck.load(path, max_references=1000)
    require(not deck.warnings, "Unexpected Include or keyword diagnostics")
    return deck


def files(deck):
    return {source.path.relative_to(deck.main.path.parent).as_posix(): source.original_sha256
            for source in deck.files.values()}


def check_selection(folder, saved, deck, plot, snapshot, frames, mesh, stored):
    """Recompute every selected ID. Never load a model or CSV path from an untrusted summary."""
    source = {str(f.path): f.original_sha256 for f in deck.files.values()}
    family = {r["path"]: r["sha256"] for r in snapshot.records}
    require(saved["keyword_files"] == files(deck) and saved["units"] == "as_stored"
            and saved["results"] == {Path(p).name: h for p, h in family.items()}
            and stable(saved["mesh"]) == stable(mesh), "Selection inputs or pairing changed")
    for name, frame in frames.items():
        expected = {k: v for k, v in frame.items() if k not in ("faces", "parts", "xyz")}
        recorded = saved["frames"]["reference" if name == "keyword" else name]
        require(stable(expected) == stable(recorded), "Recomputed shell selection differs")
        item = saved["identification"][name]
        keyword = name == "keyword"
        kind = "keyword" if keyword else "d3plot"
        params, job = read_receipt(folder, item, "query_entities", source if keyword else family)
        rows = job.data["entities"]
        require(params["path"] == str(deck.main.path if keyword else plot) and params["source_kind"] == kind
                and stable(params["selector"]) == stable(frame["selector"]) and job.data["read_only"]
                and job.data["source_kind"] == kind and job.data["entity_type"] == "shell"
                and job.data["configuration"] == frame["selector"]["configuration"]
                and params["state"] == job.data["state"] == frame["selector"]["state"]
                and job.data.get("state_time") == frame["time"]
                and job.status == item["status"] == ("partial" if job.warnings else "succeeded")
                and item["warnings"] == list(job.warnings) and set(job.warnings) <= states.ALLOWED[kind]
                and any(c.name == "input_bytes_unchanged" and c.status == "passed" for c in job.checks)
                and job.data["count"] == item["count"] == len(frame["shell_ids"])
                and stable([r["entity_id"] for r in rows]) == stable(frame["shell_ids"]),
                "Stored query differs from the checked selection")
        for row in rows:
            uid = row["entity_id"]
            corners = frame["faces"][uid]
            require(row["node_ids"] == corners and row["part_id"] == frame["parts"][uid]
                    and row["node_coordinates"] == [frame["xyz"][nid] for nid in corners], "Changed geometry")
            if name == "deformed":
                scalar = row["result"]
                require(scalar["state"] == saved["state"] and scalar["time"] == frame["time"]
                        and scalar["quantity"] == params["quantity"] == stored["quantity"]
                        and scalar["stored_sampling"]["index"] == params["stored_point"] == stored["point"]
                        and scalar["deletion_status"] == "stored" and type(scalar["alive"]) is bool
                        and (scalar["value"], scalar["alive"]) == stored["values"][uid], "Changed query scalar")
    current = frames["deformed"]
    field = saved["field"]
    params, job = read_receipt(folder, field, "extract_field", family)
    data = job.data
    require(job.status == "succeeded" and not job.warnings and params["path"] == str(plot)
            and params["family"] == data["family"] == "shell" and data["mask"] == params["mask"] == "all"
            and params["part_ids"] == saved["part_ids"] and sorted(data["part_ids"]) == sorted(saved["part_ids"])
            and data["time"] == current["time"] and params["units"] == data["units"] == "as_stored"
            and data["state"] == params["state"] == saved["state"]
            and data["quantity"] == params["quantity"] == stored["quantity"]
            and data["sampling"]["index"] == params["stored_point"] == stored["point"]
            and len(data["ids"]) == data["row_count"] == len(stored["values"])
            and all(type(flag) is bool for flag in data["alive"]) and all(type(uid) is int for uid in data["ids"])
            and all(type(v) in (float, int) for v in data["values"])
            and {eid: (v, flag) for eid, v, flag in zip(data["ids"], data["values"], data["alive"], strict=True)}
            == stored["values"], "Stored field or deletion status changed")
    selected = []
    for eid in current["shell_ids"]:
        value, alive = stored["values"][eid]
        require(alive is True, "Selected shell has been deleted at this state")
        selected.append(dict(shell_id=eid, part_id=current["parts"][eid], value=value, alive=alive))
    require(stable(selected) == stable(field["rows"]), "Stored selection values differ")


def request(frame, node_sid, shell_sid, translate, tolerance, pick_shell):
    require(frame["shell_ids"] and frame["node_ids"], "Empty selection cannot be edited")
    require(all(type(n) is int and 1 <= n <= 2_000_000_000 for n in (node_sid, shell_sid)), "Invalid set ID")
    require(isinstance(translate, (tuple, list)) and len(translate) == 3
            and all(type(v) in (float, int) and math.isfinite(v) for v in translate)
            and type(tolerance) in (float, int) and 0 <= tolerance < max(map(abs, translate)),
            "Expected a finite translation and a non-negative tolerance smaller than the largest offset")
    require(pick_shell is None or (type(pick_shell) is int and pick_shell in frame["shell_ids"]),
            "A05 requires one of the selected shell IDs")
    edits = []
    for kind, sid in (("node", node_sid), ("shell", shell_sid)):
        selector = Selector(entity_type=kind, predicate=dict(kind="ids", ids=frame[kind + "_ids"]))
        edits.append(dict(op="create_set", kind=kind, sid=sid, selector=selector.model_dump(mode="json")))
    selection = Selector(entity_type="node", predicate=dict(kind="sets", set_type="node", ids=[node_sid]))
    move = dict(op="transform_nodes", selector=selection.model_dump(mode="json"), translate=list(translate))
    return edits, move


def unchanged_text(deck, exclude=(), selected=frozenset()):
    """Hide only the newly inserted blocks or selected XYZ cells. Retain IDs, TC, RC and other text."""
    result = {}
    for source in deck.files.values():
        text = []
        for block in source.blocks:
            if block in exclude:
                continue
            lines = list(block.lines)
            if selected and block.name == "*NODE":
                rows = deck.layout(block).rows
                _, left, _, first = rows.locate("x")
                _, right, width, last = rows.locate("z")
                for uid, indices in rows.lines():
                    if uid not in selected:
                        continue
                    pos, = indices
                    line = lines[pos]
                    if is_free_format(line):
                        cells = body(line).split(",")
                        lines[pos] = ",".join(cells[:first] + ["<xyz>"] + cells[last + 1:]) + ending(line)
                    else:
                        lines[pos] = line[:left] + "<xyz>" + body(line)[right + width:] + ending(line)
            text.extend(lines)
        key = source.path.relative_to(deck.main.path.parent).as_posix()
        result[key] = "".join(text)
    return result


def check_sets(deck, edits):
    blocks = []
    for edit in edits:
        kind, sid = edit["kind"], edit["sid"]
        name = "*SET_" + kind.upper() + "_LIST"
        # HAT has a pre-existing *SET_SHELL_LIST_GENERATE_TITLE. Check every sibling's SID,
        # but read only our plain LIST. No need to interpret unrelated generated ranges.
        matches = [b for b in deck.blocks("*SET_" + kind.upper() + "*") if deck.get(b, "sid").value == sid]
        require(len(matches) == 1 and matches[0].file is deck.main and matches[0].name == name,
                "New set absent, ambiguous or relocated")
        members = edit["selector"]["predicate"]["ids"]
        width = 20 if kind == "node" and deck.format == "long" else 10
        rows = [body(line) for _, line in matches[0].data()]
        require(rows[0].strip() == str(sid) and all(len(row) % width == 0 for row in rows[1:]),
                "Unexpected new list layout")
        raw = [int(row[i:i+width]) for row in rows[1:] for i in range(0, len(row), width)]
        require(raw == deck.members(matches[0]) == members == resolve(deck, edit["selector"]).tolist(),
                "Set members changed")
        if kind == "node":
            by_set = Selector(entity_type="node", predicate=dict(kind="sets", set_type="node", ids=[sid]))
            require(resolve(deck, by_set).tolist() == members, "Node-set selector differs from new list")
        blocks.extend(matches)
    return blocks


def check_move(before, after, ids, translate, tolerance):
    chosen = set(ids)
    require(unchanged_text(before, selected=chosen) == unchanged_text(after, selected=chosen),
            "Text outside selected node coordinates changed")
    nids, xyz = geometry.nodes(before)
    other, actual = geometry.nodes(after)
    mask = np.isin(nids, ids)
    require(np.array_equal(nids, other) and mask.sum() == len(ids) and len(chosen) == len(ids)
            and np.array_equal(xyz[~mask], actual[~mask]) and np.all((xyz[mask] != actual[mask]).any(axis=1)),
            "Expected all and only selected nodes to move")
    error = float(np.max(np.abs(actual[mask] - (xyz[mask] + translate))))
    require(math.isfinite(error) and error <= tolerance, "Coordinate error exceeds the supplied tolerance")
    return error


async def edit(session, profile, work, action, deck, edits):
    key = "entities" if action == "create_entities" else "operations"
    raw = await call(session, profile, action, model=str(deck.main.path), **{key: edits})
    job = JobResult.model_validate(raw)
    require(job.operation == action and job.job_id and re.fullmatch("[0-9a-f]{32}", job.job_id)
            and job.status == "succeeded" and job.backend == "keyword-engine" and job.check_status == "passed"
            and not job.error and not job.warnings and not job.data["new_dangling"]
            and {"edits_applied", "no_new_dangling_references", "saved_deck_reloads"}
            <= {c.name for c in job.checks if c.status == "passed"}, f"{action} failed: {job.error or job.warnings}")
    root = work / "jobs" / job.job_id / "deck"
    main = root / deck.main.path.name
    require(main == Path(job.data["main"]) and len(job.artifacts) == len(deck.files), "Incomplete deck copy")
    guard = root_guard((work,))
    guard(main)
    output = load_deck(main)
    checksums = files(output)
    require(set(files(deck)) == set(checksums), "Include structure changed")
    seen = set()
    for a in job.artifacts:
        path = Path(a.path)
        guard(path)
        key = path.relative_to(root).as_posix()
        require(path == path.resolve(strict=True) and key not in seen and a.kind == "keyword"
                and a.verification == "verified" and path.stat().st_size == a.size_bytes
                and a.sha256 == checksums[key] == digest(path)
                and Path(a.metadata["source"]) == deck.main.path.parent / key, "Edited artifact differs")
        seen.add(key)
    require(seen == set(checksums), "Missing output artifact")
    return output, dict(job_id=job.job_id, files=checksums, main=main.relative_to(work.parent).as_posix())


async def preview(session, profile, plot, snapshot, reference, uid):
    selector = Selector(entity_type="shell", predicate=dict(kind="ids", ids=[uid]))
    geometry_only = dict(reference, selector=selector.model_dump(mode="json"), shell_ids=[uid])
    job = await states.identify(session, profile, plot, "d3plot", geometry_only)
    reply = await call(session, profile, "prepare_native_program", language="macro", code=PICK,
                       macro_pick_jobs={"E1": job["job_id"]})
    data = reply["data"]
    members = [dict(suffix=r["path"][len(str(plot)):], sha256=r["sha256"]) for r in snapshot.records]
    expected = dict(model=dict(source_kind="d3plot", path=str(plot), family=members),
                    picks=dict(E1=dict(job_id=job["job_id"], entity_type="shell", entity_id=uid,
                                       query_status=job["status"], warnings=job["warnings"])))
    commands = [f"parameter E1 {uid}", nc.selection("clear"), nc.selection_target("shell"),
                nc.selection_add("shell", uid)]
    compiled = "\n".join(commands) + "\n"
    require(reply["status"] == "prepared" and reply["action"] == "prepare_native_program"
            and re.fullmatch("[0-9a-f]{32}", reply["job_id"]) and data["macro_pick_binding"] == expected
            and data["native_macro"]["source_text_sha256"] == sha(PICK.encode())
            and data["native_macro"]["parameters"] == dict(E1=uid) and data["rendered_source"] == compiled
            and data["sha256"] == identity(compiled.encode(), data), "A05 reference binding differs")
    return dict(status="prepared", query=job, shell_id=uid, job_id=reply["job_id"], sha256=data["sha256"],
                rendered_source=compiled)


async def run(model, d3plot, selection, output, node_sid, shell_sid, translate, tolerance,
              pick_shell=None, profile="compact", selection_sha256=None):
    require(profile in ("full", "compact"), "Unknown MCP profile")
    roots = tuple(Path(p) for p in os.getenv("LSPP_ALLOWED_ROOTS", "").split(os.pathsep) if p)
    guard = root_guard(roots or (model.absolute().parent, d3plot.absolute().parent))
    for path in (model, d3plot):
        guard(path.absolute())
    model, plot, selection = map(checked_path, (model, d3plot, selection))
    root_guard((output.absolute().parent,))(output.absolute())
    output = output.resolve()
    parents = (model.parent, plot.parent)
    require(not output.exists() and all(not output.is_relative_to(p) for p in (*parents, selection.parent))
            and all(os.pathsep not in str(p) for p in parents), "Use a fresh, separate output directory")
    raw = selection.read_bytes()
    require(selection_sha256 is None or sha(raw) == selection_sha256, "Reviewed selection digest changed")
    saved = parameter_object(raw.decode("utf8"))
    with confined(guard):
        deck = load_deck(model)
        snapshot = plan_family(plot, guard).capture()
        with reading_family(plot, snapshot=snapshot):
            arrays = lb._arrays(plot, ["timesteps", "node_displacement"])
            state = saved["state"]
            frames, mesh = states.plan(deck, arrays, state, saved["seed_id"], saved["feature_angle_degrees"],
                                       saved["part_ids"], saved["centroid_box"])
            current = frames["deformed"]
            sets, move = request(current, node_sid, shell_sid, translate, tolerance, pick_shell)
            db, _ = selected_database(plot, [state], ["element_shell_stress", "element_shell_is_alive"])
            stored = states.stored_values(current, arrays, lb._reader_arrays(db), saved["requested_quantity"],
                                          saved["requested_point"])
    check_selection(selection.parent, saved, deck, plot, snapshot, frames, mesh, stored)

    def verify():
        snapshot.verify()
        require(selection.read_bytes() == raw and files(load_deck(model)) == files(deck), "Original inputs changed")

    verify()
    output.mkdir(parents=True, exist_ok=False)
    work = output / "work"
    env = {k: v for k, v in os.environ.items() if not k.startswith("LSPP_")}
    env.update(LSPP_WORKSPACE=str(work), LSPP_TOOL_PROFILE=profile,
               LSPP_ALLOWED_ROOTS=os.pathsep.join(map(str, parents)),
               PYTHONPATH=os.pathsep.join((str(ROOT / "src"), str(ROOT))))
    host = StdioServerParameters(command=sys.executable, args=["-B", "-m", "ls_prepost_mcp.server"],
                                 cwd=str(output), env=env)
    async with stdio_client(host) as streams, ClientSession(*streams) as session:
        await session.initialize()
        macro = await preview(session, profile, plot, snapshot, frames["reference"], pick_shell) if pick_shell else None
        set_deck, created = await edit(session, profile, work, "create_entities", deck, sets)
        blocks = check_sets(set_deck, sets)
        require(unchanged_text(deck) == unchanged_text(set_deck, blocks), "Existing keyword text changed")
        moved_deck, moved = await edit(session, profile, work, "mesh_ops", set_deck, [move])
    check_sets(moved_deck, sets)
    error = check_move(set_deck, moved_deck, current["node_ids"], translate, tolerance)
    require(files(load_deck(set_deck.main.path)) == created["files"], "Set copy changed during translation")
    verify()
    result = dict(status="host_verified", profile=profile, selection_sha256=sha(raw), state=state,
                  time=current["time"], units="as_stored", keyword_files=files(deck), results=saved["results"],
                  sets=sets, move=move, tolerance=tolerance, max_absolute_error=error, created=created, moved=moved,
                  preview=macro, scope="Selected IDs on original keyword coordinates. Shared nodes also affect "
                  "adjacent elements. Optional A05 reference d3plot preview only. No native or solver execution.")
    with (output / "summary.json").open("x", encoding="utf8") as f:
        json.dump(result, f, indent=2, allow_nan=False)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("model", "d3plot", "selection", "output"):
        parser.add_argument("--" + name, required=True, type=Path)
    for name in ("node-sid", "shell-sid"):
        parser.add_argument("--" + name, required=True, type=int)
    parser.add_argument("--translate", nargs=3, required=True, type=float, metavar=("DX", "DY", "DZ"))
    parser.add_argument("--tolerance", required=True, type=float, help="Maximum coordinate error in input units")
    parser.add_argument("--pick-shell", type=int, help="Preview one selected shell in the original result family")
    parser.add_argument("--selection-sha256", help="Optional reviewed feature_angle_states summary digest")
    parser.add_argument("--profile", choices=("compact", "full"), default="compact")
    result = asyncio.run(run(**vars(parser.parse_args())))
    print(result["status"], result["moved"]["main"])
