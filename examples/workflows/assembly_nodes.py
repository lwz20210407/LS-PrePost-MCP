"""Build a separate *SET_NODE_LIST Include from native assembly coordinates via MCP.

Only direct, local, short-format INCLUDE_TRANSFORM trees without pre-existing sets.
No template ID arithmetic or local-to-global coordinate inference. The node projection
exists solely to reuse G03 and P04 with IDs read from the instantiated assembly.
"""

import argparse
import asyncio
import json
import math
import re
from hashlib import sha256
from pathlib import Path
from struct import pack

from examples.workflows.engineering_request import ROOT, call, connect, require
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult, Selector
from ls_prepost_mcp.domain.model import KeywordDeck
from ls_prepost_mcp.domain.model.blocks import SourceFile
from ls_prepost_mcp.domain.model.sets import set_text
from ls_prepost_mcp.native_transform import GEOMETRY_KEYS

MODEL = ROOT / "examples/native/include_transform/main.k"
DEFAULT_BOX = dict(entity_type="node", predicate=dict(kind="box", minimum=[9, -3, 2], maximum=[12, 0, 4]))
SET_FILE = "assembly-nodes.k"


def write(path, content):
    with path.open("xb") as stream:
        stream.write(content)


def source_files(model, work):
    """Use the same guarded Include resolver as save_model. Keep staged names unambiguous."""
    settings = Settings(work, allowed_roots=(model.parent,))
    report = settings.native_keyword_report(settings.input_path(str(model)))
    require("transform_repeats" in report and all(
        ref["keyword"] == "*INCLUDE_TRANSFORM" and Path(ref["file"]) == model
        and ref["name"] == Path(ref["path"]).name for ref in report["references"]
    ), "Expected direct INCLUDE_TRANSFORM references to sibling files")
    files = {}
    for record in report["files"]:
        path = Path(record["path"])
        require(path.parent == model.parent and path.name.lower() != SET_FILE
                and re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*\.k", path.name, re.I),
                "Only sibling keyword files without reserved output names are supported")
        src = SourceFile.read(path)
        require(not src.wide and src.original_sha256 == record["sha256"], "Unsupported or changed input")
        for block in src.keyword_blocks():
            require(not block.name.startswith("*SET_"), "Existing set definitions require a separate ID audit")
        files[path.name] = src.original
    main = files[model.name]
    require(main.splitlines()[0] == b"*KEYWORD" and main.rstrip().endswith(b"\n*END"),
            "Expected short-format *KEYWORD and final *END on separate lines")
    return files


def read_nodes(listing, identity, expected):
    rows = listing["rows"]
    require(listing["coordinate_configuration"] == "reference"
            and listing["columns"] == ["node_id", "x", "y", "z"]
            and type(listing["total"]) is int and listing["total"] == len(rows) == expected,
            "Incomplete native reference node table")
    nodes = {}
    for uid, *xyz in rows:
        require(type(uid) is int and 0 < uid <= 99_999_999 and uid not in nodes
                and len(xyz) == 3 and all(type(v) in (int, float) and math.isfinite(v) for v in xyz),
                "Invalid or duplicate native node")
        nodes[uid] = xyz
    ids = sha256(b"".join(pack("!q", i) for i in nodes)).hexdigest()
    coords = sha256(b"".join(pack("!d", xyz[k]) for k in range(3) for xyz in nodes.values())).hexdigest()
    require(ids == identity["node_ids"] and coords == identity["coordinates"],
            "Native node IDs or coordinates differ from the reopened assembly")
    return nodes


def members(nodes, predicate):
    if predicate.kind == "ids":
        require(set(predicate.ids) <= nodes.keys(), "Expected instantiated node IDs")
        selected = sorted(predicate.ids)
    else:
        selected = sorted(uid for uid, point in nodes.items() if all(
            lo <= value <= hi for lo, value, hi in zip(predicate.minimum, point, predicate.maximum, strict=True)))
    require(0 < len(selected) <= 1000, "Select between 1 and 1000 assembly nodes")
    return selected


def check_selection(data, nodes, expected):
    rows = data["entities"]
    require(data["entity_type"] == "node" and data["configuration"] == "reference"
            and data["count"] == len(rows) and [r["entity_id"] for r in rows] == expected
            and all(r["coordinates"] == nodes[r["entity_id"]] for r in rows),
            "Selected IDs or coordinates differ from the native instance")


