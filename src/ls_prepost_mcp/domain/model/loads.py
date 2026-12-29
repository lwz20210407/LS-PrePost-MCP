"""Boundary conditions, loads and initial conditions at keyword level (tasks.yaml P05).

Every function writes one keyword through :func:`cards.insert_card` (PyDYNA text, every given
field read back) and creates the node set, segment set or curve it needs. Values are written
as given in the unit system the caller declares; nothing is converted and no physical value
is invented. Targets:

* nodes: ``{"node_set": sid}``, ``{"nodes": [...]}`` or ``{"select": {box|sphere|plane|parts}}``
* segments: ``{"segment_set": sid}``, ``{"segments": [[n1, n2, n3, n4], ...]}`` or
  ``{"exterior": {parts, direction, angle, box}}`` (outward faces of solid parts)
* curves: ``{"lcid": id}`` (must exist) or ``{"points": [[x, y], ...], "title"?: str}``
"""
from __future__ import annotations

from collections.abc import Mapping
from functools import wraps
from math import isfinite
from typing import TYPE_CHECKING

import numpy as np

from . import geometry, selectors, sets
from ._identity import exact_integer, identity_sequence, part_filter
from .cards import insert_card
from .fields import FieldError, single_line
from .text import is_keyword

if TYPE_CHECKING:
    from .deck import KeywordDeck

DOFS = {"x": 1, "y": 2, "z": 3, "rx": 5, "ry": 6, "rz": 7}
MOTION = {"velocity": 0, "acceleration": 1, "displacement": 2}


def _code(value, choices: dict, label: str) -> int:
    if not isinstance(value, str) or value.lower() not in choices:
        raise FieldError(f"{label} must be one of {sorted(choices)}")
    return choices[value.lower()]


def _number(value, label: str) -> float:
    try:
        if isinstance(value, (bool, np.bool_, np.ndarray)):
            raise ValueError
        result = float(value)
        if isfinite(result):
            return result
    except (TypeError, ValueError, OverflowError):
        pass
    raise FieldError(f"{label} must be a finite real number")


def _components(value, label: str, size: int) -> list[float]:
    if (not isinstance(value, (list, tuple, np.ndarray))
            or (isinstance(value, np.ndarray) and value.ndim != 1) or len(value) != size):
        raise FieldError(f"{label} requires exactly {size} components")
    return [_number(x, label) for x in value]


def _curve_points(value) -> list[tuple[float, float]]:
    if not isinstance(value, (list, tuple, np.ndarray)) or (isinstance(value, np.ndarray) and value.ndim != 2):
        raise FieldError("A curve needs a sequence of point pairs")
    points = []
    for pair in value:
        a, o = _components(pair, "Curve point", 2)
        if points and a <= points[-1][0]:
            raise FieldError("Load curve abscissae must be strictly increasing")
        points.append((a, o))
    if len(points) < 2:
        raise FieldError("A curve needs at least two points")
    return points


def audit_curve_points(deck: KeywordDeck, report) -> None:
    """Check curves during check_model without rereading every curve for each ID lookup."""
    from .lists import is_curve
    from .references import Site

    for block in deck.iter_blocks():
        if not is_curve(block.name):
            continue
        try:
            _curve_points(deck.points(block))
        except (FieldError, ValueError, OverflowError) as error:
            site = Site(block.name, str(block.file.path), block.line_number, "points")
            report.load_issue(site, "", str(error))


def _append_boundary(function):
    """Undo P05's appended dependencies on rejection; never clone mesh arrays."""
    @wraps(function)
    def apply(deck, *args, **kwargs):
        main = deck.main
        blocks = list(main.blocks)
        tails = [(block, block.lines[-1]) for block in blocks if block.lines]
        modified, changes = main.modified, len(deck.changes)
        files, warnings = dict(deck.files), list(deck.warnings)
        try:
            return function(deck, *args, **kwargs)
        except Exception:
            # P05 only inserts main-file blocks and edits those new blocks.
            # Core insert may also supply a missing newline on an old tail.
            main.blocks[:] = blocks
            for block, tail in tails:
                block.lines[-1] = tail
            main.modified = modified
            del deck.changes[changes:]
            deck.files.clear()
            deck.files.update(files)
            main.invalidate_line_numbers()
            # No P05 block is structural. Do not rebuild/re-read a loaded
            # Include tree: its resources may have changed outside this AST.
            deck._layouts.clear()
            deck.warnings[:] = warnings
            raise
    return apply


