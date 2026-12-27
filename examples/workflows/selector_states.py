"""G03. Compare one node Selector on a keyword deck and an explicitly paired d3plot.

Read-only, full or compact MCP over stdio. Re-evaluate the original predicate on the binary
mesh, substituting node-set members only from the verified paired deck. Independent keyword
projections check the selected IDs before sending the deformed selection to Q05.
"""
import argparse
import asyncio
import csv
import json
import os
import sys
from pathlib import Path

import numpy as np
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from examples.workflows.engineering_request import ROOT, call, require
from examples.workflows.macro_pick import digest
from ls_prepost_mcp.core.contracts import JobResult, Selector
from ls_prepost_mcp.domain.model import KeywordDeck, geometry
from ls_prepost_mcp.domain.model.access import confined, root_guard
from ls_prepost_mcp.domain.model.blocks import SourceFile, parse_blocks
from ls_prepost_mcp.domain.model.node_sets import NodeSets
from ls_prepost_mcp.domain.model.selectors import resolve
from ls_prepost_mcp.domain.results import lasso_backend as lb
from ls_prepost_mcp.domain.results.family import plan_family, reading_family
from ls_prepost_mcp.entity_query import FAMILIES, _binary_tables


def check_beams(deck, arrays, nodes, parts):
    """Check beam ownership and N1/N2/N3. Do not treat the last two SDK slots as nodes."""
    expected = {}
    for block in deck.blocks("*ELEMENT_BEAM"):
        layout = deck.layout(block)
        require(layout.key == "eid", "Beam user IDs required")
        for eid in layout.rows:
            require(eid not in expected, "Duplicate beam ID")
            expected[eid] = [deck.get(block, k, row=eid).value for k in ("pid", "n1", "n2", "n3")]
    ids = np.asarray(arrays.get("element_beam_ids", []))
    require(len(expected) == ids.size, "Beam count differs")
    if ids.size:
        where = lb._index(ids, list(expected), "beam")
        indexes = arrays["element_beam_node_indexes"][where, :3]
        owners = arrays["element_beam_part_indexes"][where]
        require(indexes.dtype.kind in "iu" and owners.dtype.kind in "iu"
                and np.all((indexes >= 0) & (indexes < nodes.size))
                and np.all((owners >= 0) & (owners < parts.size)), "Unsupported beam indexes")
        actual = np.column_stack((parts[owners], nodes[indexes]))
        wanted = np.asarray(list(expected.values()), dtype=np.int64)
        # Some files store N2 again when the optional orientation node is zero in the keyword.
        # Only accept that exact representation. Never infer an orientation node.
        padded = (wanted[:, 3] == 0) & (actual[:, 3] == actual[:, 2])
        actual[padded, 3] = 0
        require(np.array_equal(wanted, actual), "Beam connectivity or ownership differs")
    return len(expected)


def normalize_move(deck, tables, nodes, coords, beams):
    """Admit one global *PART_MOVE only if all its nodes are exclusive and exact at stored precision."""
    cards = deck.blocks("*PART_MOVE")
    if not cards:
        return None
    require(len(cards) == 1 and not beams, "Only one isolated global Part translation is supported")
    block, = cards
    pid, *delta, cid, ifset = [deck.get(block, k).value for k in ("pid", "xmov", "ymov", "zmov", "cid", "ifset")]
    require(cid == ifset == 0 and len(block.data()) == 1, "Expected one global *PART_MOVE")
    own, other = set(), set()
    for _, owners, conn in tables.values():
        own.update(conn[owners == pid].ravel().tolist())
        other.update(conn[owners != pid].ravel().tolist())
    require(own and own.isdisjoint(other), "Moved Part has missing or shared nodes")
    coords[lb._index(nodes, list(own), "node")] += np.asarray(delta, dtype=coords.dtype)
    return dict(part_id=pid, translation=delta, node_count=len(own))


