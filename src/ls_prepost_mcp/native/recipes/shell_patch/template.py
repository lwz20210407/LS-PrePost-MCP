"""Batch-only, bounded QUAD4 edits in the native Python interpreter."""
import hashlib
import json
import math
import os
from collections import defaultdict

import DataCenter as dc
import LsPrePost as lp

# Frozen from native.commands. The embedded interpreter has no host package.
COMMANDS = {
    "clear": "genselect clear",
    "shell": "genselect target shell",
    "node": "genselect target node",
    "add_shell": "genselect shell add shell %d",
    "add_node": "genselect node add node %d",
    "import": 'import keyword "layer.k"',
    "save": 'save keyword "edited.k"',
}
LIMIT = 20000
MAX_ID = 99999999


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def file_identity(name):
    require(0 < os.path.getsize(name) <= 32 * 1024**2, "Expected a single deck of at most 32 MiB")
    allowed = {b"*KEYWORD", b"*TITLE", b"*NODE", b"*ELEMENT_SHELL", b"*MAT_ELASTIC",
               b"*PART", b"*SECTION_SHELL", b"*END"}
    sha = hashlib.sha256()
    found = set()
    with open(name, "rb") as stream:
        for line in stream:
            sha.update(line)
            card = line.strip().upper()
            if card.startswith(b"*"):
                require(card in allowed, "Only plain QUAD4 models with MAT_ELASTIC are supported")
                found.add(card)
    require(allowed - {b"*TITLE"} <= found, "Missing shell model definitions")
    return sha.hexdigest()


def ids(values, size=None):
    require(0 < len(values) <= LIMIT and (size is None or len(values) == size), "Invalid registry size")
    result = tuple(values)
    require(all(type(uid) is int and 0 < uid <= MAX_ID for uid in result)
            and len(set(result)) == len(result), "Expected distinct positive eight-column user IDs")
    return result


def finite(xyz):
    require(all(math.isfinite(v) and abs(v) <= 1e7 for v in xyz), "Coordinate outside the supported range")
    return xyz


def snapshot():
    get = dc.get_data
    totals = (get("num_nodes"), get("num_elements"), get("num_validparts"))
    require(all(type(n) is int and 0 < n <= LIMIT for n in totals), "Expected 1..20000 nodes, elements and parts")
    # Read scalar counts before any SDK vector call. Strict zip is
    # required for registry alignment throughout this Python 3.10+ recipe.
    try:
        counts = dict(zip(("nodes", "shells", "parts"), totals, strict=True))
    except TypeError as exc:
        raise ValueError("Embedded Python lacks strict vector alignment") from exc
    nodes = ids(get("node_ids"), counts["nodes"])
    columns = []
    for name in ("node_x", "node_y", "node_z"):
        values = get(name, type=dc.Type.NODE)
        require(len(values) == counts["nodes"], "Native coordinate size mismatch")
        columns.append(tuple(float(v) for v in values))
    points = {uid: finite(xyz) for uid, xyz in zip(nodes, zip(*columns, strict=True), strict=True)}
    shells = ids(get("element_ids", type=dc.Type.SHELL), counts["shells"])
    faces = {}
    for eid in shells:
        face = ids(get("element_connectivity", type=dc.Type.SHELL, id=eid), 4)
        require(all(uid in points for uid in face), "Unknown node in shell connectivity")
        faces[eid] = face
    require(len({frozenset(face) for face in faces.values()}) == len(faces), "Repeated shell face")
    owner = {}
    for part in ids(get("validpart_ids"), counts["parts"]):
        for eid in ids(get("elemofpart_ids", type=1, id=part)):
            require(eid in faces and eid not in owner, "Ambiguous shell part membership")
            owner[eid] = part
    require(owner.keys() == faces.keys(), "Incomplete shell part membership")
    return points, faces, owner


def delta(a, b):
    return tuple(x - y for x, y in zip(a, b))


def move(point, vector, scale):
    return finite(tuple(x + scale * d for x, d in zip(point, vector)))


def cross(a, b):
    return tuple(a[i-2]*b[i-1] - a[i-1]*b[i-2] for i in range(3))


def aligned(a, b):
    return sum(x*y for x, y in zip(a, b)) > 1e-10 * math.hypot(*a) * math.hypot(*b)


