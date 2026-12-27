"""G04 selector evaluation on a single verified d3plot geometry snapshot."""

from __future__ import annotations

import numpy as np

from .domain.model import geometry
from .domain.results import lasso_backend as lb

WIDTHS = {"solid": 8, "shell": 4, "beam": 5, "tshell": 8}


def result_geometry(db, configuration):
    """One geometry interpretation for G04 identification and A05 ID-only replay."""
    arrays = lb._reader_arrays(db)
    node_ids = np.asarray(arrays["node_ids"])
    lb._index(node_ids, [], "Node")
    xyz = np.asarray(arrays["node_coordinates"], dtype=float)
    if configuration == "deformed":
        if np.shape(arrays.get("node_displacement")) != (1, node_ids.size, 3):
            raise ValueError("No stored deformed node coordinates; reference fallback is not allowed")
        xyz = np.asarray(arrays["node_displacement"][0], dtype=float)
    if xyz.shape != (node_ids.size, 3) or not np.isfinite(xyz).all():
        raise ValueError("Node coordinates must be finite and aligned with stored user IDs")
    parts, part_scope, tables = binary_tables(arrays, node_ids, db.header.n_parts)
    return arrays, node_ids, xyz, parts, part_scope, tables


def missing_links(parts):
    """Describe only unavailable keyword metadata, independent of geometric identity."""
    warnings = {"d3plot does not identify keyword material/section user IDs; no neighboring model was loaded"}
    if parts is None:
        warnings.add("Part user IDs unavailable; no fallback to internal indexes or title ordinals")
    return warnings


def binary_tables(arrays, node_ids, part_count):
    """Map endpoint indexes to user IDs without using title ordinals or guessing Part IDs."""
    stored, part_scope, _ = lb._part_identity(arrays)
    parts = stored if part_scope == "stored_user_ids" else None
    if (
        isinstance(part_count, bool)
        or not isinstance(part_count, (int, np.integer))
        or part_count < 0
        or (parts is not None and parts.size != part_count)
    ):
        raise ValueError("Stored Part registry differs from the result header")
    tables = {}
    for family, width in WIDTHS.items():
        key = f"element_{family}_"
        ids = np.asarray(arrays.get(key + "ids", np.empty(0, dtype=np.int64)))
        lb._index(ids, [], family)
        if not ids.size:
            if any(
                np.asarray(arrays.get(key + field, ())).size for field in ("node_indexes", "part_indexes")
            ):
                raise ValueError(f"Missing {family} user IDs for existing connectivity")
            if family in ("solid", "shell"):
                tables[family] = (ids, np.empty(0, dtype=np.int64), np.empty((0, width), dtype=np.int64))
            continue
        conn = np.asarray(arrays[key + "node_indexes"])
        owners = np.asarray(arrays[key + "part_indexes"])
        if conn.shape != (ids.size, width) or conn.dtype.kind not in "iu":
            raise ValueError(f"Unexpected {family} connectivity layout")
        if family == "beam":
            # N3 can be an orientation node, or N2 padding. The last two SDK
            # slots are not node indexes. Only N1/N2 define line geometry.
            conn = conn[:, :2]
        if (
            np.any(conn < 0)
            or np.any(conn >= node_ids.size)
            or owners.shape != ids.shape
            or owners.dtype.kind not in "iu"
            or np.any(owners < 0)
            or np.any(owners >= part_count)
        ):
            raise ValueError("Result connectivity/Part-index axis cannot be matched to stored user IDs")
        tables[family] = (ids, parts[owners] if parts is not None else None, node_ids[conn])
    return parts, part_scope, tables


def _centers(kind, conn, node_ids, xyz):
    # LS-DYNA collapses triangular shells by repeating N3 in N4. Mirror the
    # keyword Selector centroid rule instead of weighting that corner twice.
    corners = geometry._index(node_ids)[conn]
    points = xyz[corners].mean(axis=1)
    if kind == "shell":
        triangular = conn[:, 2] == conn[:, 3]
        points[triangular] = xyz[corners[triangular, :3]].mean(axis=1)
    if not np.isfinite(points).all():
        raise ValueError("Cannot resolve finite element positions")
    return points