def _boundary_title(title, label):
    if title:
        single_line(title, label)
        if is_keyword(title):
            raise FieldError(f"{label} may not introduce a keyword line")
    return title


def _one_target(target: dict, *choices: str) -> None:
    """Never treat a misspelled or conflicting target as an unrestricted selection."""
    if isinstance(target, Mapping):
        keys = set(target) - {"title"}
        if len(keys) == 1 and keys.issubset(choices):
            return
    raise FieldError(f"Give exactly one of {', '.join(choices)} and an optional title")


def _node_target(deck: KeywordDeck, target: dict) -> dict:
    """Resolve and validate with existing readers before allocating dependencies."""
    from .node_sets import NodeSets, integer

    _one_target(target, "node_set", "nodes", "select", "selector")
    if "node_set" in target:
        sid = integer(target["node_set"], "Node set SID", positive=True)
        if sid not in deck.references(False).defined.get("node_set", set()):
            raise FieldError(f"Node set {sid} is not defined")
        if not NodeSets(deck).resolve(sid):
            raise FieldError("The target node set selects no nodes")
        return {"node_set": sid}
    if "selector" in target:
        chosen = selectors.selector(target["selector"])
        if chosen.entity_type != "node":
            raise FieldError("A load or boundary target Selector must select nodes")
        ids = selectors.resolve(deck, chosen).tolist()
    elif "nodes" in target:
        ids = identity_sequence(target["nodes"], "Target node ID")
    else:
        select = part_filter(target["select"], "Selected")
        if set(select) - {"parts", "box", "sphere", "plane"}:
            raise FieldError("Unknown node selection field")
        ids = geometry.select_nodes(deck, **select).tolist()
    if any(n <= 0 for n in ids):
        raise FieldError("Target node ID must be positive")
    if not ids:
        raise FieldError("The target selects no nodes")
    if np.any(~np.isin(ids, NodeSets(deck).ids)):
        raise FieldError("The target refers to undefined nodes")
    return {"nodes": ids, "title": _boundary_title(target.get("title"), "Node-set title")}


def _node_set(deck: KeywordDeck, target: dict) -> int:
    target = _node_target(deck, target)
    if "node_set" in target:
        return target["node_set"]
    return sets.create_set(deck, "node", target["nodes"], title=target.get("title"))[0]


def _segment_target(deck: KeywordDeck, target: dict) -> dict:
    sets.require_assembly_ids(deck)
    _one_target(target, "segment_set", "segments", "exterior")
    if "segment_set" in target:
        sid = exact_integer(target["segment_set"], "Segment set SID")
        if sid not in deck.references(False).defined.get("segment_set", set()):
            raise FieldError(f"Segment set {sid} is not defined")
        for block in deck.iter_blocks():
            if block.name not in {"*SET_SEGMENT", "*SET_SEGMENT_TITLE"} or deck.get(block, "sid").value != sid:
                continue
            row_ids = deck.layout(block).rows
            if not row_ids:
                raise FieldError(f"Segment set {sid} is empty")
            for row in row_ids:
                sets.segment_rows([[deck.get(block, f"n{i}", row=row).value for i in range(1, 5)]])
        return {"segment_set": sid}
    if "segments" in target:
        rows = sets.segment_rows(target["segments"])
    else:
        exterior = part_filter(target["exterior"], "Exterior")
        if set(exterior) - {"parts", "direction", "angle", "box"}:
            raise FieldError("Unknown exterior selection field")
        if "angle" in exterior and exterior.get("direction") is None:
            raise FieldError("Exterior angle requires a direction")
        rows = geometry.exterior_segments(deck, **exterior).tolist()
    if not rows:
        raise FieldError("The segment target selects no segments")
    return {"segments": rows, "title": _boundary_title(target.get("title"), "Segment-set title")}