def normal(points, face, original=None):
    corners = [points[n] for n in face]
    a, b, c, d = corners
    area = cross(delta(c, a), delta(d, b))
    for i, p in enumerate(corners):
        local = cross(delta(corners[(i+1) % 4], p), delta(corners[i-1], p))
        require(aligned(local, area) and (original is None or aligned(local, original)),
                "Collapsed, folded or reversed quadrilateral")
    return area


def patch(faces, selected):
    adjacent, incident, edges = defaultdict(set), defaultdict(set), defaultdict(list)
    for eid in selected:
        face = faces[eid]
        for a, b in zip(face, face[1:]+face[:1]):
            adjacent[a].add(b)
            adjacent[b].add(a)
            incident[a].add(eid)
            edges[tuple(sorted((a, b)))].append((eid, a))
    boundary = set()
    for pair, entries in edges.items():
        if len(entries) == 1:
            boundary.update(pair)
        else:
            require(len(entries) == 2 and entries[0][1] != entries[1][1],
                    "Non-manifold or inconsistently oriented patch")
    for n, members in incident.items():
        unseen = members.copy()
        stack = [unseen.pop()]
        while stack:
            face = faces[stack.pop()]
            i = face.index(n)
            for other in (face[i-1], face[(i+1) % 4]):
                for eid, _ in edges[tuple(sorted((n, other)))]:
                    if eid in unseen:
                        unseen.remove(eid)
                        stack.append(eid)
        require(not unseen, "Disconnected shell fans at a selected node")
    return adjacent, incident, boundary


def reserve(registry, count):
    start = max(registry) + 1
    require(len(registry) + count <= LIMIT and start + count - 1 <= MAX_ID, "Result exceeds mesh or user ID limit")
    return iter(range(start, start + count))


def layers(params, expected, selected, incident, normals):
    points, faces, parts = expected
    copies = params.get("count", 1)
    node_ids = reserve(points, len(incident) * copies)
    shell_ids = reserve(faces, len(selected) * copies)
    offset = params["op"] == "offset_shells"
    directions = {}
    for n, owners in incident.items():
        if offset:
            total = [math.fsum(normals[e][k] for e in sorted(owners)) for k in range(3)]
            length = math.hypot(*total)
            require(length > 1e-12 * max(math.hypot(*normals[e]) for e in owners), "Vanishing nodal normal")
            directions[n] = tuple(params["distance"] * v / length for v in total)
        else:
            directions[n] = params["translate"]
    node_rows, shell_rows = [], []
    seen = set(points.values())
    for layer in range(1, copies + 1):
        mapping = {}
        for n in sorted(incident):
            uid = mapping[n] = next(node_ids)
            xyz = points[uid] = move(points[n], directions[n], layer)
            require(xyz not in seen, "Coincident layer node")
            seen.add(xyz)
            node_rows.append(",".join([str(uid)] + [format(v, ".10g") for v in xyz]))
        for eid in selected:
            uid = next(shell_ids)
            face = faces[uid] = tuple(mapping[n] for n in faces[eid])
            normal(points, face, normals[eid])
            parts[uid] = parts[eid]
            shell_rows.append(",".join(map(str, (uid, parts[eid]) + face)))
    with open("layer.k", "x", encoding="ascii") as stream:
        stream.write("\n".join(["*KEYWORD", "*NODE"] + node_rows + ["*ELEMENT_SHELL"] + shell_rows + ["*END", ""]))
    lp.execute_command(COMMANDS["import"])
    return set()


def detach(expected, selected, shared):
    points, faces, _ = expected
    require(shared, "No shared nodes to detach")
    assigned = dict(zip(sorted(shared), reserve(points, len(shared))))
    for n, uid in assigned.items():
        points[uid] = points[n]
    for eid in selected:
        faces[eid] = tuple(assigned.get(n, n) for n in faces[eid])
    lp.execute_command("detach select shell element")
    lp.execute_command(COMMANDS["clear"])
    lp.execute_command(COMMANDS["shell"])
    for eid in selected:
        lp.execute_command(COMMANDS["add_shell"] % eid)
    lp.execute_command("detach apply %d" % min(assigned.values()))
    lp.execute_command("detach accept")
    lp.execute_command(COMMANDS["clear"])
    return set()


