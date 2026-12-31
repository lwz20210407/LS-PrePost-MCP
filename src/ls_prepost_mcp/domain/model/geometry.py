"""Mesh geometry from keyword decks: node/element arrays, selections and exterior segments.

Pure keyword-level (no LS-PrePost): nodes by box / sphere / plane / part, element faces
that belong to exactly one solid (exterior), oriented outward by geometry (the normal
points away from the owning element's centroid) and filtered by direction or region.
Triangles use the LS-DYNA segment form ``n1 n2 n3 n3``. Used to build node, part and
segment sets for loads and boundaries (tasks.yaml G03, P04).
"""
from __future__ import annotations

from collections.abc import Mapping
from numbers import Real
from typing import TYPE_CHECKING

import numpy as np

from .fields import FieldError, parse_number
from .layouts import RowMap, Unsupported
from .parameters import field_expression, resolve_field

if TYPE_CHECKING:
    from .deck import KeywordDeck

# Faces as positions in the 8-node connectivity. Hexahedra, pentahedra (1 2 3 4 5 5 6 6) and
# pyramids (1 2 3 4 5 5 5 5) use the hexahedron table; collapsed faces are dropped afterwards.
HEX_FACES = ((0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7))
# Tetrahedra (1 2 3 4 4 4 4 4): the hexahedron table would mix the apex into the base.
TET_FACES = ((0, 2, 1, 1), (0, 1, 3, 3), (1, 2, 3, 3), (0, 3, 2, 2))


def _number(text: str, lookup: dict) -> float:
    if field_expression(text) is not None:
        resolved = resolve_field(text, lookup)
        if not isinstance(resolved, (int, float)):
            raise FieldError(f"{text.strip()!r} is not numeric")
        return float(resolved)
    value = parse_number(text)
    return 0.0 if value is None else float(value)


def _fast_columns(block: object, rows: RowMap, names: list[str]) -> np.ndarray | None:
    """Columns as floats parsed by numpy when the block is plain fixed format (no commas, no &).

    Returns None when a cell needs the general parser (Fortran exponents, blanks, parameters).
    """
    if any("," in line or "&" in line for line in block.lines[1:]):
        return None
    spots = [rows.locate(name) for name in names]
    if any(spot is None for spot in spots):
        return None
    indices = [idx for _, idx in rows.lines()]
    columns = []
    for position, offset, width, _ in spots:
        texts = [block.lines[idx[position]][offset:offset + width] for idx in indices]
        try:
            columns.append(np.array(texts, dtype=float))
        except ValueError:
            return None
    return np.stack(columns, axis=1) if columns else np.empty((len(indices), 0))


# Option variants whose N1..N8 mean the same corner nodes as the plain keyword.
SAME_CONNECTIVITY = {"*ELEMENT_SHELL": {"THICKNESS", "BETA", "MCID", "OFFSET", "DOF"},
                     "*ELEMENT_SOLID": {"ORTHO", "DOF"}}


def _where(block: object) -> str:
    return f"{block.name} ({block.file.path.name}:{block.line_number})"


def _skip(block: object, error: Exception, skipped: list[str] | None) -> None:
    """Record an unreadable mesh block in ``skipped``, or raise when the caller gave no list."""
    message = f"{_where(block)}: {error}"
    if skipped is None:
        raise Unsupported(message) from error
    skipped.append(message)


def _node_block(deck: KeywordDeck, block: object) -> tuple[list[int], np.ndarray]:
    layout = deck.layout(block)
    rows, lookup = layout.rows, deck.lookup(block)
    if not isinstance(rows, RowMap):
        raise Unsupported("no row layout")
    fast = _fast_columns(block, rows, ["x", "y", "z"])
    if fast is not None:
        return list(rows), fast
    spots = [rows.locate(axis) for axis in ("x", "y", "z")]
    coords = [[_number(rows.cell(indices, spot), lookup) for spot in spots] for _, indices in rows.lines()]
    return list(rows), np.asarray(coords, dtype=float).reshape(-1, 3)


def nodes(deck: KeywordDeck, skipped: list[str] | None = None) -> tuple[np.ndarray, np.ndarray]:
    """``(ids, xyz)`` of every ``*NODE`` row in reading order (unreadable blocks: see :func:`elements`)."""
    ids: list[int] = []
    coords: list[np.ndarray] = []
    for block in deck.blocks("*NODE"):
        try:
            keys, xyz = _node_block(deck, block)
        except (Unsupported, FieldError) as error:
            _skip(block, error, skipped)
            continue
        ids.extend(keys)
        coords.append(xyz)
    return np.asarray(ids, dtype=np.int64), np.concatenate(coords) if coords else np.empty((0, 3))


