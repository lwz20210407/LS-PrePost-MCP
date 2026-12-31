"""``core.contracts.Selector`` resolved to IDs of a keyword deck (I02 Selector adapter for M3).

A keyword deck has reference coordinates only, so ``configuration="deformed"``, a state and a
validity other than ``all`` are refused (they belong to results). Entity types: ``node``,
``shell``, ``solid`` and ``part``; the others are result-side domains and are refused.

Predicates:

* ``all`` / ``none``; ``ids`` (every ID must exist); ``parts`` (including N1/N2 of plain beams and discrete elements);
* ``sets``: node definitions use the node-set resolver. Plain list sets select shells, solids,
  Parts or their nodes. Segment sets supply corners and plain beam sets supply N1/N2 endpoints.
  Unsupported definitions with the requested SID cannot be substituted by a list;
* ``box`` / ``sphere``: nodes by position, elements by centroid;
* ``plane``: signed distance to the plane through ``origin`` along ``normal``; ``on`` keeps
  |d| <= tolerance, ``positive`` d > tolerance, ``negative`` d < -tolerance;
* ``surface``: nodes of the exterior faces of solid elements of ``part_ids``; no seed is inferred;
* ``feature_angle``: shells reached across shared edges from ``seed_shell_ids`` within
  ``part_ids``, or the corner nodes of these shells;
* ``boolean``: union / intersection / difference of resolved operands.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING

import numpy as np

from ...core import contracts as c
from . import lists
from ._identity import exact_integer
from .endpoint_ownership import part_endpoints
from .fields import FieldError
from .geometry import _index, _shell_corners, elements, exterior_segments, nodes

if TYPE_CHECKING:
    from .deck import KeywordDeck

ELEMENTS = {"shell": ("*ELEMENT_SHELL", 4), "solid": ("*ELEMENT_SOLID", 8)}
SET_PREFIX = {"node": "*SET_NODE", "shell": "*SET_SHELL", "solid": "*SET_SOLID", "part": "*SET_PART",
              "beam": "*SET_BEAM", "segment": "*SET_SEGMENT"}


def selector(value: c.Selector | dict) -> c.Selector:
    """Validate a Selector given as the contract object or its JSON form."""
    raw = value.model_dump(mode="python") if isinstance(value, c.Selector) else value
    if not isinstance(raw, Mapping):
        return c.Selector.model_validate(raw, strict=False)
    normalized = dict(raw)
    if raw.get("state") is not None:
        normalized["state"] = exact_integer(raw["state"], "Selector state")
    predicate = raw.get("predicate")
    if isinstance(predicate, c.Contract):
        predicate = predicate.model_dump(mode="python")
    if isinstance(predicate, Mapping):
        copied, pending = {}, []

        def copy_predicate(item):
            if isinstance(item, c.Contract):
                item = item.model_dump(mode="python")
            if not isinstance(item, Mapping):
                return item
            key = id(item)
            if key not in copied:
                copied[key] = dict(item)
                pending.append((item, copied[key]))
            return copied[key]

        normalized["predicate"] = copy_predicate(predicate)
        while pending:
            original, output = pending.pop()
            kind = original.get("kind")
            field = "part_ids" if kind == "surface" else "ids" if kind in {"ids", "parts", "sets"} else None
            values = original.get(field) if field else None
            if field and values is not None and not isinstance(values, (str, bytes, Mapping)):
                try:
                    output[field] = tuple(exact_integer(item, f"Selector {field}") for item in values)
                except TypeError:
                    output[field] = values  # Let the existing contract report a malformed container.
            operands = original.get("operands")
            if kind == "boolean" and operands is not None and not isinstance(operands, (str, bytes, Mapping)):
                try:
                    output["operands"] = tuple(copy_predicate(item) for item in operands)
                except TypeError:
                    output["operands"] = operands
    return c.Selector.model_validate(normalized, strict=False)


def resolve(deck: KeywordDeck, value: c.Selector | dict) -> np.ndarray:
    """Sorted unique IDs selected by ``value``."""
    chosen = selector(value)
    if chosen.configuration != "reference" or chosen.validity != "all":
        raise FieldError("A keyword deck has reference coordinates only; deformed states and element validity "
                         "are result selections")
    if chosen.entity_type not in ("node", "shell", "solid", "part"):
        raise FieldError(f"Selector entity type {chosen.entity_type!r} is not a keyword-deck entity "
                         "(use node, shell, solid or part)")
    return np.unique(_predicate(deck, chosen.entity_type, chosen.predicate)).astype(np.int64)


def _universe(deck: KeywordDeck, entity: str) -> tuple[np.ndarray, np.ndarray | None, np.ndarray | None]:
    """(IDs, positions, part IDs) of every entity of the type; positions are element centroids."""
    if entity == "node":
        ids, xyz = nodes(deck)
        return ids, xyz, None
    if entity == "part":
        return np.asarray(sorted(deck.references(False).defined.get("part", set())), dtype=np.int64), None, None
    keyword, width = ELEMENTS[entity]
    eids, pids, conn = elements(deck, keyword, width)
    triangle = None
    if entity == "shell" and conn.size:
        conn, triangle = _shell_corners(conn)
    node_ids, xyz = nodes(deck)
    lookup = _index(node_ids)
    if conn.size and (conn.max() >= lookup.size or (lookup[conn] < 0).any()):
        raise FieldError(f"{keyword} rows reference undefined nodes")
    centroid = xyz[lookup[conn]].mean(axis=1) if conn.size else np.empty((0, 3))
    if triangle is not None:
        centroid[triangle] = xyz[lookup[conn[triangle, :3]]].mean(axis=1)
    return eids, centroid, pids


def _set_members(deck: KeywordDeck, set_type: str, sids: tuple[int, ...]) -> dict[int, list]:
    if set_type == "node":
        from .node_sets import resolve_many

        return resolve_many(deck, sids)
    prefix = SET_PREFIX[set_type]
    requested = set(sids)
    found: dict[int, list] = {}
    for block in deck.iter_blocks():
        name = block.name
        if not (name == prefix or name.startswith(prefix + "_")):
            continue
        # Prove disjoint identity before ignoring an unsupported definition.
        # In particular HAT has a generated list alongside independently created lists.
        sid = exact_integer(deck.get(block, "sid").value, f"{name} SID")
        if sid not in requested:
            continue
        if sid in found:
            raise FieldError(f"Multiple {prefix} definitions make SID {sid} ambiguous")
        base, _ = lists.base_name(name)
        if lists.collected(name) or base not in (prefix, prefix + "_LIST"):
            raise FieldError(f"{name} sets are not resolved by the Selector adapter; use list sets")
        if set_type == "segment":
            rows = deck.layout(block).rows
            found[sid] = [exact_integer(v.value, "Segment node") for key in rows
                          for v in (deck.get(block, n, row=key) for n in ("n1", "n2", "n3", "n4")) if v.value]
        else:
            found[sid] = [int(m) for m in deck.members(block)]
    missing = sorted(set(sids) - set(found))
    if missing:
        raise FieldError(f"{prefix} sets not defined: {missing[:10]}")
    return found


def _nodes_of_elements(deck: KeywordDeck, entity: str, eids: np.ndarray) -> np.ndarray:
    keyword, width = ELEMENTS[entity]
    all_eids, _, conn = elements(deck, keyword, width)
    _predicate_ids(all_eids, eids, entity)
    used = conn[np.isin(all_eids, eids)]
    return np.unique(used[used > 0])


def _beam_endpoints(deck: KeywordDeck, eids: np.ndarray) -> np.ndarray:
    """A beam's optional orientation node must never be transformed with its endpoints."""
    requested = set(eids.tolist())
    found = {}
    for block in deck.blocks("*ELEMENT_BEAM*"):
        if block.name != "*ELEMENT_BEAM" or deck.layout(block).key != "eid":
            raise FieldError("Beam sets require plain *ELEMENT_BEAM rows with unique IDs")
        for eid in deck.layout(block).rows:
            if eid not in requested:
                continue
            if eid in found:
                raise FieldError(f"Duplicate beam ID {eid}")
            found[eid] = [exact_integer(deck.get(block, key, row=eid).value, "Beam endpoint")
                          for key in ("n1", "n2")]
    missing = sorted(requested - found.keys())
    if missing:
        raise FieldError(f"Beam IDs are not defined: {missing[:10]}")
    return np.asarray(list(found.values()), dtype=np.int64).ravel()