def _segment_set(deck: KeywordDeck, target: dict) -> int:
    target = _segment_target(deck, target)
    if "segment_set" in target:
        return target["segment_set"]
    return sets.create_set(deck, "segment", target["segments"], title=target.get("title"))[0]


@_append_boundary
def ensure_curve(deck: KeywordDeck, spec: dict) -> int:
    """Existing curve ID, or a new *DEFINE_CURVE from ``points`` (next free ID)."""
    _one_target(spec, "lcid", "points")
    sets.require_assembly_ids(deck)
    references = deck.references(False)
    if "curve" in references.unverified_kinds:
        raise FieldError("Cannot verify curve IDs because a curve definition could not be read")
    defined = references.defined.get("curve", set())
    if "lcid" in spec:
        lcid = exact_integer(spec["lcid"], "Curve LCID")
        if lcid not in defined:
            raise FieldError(f"Curve {lcid} is not defined")
        candidates = [block for block in deck.iter_blocks()
                      if block.name in {"*DEFINE_CURVE", "*DEFINE_CURVE_TITLE"}
                      and deck.get(block, "lcid").value == lcid]
        if len(references.definition_sites["curve"][lcid]) != 1:
            raise FieldError(f"Curve {lcid} has multiple definitions")
        if candidates:  # *DEFINE_FUNCTION and *DEFINE_TABLE also occupy the LCID namespace.
            _curve_points(deck.points(candidates[0]))
        return lcid
    points = _curve_points(spec["points"])
    lcid = max(defined, default=0) + 1
    if lcid >= 10**10:
        raise FieldError("New curve LCID exceeds the ten-digit ID limit")
    title = _boundary_title(spec.get("title"), "Curve title")
    head = ["*DEFINE_CURVE_TITLE", single_line(title, "Curve title")] if title else ["*DEFINE_CURVE"]
    width = 20 if deck.format == "long" else 10
    blocks = deck.insert("\n".join(head + [f"{lcid:>{width}}", "0.0 0.0"]) + "\n")
    deck.set_points(blocks[0], points)
    if deck.get(blocks[0], "lcid").value != lcid:
        raise FieldError("New curve LCID failed verification")
    _curve_points(deck.points(blocks[0]))
    return lcid


def _card(deck: KeywordDeck, keyword: str, fields: dict, **ids: int) -> dict:
    block = insert_card(deck, keyword, fields)[0]
    return {"keyword": keyword, "file": str(block.file.path), "line": block.line_number, **ids}


@_append_boundary
def add_spc(deck: KeywordDeck, target: dict, dofs: list[str] | str, cid: int = 0) -> dict:
    """*BOUNDARY_SPC_SET; ``dofs`` from x, y, z, rx, ry, rz or ``"all"``."""
    if not isinstance(dofs, (list, tuple, str)) or not all(isinstance(d, str) for d in dofs):
        raise FieldError("SPC dofs must be degree-of-freedom names or 'all'")
    if isinstance(dofs, str):
        wanted = set(DOFS) if dofs.lower() == "all" else {dofs.lower()}
    else:
        wanted = {d.lower() for d in dofs}
    if not wanted or wanted - set(DOFS):
        raise FieldError(f"dofs must come from {sorted(DOFS)} or be 'all'")
    cid = exact_integer(cid, "SPC coordinate-system CID")
    if cid < 0:
        raise FieldError("SPC CID must be zero (global) or a positive coordinate-system ID")
    if cid and cid not in deck.references(False).defined.get("coordinate", ()):
        raise FieldError(f"Coordinate system CID {cid} is not defined")
    nsid = _node_set(deck, target)
    fields = {"nsid": nsid, "cid": cid, **{f"dof{d}": int(d in wanted) for d in DOFS}}
    return _card(deck, "*BOUNDARY_SPC_SET", fields, nsid=nsid)


