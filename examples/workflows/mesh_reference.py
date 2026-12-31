"""Independent A08 CSV checks using the project's read-only keyword geometry."""
import csv
import math
from collections import Counter
from pathlib import Path

import numpy as np

from ls_prepost_mcp.domain.model import KeywordDeck, geometry
from ls_prepost_mcp.domain.model.access import confined, root_guard
from ls_prepost_mcp.domain.model.node_sets import NodeSets

HEADERS = {
    "part_joint_nodes.csv": "node_id,in_first,in_second,shared",
    "node_part_nearest.csv": "node_id,part_id,nearest_id,dx,dy,dz,distance",
    "shell_edge_metrics.csv": "element_id,part_id,edges,min_edge,max_edge,perimeter",
    "part_node_valence.csv": "node_id,part_id,incident_elements",
    "part_bounds.csv": "part_id,node_count,x_min,y_min,z_min,x_max,y_max,z_max,span_x,span_y,span_z",
    "node_set.csv": "set_id,node_count,mean_x,mean_y,mean_z",
    "nodes.csv": "node_id,x,y,z",
    "part_set.csv": "part_id,type,element_count",
    "shell_set.csv": "element_id,part_id",
    "connectivity.csv": "part_id,type,element_id,node_count,n1,n2,n3,n4,n5,n6,n7,n8",
    "overlap.csv": "first_id,second_id,first_count,second_count,common_count,union_count,first_only,second_only",
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def list_members(deck, kind, sid):
    prefix = "*SET_" + kind
    blocks = deck.blocks(prefix + "*")
    require(all(b.name.removesuffix("_TITLE") in (prefix, prefix + "_LIST") for b in blocks),
            f"Only explicit {prefix} lists are supported")
    selected, = [b for b in blocks if deck.get(b, "sid").value == sid]
    ids = set(deck.members(selected))
    require(ids and min(ids) > 0, f"Invalid or empty {prefix} {sid}")
    return ids


def part_mesh(deck, node_ids):
    require(all(b.name in ("*ELEMENT_SHELL", "*ELEMENT_SOLID") for b in deck.blocks("*ELEMENT*")),
            "Only plain shell and solid elements are supported")
    parts = [pid for b in deck.blocks("*PART") for pid in deck.layout(b).rows]
    require(len(parts) == len(set(parts)), "Duplicate part ID")
    mesh = {pid: {} for pid in parts}
    for tp, key, width in ((2, "*ELEMENT_SHELL", 4), (3, "*ELEMENT_SOLID", 8)):
        eids, pids, conn = geometry.elements(deck, key, width)
        require(len(np.unique(eids)) == len(eids) and np.all(eids > 0), f"Invalid {key} IDs")
        for eid, pid, row in zip(eids.tolist(), pids.tolist(), conn.tolist(), strict=True):
            require(pid in mesh and node_ids.issuperset(row), f"Unresolved {key} {eid}")
            mesh[pid][tp, eid] = tuple(row)
    return mesh


def interface_rows(mesh, xyz, recipe, params):
    """Treat node identity separately from geometric proximity."""
    def connected(pid):
        require(mesh.get(pid), "Missing or empty part")
        return {n for row in mesh[pid].values() for n in row}

    if recipe == "part_joint_nodes":
        a, b = params["first_id"], params["second_id"]
        require(a != b, "Choose different parts")
        left, right = connected(a), connected(b)
        return [(n, int(n in left), int(n in right), int(n in left and n in right))
                for n in sorted(left | right)]
    pid = params["part_id"]
    members = connected(pid)
    if recipe == "part_node_valence":
        counts = Counter(n for row in mesh[pid].values() for n in set(row))
        return [(n, pid, counts[n]) for n in sorted(members)]

    # The SCL data center exposes single-precision coordinates, including at ties.
    points = {n: np.asarray(xyz[n], dtype=np.float32).astype(float).tolist() for n in members}
    if recipe == "node_part_nearest":
        origin = params["node_id"]
        require(origin in xyz, "Missing reference node")
        start = np.asarray(xyz[origin], dtype=np.float32).astype(float).tolist()
        dist, best = min((math.dist(start, points[n]), n) for n in members)
        delta = [b-a for a, b in zip(start, points[best], strict=True)]
        return [(origin, pid, best, *delta, dist)]
    if recipe == "shell_edge_metrics":
        rows = []
        for (kind, eid), nodes in mesh[pid].items():
            require(kind == 2 and len(nodes) == 4, "Expected linear shells")
            if nodes[3] == nodes[2]:
                nodes = nodes[:3]
            edges = [math.dist(points[n], points[nodes[i-1]]) for i, n in enumerate(nodes)]
            rows.append((eid, pid, len(nodes), min(edges), max(edges), math.fsum(edges)))
        return rows
    raise ValueError("Unknown part comparison")


def reference(model: Path, recipe: str, params: dict) -> dict:
    """Compute expected CSV rows by user ID. Shell and solid IDs are separate namespaces."""
    root_guard((model.absolute().parent,))(model.absolute())
    with confined(root_guard((model.absolute().parent,))):
        deck = KeywordDeck.load(model, max_references=0)
        require(not deck.includes and not deck.warnings and len(deck.files) == 1, "Expected a flat keyword model")
        blocks = deck.blocks("*NODE*")
        require(all(b.name == "*NODE" for b in blocks), "Unsupported node definition")
        ids, coords = geometry.nodes(deck)
    xyz = dict(zip(ids.tolist(), coords.tolist(), strict=True))
    count = sum(bool(line.strip()) for b in blocks for _, line in b.data())
    require(0 < len(xyz) == len(ids) == count and min(xyz) > 0 and np.isfinite(coords).all(),
            "Missing, duplicate or invalid nodes")
    require(all(type(v) is int and 1 <= v <= 2_000_000_000 for v in params.values()), "Expected user IDs")
    if recipe in ("node_set_stats", "node_set_overlap"):
        sets = NodeSets(deck)
        if recipe == "node_set_overlap":
            first, second = params["first_id"], params["second_id"]
            a, b = set(sets.resolve(first)), set(sets.resolve(second))
            require(a and b, "Empty node set")
            return {"overlap.csv": [(first, second, len(a), len(b), len(a & b), len(a | b), len(a-b), len(b-a))]}
        sid = params["set_id"]
        members = sets.resolve(sid)
        require(members, "Empty node set")
        rows = [(nid, *xyz[nid]) for nid in members]
        mean = [math.fsum(row[k] for row in rows) / len(rows) for k in (1, 2, 3)]
        return {"node_set.csv": [(sid, len(rows), *mean)], "nodes.csv": rows}

    mesh = part_mesh(deck, set(xyz))
    if recipe in ("part_joint_nodes", "node_part_nearest", "shell_edge_metrics", "part_node_valence"):
        return {recipe + ".csv": interface_rows(mesh, xyz, recipe, params)}
    if recipe == "shell_set_members":
        selected = list_members(deck, "SHELL", params["set_id"])
        rows = [(eid, pid) for pid, elements in mesh.items() for tp, eid in elements
                if tp == 2 and eid in selected]
        require(len(rows) == len(selected), "Missing shell set member")
        return {"shell_set.csv": rows}
    if recipe == "part_set_summary":
        rows = []
        for pid in list_members(deck, "PART", params["set_id"]):
            types = {tp for tp, _ in mesh.get(pid, {})}
            require(len(types) == 1, "Expected one element type per selected part")
            rows.append((pid, types.pop(), len(mesh[pid])))
        return {"part_set.csv": rows}
    require(recipe in ("part_bounds", "part_connectivity"), "Unsupported measurement")
    pid = params["part_id"]
    require(mesh.get(pid), "Missing or empty part")
    if recipe == "part_connectivity":
        rows = [(pid, tp, eid, len(row), *row, *(0,) * (8-len(row)))
                for (tp, eid), row in mesh[pid].items()]
        return {"connectivity.csv": rows}
    selected = {nid for row in mesh[pid].values() for nid in row}
    points = np.asarray([xyz[n] for n in selected])
    low, high = points.min(axis=0), points.max(axis=0)
    return {"part_bounds.csv": [(pid, len(points), *low.tolist(), *high.tolist(), *(high-low).tolist())]}


def float32_reference(expected):
    """Also model SCL reading float32 coordinates before taking differences or averaging."""
    if "part_bounds.csv" in expected:
        row, = expected["part_bounds.csv"]
        low, high = np.array(row[2:8], dtype=np.float32).astype(float).reshape(2, 3)
        return dict(zip(("span_x", "span_y", "span_z"), (high-low).tolist(), strict=True))
    if "nodes.csv" in expected:
        rows = expected["nodes.csv"]
        mean = [math.fsum(float(np.float32(row[k])) for row in rows) / len(rows) for k in (1, 2, 3)]
        return dict(zip(("mean_x", "mean_y", "mean_z"), mean, strict=True))
    return {}


def matches(token, target, alternative):
    if isinstance(target, int):
        return token == str(target)
    value = float(token)
    if not math.isfinite(value):
        return False
    if math.isclose(value, target, rel_tol=1e-6):
        return True
    return alternative is not None and math.isclose(value, alternative, rel_tol=1e-7)


def validate(model: Path, recipe: str, params: dict, files: dict[str, Path]) -> dict:
    expected = reference(model, recipe, params)
    require(expected.keys() == files.keys(), "Unexpected measurement files")
    alternate = float32_reference(expected)
    summary = {}
    for name, rows in expected.items():
        key = 2 if name == "connectivity.csv" else 0
        remaining = {row[key]: row for row in rows}
        require(len(remaining) == len(rows), "Ambiguous source entity IDs")
        with files[name].open(encoding="ascii", newline="") as stream:
            reader = csv.reader(stream, strict=True)
            columns = HEADERS[name].split(",")
            require(next(reader, None) == columns, f"Unexpected {name} header")
            for line in reader:
                require(len(line) == len(columns), f"Unexpected {name} fields")
                target = remaining.pop(int(line[key]), None)
                require(target is not None, f"Unexpected or duplicate {name} ID")
                for column, token, value in zip(columns, line, target, strict=True):
                    ok = matches(token, value, alternate.get(column))
                    require(ok, f"{name} ID {line[key]}: incorrect {column}")
            require(not remaining, f"Missing {name} rows")
        summary[name] = dict(row_count=len(rows))
        if len(rows) == 1:
            summary[name]["reference"] = dict(zip(columns, rows[0], strict=True))
    return summary