def _checked_parts(deck: KeywordDeck, parts: np.ndarray) -> np.ndarray:
    refs = deck.references(False)
    requested = set(parts.tolist())
    missing = sorted(requested.difference(refs.defined.get("part", ())))
    if missing:
        raise FieldError(f"Part IDs not defined in the keyword model: {missing[:10]}")
    # The allocation check also flags a nodal rigid body with the same PID.
    # Only actual Part definitions (including CESE and Part variants) can own
    # mesh elements. A body alone cannot satisfy the missing-ID check above.
    definitions = refs.definition_sites.get("part", {})
    if any(len(definitions.get(pid, ())) != 1 for pid in requested):
        raise FieldError("Duplicate Part IDs make the selection ambiguous")
    return parts


def _nodes_of_parts(deck: KeywordDeck, parts: np.ndarray, node_ids: np.ndarray) -> np.ndarray:
    used = [np.empty(0, dtype=np.int64)]
    for entity in ELEMENTS:
        keyword, width = ELEMENTS[entity]
        _, pids, conn = elements(deck, keyword, width)
        chosen = conn[np.isin(pids, parts)]
        used.append(chosen[chosen > 0])
    used.extend(part_endpoints(deck, parts, node_ids))
    return _predicate_ids(node_ids, np.unique(np.concatenate(used)), "node")