@_append_boundary
def add_prescribed_motion(deck: KeywordDeck, target: dict, dof: str, motion: str, curve: dict,
                          sf: float = 1.0) -> dict:
    """*BOUNDARY_PRESCRIBED_MOTION_SET, or _RIGID when ``target`` is ``{"rigid_part": pid}``."""
    fields = {"dof": _code(dof, DOFS, "dof"), "vad": _code(motion, MOTION, "motion"), "sf": _number(sf, "sf")}
    if not isinstance(target, Mapping):
        raise FieldError("Motion target must be a mapping")
    if "rigid_part" in target:
        from .joint_checks import rigid_bodies

        sets.require_assembly_ids(deck)
        _one_target(target, "rigid_part")
        pid = exact_integer(target["rigid_part"], "Rigid Part ID")
        if pid not in deck.references(False).defined.get("part", set()):
            raise FieldError(f"Part {pid} is not defined")
        if pid not in rigid_bodies(deck, read_only=True).rigid_parts:
            raise FieldError(f"Part {pid} must have a verified rigid material")
    else:
        target = _node_target(deck, target)
    lcid = ensure_curve(deck, curve)
    fields["lcid"] = lcid
    if "rigid_part" in target:
        return _card(deck, "*BOUNDARY_PRESCRIBED_MOTION_RIGID", {"pid": pid, **fields}, pid=pid, lcid=lcid)
    nsid = _node_set(deck, target)
    return _card(deck, "*BOUNDARY_PRESCRIBED_MOTION_SET", {"nsid": nsid, **fields}, nsid=nsid, lcid=lcid)


@_append_boundary
def add_nodal_load(deck: KeywordDeck, target: dict, dof: str, curve: dict, sf: float = 1.0) -> dict:
    """*LOAD_NODE_SET (force for x/y/z, moment for rx/ry/rz)."""
    sf = _number(sf, "sf")
    target = _node_target(deck, target)
    dof = _code(dof, DOFS, "dof")
    lcid = ensure_curve(deck, curve)
    nsid = _node_set(deck, target)
    fields = {"nsid": nsid, "dof": dof, "lcid": lcid, "sf": sf}
    return _card(deck, "*LOAD_NODE_SET", fields, nsid=nsid, lcid=lcid)


@_append_boundary
def add_pressure(deck: KeywordDeck, target: dict, curve: dict, sf: float = 1.0) -> dict:
    """*LOAD_SEGMENT_SET (positive pressure acts against the segment normal)."""
    sf = _number(sf, "sf")
    target = _segment_target(deck, target)
    lcid = ensure_curve(deck, curve)
    ssid = _segment_set(deck, target)
    return _card(deck, "*LOAD_SEGMENT_SET", {"ssid": ssid, "lcid": lcid, "sf": sf}, ssid=ssid, lcid=lcid)


@_append_boundary
def add_gravity(deck: KeywordDeck, direction: str, curve: dict, sf: float = 1.0) -> dict:
    """*LOAD_BODY_X/Y/Z with the curve scaled by ``sf`` (sign convention as in LS-DYNA, not altered)."""
    axis = direction.lower() if isinstance(direction, str) else ""
    if axis not in ("x", "y", "z"):
        raise FieldError("direction must be x, y or z")
    sf = _number(sf, "sf")
    lcid = ensure_curve(deck, curve)
    return _card(deck, f"*LOAD_BODY_{axis.upper()}", {"lcid": lcid, "sf": sf}, lcid=lcid)


