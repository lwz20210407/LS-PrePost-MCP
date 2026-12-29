"""Topology-preserving smoothing and explicit seam separation on plain shell patches."""
from __future__ import annotations

import math
from collections import defaultdict

import numpy as np

from . import mesh
from .fields import FieldError
from .geometry import elements, nodes
from .layouts import Unsupported

SHELL = "*ELEMENT_SHELL"


def _patch(deck, selected):
    if len(deck.files) != 1 or deck.warnings or deck.format != "standard":
        raise Unsupported("Use a resolved single-file, standard shell model")
    for block in deck.iter_blocks():
        if ((block.name.startswith("*ELEMENT_") and block.name != SHELL)
                or block.name.startswith(("*NODE_", "*INCLUDE"))):
            raise Unsupported(f"Cannot establish plain shell connectivity with {block.name}")
    node_ids, xyz = nodes(deck)
    eids, pids, connectivity = elements(deck, SHELL, 4)
    if (len(np.unique(node_ids)) != len(node_ids) or len(np.unique(eids)) != len(eids)
            or not np.isfinite(xyz).all() or np.any(node_ids <= 0) or np.any(eids <= 0)):
        raise FieldError("Expected finite coordinates and unique positive node and shell IDs")
    mesh.source_elements(deck, SHELL, selected)
    points = {int(n): v for n, v in zip(node_ids, xyz, strict=True)}
    wanted = set(selected)
    faces, outside, parts = {}, set(), defaultdict(set)
    padded = set()
    for eid, pid, row in zip(eids, pids, connectivity, strict=True):
        corners = tuple(map(int, row))
        if corners[3] == corners[2]:
            padded.add(int(eid))
        if corners[3] in (0, corners[2]):
            corners = corners[:3]
        if len(set(corners)) != len(corners) or not all(n in points for n in corners):
            raise FieldError(f"Invalid shell connectivity on element {eid}")
        if int(eid) not in wanted:
            outside.update(corners)
            continue
        faces[int(eid)] = corners
        for n in corners:
            parts[n].add(int(pid))
    if not faces or faces.keys() != wanted:
        raise FieldError("Select existing shell elements")
    return points, faces, outside, {n for n, parts in parts.items() if len(parts) > 1}, padded


def detach(deck, selected):
    """Duplicate each shared node once, retaining original IDs on the stationary side."""
    points, faces, outside, _, padded = _patch(deck, selected)
    shared = sorted(outside.intersection(n for corners in faces.values() for n in corners))
    if not shared:
        raise FieldError("Selected shells have no seam with the remaining mesh")
    first = max(points) + 1
    if first + len(shared) - 1 > 99999999:
        raise FieldError("New node IDs exceed the standard eight-column field")
    mapping = {key: first + index for index, key in enumerate(shared)}
    copied = {}
    for block in deck.blocks("*NODE"):
        rows = deck.layout(block).rows
        keys = mapping.keys() & rows.keys()
        if keys:
            edits, _ = mesh._plan_rows(deck, block, rows, {n: {"nid": mapping[n]} for n in keys}, "int")
            for n in keys:
                index, = rows.line_indices(n)
                copied[n] = edits[index]
    if copied.keys() != mapping.keys():
        raise FieldError("Could not reproduce every seam node")
    plans, touched = [], []
    for block, rows in mesh._element_rows(deck, SHELL):
        updates = {}
        for eid in rows:
            corners = faces.get(eid)
            if not corners or mapping.keys().isdisjoint(corners):
                continue
            # Keep both repeated corners of a triangular shell in the same new node.
            updates[eid] = {f"n{i}": mapping[n] for i, n in enumerate(corners, 1) if n in mapping}
            if eid in padded and corners[2] in mapping:
                updates[eid]["n4"] = mapping[corners[2]]
            touched.append(int(eid))
        if updates:
            plans.append((block, mesh._plan_rows(deck, block, rows, updates, "int")[0]))
    newline = deck.main.newline()
    mesh._apply(deck, plans, "detach selected shells")
    deck.insert("*NODE" + newline + newline.join(copied[n].rstrip("\r\n") for n in shared) + newline,
                file=deck.main)
    after, _, other, _, after_padded = _patch(deck, selected)
    if after_padded != padded:
        raise FieldError("Triangle padding changed")
    if not all(np.array_equal(after[b], points[a]) and a in other for a, b in mapping.items()):
        raise FieldError("Detached seam changed node positions")
    element_ids, _, cells = elements(deck, SHELL, 4)
    check = dict(zip(element_ids, cells, strict=True))
    for eid, corners in faces.items():
        expected = [mapping.get(n, n) for n in corners]
        if list(check[eid][:len(expected)]) != expected or outside.intersection(check[eid]):
            raise FieldError("Detached shells still share a seam")
    return {"node_map": mapping, "elements": sorted(touched), "unchanged_references": "original node IDs"}


