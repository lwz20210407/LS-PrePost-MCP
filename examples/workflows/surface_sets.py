"""Select the top of the original 026 rigid mesh and verify ordered LS-DYNA sets via MCP."""

import argparse
import asyncio
import hashlib
import json
import math
from pathlib import Path

import numpy as np

from examples.workflows import include_impact as impact
from examples.workflows.engineering_request import call, connect, require
from examples.workflows.fixture_roundtrip import reopen_export
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.domain.model import KeywordDeck, geometry
from ls_prepost_mcp.domain.model.access import confined, root_guard
from ls_prepost_mcp.native.versions import require_capability
from ls_prepost_mcp.service import Service

SOURCE = "33973d254e72eaff84ca0ec6d5117e4f2c9697f1562d4b628d985ad04f63330c"
EXPECT = dict(expected_counts=dict(nodes=180, elements=102), expected_part_ids=[1])
SURFACE = dict(kind="boolean", operator="intersection", operands=[
    dict(kind="surface", part_ids=[1]),
    dict(kind="plane", origin=[0., 0., .16], normal=[0., 0., 1.], tolerance=1e-7),
])
REGION = dict(kind="boolean", operator="intersection", operands=[
    dict(kind="parts", ids=[1]),
    dict(kind="box", minimum=[-.061, .039, .15], maximum=[-.047, .064, .17]),
])
CORNER = dict(kind="sphere", center=[-.06, .04, .16], radius=.0095)
SELECTORS = {
    901: dict(entity_type="node", predicate=SURFACE),
    902: dict(entity_type="solid", predicate=REGION),
    903: dict(entity_type="part", predicate=dict(kind="ids", ids=[1])),
    904: dict(entity_type="node", predicate=dict(kind="boolean", operator="intersection",
                                                 operands=[SURFACE, CORNER])),
}
KINDS = {901: "node", 902: "solid", 903: "part", 904: "node", 905: "segment", 906: "segment"}
NAMES = {"node": "*SET_NODE_LIST", "part": "*SET_PART_LIST", "solid": "*SET_SOLID", "segment": "*SET_SEGMENT"}


def digest(rows):
    return hashlib.sha256(json.dumps(rows, separators=(",", ":"), allow_nan=False).encode("ascii")).hexdigest()


def read_mesh(path):
    with confined(root_guard((path.parent,))):
        deck = KeywordDeck.load(path, max_references=0)
        require(not deck.warnings and not deck.references(True).dangling(), "Unexpected deck diagnostics")
        ids, xyz = geometry.nodes(deck)
        eids, pids, cells = geometry.elements(deck, "*ELEMENT_SOLID", 8)
        require(sorted(ids) == list(range(1, 181)) and sorted(eids) == list(range(1, 103))
                and set(pids) == {1} and set(cells.flat) == set(ids) and np.isfinite(xyz).all(), "Wrong mesh")
        return xyz[np.argsort(ids)], cells[np.argsort(eids)]


def expected_ids(xyz):
    # The archived component has a 6 x 6 x 5 lattice, nodes numbered X first, then Y, then Z.
    # EID 1..98 follow a 5 x 5 grid per layer. The last two cells are split into four wedges.
    top = list(range(145, 181))
    require([i for i, p in enumerate(xyz, 1) if abs(p[2] - .16) <= 1e-7] == top, "Wrong upper plane")
    solids = [1 + x + 5*y + 25*z for z in (2, 3) for y in range(5) for x in range(3)]
    corner = [n for n in top if math.dist(xyz[n-1], (-.06, .04, .16)) <= .0095]
    require(corner == [145, 146, 147, 151, 152, 157], "Wrong corner nodes")
    return {901: top, 902: solids, 903: [1], 904: corner, 905: top, 906: top}


def grid_segments(selected, xyz):
    """Convert a verified plane/surface node selection to oriented lattice cells for this mesh."""
    require(selected == list(range(145, 181)), "Expected the complete top node selection")
    rows = []
    for y in range(5):
        for x in range(5):
            first = 6*y + x
            row = [selected[first+i] for i in (0, 1, 7, 6)]
            a, b, c, d = xyz[np.asarray(row)-1]
            require(a[0] < b[0] == c[0] and c[1] == d[1] > b[1] and a[1] == b[1]
                    and a[0] == d[0] and all(abs(v[2] - .16) <= 1e-7 for v in (a, b, c, d)),
                    "Wrong top-cell layout")
            rows.append(row)
    return rows


def verify_segments(rows, xyz, expected):
    require(len(rows) == len(expected) == 25, "Expected all 25 exterior segments")
    for row, target in zip(rows, expected, strict=True):
        require(len(row) == 4 and set(row) == set(target), "Wrong cell membership or segment order")
        a, b, c, d = xyz[np.asarray(row)-1]
        for first, second in ((b-a, c-a), (c-a, d-a)):
            normal = np.cross(first, second)
            require(np.linalg.norm(normal) > 0 and normal[2] / np.linalg.norm(normal) > .999999,
                    "Segment normal must point along +Z")
        start = row.index(min(row))
        require(row[start:] + row[:start] == target, "Wrong corner winding")