@_append_boundary
def add_initial_velocity(deck: KeywordDeck, target: dict, velocity: list[float]) -> dict:
    """*INITIAL_VELOCITY_GENERATION for ``{"part": pid}`` / ``{"part_set": sid}``, else *INITIAL_VELOCITY."""
    sets.require_assembly_ids(deck)
    if not isinstance(target, Mapping):
        raise FieldError("Velocity target must be a mapping")
    vx, vy, vz = _components(velocity, "Velocity", 3)
    defined = deck.references(False).defined
    if "part" in target or "part_set" in target:
        _one_target(target, "part", "part_set")
        kind, styp = ("part", 2) if "part" in target else ("part_set", 1)
        ident = exact_integer(target[kind], "Initial-velocity " + kind + " ID")
        if ident not in defined.get(kind, set()):
            raise FieldError(f"{kind} {ident} is not defined")
        fields = {"id": ident, "styp": styp, "omega": 0.0, "vx": vx, "vy": vy, "vz": vz}
        return _card(deck, "*INITIAL_VELOCITY_GENERATION", fields, **{kind: ident})
    nsid = _node_set(deck, target)
    return _card(deck, "*INITIAL_VELOCITY", {"nsid": nsid, "vx": vx, "vy": vy, "vz": vz}, nsid=nsid)


@_append_boundary
def add_rigid_wall(deck: KeywordDeck, point: list[float], normal: list[float], target: dict | None = None,
                   friction: float = 0.0) -> dict:
    """*RIGIDWALL_PLANAR through ``point`` with ``normal`` towards the model; nodes default to all."""
    tail = _components(point, "Wall point", 3)
    head = [t + n for t, n in zip(tail, _components(normal, "Wall normal", 3), strict=True)]
    if head == tail:
        raise FieldError("normal must not be zero")
    friction = _number(friction, "friction")
    nsid = _node_set(deck, target) if target is not None else 0
    fields = {"nsid": nsid, "xt": tail[0], "yt": tail[1], "zt": tail[2], "xh": head[0], "yh": head[1],
              "zh": head[2], "fric": friction}
    return _card(deck, "*RIGIDWALL_PLANAR", fields, nsid=nsid)


@_append_boundary
def add_nodal_rigid_body(deck: KeywordDeck, target: dict, pid: int | None = None) -> dict:
    """Allocate a PID distinct from all parts and nodal rigid bodies in the loaded deck."""
    defined = deck.references(False).reserved_pids()
    pid = max(defined, default=0) + 1 if pid is None else exact_integer(pid, "Nodal rigid-body PID")
    if not 0 < pid < 10**10:
        raise FieldError("Nodal rigid-body PID must be positive and fit the ten-column field")
    if pid in defined:
        raise FieldError(f"Part ID {pid} is already used by a part or nodal rigid body")
    nsid = _node_set(deck, target)
    width = 20 if deck.format == "long" else 10
    header = "".join(f"{value:>{width}}" for value in (pid, 0, nsid))
    block = deck.insert(f"*CONSTRAINED_NODAL_RIGID_BODY\n{header}\n")[0]
    if deck.get(block, "nsid", row=pid).value != nsid:
        deck.delete(block, force=True)
        raise FieldError("New *CONSTRAINED_NODAL_RIGID_BODY failed verification")
    return {"keyword": block.name, "file": str(block.file.path), "line": block.line_number, "pid": pid, "nsid": nsid}


@_append_boundary
def add_non_reflecting(deck: KeywordDeck, target: dict) -> dict:
    """*BOUNDARY_NON_REFLECTING on a segment set (dilatational and shear waves absorbed)."""
    ssid = _segment_set(deck, target)
    return _card(deck, "*BOUNDARY_NON_REFLECTING", {"ssid": ssid}, ssid=ssid)


KINDS = {"spc": add_spc, "prescribed_motion": add_prescribed_motion, "nodal_load": add_nodal_load,
         "pressure": add_pressure, "gravity": add_gravity, "initial_velocity": add_initial_velocity,
         "rigid_wall": add_rigid_wall, "cnrb": add_nodal_rigid_body, "non_reflecting": add_non_reflecting}

__all__ = ["DOFS", "KINDS", "MOTION", "add_gravity", "add_initial_velocity", "add_nodal_load",
           "add_nodal_rigid_body", "add_non_reflecting", "add_pressure", "add_prescribed_motion",
           "add_rigid_wall", "add_spc", "ensure_curve"]
