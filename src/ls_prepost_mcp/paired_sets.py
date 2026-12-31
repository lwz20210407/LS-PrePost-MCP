"""Resolve explicit keyword sets after verifying the complete stored d3plot reference mesh."""

from __future__ import annotations

import hashlib

import numpy as np

from .core.contracts import IdSelection, NoSelection, PartSelection
from .domain.model import geometry
from .domain.model._identity import exact_integer
from .domain.model.selectors import ELEMENTS, _set_members
from .domain.results import lasso_backend as lb


def _match_ids(stored, requested, family):
    # A one-way lookup alone would permit a duplicated ID to hide an omitted entity.
    lb._index(requested, [], "keyword " + family)
    if requested.size != stored.size:
        raise ValueError(f"Paired {family} count differs")
    return lb._index(stored, requested.tolist(), family).astype(np.intp)


def _identities(deck, block, names):
    """Require exact integer fields before converting to arrays. Never accept fallback row numbers."""
    layout = deck.layout(block)
    if layout.key != names[0]:
        raise ValueError(f"Paired {block.name} requires unique {names[0]} IDs")
    raw = geometry._fast_columns(block, layout.rows, names)
    if raw is None:
        def field(row, name):
            value = deck.get(block, name, row=row).value
            if value is None and (block.name, name) in (("*ELEMENT_SHELL", "n4"), ("*ELEMENT_BEAM", "n3")):
                return 0
            return exact_integer(value, name)

        raw = np.asarray([[field(row, name) for name in names] for row in layout.rows], dtype=np.int64)
    if (not raw.size or not np.isfinite(raw).all() or np.any(raw < 0)
            or np.any(raw > 2_000_000_000) or not np.array_equal(raw, raw.astype(np.int64))
            or not np.array_equal(raw[:, 0], list(layout.rows))):
        raise ValueError(f"Invalid {block.name} identity fields")
    return raw.astype(np.int64, copy=False)


def _elements(deck, name, width):
    fields = ["eid", "pid", *(f"n{i}" for i in range(1, width + 1))]
    rows = [_identities(deck, block, fields) for block in deck.blocks(name)]
    return np.concatenate(rows) if rows else np.empty((0, width + 2), dtype=np.int64)


def _check_beams(deck, arrays, nodes, tables):
    expected = _elements(deck, "*ELEMENT_BEAM", 3)
    if not expected.size and "beam" not in tables:
        return 0
    if not expected.size or "beam" not in tables:
        raise ValueError("Paired beam count differs")
    ids, owners, endpoints = tables["beam"]
    order = _match_ids(ids, expected[:, 0], "beam")
    indexes = np.asarray(arrays["element_beam_node_indexes"])[order, 2]
    if np.any(indexes < 0) or np.any(indexes >= nodes.size):
        raise ValueError("Cannot identify the stored beam orientation nodes")
    orientation = nodes[indexes]
    # When the optional N3 is zero d3plot may repeat N2. The other SDK slots are not nodes.
    orientation[(expected[:, 4] == 0) & (orientation == expected[:, 3])] = 0
    actual = np.column_stack((owners[order], endpoints[order], orientation))
    if not np.array_equal(actual, expected[:, 1:]):
        raise ValueError("Paired beam connectivity, orientation or ownership differs")
    return len(expected)


def _apply_move(deck, tables, nodes, xyz, beams):
    cards = deck.blocks("*PART_MOVE")
    if not cards:
        return None
    if len(cards) != 1 or beams:
        raise ValueError("Only one isolated global *PART_MOVE without beams is supported")
    block, = cards
    pid, *delta, cid, ifset = (deck.get(block, name).value for name in
                               ("pid", "xmov", "ymov", "zmov", "cid", "ifset"))
    if cid != 0 or ifset != 0 or len(block.data()) != 1:
        raise ValueError("Only one global *PART_MOVE is supported")
    own, others = set(), set()
    for _, owners, conn in tables.values():
        own.update(conn[owners == pid].ravel().tolist())
        others.update(conn[owners != pid].ravel().tolist())
    if not own or not own.isdisjoint(others):
        raise ValueError("Moved Part must have exclusive nodes")
    xyz[lb._index(nodes, list(own), "node")] += np.asarray(delta, dtype=xyz.dtype)
    return dict(part_id=pid, translation=delta, node_count=len(own))