def paired_mesh(deck, arrays):
    """Match every supported entity by stored user ID, independent of file order."""
    supported = {"*ELEMENT_BEAM", "*ELEMENT_SHELL", "*ELEMENT_SOLID", "*ELEMENT_MASS_PART"}
    require(not deck.warnings and all(r.block.name == "*INCLUDE" and r.child is not None
                                      and not r.repeated for r in deck.includes), "Expected plain, unique Includes")
    require(all(b.name in supported for b in deck.blocks("*ELEMENT*"))
            and all(b.name == "*NODE" for b in deck.blocks("*NODE*")), "Unsupported mesh definitions")
    require(not np.size(arrays.get("element_tshell_ids", [])), "Unsupported thick shells")
    parts = lb._part_ids(arrays)
    declared = []
    for b in deck.blocks("*PART*"):
        if b.name == "*PART_MOVE":
            continue
        require(b.name in ("*PART", "*PART_CONTACT"), "Unsupported Part definition")
        declared.extend(deck.layout(b).rows if b.name == "*PART" else [deck.get(b, "pid").value])
    require(sorted(declared) == sorted(parts.tolist()), "Part IDs differ")
    nodes, coords = np.asarray(arrays["node_ids"]), np.asarray(arrays["node_coordinates"])
    k_ids, k_xyz = geometry.nodes(deck)
    require(len(set(k_ids)) == k_ids.size == nodes.size > 0, "Node count or uniqueness differs")
    where = lb._index(nodes, k_ids.tolist(), "node")
    require(coords.dtype.kind == "f" and coords.shape == (nodes.size, 3) and np.isfinite(coords).all(),
            "Invalid reference coordinates")
    tables = _binary_tables(arrays, nodes, parts)
    for family, (name, width) in FAMILIES.items():
        ids, owners, conn = tables[family]
        eids, pids, corners = geometry.elements(deck, name, width)
        require(len(set(eids)) == eids.size == ids.size, f"{family} count or uniqueness differs")
        if ids.size:
            order = lb._index(ids, eids.tolist(), family)
            if family == "shell":
                corners, _ = geometry._shell_corners(corners)
            require(np.array_equal(pids, owners[order]) and np.array_equal(corners, conn[order]),
                    f"{family} connectivity or ownership differs")
    beams = check_beams(deck, arrays, nodes, parts)
    expected = k_xyz.astype(coords.dtype)
    move = normalize_move(deck, tables, k_ids, expected, beams)
    require(np.array_equal(expected, coords[where]), "Reference coordinates differ")
    counts = dict(nodes=nodes.size, parts=parts.size, beams=beams, part_move=move,
                  shells=tables["shell"][0].size, solids=tables["solid"][0].size)
    return tables, counts


def select_result(deck, selector, nodes, xyz, tables):
    """Build a transient geometry view using only binary data. Node sets come from the matched deck."""
    require(xyz.shape == (nodes.size, 3) and np.isfinite(xyz).all(), "Invalid stored coordinates")
    lines = ["*KEYWORD", "*NODE"]
    lines.extend(f"{uid},{x},{y},{z}" for uid, (x, y, z) in zip(nodes.tolist(), xyz.tolist(), strict=True))
    # The transient view needs the same Part registry as the checked connectivity.
    # Use stored owner IDs only. No material or section is inferred from the result.
    for pid in sorted({int(pid) for _, owners, _ in tables.values() for pid in owners}):
        lines.extend(["*PART", "Result mesh Part", str(pid)])
    for family, (ids, owners, conn) in tables.items():
        if ids.size:
            lines.append(FAMILIES[family][0])
            lines.extend(",".join(map(str, row)) for row in np.column_stack((ids, owners, conn)).tolist())
    pending, requested = [selector.predicate], set()
    while pending:
        p = pending.pop()
        if p.kind == "boolean":
            pending.extend(p.operands)
        elif p.kind == "sets":
            require(p.set_type == "node", "Only keyword-defined node sets are supported")
            requested.update(p.ids)
        elif p.kind in ("surface", "parts"):
            families = ["solid"] if p.kind == "surface" else FAMILIES
            supported = {pid for f in families for pid in tables[f][1]}
            require(supported.issuperset(p.part_ids if p.kind == "surface" else p.ids),
                    "Select a mesh Part, or a solid Part for surface")
    if requested:
        sets = NodeSets(deck)
        for sid in sorted(requested):
            lines.extend(["*SET_NODE_LIST", str(sid)])
            lines.extend(str(uid) for uid in sets.resolve(sid))
    text = "\n".join([*lines, "*END", ""])
    source = SourceFile(deck.main.path.with_name("result-view.k"), text.encode("ascii"), parse_blocks(text))
    for block in source.blocks:
        block.file = source
    return resolve(KeywordDeck(source, []), selector).tolist(), sorted(requested)


