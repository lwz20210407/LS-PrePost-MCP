"""Make a new NODE LIST from existing node sets by first occurrence in operand order.

Supply a flat keyword model and an unused positive SID. A materialized LIST is a
snapshot. Recreate it if the input sets change. This leaves any ADD in the input
intact. An ADD definition alone does not guarantee native expansion order.
"""

import argparse
import asyncio
import json
import os
from pathlib import Path

from examples.workflows.contact_window import edited
from examples.workflows.engineering_request import call, connect, require
from examples.workflows.macro_pick import digest
from examples.workflows.mcp_macro_replay import checked_path
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.domain.model import KeywordDeck, SourceFile
from ls_prepost_mcp.domain.model.access import confined, root_guard
from ls_prepost_mcp.domain.model.node_sets import NodeSets

MAX_MEMBERS = 100_000


def prepare(model, sid, set_ids):
    require(type(sid) is int and sid > 0 and type(set_ids) is list and 1 <= len(set_ids) <= 100
            and all(type(i) is int and i > 0 for i in set_ids) and len(set(set_ids)) == len(set_ids)
            and sid not in set_ids, "Supply a fresh positive SID and 1–100 distinct positive operand SIDs")
    with confined(root_guard((model.parent,))):
        deck = KeywordDeck(SourceFile.read(model), [], max_files=1, network=False, max_references=0)
        require(not deck.includes and not deck.warnings and not deck.references(True).dangling(),
                "A verified, single-file deck without dangling references is required")
        index = NodeSets(deck)
        require(sid not in index.blocks, "Target SID already exists")
        selected = {}
        size = 0
        for operand in set_ids:
            members = index.resolve(operand)
            size += len(members)
            require(0 < len(members) and size <= MAX_MEMBERS, "Empty set or cumulative member limit exceeded")
            selected.update(dict.fromkeys(members))
        return dict(op="create_set", kind="node", sid=sid, ids=list(selected))


async def create(session, profile, work, model, operations):
    source = digest(model)
    reply = await call(session, profile, "create_entities", model=str(model), entities=operations)
    result = JobResult.model_validate(reply)
    require(result.operation == "create_entities" and result.check_status == "passed"
            and digest(model) == source, f"Set creation failed or input changed: {result.error}")
    return edited(result, work, model, operations)


async def materialize(session, profile, work, model, sid, set_ids):
    source = digest(model)
    operation = prepare(model, sid, set_ids)
    require(source == digest(model), "Input changed while resolving node sets")
    path, record = await create(session, profile, work, model, [operation])
    with confined(root_guard((path.parent,))):
        deck = KeywordDeck(SourceFile.read(path), [], max_files=1, network=False, max_references=0)
        index = NodeSets(deck)
        definition = index.definition(sid)
        require(not deck.includes and not deck.warnings and not deck.references(True).dangling()
                and definition.kind == "list" and list(definition.operands) == index.resolve(sid) == operation["ids"]
                and digest(model) == source and digest(path) == record["sha256"],
                "The LIST definition does not match the ordered node IDs")
    return path, dict(record, sid=sid, set_ids=set_ids, member_count=len(operation["ids"]), input_sha256=source,
                      storage="LIST", order="first occurrence", updates_with_operands=False)


async def run(*, model, output, sid, set_ids, profile="compact"):
    model = checked_path(model)
    roots = tuple(Path(p) for p in os.getenv("LSPP_ALLOWED_ROOTS", "").split(os.pathsep) if p)
    if roots:
        root_guard(roots)(model)
    require(profile in ("full", "compact") and 0 < model.stat().st_size <= 64 * 1024**2,
            "Expected full/compact and a local model up to 64 MiB")
    root_guard((output.absolute().parent,))(output.absolute())
    output = output.resolve()
    require(not output.exists(), "Use a fresh output folder")
    work = output / "work"
    work.mkdir(parents=True)
    source = work / "source.k"
    raw = model.read_bytes()
    with source.open("xb") as stream:
        stream.write(raw)
    async with connect(work, profile) as session:
        path, summary = await materialize(session, profile, work, source, sid, set_ids)
    require(source.read_bytes() == raw == model.read_bytes(), "Source changed")
    summary.update(profile=profile, main=path.relative_to(output).as_posix(), native=False)
    with (output / "summary.json").open("x", encoding="utf8") as stream:
        json.dump(summary, stream, indent=2, allow_nan=False)
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--sid", type=int, required=True)
    parser.add_argument("--set-ids", type=int, nargs="+", required=True)
    parser.add_argument("--profile", choices=("full", "compact"), default="compact")
    print(asyncio.run(run(**vars(parser.parse_args()))))