def _match_reference_mesh(deck, arrays, nodes, parts, tables):
    if deck.warnings or any(r.block.name != "*INCLUDE" or r.child is None or r.repeated for r in deck.includes):
        raise ValueError("Pairing requires a resolved keyword deck with plain, unique Includes")
    supported = {"*ELEMENT_BEAM", "*ELEMENT_SHELL", "*ELEMENT_SOLID", "*ELEMENT_MASS_PART"}
    if ("tshell" in tables or any(b.name not in supported for b in deck.blocks("*ELEMENT*"))
            or any(b.name != "*NODE" for b in deck.blocks("*NODE*"))):
        raise ValueError("Pairing supports plain nodes, shells, solids and beams only")
    if parts is None:
        raise ValueError("Pairing requires stored Part user IDs")
    declared = []
    for block in deck.blocks("*PART*"):
        if block.name == "*PART_MOVE":
            continue
        if block.name not in ("*PART", "*PART_CONTACT"):
            raise ValueError("Unsupported paired Part definition")
        if block.name == "*PART":
            declared.extend(_identities(deck, block, ["pid"])[:, 0])
        else:
            declared.append(exact_integer(deck.get(block, "pid").value, "Part ID"))
    _match_ids(parts, np.asarray(declared, dtype=np.int64), "Part")
    for block in deck.blocks("*NODE"):
        _identities(deck, block, ["nid"])
    keyword_nodes, expected = geometry.nodes(deck)
    order = _match_ids(nodes, keyword_nodes, "node")
    reference = np.asarray(arrays["node_coordinates"])
    if (not nodes.size or reference.shape != (nodes.size, 3) or reference.dtype.kind != "f"
            or not np.isfinite(reference).all()):
        raise ValueError("Invalid d3plot reference coordinates")
    for family, (name, width) in ELEMENTS.items():
        ids, owners, corners = tables[family]
        rows = _elements(deck, name, width)
        where = _match_ids(ids, rows[:, 0], family)
        pids, conn = rows[:, 1], rows[:, 2:]
        if family == "shell":
            conn, _ = geometry._shell_corners(conn)
        if not np.array_equal(owners[where], pids) or not np.array_equal(corners[where], conn):
            raise ValueError(f"Paired {family} connectivity or ownership differs")
    beams = _check_beams(deck, arrays, nodes, tables)
    expected = expected.astype(reference.dtype)
    move = _apply_move(deck, tables, keyword_nodes, expected, beams)
    if not np.array_equal(reference[order], expected):
        raise ValueError("Paired reference coordinates differ at stored precision")
    return dict(nodes=nodes.size, parts=parts.size, shells=tables["shell"][0].size,
                solids=tables["solid"][0].size, beams=beams, part_move=move,
                coordinate_dtype=str(reference.dtype))


def has_sets(predicate):
    return predicate.kind == "sets" or (
        predicate.kind == "boolean" and any(has_sets(operand) for operand in predicate.operands)
    )


def bind_sets(selector, deck, arrays, nodes, parts, tables):
    """Substitute sets only. Spatial and validity predicates keep their binary state semantics."""
    mesh = _match_reference_mesh(deck, arrays, nodes, parts, tables)
    resolutions = []
    target = selector.entity_type

    def substitute(predicate):
        if predicate.kind == "boolean":
            operands = tuple(substitute(item) for item in predicate.operands)
            return predicate.model_copy(update={"operands": operands})
        if predicate.kind != "sets":
            return predicate
        family = predicate.set_type
        groups = _set_members(deck, family, predicate.ids)
        members = sorted({uid for group in groups.values() for uid in group})
        if family == "part":
            lb._index(parts, members, "Part")
            replacement = PartSelection
        else:
            replacement = IdSelection
            if family in ("node", "segment") and target == "node":
                lb._index(nodes, members, "node")
            elif family in tables and target in ("node", family):
                ids, _, connectivity = tables[family]
                rows = lb._index(ids, members, family).astype(np.intp)
                if target == "node":
                    members = np.unique(connectivity[rows]).tolist()
            else:
                raise ValueError(f"A {family} set does not select {target} entities on this mesh")
        resolutions.append(dict(set_type=family, ids=list(predicate.ids), member_type=(
            "part" if family == "part" else target), count=len(members),
            ids_sha256=hashlib.sha256(np.asarray(members, dtype="<i8").tobytes()).hexdigest()))
        return replacement(ids=tuple(members)) if members else NoSelection()

    chosen = selector.model_copy(update={"predicate": substitute(selector.predicate)})
    return chosen, dict(mesh=mesh, resolved_sets=resolutions, digest_format="sorted int64 little-endian")