def _element_block(deck: KeywordDeck, block: object, keyword: str, columns: list[str]) -> np.ndarray:
    """``[n, 1 + len(columns)]`` integer table: element ID followed by ``columns``."""
    name = block.name
    options = set(name[len(keyword) + 1:].split("_")) if name != keyword else set()
    if not options <= SAME_CONNECTIVITY[keyword]:
        raise Unsupported("connectivity of this variant is not read")
    layout = deck.layout(block)
    rows, lookup = layout.rows, deck.lookup(block)
    keyed = layout.key == "eid"  # duplicate element IDs fall back to row numbers: read the column
    wanted = columns if keyed else ["eid"] + columns
    spots = [rows.locate(c) for c in wanted] if isinstance(rows, RowMap) else []
    if not spots or any(s is None for s in spots):
        raise Unsupported("element rows are not available")
    fast = _fast_columns(block, rows, wanted)
    if fast is not None:
        table = fast.astype(np.int64)
    else:
        table = np.asarray([[int(_number(rows.cell(indices, s), lookup)) for s in spots]
                            for _, indices in rows.lines()], dtype=np.int64).reshape(-1, len(wanted))
    return np.column_stack([np.asarray(list(rows), dtype=np.int64), table]) if keyed else table


def elements(deck: KeywordDeck, keyword: str, width: int,
             skipped: list[str] | None = None) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """``(eids, pids, connectivity[n, width])`` for ``*ELEMENT_SOLID`` (8) or ``*ELEMENT_SHELL`` (4).

    Includes option variants with the same connectivity (``_THICKNESS``, ``_ORTHO``, ...).
    Blocks that cannot be read (other variants, unsupported layouts, malformed rows) raise
    :class:`Unsupported`, or are listed in ``skipped`` when a list is given, so callers never
    miss elements silently.
    """
    columns = ["pid"] + [f"n{i}" for i in range(1, width + 1)]
    tables = []
    for block in deck.iter_blocks():
        if block.name != keyword and not block.name.startswith(keyword + "_"):
            continue
        try:
            tables.append(_element_block(deck, block, keyword, columns))
        except (Unsupported, FieldError) as error:
            _skip(block, error, skipped)
    table = np.concatenate(tables) if tables else np.empty((0, width + 2), dtype=np.int64)
    return table[:, 0], table[:, 1], table[:, 2:]


