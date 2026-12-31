"""G03. Seeded, unoriented shell propagation on one verified geometry snapshot.

Restrict the graph to the named Parts before adjacency or angle tests. First
validate the entire scoped surface, including components disconnected from the
seeds. Linear triangular and quadrilateral faces can meet across a Part boundary
only when both Parts were named. Other element types never bridge components.
"""
from __future__ import annotations

import numpy as np

from . import geometry
from .fields import FieldError

MAX_SCOPE = 100_000
ANGLE_TOLERANCE = 1.e-7  # degrees, as in the independent visible-shell reference


def select_keyword(deck, entity, predicate):
    if any(r.block.name not in {"*INCLUDE", "*INCLUDE_PATH", "*INCLUDE_PATH_RELATIVE"} for r in deck.includes):
        raise FieldError("Feature angle does not support transformed or opaque Includes")
    refs = deck.references(False)
    if (set(predicate.part_ids).difference(refs.defined.get("part", ()))
            or any(row["kind"] == "part" and row["id"] in predicate.part_ids for row in refs.duplicates())):
        raise FieldError("Feature angle requires unambiguous Part definitions")
    validate_linear_shells(deck, "Feature angle")
    return propagate(entity, predicate, *geometry.nodes(deck), *geometry.elements(deck, "*ELEMENT_SHELL", 4))


def validate_linear_shells(deck, purpose):
    """Verify the uncoerced layout shared by propagation and shell segment creation."""
    for block in deck.blocks("*NODE*"):
        if block.name != "*NODE" or deck.layout(block).key != "nid":
            raise FieldError(f"{purpose} needs plain *NODE blocks with unique node IDs")
    for block in deck.blocks("*ELEMENT_SHELL*"):
        if block.name != "*ELEMENT_SHELL" or deck.layout(block).key != "eid":
            raise FieldError(f"{purpose} needs plain *ELEMENT_SHELL blocks with unique shell IDs")
        rows, lookup = deck.layout(block).rows, deck.lookup(block)
        fields = [rows.locate(field) for field in ("pid", *(f"n{i}" for i in range(1, 9)))]
        if not all(fields):
            raise FieldError("Expected the standard shell layout through N8")
        # Validate before the shared integer table can coerce a fractional corner
        # ID or ignore extra midside nodes in the same keyword layout.
        for eid, line in rows.lines():
            values = [geometry._number(rows.cell(line, f), lookup) for f in fields]
            if not all(v.is_integer() for v in values) or any(values[5:]):
                raise FieldError(f"Expected integer Tri3/Quad4 shell connectivity at {eid}")


def _registry(values, name):
    if (values.ndim != 1 or values.dtype.kind not in "iu" or np.any(values <= 0)
            or np.any(values > 2_000_000_000) or len(np.unique(values)) != values.size):
        raise FieldError(f"Expected unique positive {name} user IDs")


def _normals(points, triangle):
    """Cross diagonals, checking the local turns of every corner in the projection."""
    out = np.empty((len(points), 3))
    for selected, width in ((triangle, 3), (~triangle, 4)):
        if not np.any(selected):
            continue
        p = points[selected, :width]
        with np.errstate(over="ignore", under="ignore", invalid="ignore"):
            edges = np.roll(p, -1, axis=1) - p
            scales = np.max(np.abs(edges), axis=(1, 2))
            if not np.isfinite(scales).all() or np.any(scales == 0):
                raise FieldError("Degenerate shell or nonfinite edge")
            edges /= scales[:, None, None]
            turns = np.cross(edges, np.roll(edges, -1, axis=1))
            normals = turns.sum(axis=1)
            lengths = np.hypot.reduce(normals, axis=1)
            if np.any(lengths == 0):
                raise FieldError("Degenerate shell normal")
            unit = normals / lengths[:, None]
            if np.any((turns * unit[:, None, :]).sum(axis=2) <= 1.e-12):
                raise FieldError("Degenerate, concave or folded shell")
            out[selected] = unit
    return out


