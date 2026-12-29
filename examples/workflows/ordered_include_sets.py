"""Materialize an ordered node LIST in a fresh copy of a plain INCLUDE assembly.

Source sets and any existing ADD stay untouched. Ordered verification reads the saved
keyword definitions; it never interprets a sorted selector query as stored member order.
"""

import argparse
import asyncio
import json
import os
import re
from pathlib import Path

from examples.workflows import include_impact as impact
from examples.workflows.engineering_request import call, connect, require
from examples.workflows.ordered_node_sets import MAX_MEMBERS
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.domain.model import KeywordDeck
from ls_prepost_mcp.domain.model.access import confined, root_guard
from ls_prepost_mcp.domain.model.node_sets import NodeSets


def tree(model):
    report, files, edges = impact._tree(model.parent, model)
    require(report["references"] and all(
        ref["kind"] == "file" and ref["keyword"] == "*INCLUDE" for ref in report["references"]
    ), "Expected a plain relative INCLUDE tree without instance offsets")
    return files, edges


def resolve(model, sid, set_ids, *, existing=False):
    require(type(sid) is int and sid > 0 and type(set_ids) is list and 0 < len(set_ids) <= 100
            and all(type(k) is int and k > 0 for k in set_ids) and len(set(set_ids)) == len(set_ids)
            and sid not in set_ids, "Supply a fresh SID and distinct positive operand set IDs")
    with confined(root_guard((model.parent,))):
        deck = KeywordDeck.load(model)
        require(not deck.warnings and not deck.references(True).dangling(), "Unexpected deck diagnostics")
        index = NodeSets(deck)
        require(not index.unknown and (sid in index.blocks) == existing, "Missing or conflicting target SID")
        order = {}
        count = 0
        for operand in set_ids:
            values = index.resolve(operand)
            count += len(values)
            require(values and count <= MAX_MEMBERS, "Empty set or cumulative member limit exceeded")
            order.update(dict.fromkeys(values))
        if existing:
            definition = index.definition(sid)
            require(definition.kind == "list" and list(definition.operands) == index.resolve(sid) == list(order),
                    "Stored LIST members differ from first occurrence in source set order")
    return list(order)


def verify_tree(model, original, files, edges, sid, set_ids, expected):
    current, paths = tree(model)
    require(edges == paths and current.keys() == files.keys()
            and all(current[k] == v for k, v in files.items() if k != model.name),
            "An included file or the INCLUDE graph changed")
    require(resolve(model, sid, set_ids, existing=True) == expected, "Source node sets changed")
    # Only a new LIST in the main file is allowed. Compare across its insertion point.
    with confined(root_guard((model.parent,))):
        deck = KeywordDeck.load(model)
        blocks = [b for b in deck.main.keyword_blocks() if b.name == "*SET_NODE_LIST"
                  and deck.get(b, "sid").value == sid]
        require(len(blocks) == 1, "Expected exactly one new LIST in the main file")
        added = blocks[0].text().encode("ascii")
    raw = model.read_bytes()
    require(raw.count(added) == 1 and raw.replace(added, b"", 1) == original,
            "Main file changed outside the new LIST")
    return current


def checked_artifacts(result, work, name):
    job = result.job_id
    require(job and re.fullmatch("[a-f0-9]{32}", job), "No job identity")
    root = work / "jobs" / job / "deck"
    main = root / name
    require(main.resolve(strict=True) == main and str(main) == result.data["main"], "Unexpected main output")
    files, _ = tree(main)
    artifacts = {str(root / key): value for key, value in files.items()}
    require(len(result.artifacts) == len(files) and all(
        a.kind == "keyword" and a.verification == "verified" for a in result.artifacts
    ) and {a.path: a.sha256 for a in result.artifacts} == artifacts, "Output files differ from verified artifacts")
    return main


async def run(*, model, output, sid, set_ids, profile="compact", native_executable=None):
    model = impact._local(model)
    roots = tuple(Path(p) for p in os.getenv("LSPP_ALLOWED_ROOTS", "").split(os.pathsep) if p)
    if roots:
        root_guard(roots)(model)
    output = impact._local(output)
    require(profile in {"full", "compact"} and not output.exists() and not output.is_relative_to(model.parent),
            "Use full or compact with a fresh output directory outside the input tree")
    files, edges = tree(model)
    require(sum((model.parent / key).stat().st_size for key in files) <= 64 * 1024**2,
            "This workflow accepts at most 64 MiB of source files")
    expected = resolve(model, sid, set_ids)
    work = output / "work"
    work.mkdir(parents=True)
    source = work / "input" / model.name
    for key in files:
        target = source.parent / key
        target.parent.mkdir(exist_ok=True, parents=True)
        with target.open("xb") as stream:
            stream.write((model.parent / key).read_bytes())
    require(tree(source) == (files, edges), "Staging changed the INCLUDE tree")
    original = source.read_bytes()
    exe = impact._local(native_executable) if native_executable is not None else None
    async with connect(work, profile, exe) as client:
        edit = dict(op="create_set", kind="node", sid=sid, ids=expected)
        reply = await call(client, profile, "create_entities", model=str(source), entities=[edit])
        action = JobResult.model_validate(reply)
        require(action.operation == "create_entities" and action.status == "succeeded"
                and action.check_status == "passed", f"Node-set creation failed: {action.error}")
        edited = checked_artifacts(action, work, source.name)
        changed = verify_tree(edited, original, files, edges, sid, set_ids, expected)
        result = dict(profile=profile, sid=sid, source_sets=set_ids, members=expected,
                      storage="LIST", order="first occurrence", updates_with_operands=False,
                      member_verification="saved keyword definition", inputs=files, outputs=changed,
                      edit_job=action.job_id, native_reopen=False)
        final = edited
        if exe is not None:
            saved = JobResult.model_validate(await call(client, profile, "save_model", model=str(edited)))
            require(saved.operation == "save_model" and saved.status == "succeeded" and saved.check_status == "passed"
                    and not saved.data["differences"] and not saved.data["external_unchanged"],
                    f"Native reopen failed: {saved.error}")
            final = checked_artifacts(saved, work, edited.name)
            pair = [saved.data["observations"][phase] for phase in ("before_save", "after_reopen")]
            opened = pair[1].get("input_open") or {}
            require(opened.get("normalized") is False and Path(opened["resolved_main"]).resolve() == final
                    and all(p["status"] == "succeeded" for p in pair)
                    and verify_tree(final, original, files, edges, sid, set_ids, expected) == changed,
                    "Reopen must read the saved tree and preserve every set definition")
            result.update(native_reopen=True, native_jobs=[p["job_id"] for p in pair], save_job=saved.job_id)
    require(tree(model) == tree(source) == (files, edges) and tree(edited) == tree(final) == (changed, edges),
            "An input or output changed during verification")
    result["main"] = final.relative_to(output).as_posix()
    impact._write(output / "summary.json", result)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--sid", type=int, required=True)
    parser.add_argument("--set-ids", type=int, nargs="+", required=True)
    parser.add_argument("--profile", choices=("full", "compact"), default="compact")
    parser.add_argument("--native-executable", type=Path, help="Opt in to two native read-only inspections")
    print(json.dumps(asyncio.run(run(**vars(parser.parse_args()))), indent=2))