def _shell_corners(conn: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Copy padded Tri3/Quad4 corners; identify only the existing N4=N3/0 Tri3 forms."""
    triangle = (conn[:, 3] == conn[:, 2]) | (conn[:, 3] == 0)
    corners = conn.copy()
    corners[triangle, 3] = corners[triangle, 2]
    return corners, triangle


def _normalize(faces: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Collapsed quads of degenerate solids: first-appearance order, triangles padded (a b c c)."""
    ordered = np.empty_like(faces)
    keep = np.zeros(len(faces), dtype=bool)
    for row, face in enumerate(faces):
        unique = list(dict.fromkeys(face.tolist()))
        keep[row] = len(unique) >= 3
        ordered[row] = (unique + [unique[-1]] * 4)[:4]
    return ordered[keep], keep


def _faces(conn: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Non-degenerate faces ``[m, 4]`` (triangles as ``a b c c``) and the owning element index."""
    distinct = (np.diff(np.sort(conn, axis=1), axis=1) != 0).sum(axis=1) + 1
    tet = (distinct == 4) & (conn[:, 4:] == conn[:, [3]]).all(axis=1)
    if ((distinct == 4) & ~tet).any() or (distinct < 4).any():
        raise Unsupported("Unrecognized degenerate solid connectivity")
    hexa = distinct == 8
    groups = []
    for mask, table, collapse in ((hexa, HEX_FACES, False), (tet, TET_FACES, False),
                                  (~hexa & ~tet, HEX_FACES, True)):  # pyramids, pentahedra
        index = np.nonzero(mask)[0]
        if not index.size:
            continue
        faces = conn[index][:, np.asarray(table)].reshape(-1, 4)
        owner = np.repeat(index, len(table))
        if collapse:
            faces, keep = _normalize(faces)
            owner = owner[keep]
        groups.append((faces, owner))
    if not groups:
        return np.empty((0, 4), dtype=np.int64), np.empty(0, dtype=np.int64)
    return np.concatenate([g[0] for g in groups]), np.concatenate([g[1] for g in groups])


def _normals(xyz: np.ndarray, faces: np.ndarray, lookup: np.ndarray) -> np.ndarray:
    p = xyz[lookup[faces]]
    normal = np.cross(p[:, 2] - p[:, 0], p[:, 3] - p[:, 1])  # diagonals; equals (b-a)x(c-a) for a b c c
    length = np.linalg.norm(normal, axis=1, keepdims=True)
    return np.divide(normal, length, out=np.zeros_like(normal), where=length > 0)


class _SparseIndex:
    """User-ID lookup with memory proportional to node count, not largest ID."""

    def __init__(self, ids):
        self.rows = np.argsort(ids)
        self.ids = ids[self.rows]
        self.size = int(self.ids[-1]) + 1

    def __getitem__(self, values):
        values = np.asarray(values)
        if values.size and values.dtype.kind not in "iu":
            raise IndexError("Node lookup requires integer user IDs")
        positions = np.searchsorted(self.ids, values)
        bounded = np.minimum(positions, self.ids.size - 1)
        found = (positions < self.ids.size) & (self.ids[bounded] == values)
        return np.where(found, self.rows[bounded], -1).astype(np.int64)


def _index(ids: np.ndarray) -> np.ndarray | _SparseIndex:
    ids = np.asarray(ids)
    if ids.ndim != 1 or (ids.size and (ids.dtype.kind not in "iu" or (ids <= 0).any()
                                      or np.unique(ids).size != ids.size)):
        raise FieldError("Node IDs must be unique positive stored integers")
    span = int(ids.max()) + 1 if ids.size else 1
    if span > max(1_000_000, 4 * ids.size):
        return _SparseIndex(ids)
    lookup = np.full(span, -1, dtype=np.int64)
    lookup[ids] = np.arange(ids.size)
    return lookup


def _segment_unit(direction: list[float], angle: float) -> np.ndarray:
    vector = _vector(direction, "Segment direction")
    if (isinstance(angle, bool) or not isinstance(angle, Real) or not 0 <= angle <= 180):
        raise FieldError("Segment direction angle must be finite and within 0..180 degrees")
    scale = np.max(np.abs(vector))
    if not scale:
        raise FieldError("Segment direction must be nonzero")
    vector = vector / scale
    return vector / np.linalg.norm(vector)


def _flip_faces(faces: np.ndarray, flip: np.ndarray) -> None:
    triangle = faces[:, 2] == faces[:, 3]
    faces[flip & ~triangle] = faces[flip & ~triangle][:, [0, 3, 2, 1]]
    faces[flip & triangle] = faces[flip & triangle][:, [0, 2, 1, 1]]


def orient_segments(deck: KeywordDeck, rows: list[list[int]], direction: list[float], angle: float) -> list[list[int]]:
    """Orient every selected face to a requested side without dropping any faces."""
    unit = _segment_unit(direction, angle)
    if not rows:
        return []
    node_ids, xyz = nodes(deck)
    lookup = _index(node_ids)
    faces = np.asarray(rows, dtype=np.int64)
    if faces.min() <= 0 or faces.max() >= lookup.size or (lookup[faces] < 0).any():
        raise FieldError("Segment direction requires defined nodes")
    signed = _normals(xyz, faces, lookup) @ unit
    tolerance = np.cos(np.radians(angle))
    if not np.isfinite(signed).all() or (signed == 0).any() or (np.abs(signed) + 1e-14 < tolerance).any():
        raise FieldError("Cannot orient all selected segments within the requested direction angle")
    _flip_faces(faces, signed < 0)
    return faces.tolist()


def exterior_segments(deck: KeywordDeck, parts: list[int] | None = None, direction: list[float] | None = None,
                      angle: float = 30.0, box: list[float] | None = None) -> np.ndarray:
    """Outward exterior faces ``[m, 4]`` (node IDs) of solid elements, optionally filtered.

    ``direction``: keep faces whose outward normal is within ``angle`` degrees of it.
    ``box``: keep faces whose centroid lies in ``[xmin, ymin, zmin, xmax, ymax, zmax]``.
    """
    unit = _segment_unit(direction, angle) if direction is not None else None
    node_ids, xyz = nodes(deck)
    _, pids, conn = elements(deck, "*ELEMENT_SOLID", 8)
    if parts is not None:
        conn = conn[np.isin(pids, np.asarray(parts))]
    if not conn.size:
        return np.empty((0, 4), dtype=np.int64)
    lookup = _index(node_ids)
    if conn.min() <= 0 or conn.max() >= lookup.size or (lookup[conn] < 0).any():
        raise FieldError("Solid elements reference nodes that are not defined")
    faces, owner = _faces(conn)
    triangle = faces[:, 2] == faces[:, 3]
    key = faces.copy()
    key[triangle, 3] = faces[triangle, :3].max(axis=1)
    _, inverse, counts = np.unique(np.sort(key, axis=1), axis=0, return_inverse=True, return_counts=True)
    outer = counts[inverse.ravel()] == 1
    faces, owner = faces[outer], owner[outer]
    normal = _normals(xyz, faces, lookup)
    face_mid = np.stack([xyz[lookup[faces[:, i]]] for i in range(4)], axis=1).mean(axis=1)
    centroid = xyz[lookup[conn[owner]]].mean(axis=1)
    flip = np.einsum("ij,ij->i", normal, face_mid - centroid) < 0
    _flip_faces(faces, flip)
    normal[flip] *= -1
    keep = np.ones(len(faces), dtype=bool)
    if unit is not None:
        keep &= normal @ unit >= np.cos(np.radians(angle))
    if box is not None:
        keep &= ((face_mid >= np.asarray(box[:3])) & (face_mid <= np.asarray(box[3:]))).all(axis=1)
    return faces[keep]


def _face_owner(conn: np.ndarray, face: list[int]) -> np.ndarray | None:
    """Require exactly one matching face, including quad edges and triangular padding."""
    corners = set(face)
    if len(corners) != (3 if face[2] == face[3] else 4):
        return None
    # A padded tet apex can appear five times. Counting occurrences does not
    # establish membership, and three corners of a quad do not make a face.
    nearby = conn[(conn == face[0]).any(axis=1)]
    faces, owners = _faces(nearby)
    matches = []
    for row, owner in zip(faces, owners, strict=True):
        if set(row) != corners:
            continue
        if len(corners) == 4 and row[(row.tolist().index(face[0]) + 2) % 4] != face[2]:
            continue
        matches.append(owner)
    return nearby[matches[0]] if len(matches) == 1 else None


def check_segment_normals(deck: KeywordDeck, block: object, direction: list[float] | None = None,
                          angle: float = 30.0, samples: int = 20, seed: int = 0,
                          *, parts: list[int] | None = None, require_outward: bool = True,
                          allow_unowned: bool = False) -> dict:
    """Independent check of a written segment set (tasks.yaml P04): sampled segments, read back.

    Require outward normals relative to the owning solid unless an explicit direction
    replaces the default. Explicit segment lists can include shell or standalone
    faces. Count those separately if solid ownership is optional.
    """
    rows = list(deck.layout(block).rows)
    picks = np.random.default_rng(seed).choice(len(rows), size=min(samples, len(rows)), replace=False)
    node_ids, xyz = nodes(deck)
    lookup = _index(node_ids)
    _, pids, conn = elements(deck, "*ELEMENT_SOLID", 8)
    if parts is not None:
        conn = conn[np.isin(pids, parts)]
    unit = None if direction is None else _segment_unit(direction, angle)
    failures, worst, outward, unowned = [], 0.0, 0, 0
    for row in (rows[int(i)] for i in picks):
        face = [int(deck.get(block, f"n{i}", row=row).value or 0) for i in range(1, 5)]
        owner = _face_owner(conn, face)
        if owner is None and allow_unowned and unit is None:
            unowned += 1
            continue
        if owner is None or owner.min() <= 0 or owner.max() >= lookup.size or (lookup[owner] < 0).any():
            failures.append(row)
            continue
        p = xyz[lookup[np.asarray(face)]]
        normal = np.cross(p[2] - p[0], p[3] - p[1]) if face[2] != face[3] else np.cross(p[1] - p[0], p[2] - p[0])
        length = np.linalg.norm(normal)
        if not np.isfinite(length) or length == 0:
            failures.append(row)
            continue
        normal /= length
        centroid = xyz[lookup[owner]].mean(axis=0)
        good = float(normal @ (p.mean(axis=0) - centroid)) > 0
        outward += good
        if unit is not None:
            between = float(np.degrees(np.arccos(np.clip(normal @ unit, -1.0, 1.0))))
            worst = max(worst, between)
            good = (good or not require_outward) and between <= angle + 1e-9
        if not good:
            failures.append(row)
    return {"sampled": len(picks) - unowned, "of": len(rows), "outward": outward,
            **({"unowned": unowned} if unowned else {}),
            "max_angle_deg": round(worst, 3) if unit is not None else None, "failures": failures}


_NO_PLANE = object()


def _vector(value: object, name: str) -> np.ndarray:
    if not isinstance(value, (list, tuple, np.ndarray)) or np.shape(value) != (3,) or not all(
        isinstance(component, Real) and not isinstance(component, bool) for component in value
    ):
        raise FieldError(f"{name} requires three real components")
    vector = np.asarray(value, dtype=float)
    if not np.isfinite(vector).all():
        raise FieldError(f"{name} requires three finite components")
    return vector


def _on_plane(xyz: np.ndarray, plane: object) -> np.ndarray:
    if not isinstance(plane, Mapping):
        raise FieldError("select.plane requires an object")
    unknown = set(plane) - {"point", "normal", "tolerance"}
    if unknown:
        raise FieldError(f"Unknown select.plane fields: {sorted(unknown)}")
    point = _vector(plane.get("point"), "select.plane.point")
    normal = _vector(plane.get("normal"), "select.plane.normal")
    tolerance = plane.get("tolerance", 1e-6)
    if (isinstance(tolerance, bool) or not isinstance(tolerance, Real)
            or not np.isfinite(float(tolerance)) or tolerance < 0):
        raise FieldError("select.plane.tolerance must be finite and nonnegative")
    scale = np.max(np.abs(normal))
    if not scale:
        raise FieldError("select.plane.normal must be nonzero")
    # Scale before squaring. A normal's magnitude must not change the selection.
    direction = normal / scale
    with np.errstate(over="ignore", invalid="ignore"):
        distances = (xyz - point) @ (direction / np.linalg.norm(direction))
    if not np.isfinite(distances).all():
        raise FieldError("select.plane distances are not finite")
    return np.abs(distances) <= tolerance


def select_nodes(deck: KeywordDeck, *, box: list[float] | None = None, sphere: list[float] | None = None,
                 plane: object = _NO_PLANE, parts: list[int] | None = None) -> np.ndarray:
    """Node IDs satisfying every given criterion (intersection)."""
    ids, xyz = nodes(deck)
    keep = np.ones(ids.size, dtype=bool)
    if box is not None:
        keep &= ((xyz >= np.asarray(box[:3])) & (xyz <= np.asarray(box[3:]))).all(axis=1)
    if sphere is not None:
        keep &= np.linalg.norm(xyz - np.asarray(sphere[:3]), axis=1) <= sphere[3]
    if plane is not _NO_PLANE:
        keep &= _on_plane(xyz, plane)
    if parts is not None:
        used: set[int] = set()
        for keyword, width in (("*ELEMENT_SOLID", 8), ("*ELEMENT_SHELL", 4)):
            _, pids, conn = elements(deck, keyword, width)
            used.update(np.unique(conn[np.isin(pids, np.asarray(parts))]).tolist())
        keep &= np.isin(ids, np.asarray(sorted(used), dtype=np.int64))
    return ids[keep]


def select_elements(deck: KeywordDeck, keyword: str, *, parts: list[int] | None = None,
                    box: list[float] | None = None) -> np.ndarray:
    """Element IDs of ``*ELEMENT_SOLID`` / ``*ELEMENT_SHELL`` by part and/or centroid inside ``box``."""
    width = 8 if keyword == "*ELEMENT_SOLID" else 4
    eids, pids, conn = elements(deck, keyword, width)
    keep = np.ones(eids.size, dtype=bool)
    if parts is not None:
        keep &= np.isin(pids, np.asarray(parts))
    if box is not None and eids.size:
        triangle = None
        if keyword == "*ELEMENT_SHELL":
            conn, triangle = _shell_corners(conn)
        node_ids, xyz = nodes(deck)
        lookup = _index(node_ids)
        centroid = xyz[lookup[conn]].mean(axis=1)
        if triangle is not None:
            centroid[triangle] = xyz[lookup[conn[triangle, :3]]].mean(axis=1)
        keep &= ((centroid >= np.asarray(box[:3])) & (centroid <= np.asarray(box[3:]))).all(axis=1)
    return eids[keep]