def smooth(params, expected, selected, normals, adjacent, incident, locked):
    points, faces, parts = expected
    fixed = set(params.get("fixed_nodes", []))
    require(fixed <= adjacent.keys(), "Fixed nodes must belong to the selected patch")
    seams = {n for n, eids in incident.items() if len({parts[e] for e in eids}) != 1}
    interior = sorted(adjacent.keys() - locked - seams - fixed)
    require(interior, "No movable interior nodes")
    require(len(interior) <= 1000 and len(selected) * params["iterations"] <= 2000000,
            "Reduce the patch size or iteration count")
    before = points.copy()
    for _ in range(params["iterations"]):
        updated = {}
        for n in interior:
            neighbors = sorted(adjacent[n])
            step = [math.fsum(points[k][i]-points[n][i] for k in neighbors) / len(neighbors) for i in range(3)]
            updated[n] = move(points[n], step, params["relaxation"])
        points.update(updated)
        for eid in selected:
            normal(points, faces[eid], normals[eid])
    changed = [n for n in interior if points[n] != before[n]]
    require(changed, "Smoothing would not move any nodes")
    for n in changed:
        lp.execute_command(COMMANDS["clear"])
        lp.execute_command(COMMANDS["node"])
        lp.execute_command(COMMANDS["add_node"] % n)
        lp.execute_command("translate_model " + " ".join(format(v, ".15g") for v in delta(points[n], before[n])))
        lp.execute_command("translate_model accept")
    lp.execute_command(COMMANDS["clear"])
    return set(changed)


def check(before, expected, actual, moved):
    points, faces, parts = actual
    require(faces == expected[1] and parts == expected[2], "Unexpected native connectivity or shell owner")
    require(points.keys() == expected[0].keys(), "Unexpected native node IDs")
    if faces.keys() != before[1].keys():
        added = {points[n] for n in points.keys() - before[0].keys()}
        require(len(added) == len(points) - len(before[0]) and added.isdisjoint(before[0].values()),
                "Native layer coordinates collapsed")
    for n, xyz in points.items():
        target = expected[0][n]
        if n in before[0] and n not in moved:
            require(target == xyz, "Unselected native coordinate changed")
        else:
            require(all(math.isclose(v, t, rel_tol=2e-6, abs_tol=1e-6) for v, t in zip(xyz, target)),
                    "Native coordinate differs from expected position")
        if n in moved:
            require(xyz != before[0][n], "Native adjustment below representable precision")
    for eid, face in faces.items():
        normal(points, face, normal(expected[0], expected[1][eid]))


def run(params):
    require(all(not os.path.lexists(name) for name in ("layer.k", "edited.k", "mesh-check.json")),
            "Expected unused output names")
    token = file_identity("input_data")
    require(params["units"].isprintable() and params["units"].strip(), "Expected printable units")
    selected = sorted(ids(params["ids"]))
    before = snapshot()
    points, faces, _ = before
    require(set(selected) <= faces.keys(), "Unknown selected shell ID")
    normals = {eid: normal(points, face) for eid, face in faces.items()}
    adjacent, incident, boundary = patch(faces, selected)
    outside = {n for eid in faces.keys() - set(selected) for n in faces[eid]}
    shared = outside.intersection(incident)
    expected = tuple(r.copy() for r in before)
    op = params["op"]
    if op in ("offset_shells", "array_elements"):
        moved = layers(params, expected, selected, incident, normals)
    elif op == "detach_shells":
        moved = detach(expected, selected, shared)
    elif op == "smooth_shells":
        moved = smooth(params, expected, selected, normals, adjacent, incident, boundary | shared)
    else:
        raise ValueError("Unsupported shell edit")
    after = snapshot()
    check(before, expected, after, moved)
    lp.execute_command(COMMANDS["save"])
    saved = file_identity("edited.k")
    require(after == snapshot(), "Native mesh changed during export")
    require(token == file_identity("input_data") and saved == file_identity("edited.k"), "File changed during edit")
    report = dict(op=op, units=params["units"], input_sha256=token, output_sha256=saved,
                  selected=selected, moved=sorted(moved), before=before, after=after)
    with open("mesh-check.json", "x", encoding="ascii") as stream:
        json.dump(report, stream, allow_nan=False)


if __name__ == "__main__":
    run(PARAMETERS)  # noqa: F821 - supplied by the checked Python recipe runner