def selections(deck, arrays, selector, state):
    require(selector.entity_type == "node" and selector.configuration == "reference"
            and selector.validity == "all", "Pass a reference node Selector, validity=all")
    times = lb._times(arrays)
    require(type(state) is int and 1 <= state <= len(times), "State must be 1-based and stored")
    tables, counts = paired_mesh(deck, arrays)
    nodes, xyz = arrays["node_ids"], arrays["node_coordinates"]
    current = arrays.get("node_displacement")
    require(current is not None and current.shape == (len(times), nodes.size, 3),
            "Missing or misaligned stored deformed coordinates")
    ids = resolve(deck, selector).tolist()
    reference, sets = select_result(deck, selector, nodes, xyz, tables)
    require(ids == reference, "Reference selection differs at stored precision")
    if counts["part_move"]:
        moved = counts["part_move"]["part_id"]
        require(all(set(ids).isdisjoint(c[p == moved].ravel()) for _, p, c in tables.values()),
                "Identify uses raw coordinates on a moved Part")
    deformed, _ = select_result(deck, selector, nodes, current[state-1], tables)
    require(len(ids) <= 1000 and len(deformed) <= 100,
            "Narrow the selection to at most 1000 reference nodes and 100 deformed nodes for Q05")
    return dict(mesh=counts, keyword_node_sets=sets, reference_ids=ids, deformed_ids=deformed,
                entered=sorted(set(deformed)-set(ids)), left=sorted(set(ids)-set(deformed)),
                state=state, state_count=len(times), time=float(times[state-1]))


def result_selector(deck, chosen, state=None):
    """Keep geometry and Boolean predicates intact. d3plot has no keyword node-set registry."""
    def translate(predicate):
        if predicate.kind == "sets":
            require(predicate.set_type == "node", "Only matched keyword node sets can be substituted")
            sets = NodeSets(deck)
            ids = sorted({uid for sid in predicate.ids for uid in sets.resolve(sid)})
            return dict(kind="ids", ids=ids) if ids else dict(kind="none")
        if predicate.kind == "boolean":
            return dict(kind="boolean", operator=predicate.operator,
                        operands=[translate(child) for child in predicate.operands])
        return predicate.model_dump(mode="json")

    require(chosen.entity_type == "node" and chosen.configuration == "reference" and chosen.validity == "all",
            "Pass a reference node Selector with all validity")
    return Selector(entity_type="node", predicate=translate(chosen.predicate), state=state,
                    configuration="deformed" if state is not None else "reference")