def _orientations(faces, points):
    """A positive corner Jacobian must survive each step, including text rounding."""
    result = {}
    for eid, corners in faces.items():
        coords = np.asarray([points[n] for n in corners])
        with np.errstate(over="ignore", invalid="ignore", under="ignore"):
            edges = np.roll(coords, -1, axis=0) - coords
            sizes = np.hypot.reduce(edges, axis=1)
            directions = edges / sizes[:, None]
            normals = np.cross(directions, -np.roll(directions, 1, axis=0))
            center = normals.sum(axis=0)
        if not np.isfinite(normals).all() or (normals @ center <= 1e-12).any():
            raise FieldError(f"Degenerate, folded or concave shell {eid}")
        result[eid] = normals
    return result


def _verify(faces, points, reference):
    for eid, normals in _orientations(faces, points).items():
        if ((normals * reference[eid]).sum(axis=1) <= 0).any():
            raise FieldError(f"Smoothing would reverse shell {eid}")


def smooth(deck, selected, iterations, relaxation, fixed):
    """Simultaneous Laplacian passes with the patch perimeter and part seams fixed."""
    if (type(iterations) is not int or not 1 <= iterations <= 100
            or type(relaxation) not in (int, float) or not 0 < relaxation <= 1
            or not math.isfinite(relaxation)):
        raise FieldError("Expected 1 to 100 iterations and 0 < relaxation <= 1")
    points, faces, outside, seams, _ = _patch(deck, selected)
    incident = defaultdict(set)
    distinct = set()
    adjacent, edges = defaultdict(set), defaultdict(list)
    for eid, corners in faces.items():
        key = frozenset(corners)
        if key in distinct:
            raise FieldError(f"Repeated shell face {eid}")
        distinct.add(key)
        for a, b in zip(corners, corners[1:] + corners[:1], strict=True):
            incident[a].add(eid)
            adjacent[a].add(b)
            adjacent[b].add(a)
            edges[tuple(sorted((a, b)))].append((eid, a))
    if any(type(n) is not int or n <= 0 for n in fixed):
        raise FieldError("Fixed nodes must be distinct selected node IDs")
    locked = set(fixed)
    if not locked <= adjacent.keys() or len(locked) != len(fixed):
        raise FieldError("Fixed nodes must be distinct selected node IDs")
    locked.update(outside.intersection(adjacent))
    locked.update(seams)
    for edge, owners in edges.items():
        if len(owners) == 1:
            locked.update(edge)
        elif len(owners) > 2 or owners[0][1] == owners[1][1]:
            raise FieldError(f"Non-manifold or inconsistently oriented edge {edge}")
    # Edge counts alone do not catch two disconnected fans sharing a vertex.
    for node, owners in incident.items():
        remaining = owners.copy()
        stack = [remaining.pop()]
        while stack:
            face = faces[stack.pop()]
            i = face.index(node)
            for other in (face[i - 1], face[(i + 1) % len(face)]):
                for eid, _ in edges[tuple(sorted((node, other)))]:
                    if eid in remaining:
                        remaining.remove(eid)
                        stack.append(eid)
        if remaining:
            raise FieldError(f"Disconnected shell fans at node {node}")
    movable = sorted(adjacent.keys() - locked)
    if not movable:
        raise FieldError("Selected patch has no movable interior nodes")
    if len(faces) * iterations > 2_000_000:
        raise FieldError("Reduce patch size or iteration count")
    original = _orientations(faces, points)
    before = points.copy()
    for _ in range(iterations):
        with np.errstate(over="ignore", invalid="ignore"):
            points.update({n: points[n] + relaxation * np.mean(
                [points[k] - points[n] for k in sorted(adjacent[n])], axis=0) for n in movable})
        _verify(faces, points, original)
    info = mesh.move_nodes(deck, movable, lambda ids, xyz: np.asarray([points[n] for n in ids]),
                           "smooth shell interiors")
    actual = dict(zip(*nodes(deck), strict=True))
    _verify(faces, actual, original)
    if any(not np.array_equal(actual[n], before[n]) for n in before.keys() - set(movable)):
        raise FieldError("Fixed node changed during smoothing")
    return dict(info, fixed_nodes=sorted(locked), interior_nodes=movable, iterations=iterations,
                max_displacement=max(math.dist(before[n], actual[n]) for n in movable))