def read_sets(path, xyz):
    expected = expected_ids(xyz)
    faces = grid_segments(expected[901], xyz)
    found = {}
    with confined(root_guard((path.parent,))):
        deck = KeywordDeck.load(path, max_references=0)
        for block in deck.blocks("*SET_*"):
            sid = deck.get(block, "sid").value
            require(type(sid) is int and sid in KINDS and sid not in found
                    and block.name == NAMES[KINDS[sid]], "Unexpected set identity")
            if KINDS[sid] == "segment":
                rows = [[deck.get(block, field, row=i).value for field in ("n1", "n2", "n3", "n4")]
                        for i in deck.layout(block).rows]
                verify_segments(rows, xyz, faces)
                require(sid != 905 or rows == faces, "Explicit segment corner order changed")
            else:
                rows = deck.members(block)
                require(rows == expected[sid], "Wrong ordered member IDs")
            found[sid] = rows
    require(set(found) == set(KINDS), "Missing set")
    return found


async def query(session, profile, path, selector, expected):
    outcome = await call(session, profile, "query_entities", path=str(path), selector=selector)
    require(outcome["status"] == "succeeded" and outcome["operation"] == "query_entities", "Query failed")
    data = outcome["data"]
    ids = [r["entity_id"] for r in data["entities"]]
    require(ids == expected and data["count"] == len(expected)
            and data["entity_type"] == selector["entity_type"] and data["read_only"] is True,
            "Selector returned unexpected entities")
    return ids, outcome["job_id"]


async def query_sets(session, profile, path, expected):
    receipts = {}
    for sid, kind in KINDS.items():
        sel = dict(entity_type="node" if kind == "segment" else kind,
                   predicate=dict(kind="sets", set_type=kind, ids=[sid]))
        _, receipts[str(sid)] = await query(session, profile, path, sel, expected[sid])
    return receipts


async def run(source, output, profile="compact", native_executable=None):
    source, output = impact._local(source), impact._local(output)
    require(source.name == "mesh_dummy.k" and source.is_file() and source.stat().st_size == 21884
            and not output.is_relative_to(source.parent) and impact._sha(source) == SOURCE,
            "Supply the unmodified 026 mesh_dummy.k component and a separate output directory")
    require(profile in ("full", "compact"), "Unexpected profile")
    exe = impact._local(native_executable) if native_executable else None
    caps = require_capability(exe, "batch") if exe else None
    output.mkdir(parents=True, exist_ok=False)
    work = output / "work"
    work.mkdir()
    model = work / source.name
    with model.open("xb") as f:
        f.write(source.read_bytes())
    require(impact._sha(model) == SOURCE, "Staging changed the source")
    xyz, cells = read_mesh(model)
    expected = expected_ids(xyz)
    service = Service(Settings(work, exe))
    report = dict(profile=profile, source_sha256=SOURCE, source_scope="Standalone component before assembly",
                  selection_jobs={}, connectivity_sha256=digest(cells.tolist()), native=None)
    async with connect(work, profile, exe) as session:
        selections = {}
        for sid, selector in SELECTORS.items():
            selections[sid], report["selection_jobs"][str(sid)] = await query(
                session, profile, model, selector, expected[sid])
        operations = [dict(op="create_set", kind=KINDS[sid], sid=sid, selector=sel)
                      for sid, sel in SELECTORS.items()]
        operations += [
            dict(op="create_set", kind="segment", sid=905, ids=grid_segments(selections[901], xyz)),
            dict(op="create_set", kind="segment", sid=906, select=dict(parts=[1], direction=[0, 0, 1], angle=.001)),
        ]
        result = JobResult.model_validate(await call(session, profile, "create_entities", model=str(model),
                                                       entities=operations))
        job = service.jobs.get(result.job_id)
        require(result.operation == "create_entities" and result.status == "succeeded"
                and job["parameters"] == dict(model=str(model), edits=operations)
                and job["result"] == result.model_dump(mode="json") and result.check_status == "passed"
                and len(result.data["changes"]) == len(KINDS) and not result.data["new_dangling"],
                "Unverified set transaction")
        edited = work / "jobs" / result.job_id / "deck" / model.name
        item, = result.artifacts
        require(edited == edited.resolve(strict=True) == Path(item.path) == Path(result.data["main"])
                and item.verification == "verified" and impact._sha(edited) == item.sha256
                and edited.stat().st_size == item.size_bytes and Path(item.metadata["source"]) == model,
                "Unverified edited model")
        xyz2, cells2 = read_mesh(edited)
        require(np.array_equal(xyz, xyz2) and np.array_equal(cells, cells2), "Changed host mesh")
        rows = read_sets(edited, xyz)
        report.update(create_job=result.job_id, edited_sha256=item.sha256,
                      sets={str(sid): dict(kind=KINDS[sid], count=len(items), ordered_sha256=digest(items))
                            for sid, items in sorted(rows.items())},
                      set_queries=await query_sets(session, profile, edited, expected))
        if exe:
            out, proof = await reopen_export(service, session, profile, edited, caps, EXPECT)
            after, links = read_mesh(out)
            delta = float(np.max(np.abs(after - xyz)))
            require(np.array_equal(cells, links) and delta <= 1e-7, "Native geometry or topology changed")
            exported = read_sets(out, after)
            require(exported == rows, "Set ID, membership, sequence or corner order changed")
            report["native"] = dict(proof, max_coordinate_error=delta, order_preserved=True,
                                    set_queries=await query_sets(session, profile, out, expected))
    require(impact._sha(source) == impact._sha(model) == SOURCE and impact._sha(edited) == item.sha256,
            "A source or generated deck changed")
    report["status"] = "native_export_verified" if exe else "host_only"
    impact._write(output / "report.json", report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--profile", choices=("full", "compact"), default="compact")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--native-executable", type=Path, help="Opt in to a raw save, reopen and native export")
    report = asyncio.run(run(**vars(parser.parse_args())))
    print(report["status"], len(report["sets"]), "sets", report["profile"])


if __name__ == "__main__":
    main()