async def identify(session, profile, source, kind, selector, ids, coords):
    payload = await call(session, profile, "query_entities", path=str(source), source_kind=kind,
                         selector=selector.model_dump(mode="json"))
    job = JobResult.model_validate(payload)
    data = job.data
    require(job.operation == "query_entities" and job.status in ("succeeded", "partial") and not job.error
            and job.backend == ("keyword-engine" if kind == "keyword" else lb.backend())
            and any(c.name == "input_bytes_unchanged" and c.status == "passed" for c in job.checks),
            f"Identification failed: {job.error}")
    allowed = {"Ownership/bounds cover supported solid/shell connectivity only",
               "Ownership/bounds omit unsupported element connectivity",
               "Material user IDs are unavailable for one or more identified Parts; no numeric fallback was used",
               "d3plot does not identify keyword material/section user IDs; no neighboring model was loaded"}
    require(set(job.warnings) <= allowed and (job.status == "succeeded" or job.warnings),
            f"Unexpected identification warning: {job.warnings}")
    require(data["read_only"] and data["source_kind"] == kind and data["entity_type"] == "node"
            and data["configuration"] == selector.configuration and data["state"] == selector.state
            and data["validity"] == "all" and data["count"] == len(ids)
            and [r["entity_id"] for r in data["entities"]] == ids, "MCP IDs or coordinate context differ")
    if kind == "d3plot":
        require(data["predicate"] == selector.predicate.model_dump(mode="json"), "MCP predicate was changed")
    if ids:
        require(np.array_equal([r["coordinates"] for r in data["entities"]], coords),
                "MCP coordinates differ")
    return dict(job_id=job.job_id, status=job.status, warnings=list(job.warnings))


async def history(session, profile, source, work, ids, arrays, axis):
    quantity = f"displacement_{axis}"
    if not ids:
        # An empty selection must never be interpreted as a request for every node.
        return dict(job_id=None, status="empty_selection", quantity=quantity, samples=0, files=[])
    payload = await call(session, profile, "extract_history", path=str(source), domain="node",
                         quantity=quantity, entity_ids=ids, units="as_stored", time_units="as_stored",
                         source_kind="d3plot", native_check=False)
    job = JobResult.model_validate(payload)
    require(job.operation == "extract_history" and job.status == "succeeded" and job.backend == lb.backend()
            and {c.name for c in job.checks if c.status == "passed"} >= {
                "input_family_unchanged", "output_identity", "entities_complete"}, f"Q05 failed: {job.error}")
    curves = job.data["curves"]
    times = lb._times(arrays)
    require([c["entity_id"] for c in curves] == ids and len(job.artifacts) == len(ids),
            "Q05 did not preserve the selection")
    axis_index = "xyz".index(axis)
    indexes = lb._index(arrays["node_ids"], ids, "node")
    files = []
    for curve, artifact, idx in zip(curves, job.artifacts, indexes, strict=True):
        path = Path(artifact.path)
        root_guard((work,))(path)
        require(path.resolve(strict=True).parent == work / "jobs" / job.job_id
                and str(path) == curve["artifact"] and artifact.kind == "csv"
                and artifact.verification == "verified" and digest(path) == artifact.sha256
                and curve["samples"] == times.size and curve["domain"] == "node"
                and curve["quantity"] == quantity and curve["units"] == {"value": "as_stored", "time": "as_stored"},
                "Q05 curve identity changed")
        with path.open(encoding="utf8", newline="") as stream:
            reader = csv.reader(stream)
            require(next(reader) == ["time", "value"], "Unexpected Q05 columns")
            saved = np.asarray(list(reader), dtype=float)
        # LASSO names stored current positions node_displacement. Subtract reference exactly once.
        expected = arrays["node_displacement"][:, idx, axis_index].astype(float)
        expected -= arrays["node_coordinates"][idx, axis_index]
        require(np.isfinite(saved).all() and np.array_equal(saved, np.column_stack((times, expected))),
                "Q05 history differs from stored coordinates")
        files.append(dict(id=curve["entity_id"], path=path.relative_to(work.parent).as_posix(),
                          sha256=artifact.sha256))
    return dict(job_id=job.job_id, quantity=quantity, samples=len(ids)*times.size, files=files)