async def select(session, profile, work, model, selector, sid):
    chosen = Selector.model_validate(selector)
    require(chosen.entity_type == "node" and chosen.configuration == "reference" and chosen.validity == "all"
            and chosen.predicate.kind in ("ids", "box"), "Use reference node IDs or a box")
    require(type(sid) is int and 1 <= sid <= 99_999_999, "Expected a positive short-format set ID")
    before = source_files(model, work)
    trace = []

    async def request(operation, **kwargs):
        reply = await call(session, profile, operation, **kwargs)
        require(reply["status"] == "succeeded", f"{operation} failed: {reply.get('error')}")
        trace.append(dict(operation=operation, job_id=reply["job_id"]))
        if operation == "save_model":
            checked = JobResult.model_validate(reply)
            require(checked.check_status == "passed" and any(c.name == "native_transform_geometry"
                    and c.status == "passed" for c in checked.checks), "Missing native transform check")
        return reply["data"]

    async def reopen(folder, contents, expected=None):
        folder.mkdir()
        for name, payload in contents.items():
            write(folder / name, payload)
        data = await request("save_model", model=str(folder / model.name),
                             **({} if expected is None else dict(expected_counts=expected["counts"],
                                                                  expected_part_ids=expected["part_ids"])))
        saved = Path(data["main"]).resolve(strict=True)
        require(not data["differences"] and not data["external_unchanged"] and saved.name == model.name
                and saved.is_relative_to(work / "jobs")
                and {p.name: p.read_bytes() for p in saved.parent.iterdir()} == contents,
                "Reopened assembly differs from its staged files")
        pair = [data["observations"][phase] for phase in ("before_save", "after_reopen")]
        opened = pair[1].get("input_open") or {}
        require(opened.get("normalized") is False and Path(opened["resolved_main"]).resolve() == saved,
                "The native reopen must read the exact saved main file")
        identity = pair[0]["mesh_digest"]
        require(all(re.fullmatch("[0-9a-f]{64}", identity[k]) for k in GEOMETRY_KEYS)
                and pair[1]["mesh_digest"] == identity and all(v["status"] == "succeeded" for v in pair),
                "Assembly identity changed on native reopen")
        trace[-1]["native"] = [v["job_id"] for v in pair]
        return saved, data["expected"], identity

    saved, expected, identity = await reopen(work / "original", before)
    count = expected["counts"]["nodes"]
    require(0 < count <= 10_000, "A complete native node page is required (1 to 10000 nodes)")
    listing = await request("list_nodes", model=str(saved), limit=count)
    nodes = read_nodes(listing, identity, count)
    selected = members(nodes, chosen.predicate)
    scratch = work / "projection"
    scratch.mkdir()
    projection = scratch / "reference.k"
    rows = [",".join(map(str, (uid, *xyz))) for uid, xyz in nodes.items()]
    write(projection, ("*KEYWORD\n*NODE\n" + "\n".join(rows) + "\n*END\n").encode("ascii"))
    check_selection(await request("query_entities", path=str(projection), selector=selector), nodes, selected)
    edit = dict(op="create_set", kind="node", selector=selector, sid=sid)
    created = await request("create_entities", model=str(projection), entities=[edit])
    result = Path(created["main"]).resolve(strict=True)
    require(result.is_relative_to(work / "jobs"), "Unexpected set job output")
    deck = KeywordDeck.load(result)
    block, = deck.blocks("*SET_NODE_LIST")
    require(deck.get(block, "sid").value == sid and deck.members(block) == selected,
            "Created set does not match the selected assembly IDs")
    card = block.text().encode("ascii")
    require(card.replace(b"\r\n", b"\n") == set_text("node", sid, selected).encode("ascii"),
            "Unexpected set card layout")

    augmented = {**before, SET_FILE: card}
    header, end = before[model.name].rsplit(b"*END", 1)
    augmented[model.name] = header + b"*INCLUDE\n" + SET_FILE.encode("ascii") + b"\n*END" + end
    output, inventory, verified = await reopen(work / "with-set", augmented, expected)
    require(inventory == expected and verified == identity, "Adding the set changed assembly identity")
    # Requery the exact Include bytes from the reopened assembly in the confirmed node namespace.
    write(scratch / SET_FILE, output.with_name(SET_FILE).read_bytes())
    readback = scratch / "readback.k"
    write(readback, projection.read_bytes().removesuffix(b"*END\n") + b"*INCLUDE\n"
          + SET_FILE.encode("ascii") + b"\n*END\n")
    by_set = dict(entity_type="node", predicate=dict(kind="sets", set_type="node", ids=[sid]))
    check_selection(await request("query_entities", path=str(readback), selector=by_set), nodes, selected)
    require(source_files(model, work) == before and (scratch / SET_FILE).read_bytes() == card
            and {p.name: p.read_bytes() for p in output.parent.iterdir()} == augmented,
            "Input or set changed during verification")
    return dict(main=str(output), include=str(output.with_name(SET_FILE)), selector=selector, sid=sid,
                selected=selected, coordinates=[nodes[i] for i in selected], identity=identity,
                inputs={n: sha256(b).hexdigest() for n, b in before.items()}, inventory=inventory,
                set_sha256=sha256(card).hexdigest(), calls=trace)


async def run(work, profile, executable, model, selector, sid):
    require(work.is_absolute() and model.is_absolute(), "Use absolute model and output paths")
    work.mkdir()
    async with connect(work, profile, executable) as session:
        result = await select(session, profile, work, model, selector, sid)
    write(work / "selection.json", (json.dumps(result, indent=2) + "\n").encode())
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, required=True, help="New isolated directory")
    parser.add_argument("--executable", type=Path, required=True)
    parser.add_argument("--run-native", action="store_true", required=True)
    parser.add_argument("--profile", choices=("full", "compact"), default="full")
    parser.add_argument("--model", type=Path, default=MODEL)
    parser.add_argument("--selector", type=json.loads, default=DEFAULT_BOX)
    parser.add_argument("--sid", type=int, default=901)
    args = parser.parse_args()
    result = asyncio.run(run(args.work.resolve(), args.profile, args.executable, args.model.resolve(strict=True),
                             args.selector, args.sid))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
