"""Independently check one shell part's A08 CSV against a flat keyword deck.

Topology is local to the selected part. All corners are represented by user IDs.
Three-dimensional corner angles use the smaller angle between the incident rays.
The signed corner Jacobian is projected onto the element area-vector direction.
Warpage compares consistently wound triangle normals for both diagonal splits.
"""

import argparse
import csv
import hashlib
import json
import math
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from ls_prepost_mcp.domain.model import KeywordDeck, geometry
from ls_prepost_mcp.domain.model.access import confined, root_guard

DUP = "shell_face_duplicates"
EDGE = "shell_edge_topology"
CORNER = "shell_corner_quality"
WARP = "shell_warpage"
HEADERS = {
    DUP: "element_id,part_id,corners,representative_id,copies,orientation",
    EDGE: "part_id,node_lo,node_hi,incident,forward,reverse,free_edge,nonmanifold,winding_conflict",
    CORNER: "element_id,part_id,corners,min_angle_deg,max_angle_deg,min_scaled_jacobian",
    WARP: "element_id,part_id,corners,split_13_deg,split_24_deg,warpage_deg",
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_part(model, pid):
    require(type(pid) is int and 1 <= pid <= 2_000_000_000, "Expected a positive part ID")
    guard = root_guard((model.absolute().parent,))
    guard(model.absolute())
    with confined(guard):
        deck = KeywordDeck.load(model, max_references=0)
        require(
            not deck.includes and not deck.warnings and len(deck.files) == 1,
            "Expected a flat keyword model",
        )
        require(all(b.name == "*NODE" for b in deck.blocks("*NODE*")), "Unsupported nodes")
        require(
            all(b.name in ("*ELEMENT_SHELL", "*ELEMENT_SOLID") for b in deck.blocks("*ELEMENT*")),
            "Only plain shells and solids are supported",
        )
        require(not deck.blocks("*PART_MOVE*"), "Part transforms are unsupported")
        parts = [p for block in deck.blocks("*PART") for p in deck.layout(block).rows]
        require(pid in parts and len(set(parts)) == len(parts), "Missing or duplicate part")
        nids, coords = geometry.nodes(deck)
        eids, pids, cells = geometry.elements(deck, "*ELEMENT_SHELL", 8)
        _, solids, _ = geometry.elements(deck, "*ELEMENT_SOLID", 8)
        for key, ids in (("*NODE", nids), ("*ELEMENT_SHELL", eids)):
            count = sum(bool(line.strip()) for b in deck.blocks(key) for _, line in b.data())
            require(
                0 < count == len(ids) == len(np.unique(ids)) and np.min(ids) > 0,
                f"Missing or duplicate {key} IDs",
            )
        require(
            len(nids) <= 1_000_000 and len(eids) + len(solids) <= 1_000_000,
            "Model limit exceeded",
        )
        require(pid not in solids, "Expected a shell-only part")
    # DataCenter exposes single-precision nodal coordinates. Calculations below use doubles.
    coords = coords.astype(np.float32).astype(np.float64)
    require(np.isfinite(coords).all(), "Nonfinite coordinates")
    points = dict(zip(nids.tolist(), coords, strict=True))
    selected = {}
    for eid, part, nodes in zip(eids.tolist(), pids.tolist(), cells.tolist(), strict=True):
        if part != pid:
            continue
        require(not any(nodes[4:]), "Expected linear shells without midside nodes")
        nodes = nodes[:4]
        if nodes[3] in (0, nodes[2]):
            nodes.pop()
        require(
            len(set(nodes)) == len(nodes) and all(i in points for i in nodes),
            f"Invalid shell {eid}",
        )
        selected[eid] = tuple(nodes)
    require(
        1 <= len(selected) <= 100_000,
        "Missing shell elements or part size limit exceeded",
    )
    return selected, points


def rotations(ring):
    return {ring[i:] + ring[:i] for i in range(len(ring))}


def topology(recipe, pid, shells):
    if recipe == EDGE:
        directed = Counter(
            (a, b) for ring in shells.values() for a, b in zip(ring, ring[1:] + ring[:1], strict=True)
        )
        rows = []
        for a, b in sorted({tuple(sorted(edge)) for edge in directed}):
            f, r = directed[a, b], directed[b, a]
            count = f + r
            rows.append(
                (
                    pid,
                    a,
                    b,
                    count,
                    f,
                    r,
                    int(count == 1),
                    int(count > 2),
                    int(count == 2 and f != r),
                )
            )
        return rows
    require(recipe == DUP, "Unknown topology recipe")
    groups = defaultdict(list)
    for eid, nodes in shells.items():
        groups[min(rotations(nodes) | rotations(nodes[::-1]))].append(eid)
    rows = []
    for members in groups.values():
        leader = min(members)
        same = rotations(shells[leader])
        for eid in members:
            ring = shells[eid]
            rows.append((eid, pid, len(ring), leader, len(members), 1 if ring in same else -1))
    return rows


def angles(left, right):
    return np.degrees(
        np.arctan2(
            np.linalg.norm(np.cross(left, right), axis=-1),
            np.sum(left * right, axis=-1),
        )
    )


def geometry_rows(recipe, pid, shells, points):
    """Vectorized independent double-precision geometry with explicit degeneracy limits."""
    rows = []
    for width in (3, 4):
        ids = [eid for eid, ring in shells.items() if len(ring) == width]
        if not ids:
            continue
        xyz = np.array([[points[n] for n in shells[eid]] for eid in ids])
        following = np.roll(xyz, -1, axis=1) - xyz
        previous = np.roll(xyz, 1, axis=1) - xyz
        length = np.linalg.norm(following, axis=-1)
        require(np.all((length > 0) & (length < 1e30)), "Invalid edge length")
        normals = np.cross(following, previous)
        area = np.linalg.norm(normals, axis=-1)
        scales = length * np.roll(length, 1, axis=1)
        require(np.all(area > 1e-6 * scales), "Degenerate corner")
        if recipe == CORNER:
            central = np.sum(normals, axis=1)
            norm = np.linalg.norm(central, axis=1)
            if width == 4:
                diagonals = np.linalg.norm(xyz[:, 2:] - xyz[:, :2], axis=-1)
                require(np.all((diagonals > 0) & (diagonals < 1e30)), "Invalid diagonal")
                require(
                    np.all(norm > 2e-6 * np.prod(diagonals, axis=1)),
                    "Ambiguous center normal",
                )
            cosines = np.einsum("ijk,ik->ij", normals, central) / (norm[:, None] * scales)
            theta = angles(following, previous)
            values = np.column_stack((theta.min(axis=1), theta.max(axis=1), cosines.min(axis=1)))
        elif width == 4:
            a, b, c, d = xyz.transpose(1, 0, 2)
            ac = angles(np.cross(b - a, c - a), np.cross(c - a, d - a))
            bd = angles(np.cross(c - b, d - b), np.cross(d - b, a - b))
            values = np.column_stack((ac, bd, np.maximum(ac, bd)))
        else:
            values = np.zeros((len(ids), 3))
        require(np.isfinite(values).all(), "Nonfinite geometry")
        rows.extend((eid, pid, width, *v) for eid, v in zip(ids, values.tolist(), strict=True))
    return rows


def reference(model: Path, recipe: str, params: dict) -> dict:
    require(
        recipe in HEADERS and set(params) == {"part_id"},
        "Expected a shell recipe and part_id",
    )
    pid = params["part_id"]
    shells, points = read_part(model, pid)
    if recipe in (DUP, EDGE):
        rows = topology(recipe, pid, shells)
    else:
        rows = geometry_rows(recipe, pid, shells, points)
    return {recipe + ".csv": sorted(rows)}


def summarize(recipe, rows):
    if recipe == DUP:
        return dict(
            duplicate_groups=sum(r[0] == r[3] and r[4] > 1 for r in rows),
            surplus_faces=sum(r[0] != r[3] for r in rows),
            reversed_faces=sum(r[-1] < 0 for r in rows),
        )
    if recipe == EDGE:
        return dict(
            free_edges=sum(r[6] for r in rows),
            nonmanifold_edges=sum(r[7] for r in rows),
            winding_conflicts=sum(r[8] for r in rows),
        )
    if recipe == CORNER:
        return dict(
            min_angle_deg=min(r[3] for r in rows),
            max_angle_deg=max(r[4] for r in rows),
            min_scaled_jacobian=min(r[5] for r in rows),
            nonpositive=sum(r[5] <= 0 for r in rows),
        )
    return dict(
        max_warpage_deg=max(r[5] for r in rows),
        quadrilaterals=sum(r[2] == 4 for r in rows),
    )


def validate(model: Path, recipe: str, params: dict, files: dict[str, Path]) -> dict:
    expected = reference(model, recipe, params)
    require(expected.keys() == files.keys(), "Unexpected measurement files")
    (name,) = files
    path = files[name]
    columns = HEADERS[recipe].split(",")
    width = 3 if recipe == EDGE else 1
    rows = expected[name]
    remaining = {row[:width]: row for row in rows}
    require(len(rows) == len(remaining), "Ambiguous source rows")
    with path.open("r", encoding="ascii", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        require(next(reader, None) == columns, "Unexpected header")
        for line in reader:
            require(len(line) == len(columns), "Invalid CSV width")
            key = tuple(int(t) for t in line[:width])
            target = remaining.pop(key, None)
            require(target is not None, f"Unexpected or duplicate row {key}")
            for col, token, wanted in zip(columns, line, target, strict=True):
                if isinstance(wanted, int):
                    ok = token == str(wanted)
                else:
                    value = float(token)
                    atol = 2e-6 if col.endswith("jacobian") else 5e-5
                    ok = math.isfinite(value) and math.isclose(value, wanted, abs_tol=atol, rel_tol=2e-6)
                require(ok, f"Incorrect {col} for {key}")
    require(not remaining, "Missing output rows")
    return {
        name: dict(
            row_count=len(rows),
            sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
            reference=summarize(recipe, rows),
        )
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True, type=Path)
    parser.add_argument("--part-id", required=True, type=int)
    parser.add_argument("--recipe", choices=HEADERS, required=True)
    parser.add_argument(
        "--csv",
        type=Path,
        help="Check this output file, otherwise report reference metrics only",
    )
    args = parser.parse_args()
    params = dict(part_id=args.part_id)
    name = args.recipe + ".csv"
    if args.csv:
        result = validate(args.model, args.recipe, params, {name: args.csv})
    else:
        rows = reference(args.model, args.recipe, params)[name]
        result = {name: dict(row_count=len(rows), reference=summarize(args.recipe, rows))}
    print(json.dumps(result, allow_nan=False, indent=2))


if __name__ == "__main__":
    main()
