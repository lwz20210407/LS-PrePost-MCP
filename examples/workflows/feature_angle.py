"""Select edge-connected reference shells by local feature angle, then identify the IDs over MCP."""

import argparse
import asyncio
import json
import math
import os
import shutil
from collections import defaultdict
from pathlib import Path

import numpy as np

from examples.workflows.engineering_request import call, connect, require
from examples.workflows.macro_pick import digest
from ls_prepost_mcp.core.contracts import JobResult, Selector
from ls_prepost_mcp.domain.model import KeywordDeck, geometry
from ls_prepost_mcp.domain.model.access import confined, root_guard
from ls_prepost_mcp.domain.model.selectors import resolve
from ls_prepost_mcp.embedded import shell_orientation_cycle, topology_shell_ids

# Identify reports other, unrelated properties too. Never discard an unrecognized warning.
ALLOWED = {
    "Ownership/bounds cover supported solid/shell connectivity only",
    "Material user IDs are unavailable for one or more identified Parts; no numeric fallback was used",
}


def validate_deck(deck):
    """Fail closed on variants, duplicate row keys and high-order nodes even outside the Part filter."""
    require(not deck.includes and not deck.warnings and len(deck.files) == 1, "Need a flat keyword model")
    validate_linear_shells(deck)


def validate_linear_shells(deck):
    """Validate the shell layouts after the caller has checked the model's Include scope."""
    for name, key in (("*NODE", "nid"), ("*ELEMENT_SHELL", "eid")):
        for block in deck.blocks(name + "*"):
            require(block.name == name, f"Only plain {name} is supported")
            layout = deck.layout(block)
            require(layout.key == key, f"Need unique {key} row keys in {name}")
            if key == "eid":
                rows, lookup = layout.rows, deck.lookup(block)
                fields = [rows.locate(field) for field in ("pid", *(f"n{i}" for i in range(1, 9)))]
                require(all(fields), "Need the standard shell layout through N8")
                for eid, indices in rows.lines():
                    numbers = [geometry._number(rows.cell(indices, field), lookup) for field in fields]
                    require(all(n.is_integer() for n in numbers), f"Non-integer ID on shell {eid}")
                    require(not any(numbers[5:]), f"Higher-order shell {eid} is unsupported")


def check_faces(faces, xyz):
    """Validate all corners and edges before filtering, including disconnected components."""
    owners = defaultdict(list)
    seen = set()
    for eid, raw in faces.items():
        cycle = shell_orientation_cycle(raw)
        key = frozenset(cycle)
        require(key not in seen, f"Duplicate shell face at {eid}")
        seen.add(key)
        require(key <= xyz.keys(), f"Missing node on shell {eid}")
        points = np.asarray([xyz[n] for n in cycle], dtype=float)
        # A convex projection onto the diagonal-normal plane is required.
        with np.errstate(over="ignore", invalid="ignore"):
            edges = np.roll(points, -1, axis=0) - points
            scale = np.max(np.abs(edges))
            require(math.isfinite(scale) and scale > 0, f"Degenerate shell {eid}")
            edges /= scale
            corners = np.cross(edges, np.roll(edges, -1, axis=0))
            normal = corners.sum(axis=0)
            norm = math.hypot(*normal)
            require(
                norm > 0 and np.all(corners @ (normal / norm) > 1e-12), f"Degenerate or folded shell {eid}"
            )
        for a, b in zip(cycle, cycle[1:] + cycle[:1]):
            edge = (min(a, b), max(a, b))
            owners[edge].append((eid, a < b))
            require(len(owners[edge]) <= 2, f"Non-manifold shell edge {edge}")
    return owners


def boundary_info(owners, scope, selected):
    """Counts on the selected component. A crease can be bypassed by a different path."""
    counts = dict(free=0, part_cut=0, angle_cut=0, interior=0, inconsistent_interior_winding=0)
    for pair in owners.values():
        ids = {eid for eid, _ in pair}
        if ids.isdisjoint(selected):
            continue
        if len(ids) == 1:
            counts["free"] += 1
        elif ids <= selected:
            counts["interior"] += 1
            counts["inconsistent_interior_winding"] += int(pair[0][1] == pair[1][1])
        else:
            counts["angle_cut" if ids <= scope else "part_cut"] += 1
    return counts