async def run(model: Path, d3plot: Path, selector, state, output: Path, profile="compact", axis="z"):
    require(profile in ("compact", "full") and axis in ("x", "y", "z"), "Unknown profile or axis")
    require(type(state) is int and state > 0, "State must be 1-based")
    chosen = Selector.model_validate(selector)
    roots = tuple(Path(x) for x in os.getenv("LSPP_ALLOWED_ROOTS", "").split(os.pathsep) if x)
    guard = root_guard(roots or (model.absolute().parent, d3plot.absolute().parent))
    for path in (model, d3plot):
        guard(path.absolute())
    model, d3plot, output = model.resolve(strict=True), d3plot.resolve(strict=True), output.resolve()
    require(all(os.pathsep not in str(p.parent) for p in (model, d3plot)), "Invalid input directory")
    with confined(guard):
        with confined(root_guard((model.parent,))):
            deck = KeywordDeck.load(model, max_references=1000)
        sources = {f.path: f.original_sha256 for f in deck.files.values()}
        identity = plan_family(d3plot, guard).capture()
        with reading_family(d3plot, snapshot=identity):
            arrays = lb._arrays(d3plot, ["timesteps", "node_displacement"])
        summary = selections(deck, arrays, chosen, state)
    output.mkdir(parents=True, exist_ok=False)
    work = output / "work"
    env = dict(os.environ, LSPP_WORKSPACE=str(work), LSPP_TOOL_PROFILE=profile,
               LSPP_ALLOWED_ROOTS=os.pathsep.join(map(str, (model.parent, d3plot.parent))),
               PYTHONPATH=os.pathsep.join((str(ROOT / "src"), str(ROOT))))
    for key in ("LSPP_EXECUTABLE", "LSPP_EXECUTABLES"):
        env.pop(key, None)
    host = StdioServerParameters(command=sys.executable, args=["-B", "-m", "ls_prepost_mcp.server"],
                                 cwd=str(output), env=env)
    checks = {}
    async with stdio_client(host) as (reader, writer), ClientSession(reader, writer) as session:
        await session.initialize()
        ref = summary["reference_ids"]
        n, x = geometry.nodes(deck)
        checks["keyword"] = await identify(session, profile, model, "keyword", chosen, ref,
                                            x[lb._index(n, ref, "node")] if ref else [])
        for context, coords in (("reference", arrays["node_coordinates"]),
                                ("deformed", arrays["node_displacement"][state-1])):
            ids = summary[context + "_ids"]
            request = result_selector(deck, chosen, state if context == "deformed" else None)
            indexes = lb._index(arrays["node_ids"], ids, "node").astype(np.intp)
            checks[context] = await identify(session, profile, d3plot, "d3plot", request, ids, coords[indexes])
            checks[context]["selector"] = request.model_dump(mode="json")
        history_result = await history(session, profile, d3plot, work, summary["deformed_ids"], arrays, axis)
    identity.verify()
    with confined(root_guard((model.parent,))):
        after = KeywordDeck.load(model, max_references=1000)
        require(not after.warnings and sources == {f.path: f.original_sha256 for f in after.files.values()},
                "Keyword family changed")
    summary.update(profile=profile, selector=chosen.model_dump(mode="json"), units="as_stored",
                   model_sha256=deck.main.original_sha256,
                   keyword_files={p.relative_to(model.parent).as_posix(): h for p, h in sources.items()},
                   results={Path(f["path"]).name: f["sha256"] for f in identity.records},
                   identification=checks, history=history_result,
                   scope="MCP evaluates geometric predicates directly on both sources. Only node-set members "
                         "are resolved from the paired keyword file. No material, deletion or visibility claims.")
    with (output / "summary.json").open("x", encoding="utf8") as stream:
        json.dump(summary, stream, indent=2, allow_nan=False)
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--d3plot", type=Path, required=True)
    parser.add_argument("--selector-file", type=Path, required=True)
    parser.add_argument("--state", type=int, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--profile", choices=["full", "compact"], default="compact")
    parser.add_argument("--axis", choices=["x", "y", "z"], default="z")
    args = vars(parser.parse_args())
    args["selector"] = json.loads(args.pop("selector_file").read_text(encoding="utf-8-sig"))
    print(json.dumps(asyncio.run(run(**args)), indent=2, allow_nan=False))