def _predicate(deck: KeywordDeck, entity: str, predicate: object) -> np.ndarray:
    kind = predicate.kind
    if kind == "boolean":
        parts = [_predicate(deck, entity, operand) for operand in predicate.operands]
        if predicate.operator == "union":
            return np.unique(np.concatenate(parts))
        if predicate.operator == "intersection":
            result = parts[0]
            for other in parts[1:]:
                result = np.intersect1d(result, other)
            return result
        return np.setdiff1d(parts[0], parts[1])
    if kind == "sets" and predicate.set_type == "node":
        if entity != "node":
            raise FieldError(f"A node set does not select {entity} entities")
        return np.asarray([member for group in _set_members(deck, "node", predicate.ids).values()
                           for member in group], dtype=np.int64)
    if kind == "feature_angle":
        from .shell_propagation import select_keyword

        return select_keyword(deck, entity, predicate)
    ids, positions, pids = _universe(deck, entity)
    if kind == "all":
        return ids
    if kind == "none":
        return np.empty(0, dtype=np.int64)
    if kind == "ids":
        wanted = np.asarray(predicate.ids, dtype=np.int64)
        missing = np.setdiff1d(wanted, ids)
        if missing.size:
            raise FieldError(f"{missing.size} {entity} IDs are not defined, e.g. {missing[:10].tolist()}")
        return wanted
    if kind == "parts":
        parts = _checked_parts(deck, np.asarray(predicate.ids, dtype=np.int64))
        if entity == "node":
            return _nodes_of_parts(deck, parts, ids)
        if entity == "part":
            return _predicate_ids(ids, parts, "part")
        return ids[np.isin(pids, parts)]
    if kind == "sets":
        members = np.asarray([m for group in _set_members(deck, predicate.set_type, predicate.ids).values()
                              for m in group], dtype=np.int64)
        if predicate.set_type == "part":
            _checked_parts(deck, members)
        if predicate.set_type == entity or (predicate.set_type == "segment" and entity == "node"):
            return _predicate_ids(ids, members, entity)
        if entity == "node" and predicate.set_type == "beam":
            return _predicate_ids(ids, _beam_endpoints(deck, members), "node")
        if entity == "node" and predicate.set_type in ELEMENTS:
            return _predicate_ids(ids, _nodes_of_elements(deck, predicate.set_type, members), "node")
        if entity == "node" and predicate.set_type == "part":
            return _nodes_of_parts(deck, members, ids)
        if entity in ELEMENTS and predicate.set_type == "part":
            return ids[np.isin(pids, members)]
        raise FieldError(f"A {predicate.set_type} set does not select {entity} entities")
    if kind == "surface":
        if predicate.feature_angle_degrees is not None:
            raise FieldError("Surface selection by feature angle is not supported for keyword decks")
        if entity != "node":
            raise FieldError("Surface selection resolves to nodes (entity_type node)")
        parts = _checked_parts(deck, np.asarray(predicate.part_ids, dtype=np.int64))
        faces = exterior_segments(deck, parts=parts.tolist())
        return np.unique(faces[faces > 0])
    if positions is None:
        raise FieldError(f"A {kind} predicate needs positions; {entity} entities have none")
    if kind == "box":
        low, high = np.asarray(predicate.minimum), np.asarray(predicate.maximum)
        return ids[((positions >= low) & (positions <= high)).all(axis=1)]
    if kind == "sphere":
        # Squaring a finite displacement can overflow or underflow at valid model scales.
        with np.errstate(over="ignore", under="ignore"):
            distance = np.hypot.reduce(positions - predicate.center, axis=1)
        return ids[distance <= predicate.radius]
    if kind == "plane":
        normal = np.asarray(predicate.normal, dtype=float)
        with np.errstate(over="ignore", under="ignore", invalid="ignore"):
            normal /= np.max(np.abs(normal))
            distance = (positions - predicate.origin) @ (normal / np.linalg.norm(normal))
        if not np.isfinite(distance).all():
            raise FieldError("Invalid signed distance from selection plane")
        keep = {"on": np.abs(distance) <= predicate.tolerance, "positive": distance > predicate.tolerance,
                "negative": distance < -predicate.tolerance}[predicate.side]
        return ids[keep]
    raise FieldError(f"Unsupported selection predicate {kind!r}")


def _predicate_ids(ids: np.ndarray, wanted: np.ndarray, kind: str) -> np.ndarray:
    missing = np.setdiff1d(wanted, ids)
    if missing.size:
        raise FieldError(f"{missing.size} {kind} IDs are not defined, e.g. {missing[:10].tolist()}")
    return wanted


__all__ = ["resolve", "selector"]