def _joined_edges(corners, normals, angle):
    """Reject duplicated/non-manifold geometry, then compare each shared edge once."""
    sides = np.stack((corners, np.roll(corners, -1, axis=1)), axis=-1)
    # Tri3 padding repeats N3, so the artificial edge N3--N3 must be omitted.
    face, edge = np.nonzero(sides[:, :, 0] != sides[:, :, 1])
    keys = np.sort(sides[face, edge], axis=1)
    order = np.lexsort((keys[:, 1], keys[:, 0]))
    keys, face = keys[order], face[order]
    coincident = (keys[:-1] == keys[1:]).all(axis=1)
    if np.any(coincident[:-1] & coincident[1:]):
        raise FieldError("Non-manifold shell edge in requested Part scope")
    a, b = face[:-1][coincident], face[1:][coincident]
    if angle < 90:
        left, right = normals[a], normals[b]
        sine = np.hypot.reduce(np.cross(left, right), axis=1)
        cosine = np.abs((left * right).sum(axis=1))
        keep = np.degrees(np.arctan2(sine, cosine)) <= angle + ANGLE_TOLERANCE
        a, b = a[keep], b[keep]
    return zip(a.tolist(), b.tolist(), strict=True)


def propagate(entity, predicate, node_ids, xyz, shell_ids, owners, connectivity):
    """Return sorted shell/node IDs. Never use a row number as a user ID."""
    if entity not in ("shell", "node"):
        raise FieldError("Feature angle selects shells or nodes")
    _registry(node_ids, "node")
    _registry(shell_ids, "shell")
    if (owners is None or owners.shape != shell_ids.shape or owners.dtype.kind not in "iu"
            or connectivity.shape != (shell_ids.size, 4) or connectivity.dtype.kind not in "iu"
            or xyz.shape != (node_ids.size, 3) or not np.isfinite(xyz).all()):
        raise FieldError("Feature angle requires aligned, finite shell geometry and verified Part IDs")
    scope = np.isin(owners, predicate.part_ids)
    if set(predicate.part_ids).difference(np.unique(owners[scope]).tolist()):
        raise FieldError("One or more requested Parts have no shells")
    if scope.sum() > MAX_SCOPE:
        raise FieldError(f"Narrow the Part scope to at most {MAX_SCOPE} shells")
    ids = shell_ids[scope]
    seeds = np.flatnonzero(np.isin(ids, predicate.seed_shell_ids)).tolist()
    if not seeds or len(seeds) != len(predicate.seed_shell_ids):
        raise FieldError("Missing seed shell or seed outside the requested Parts")
    corners, normals = checked_faces(node_ids, xyz, connectivity[scope])
    adjacent = [[] for _ in ids]
    for a, b in _joined_edges(corners, normals, predicate.feature_angle_degrees):
        adjacent[a].append(b)
        adjacent[b].append(a)
    reached = np.zeros(len(ids), dtype=bool)
    reached[seeds] = True
    while seeds:
        for neighbor in adjacent[seeds.pop()]:
            if not reached[neighbor]:
                reached[neighbor] = True
                seeds.append(neighbor)
    return np.sort(ids[reached]) if entity == "shell" else np.unique(corners[reached])


def checked_faces(node_ids, xyz, connectivity):
    """Preserve the selected shell row order, padding and local normal signs."""
    corners, tri = geometry._shell_corners(connectivity)
    keys = corners.copy()
    keys[tri, 3] = 0
    keys.sort(axis=1)
    if np.any(corners <= 0) or np.any(keys[:, 1:] == keys[:, :-1]):
        raise FieldError("Repeated or invalid shell corner")
    if len(np.unique(keys, axis=0)) != len(corners):
        raise FieldError("Duplicate shell face")
    # Search the sparse registry instead of allocating a table up to max(user ID).
    order = np.argsort(node_ids)
    index = np.searchsorted(node_ids, corners, sorter=order)
    if np.any(index >= node_ids.size) or not np.array_equal(node_ids[order[index]], corners):
        raise FieldError("Shell references an undefined node")
    normals = _normals(xyz[order[index]].astype(float), tri)
    return corners, normals