def _spatial(predicate, points):
    if predicate.kind == "box":
        return ((points >= predicate.minimum) & (points <= predicate.maximum)).all(axis=1)
    if predicate.kind == "sphere":
        return np.hypot.reduce(points - predicate.center, axis=1) <= predicate.radius
    if predicate.kind == "plane":
        normal = np.asarray(predicate.normal, dtype=float)
        normal /= np.max(np.abs(normal))
        distance = (points - predicate.origin) @ (normal / np.linalg.norm(normal))
        if not np.isfinite(distance).all():
            raise ValueError("Invalid signed distance from selection plane")
        if predicate.side == "on":
            return np.abs(distance) <= predicate.tolerance
        if predicate.side == "positive":
            return distance > predicate.tolerance
        return distance < -predicate.tolerance
    raise ValueError(f"{predicate.kind} requires an explicit paired keyword model")


def _solid_skin(predicate, node_ids, tables, parts):
    """All stored solid cells in this Part scope, independent of position or deletion flags."""
    if predicate.feature_angle_degrees is not None:
        raise ValueError("A solid skin cannot specify a feature angle or infer a seed face")
    if parts is None:
        raise ValueError("Surface filtering requires confirmed Part user IDs")
    lb._index(parts, list(predicate.part_ids), "Part")
    _, owners, corners = tables["solid"]
    scoped = corners[np.isin(owners, predicate.part_ids)]
    if not scoped.size:
        return np.zeros(node_ids.size, dtype=bool)
    faces, _ = geometry._faces(scoped)
    # As in keyword exterior_segments, triangular faces must share a key
    # even if the adjacent solid stores a different repeated fourth corner.
    triangles = faces[:, 2] == faces[:, 3]
    keys = faces.copy()
    keys[triangles, 3] = faces[triangles, :3].max(axis=1)
    _, inverse, counts = np.unique(np.sort(keys, axis=1), axis=0, return_inverse=True, return_counts=True)
    return np.isin(node_ids, faces[counts[inverse.ravel()] == 1])


def select_result(selector, node_ids, xyz, tables, parts):
    """Return sorted user IDs. Validate every operand, even if the intersection is empty."""
    kind = selector.entity_type
    if kind == "part" and parts is None:
        raise ValueError("Part user IDs are unconfirmed; title ordinals are not identifiers")
    if kind not in ("node", "part") and kind not in tables:
        raise ValueError(f"Result contains no {kind} elements")
    universe = node_ids if kind == "node" else parts if kind == "part" else tables[kind][0]
    positions = xyz if kind == "node" else None

    def evaluate(predicate):
        nonlocal positions
        tag = predicate.kind
        if tag in ("all", "none"):
            return np.full(universe.size, tag == "all", dtype=bool)
        if tag == "ids":
            indexes = lb._index(universe, list(predicate.ids), kind).astype(np.intp)
            mask = np.zeros(universe.size, dtype=bool)
            mask[indexes] = True
            return mask
        if tag == "surface":
            if kind != "node":
                raise ValueError("Solid surface predicates select nodes only")
            return _solid_skin(predicate, node_ids, tables, parts)
        if tag == "feature_angle":
            from .domain.model.shell_propagation import propagate

            if parts is None:
                raise ValueError("Feature angle requires confirmed Part user IDs")
            lb._index(parts, list(predicate.part_ids), "Part")
            selected = propagate(kind, predicate, node_ids, xyz, *tables["shell"])
            return np.isin(universe, selected)
        if tag == "parts":
            if parts is None:
                raise ValueError("Part filtering requires confirmed user IDs")
            lb._index(parts, list(predicate.ids), "Part")
            if kind == "part":
                return np.isin(universe, predicate.ids)
            if kind == "node":
                mask = np.zeros(node_ids.size, dtype=bool)
                for _, pids, conn in tables.values():
                    mask |= np.isin(node_ids, conn[np.isin(pids, predicate.ids)])
                return mask
            return np.isin(tables[kind][1], predicate.ids)
        if tag == "boolean":
            mask = evaluate(predicate.operands[0])
            for other in predicate.operands[1:]:
                operand = evaluate(other)
                if predicate.operator == "union":
                    mask |= operand
                else:
                    mask &= ~operand if predicate.operator == "difference" else operand
            return mask
        if kind == "part":
            raise ValueError("Part entities have no unambiguous spatial position")
        if tag not in ("box", "sphere", "plane"):
            raise ValueError(f"{tag} requires an explicit paired keyword model")
        if positions is None:
            positions = _centers(kind, tables[kind][2], node_ids, xyz)
        return _spatial(predicate, positions)

    return np.sort(universe[evaluate(selector.predicate)])