def select(deck, seed_id, angle, part_ids=None):
    """Reuse the project's unoriented, per-edge propagation over a reference shell scope."""
    require(type(seed_id) is int and seed_id > 0, "Expected a positive shell user ID")
    require(type(angle) in (float, int) and 0 <= angle <= 180, "Angle must be in [0,180] degrees")
    validate_deck(deck)
    node_ids, coords = geometry.nodes(deck)
    eids, pids, conn = geometry.elements(deck, "*ELEMENT_SHELL", 4)
    conn, tri = geometry._shell_corners(conn)
    require(0 < len(eids) <= 100_000 and len(node_ids) <= 200_000, "Need 1-100000 shells and <=200000 nodes")
    require(len(set(eids)) == len(eids) and len(set(node_ids)) == len(node_ids), "Duplicate user IDs")
    require(
        all((ids > 0).all() and (ids <= 2_000_000_000).all() for ids in (node_ids, eids, pids)),
        "Need positive user IDs within the Selector range",
    )
    require(np.isfinite(coords).all(), "Reference coordinates must be finite")
    xyz = dict(zip(node_ids.tolist(), coords.tolist()))
    faces = dict(zip(eids.tolist(), conn.tolist()))
    parts = dict(zip(eids.tolist(), pids.tolist()))
    owners = check_faces(faces, xyz)
    requested = dict(kind="all") if part_ids is None else dict(kind="parts", ids=part_ids)
    selector = Selector(entity_type="shell", predicate=requested)
    if part_ids is not None:
        require(set(part_ids) <= set(parts.values()), "Unknown Part or Part without shells")
    scope = set(resolve(deck, selector).tolist())
    require(seed_id in scope, "Seed absent from the requested shell scope")
    selected = topology_shell_ids({eid: faces[eid] for eid in scope}, xyz, [seed_id], "propagate", 1, angle)
    nodes = sorted({n for eid in selected for n in faces[eid]})
    require(max(len(nodes), len(selected)) <= 20_000, "Narrow the selection to <=20000 nodes and shells")
    return dict(
        configuration="reference",
        coordinate_units="as_stored",
        validity="all",
        state=None,
        seed_id=seed_id,
        feature_angle_degrees=angle,
        scope=selector.model_dump(mode="json"),
        propagation="shared consecutive node-ID edge, local unoriented normal angle <= threshold + 1e-7 deg",
        normal="Tri3 edge cross or Quad4 diagonal cross; opposite normals are equivalent",
        mesh=dict(nodes=len(xyz), shells=len(faces), triangles=int(tri.sum()), eligible_shells=len(scope)),
        selected_edges=boundary_info(owners, scope, set(selected)),
        shell_ids=selected,
        node_ids=nodes,
        shells=[dict(entity_id=eid, part_id=parts[eid], node_ids=faces[eid]) for eid in selected],
        nodes=[dict(entity_id=uid, coordinates=xyz[uid]) for uid in nodes],
    )


async def identify(session, profile, model, result):
    """Round-trip both ID lists. The server identifies entities; it does not grow the component."""
    receipts = []
    xyz = {row["entity_id"]: row["coordinates"] for row in result["nodes"]}
    for kind in ("shell", "node"):
        records = result[kind + "s"]
        for offset in range(0, len(records), 1000):
            batch = records[offset : offset + 1000]
            ids = [row["entity_id"] for row in batch]
            selector = Selector(entity_type=kind, predicate=dict(kind="ids", ids=ids))
            payload = await call(
                session,
                profile,
                "query_entities",
                path=str(model),
                source_kind="keyword",
                selector=selector.model_dump(mode="json"),
            )
            job = JobResult.model_validate(payload)
            require(
                job.operation == "query_entities"
                and job.backend == "keyword-engine"
                and not job.error
                and job.status == ("partial" if job.warnings else "succeeded")
                and set(job.warnings) <= ALLOWED
                and any(c.name == "input_bytes_unchanged" and c.status == "passed" for c in job.checks),
                f"Identification failed for {kind}: {job.error or job.warnings}",
            )
            data = job.data
            require(
                data["read_only"] is True
                and data["source_kind"] == "keyword"
                and data["entity_type"] == kind
                and data["state"] is None
                and data["configuration"] == "reference"
                and data["validity"] == "all"
                and data["count"] == len(batch) == len(data["entities"]),
                "MCP entity count or context differs",
            )
            for expected, row in zip(batch, data["entities"], strict=True):
                require(
                    row["entity_type"] == kind and all(row[k] == v for k, v in expected.items()),
                    "MCP user ID, Part, connectivity or coordinates differ",
                )
                if kind == "shell":
                    require(
                        row["node_coordinates"] == [xyz[n] for n in expected["node_ids"]],
                        "MCP shell corner coordinates differ",
                    )
            receipts.append(
                dict(
                    entity_type=kind,
                    count=len(batch),
                    job_id=job.job_id,
                    status=job.status,
                    warnings=list(job.warnings),
                )
            )
    return receipts


async def run(model, output, seed_id, angle, part_ids=None, profile="compact"):
    require(profile in ("compact", "full"), "Expected compact or full profile")
    model, output = model.absolute(), output.absolute()
    roots = tuple(Path(x) for x in os.getenv("LSPP_ALLOWED_ROOTS", "").split(os.pathsep) if x)
    root_guard(roots or (model.parent,))(model)
    root_guard((output.parent,))(output)
    require(
        model.suffix.lower() in (".k", ".key", ".dyn") and model.is_file(), "Expected a local keyword file"
    )
    before = digest(model)
    output.mkdir(parents=True)
    work = output / "work"
    work.mkdir()
    staged = work / ("model" + model.suffix)
    shutil.copyfile(model, staged)
    require(digest(staged) == before, "Input changed during staging")
    with confined(root_guard((work,))):
        deck = KeywordDeck.load(staged, max_references=0)
        result = select(deck, seed_id, angle, part_ids)
    async with connect(work, profile) as session:
        receipts = await identify(session, profile, staged, result)
    require(before == digest(model) == digest(staged), "Input changed during selection")
    result.update(input_sha256=before, profile=profile, query_entities=receipts)
    (output / "selection.json").write_text(
        json.dumps(result, allow_nan=False, indent=2) + "\n", encoding="utf-8"
    )
    return result


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--model", type=Path, required=True)
    cli.add_argument(
        "--output", type=Path, required=True, help="New directory for the selection and staged work"
    )
    cli.add_argument("--seed-id", type=int, required=True, help="Shell user ID")
    cli.add_argument("--angle", type=float, required=True, help="Local angle in degrees, inclusive")
    cli.add_argument("--part-id", type=int, action="append", dest="part_ids")
    cli.add_argument("--profile", choices=("compact", "full"), default="compact")
    args = cli.parse_args()
    result = asyncio.run(run(**vars(args)))
    print(
        f"{len(result['shells'])} shells, {len(result['nodes'])} nodes. See {args.output / 'selection.json'}"
    )


if __name__ == "__main__":
    main()
