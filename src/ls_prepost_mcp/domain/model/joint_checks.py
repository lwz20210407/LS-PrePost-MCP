"""Rigid bodies and *CONSTRAINED_JOINT consistency checks (tasks.yaml P12, part of P09).

Rigid bodies come from four sources: the elements of rigid parts (*MAT_RIGID / *MAT_020),
*CONSTRAINED_EXTRA_NODES_SET / _NODE, *CONSTRAINED_NODAL_RIGID_BODY node sets (the "spider" that
attaches joint nodes to a deformable part) and *CONSTRAINED_RIGID_BODIES merges. A block that cannot
be read makes the ownership it would have defined unverified; it never turns into an error.

Joint rules (R17 Vol I *CONSTRAINED_JOINT and Figures 10-16 to 10-24): odd nodes on rigid body A,
even nodes on rigid body B; node pairs (1,2), (3,4), (5,6) coincide initially (universal: 1-3 and
2-4 perpendicular instead of 3 = 4). Cylindrical N3=0 joins a non-rigid N1 to the axis
through N2 and N4 (R17 Vol I p. 10-62). A translational motor uses N2-N3 for direction and N3
may belong to either rigid body (Figure 10-23). Warn at 1e-4 times the axis length and
report an error at 1e-2 times that length.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

import numpy as np

from ._identity import exact_integer
from .deck import KeywordDeck
from .fields import FieldError, parse_number
from .geometry import _number, nodes
from .layouts import RowMap, Unsupported
from .schema import block_format
from .text import body as line_text
from .text import is_comment

Body = tuple[str, int]  # ("part", pid) or ("cnrb", pid)

# kind -> (required nodes, coincident pairs, constrained relative DOF or None for drivers)
RULES: dict[str, tuple[tuple[int, ...], tuple[tuple[int, int], ...], int | None]] = {
    "SPHERICAL": ((1, 2), ((1, 2),), 3),
    "REVOLUTE": ((1, 2, 3, 4), ((1, 2), (3, 4)), 5),
    "CYLINDRICAL": ((1, 2, 3, 4), ((1, 2), (3, 4)), 4),
    "PLANAR": ((1, 2, 3, 4), ((1, 2), (3, 4)), 3),
    "UNIVERSAL": ((1, 2, 3, 4), ((1, 2),), 4),
    "TRANSLATIONAL": ((1, 2, 3, 4, 5, 6), ((1, 2), (3, 4), (5, 6)), 5),
    "LOCKING": ((1, 2, 3, 4, 5, 6), ((1, 2), (3, 4), (5, 6)), 6),
    "ROTATIONAL_MOTOR": ((1, 2, 3, 4, 5, 6), ((1, 2), (3, 4), (5, 6)), None),
    "TRANSLATIONAL_MOTOR": ((1, 2, 3), ((1, 2),), None),
}
FREE = {
    "SPHERICAL": ("rotation about x", "rotation about y", "rotation about z"),
    "REVOLUTE": ("rotation about the N1-N3 axis",),
    "CYLINDRICAL": ("rotation about the N1-N3 axis", "translation along it"),
    "PLANAR": ("translation in the plane normal to N1-N3 (2)", "rotation about N1-N3"),
    "UNIVERSAL": ("rotation about N1-N3", "rotation about N2-N4"),
    "TRANSLATIONAL": ("translation along the N1-N3 axis",),
    "LOCKING": (),
    "ROTATIONAL_MOTOR": ("drives rotation about N1-N3 (use with a revolute or cylindrical joint)",),
    "TRANSLATIONAL_MOTOR": ("drives N1 - N2 along N2-N3 (use with a translational or cylindrical joint)",),
}
NOT_JOINTS = ("STIFFNESS", "COOR", "USER_FORCE")
# *PART_* keywords that are not part definitions (no PID / MID pair to read)
PART_WITHOUT_MID = ("*PART_ANNEAL", "*PART_MOVE", "*PART_SENSOR", "*PART_ADAPTIVE_FAILURE", "*PART_DUPLICATE",
                    "*PART_MODES", "*PART_STACKED_ELEMENTS")
UNIVERSAL_WARN, UNIVERSAL_ERROR = 1e-3, 5e-2  # |cos| of the angle between N1-N3 and N2-N4
OPTIONS = {"ID", "FAILURE", "LOCAL"}
WARN, ERROR = 1e-4, 1e-2


def joint_kind(name: str) -> str | None:
    """``REVOLUTE`` for ``*CONSTRAINED_JOINT_REVOLUTE_ID_FAILURE``; None for stiffness and other blocks."""
    if not name.startswith("*CONSTRAINED_JOINT_"):
        return None
    rest = name[len("*CONSTRAINED_JOINT_"):]
    if rest.startswith(NOT_JOINTS):
        return None
    tokens = rest.split("_")
    while tokens and tokens[-1] in OPTIONS:
        tokens.pop()
    return "_".join(tokens)


@dataclass
class RigidBodies:
    owner: dict[int, set[Body]] = field(default_factory=dict)
    rigid_parts: set[int] = field(default_factory=set)
    parts: set[int] = field(default_factory=set)  # every part defined in the deck
    element_parts: set[int] = field(default_factory=set)  # every part an element refers to
    merged: set[int] = field(default_factory=set)  # parts merged into another by *CONSTRAINED_RIGID_BODIES
    unverified: list[str] = field(default_factory=list)
    # Keep original membership only for bodies participating in an actual merge.
    merge_members: dict[Body, list[set[int]]] = field(default_factory=dict)

    def joined_by_merge(self, body: Body, side_a: list[int], side_b: list[int]) -> bool:
        groups = self.merge_members.get(body, ())
        if not groups or not side_a or not side_b:
            return False
        first = {i for i, group in enumerate(groups) if group.issuperset(side_a)}
        second = {i for i, group in enumerate(groups) if group.issuperset(side_b)}
        return bool(first and second and first.isdisjoint(second))

    def of(self, node: int) -> set[Body]:
        return self.owner.get(node, set())


def _rows(deck: KeywordDeck, block: object) -> list[dict]:
    layout = deck.layout(block)
    keys = list(layout.rows) if layout.key else [None]
    return [{f.name: f.value for f in deck.fields(block, key)} for key in keys]


def _set_members(deck: KeywordDeck, sets: dict[int, object], sid: int) -> list[int]:
    block = sets.get(int(sid))
    if block is None:
        raise FieldError(f"node set {sid} is not defined as a list set")
    return deck.members(block)


def _element_nodes(deck: KeywordDeck, parts: set[int], found: RigidBodies) -> dict[int, set[int]]:
    """Node IDs of the elements of ``parts`` from every *ELEMENT_* table that can be read."""
    result: dict[int, set[int]] = {pid: set() for pid in parts}
    for block in deck.iter_blocks():
        if not block.name.startswith("*ELEMENT_"):
            continue
        try:
            rows = deck.layout(block).rows
            if not isinstance(rows, RowMap):
                continue
            names = [c.name for columns in rows.template for c in columns]
            columns = [n for n in names if re.fullmatch(r"n\d+", n)]
            if "pid" not in names or not columns:
                continue
            spots = [rows.locate("pid")] + [rows.locate(n) for n in columns]
            lookup = deck.lookup(block)
            for _, indices in rows.lines():
                values = [int(_number(rows.cell(indices, s), lookup)) for s in spots]
                found.element_parts.add(values[0])
                if values[0] in result:
                    result[values[0]].update(n for n in values[1:] if n > 0)
        except (Unsupported, FieldError, KeyError, ValueError) as error:
            found.unverified.append(f"{block.name} ({block.file.path.name}:{block.line_number}): {error}")
    return result


def node_set_blocks(deck: KeywordDeck, unread: list[str] | None = None) -> dict[int, object]:
    """sid -> block of every *SET_NODE list set (_ADD / _GENERATE / _INTERSECT / _GENERAL are not lists)."""
    found, merged = {}, set()
    for block in deck.iter_blocks():
        if block.name.startswith("*SET_NODE") and not any(
                t in block.name for t in ("_ADD", "_GENERATE", "_INTERSECT", "_GENERAL")):
            try:
                sid = int(deck.get(block, "sid").value)
            except (Unsupported, FieldError, KeyError, ValueError):
                if unread is not None:
                    unread.append(f"{block.name} ({block.file.path.name}:{block.line_number})")
                continue
            if sid in found or sid in merged:  # _COLLECT: one set spread over several blocks
                found.pop(sid, None)
                if sid not in merged and unread is not None:
                    unread.append(f"*SET_NODE {sid}: defined by several blocks (_COLLECT or a duplicate SID); "
                                  "members not merged")
                merged.add(sid)
            else:
                found[sid] = block
        elif block.name.startswith("*SET_NODE") and unread is not None:
            unread.append(f"{block.name} ({block.file.path.name}:{block.line_number}): not a member list")
    return found


def _basic_nodal_bodies(deck: KeywordDeck, sets: dict, parts: set[int]) -> dict[Body, set[int]]:
    """Read only the standard PID, zero CID, NSID cards emitted by add_nodal_rigid_body."""
    result = {}
    for block in deck.iter_blocks():
        if not block.name.startswith("*CONSTRAINED_NODAL_RIGID_BODY"):
            continue
        if (block.name != "*CONSTRAINED_NODAL_RIGID_BODY" or block.keyword.extra
                or block_format(block, deck.format) != "standard" or not block.data()
                or any("BEGIN PGP MESSAGE" in line for line in block.lines)):
            raise Unsupported("PyDYNA required for nonstandard nodal rigid bodies")
        for _, raw in block.data():
            line = line_text(raw).rstrip(" ")
            fields = line.split(",") if "," in line else [line[i:i + 10] for i in range(0, len(line), 10)]
            if len(fields) != 3 or any(not re.fullmatch(r" *[0-9]{0,10} *", field) for field in fields):
                raise Unsupported("Expected exactly three integer fields for PID, CID, NSID")
            pid, cid, nsid = (int(field.strip() or "0") for field in fields)
            key = ("cnrb", pid)
            if cid or not pid or not nsid or key in result or pid in parts:
                raise Unsupported("Expected an unused positive PID, zero CID and positive NSID")
            nodes_in_set = set(_set_members(deck, sets, nsid))
            if not nodes_in_set or min(nodes_in_set) <= 0:
                raise Unsupported("Expected a nonempty set of positive node IDs")
            result[key] = nodes_in_set
    return result


def rigid_bodies(deck: KeywordDeck, *, read_only: bool = False) -> RigidBodies:
    found = RigidBodies()
    sets = node_set_blocks(deck, found.unverified)
    rigid_mids = set()
    for block in deck.iter_blocks():
        if block.name.startswith(("*MAT_RIGID", "*MAT_020")) and not block.name.startswith("*MAT_RIGID_DISCRETE"):
            try:
                rigid_mids.add(int(deck.get(block, "mid").value))
            except (Unsupported, FieldError, KeyError, ValueError):
                found.unverified.append(f"{block.name} ({block.file.path.name}:{block.line_number})")
    for block in deck.iter_blocks():  # *PART, *PART_INERTIA, *PART_CONTACT, ... (all carry PID and MID)
        if not block.name.startswith("*PART") or block.name.startswith(PART_WITHOUT_MID):
            continue
        try:
            for row in _rows(deck, block):
                if row.get("pid") is not None:
                    found.parts.add(int(row["pid"]))
                if row.get("mid") is not None and int(row["mid"]) in rigid_mids:
                    found.rigid_parts.add(int(row["pid"]))
        except (Unsupported, FieldError, KeyError, ValueError):
            found.unverified.append(f"{block.name} ({block.file.path.name}:{block.line_number})")
    members: dict[Body, set[int]] = {("part", p): n for p, n in _element_nodes(deck, found.rigid_parts, found).items()}
    undefined = sorted(found.element_parts - found.parts)
    if undefined:  # an include fragment: the parts (and whether they are rigid) are defined elsewhere
        found.unverified.append(f"elements refer to parts not defined in this deck: {undefined[:10]}")
    leader: dict[Body, Body] = {}
    basic_read_attempted = False
    for block in deck.iter_blocks():
        name = block.name
        try:
            if name.startswith("*CONSTRAINED_NODAL_RIGID_BODY"):
                if basic_read_attempted:
                    continue
                try:
                    rows = _rows(deck, block)
                except Unsupported as error:
                    cause = error.__cause__
                    if (not read_only or not isinstance(cause, ModuleNotFoundError)
                            or cause.name not in {"ansys", "ansys.dyna", "ansys.dyna.core"}):
                        raise
                    # Never retain a partial owner map when a later card is ambiguous.
                    basic_read_attempted = True
                    members.update(_basic_nodal_bodies(deck, sets, found.parts | found.element_parts))
                    continue
                for row in rows:
                    members[("cnrb", int(row["pid"]))] = set(_set_members(deck, sets, row["nsid"]))
            elif name.startswith("*CONSTRAINED_EXTRA_NODES_SET"):
                for row in _rows(deck, block):
                    members.setdefault(("part", int(row["pid"])), set()).update(_set_members(deck, sets, row["nsid"]))
            elif name.startswith("*CONSTRAINED_EXTRA_NODES_NODE"):
                for row in _rows(deck, block):
                    members.setdefault(("part", int(row["pid"])), set()).add(int(row["nid"]))
            elif name.startswith("*CONSTRAINED_RIGID_BODIES"):
                for row in _rows(deck, block):
                    if row.get("pidc") and row.get("pidl"):  # blank rows pad the table
                        leader[("part", int(row["pidc"]))] = ("part", int(row["pidl"]))
                        found.merged.add(int(row["pidc"]))
        except (Unsupported, FieldError, KeyError, ValueError, TypeError) as error:
            found.unverified.append(f"{name} ({block.file.path.name}:{block.line_number}): {error}")

    def lead(body: Body) -> Body:
        seen = set()
        while body in leader and body not in seen:
            seen.add(body)
            body = leader[body]
        return body

    merged_roots = {lead(body) for body in leader}
    for body, ids in members.items():
        owner = lead(body)
        if owner in merged_roots:
            found.merge_members.setdefault(owner, []).append(ids)
        for node in ids:
            found.owner.setdefault(int(node), set()).add(owner)
    return found


def _int(text: str) -> int:
    value = parse_number(text)
    return exact_integer(value, "Joint ID or node number") if value is not None else 0


def _instances(deck: KeywordDeck, block: object, *, all_records: bool = False) -> list[tuple[dict, dict]]:
    """(site, {n1..n6}) per joint in ``block``; one keyword may hold several joints (repeated cards)."""
    site = {"keyword": block.name, "file": str(block.file.path), "line": block.line_number}
    if not all_records:
        try:
            n = {i: exact_integer(deck.get(block, f"n{i}").value or 0, f"Joint N{i}") for i in range(1, 7)}
            if "_ID" in block.name:
                jid = deck.get(block, "jid").value
                site["jid"] = exact_integer(jid, "Joint JID") if jid is not None else None
            return [(site, n)]
        except (Unsupported, FieldError, KeyError, ValueError, OverflowError):
            pass
    data = [(index, line_text(line)) for index, line in enumerate(block.lines[1:], 1)
            if line_text(line).strip() and not is_comment(line)]
    kind = joint_kind(block.name) or ""
    per = 1 + ("_ID" in block.name) + kind.endswith("MOTOR") + ("_LOCAL" in block.name) \
        + 2 * ("_FAILURE" in block.name)
    if not data or len(data) % per:
        raise FieldError(f"{len(data)} data lines do not split into joints of {per} cards")
    found = []
    for start in range(0, len(data), per):
        chunk = data[start:start + per]
        card = chunk[1 if "_ID" in block.name else 0][1]
        fields = card.split(",") if "," in card else [card[k:k + 10] for k in range(0, 60, 10)]
        n = {i: _int(fields[i - 1]) if i - 1 < len(fields) else 0 for i in range(1, 7)}
        here = {**site, "line": block.line_number + chunk[0][0]}
        if "_ID" in block.name:
            # A free ID may precede a comma; commas in the fixed title are not delimiters.
            here["jid"] = _int(chunk[0][1][:10].partition(",")[0])
        found.append((here, n))
    return found


def joint_instances(deck: KeywordDeck, block: object) -> list[tuple[dict, dict]]:
    """Enumerate every supported instance with its existing engine data-line boundary.

    Verification readers may project these located records back through named
    KeywordDeck fields. This does not certify native recognition or joint physics.
    """
    if joint_kind(block.name) not in RULES:
        raise FieldError(f"Unsupported Joint instance reader for {block.name}")
    return _instances(deck, block, all_records=True)


def existing_joint_ids(deck: KeywordDeck) -> set[int]:
    """Read existing joint labels before allocation, including repeated ID cards."""
    found = set()
    for block in deck.iter_blocks():
        kind = joint_kind(block.name)
        if not kind or "_ID" not in block.name:
            continue
        try:
            if kind in RULES:
                found.update(site["jid"] for site, _ in _instances(deck, block) if site["jid"] is not None)
            else:
                found.add(exact_integer(deck.get(block, "jid").value, "Joint JID"))
        except (Unsupported, FieldError, KeyError, ValueError, OverflowError) as error:
            raise FieldError(f"Cannot verify existing joint IDs at {block.name} line {block.line_number}: {error}") from error
    return found


def check_joints(deck: KeywordDeck) -> dict:
    """Findings for every node-based *CONSTRAINED_JOINT: errors, warnings, unverified and a summary."""
    bodies = rigid_bodies(deck, read_only=not deck.changes)
    skipped: list[str] = []  # unreadable *NODE blocks: their nodes count as undefined (joints unverified)
    ids, xyz = nodes(deck, skipped)
    position = dict(zip(ids.tolist(), xyz))
    # A finite model span can overflow a squared Euclidean norm.
    size = math.dist(xyz.max(axis=0), xyz.min(axis=0)) if len(xyz) else 1.0
    out: dict = {"joints": [], "errors": [], "warnings": [], "unverified": [{"reason": f"node block not read: {s}"}
                                                                            for s in skipped], "not_checked": []}
    pairs: dict[frozenset, list[tuple[str, np.ndarray | None, dict]]] = {}
    seen: dict[int, dict] = {}
    lagrange = uses_lagrange(deck)
    for block in deck.iter_blocks():
        kind = joint_kind(block.name)
        if kind is None:
            continue
        if kind not in RULES:
            out["not_checked"].append({"keyword": block.name, "file": str(block.file.path), "line": block.line_number,
                                       "reason": f"{kind} joints are not checked geometrically"})
            continue
        try:
            instances = _instances(deck, block)
        except (Unsupported, FieldError, KeyError, ValueError) as error:
            out["unverified"].append({"keyword": block.name, "file": str(block.file.path), "line": block.line_number,
                                      "reason": str(error)})
            continue
        for site, n in instances:
            jid = site.get("jid")
            if jid:
                if jid in seen:
                    out["errors"].append({**site, "kind": "duplicate_joint_id", "first": seen[jid],
                                          "message": f"Joint ID {jid} is defined more than once"})
                else:
                    seen[jid] = site
            _check_one(kind, site, n, bodies, position, size, out, pairs)
            if kind == "ROTATIONAL_MOTOR" and not lagrange:
                out["warnings"].append({**site, "kind": "motor_penalty_lag", "message": MOTOR_LAG})
    out["warnings"] += _overconstrained(pairs, position)
    out["unverified"] += [{"reason": f"rigid-body ownership not read: {item}"} for item in bodies.unverified[:20]]
    return out


# R11 2026-10-06 (P12 validation, revolute + rotational motor at 2 pi rad/s from rest, 0.5 s):
# default penalty RPS=1 turned 1.73 rad of pi, RPS=100 3.00 rad, *CONTROL_RIGID LMF=1 3.14147 rad.
MOTOR_LAG = ("rotational motor with the penalty formulation (*CONTROL_RIGID LMF=0): it lags the prescribed motion "
             "(R11 test: 45% short after 0.5 s at RPS=1, 5% at RPS=100); LMF=1 followed it within 1e-4")


def uses_lagrange(deck: KeywordDeck) -> bool:
    for block in deck.iter_blocks():
        if block.name == "*CONTROL_RIGID":
            try:
                return int(deck.get(block, "lmf").value or 0) == 1
            except (Unsupported, FieldError, KeyError, ValueError):
                return False
    return False


def _check_one(kind: str, site: dict, n: dict, bodies: RigidBodies, position: dict, size: float, out: dict,
               pairs: dict) -> None:
    required, coincident, dof = RULES[kind]
    point = kind == "CYLINDRICAL" and n[3] == 0
    if point:
        # R17 Vol I p. 10-62. A point on a line has two transverse constraints.
        required, coincident, dof = (1, 2, 4), ((1, 2),), 2
    problems = _geometry(kind, n, required, coincident, position, size, site)
    for level, finding in problems:
        out[level].append(finding)
    if any(level in ("errors", "unverified") for level, _ in problems):
        return
    a_nodes = [n[i] for i in required if i % 2 == 1 and not (kind == "TRANSLATIONAL_MOTOR" and i == 3)]
    b_nodes = [n[i] for i in required if i % 2 == 0]
    if point:
        conflict = _multiple_owners(bodies, n, required, site)
        if conflict:
            out[conflict[0]].append(conflict[1])
            return
    a, b, finding = _sides(bodies, a_nodes, b_nodes, site, point=point)
    if finding:
        out[finding[0]].append(finding[1])
        if point or finding[0] != "warnings" or a is None or b is None:
            return
    if kind == "TRANSLATIONAL_MOTOR":
        finding = _direction_owner(bodies, n, site)
        if finding:
            out[finding[0]].append(finding[1])
            return
    summary = {**site, "kind": kind, "nodes": {f"n{i}": n[i] for i in required}, "body_a": a, "body_b": b,
               "constrained_dof": dof, "free": ["translation along the N2-N4 axis"] if point else list(FREE[kind])}
    out["joints"].append(summary)
    # A point has no independent rigid body. Do not group unrelated nodes as one body.
    if not point and dof is not None and a != b:
        axis = position[n[3]] - position[n[1]] if 3 in required and n[3] else None
        pairs.setdefault(frozenset((str(a), str(b))), []).append((kind, axis, position[n[1]], site))


def _multiple_owners(bodies: RigidBodies, n: dict, slots: tuple, site: dict) -> tuple[str, dict] | None:
    # Resolve merges first. Independent rigid bodies may not share any node
    # (R17 Vol I, *CONSTRAINED_RIGID_BODIES, Remark 2).
    for slot in slots:
        node = n[slot]
        owners = bodies.of(node)
        if len(owners) > 1:
            finding = {**site, "kind": "joint_node_multiple_bodies", "nodes": [node], "owners": {node: sorted(owners)}}
            if bodies.unverified:
                return "unverified", {**finding, "reason": f"cannot verify N{slot} node {node}: {bodies.unverified[0]}"}
            return "errors", {**finding, "message": f"N{slot} node {node} belongs to independent rigid bodies {sorted(owners)}"}
    return None


def _direction_owner(bodies: RigidBodies, n: dict, site: dict) -> tuple[str, dict] | None:
    """R17 Vol I, Figure 10-23 allows the direction node on either motor body."""
    conflict = _multiple_owners(bodies, n, (1, 2, 3), site)
    if conflict:
        return conflict
    node = n[3]
    owners = bodies.of(node)
    if owners & (bodies.of(n[1]) | bodies.of(n[2])):
        return None
    finding = {**site, "nodes": [node], "kind": "joint_side_split" if owners else "joint_node_not_on_rigid_body"}
    if bodies.unverified:
        return "unverified", {**finding, "reason": f"cannot verify N3 node {node}: {bodies.unverified[0]}"}
    return "errors", {**finding, "owners": {node: sorted(owners)},
                      "message": f"N3 node {node} must belong to a rigid body of N1 ({n[1]}) or N2 ({n[2]})"}


def _geometry(kind: str, n: dict, required: tuple, coincident: tuple, position: dict, size: float,
              site: dict) -> list[tuple[str, dict]]:
    found = []
    missing = [f"n{i}" for i in required if not n[i]]
    if missing:
        return [("errors", {**site, "kind": "joint_nodes_missing", "message": f"required nodes {missing} are blank"})]
    undefined = [n[i] for i in required if n[i] not in position]
    if undefined:  # the reference check reports dangling node IDs; nothing to measure here
        return [("unverified", {**site, "reason": f"nodes {undefined} are not defined in this deck"})]
    if not math.isfinite(size):
        return [("unverified", {**site, "reason": "Joint model extent exceeds the finite coordinate range"})]
    p = {i: position[n[i]] for i in required}
    point = kind == "CYLINDRICAL" and 3 not in p
    axis_start = 2 if point or kind == "TRANSLATIONAL_MOTOR" else 1
    axis_end = 4 if point else 3
    scale = math.dist(p[axis_end], p[axis_start]) if axis_end in p else size
    if axis_end in p and scale <= 1e-12 * max(size, 1.0):
        message = f"N{axis_start} and N{axis_end} coincide, the axis is undefined"
        return [("errors", {**site, "kind": "joint_zero_axis", "message": message})]
    for i, j in coincident:
        gap = math.dist(p[i], p[j])
        if gap > ERROR * scale:
            found.append(("errors", {**site, "kind": "joint_nodes_not_coincident", "pair": [n[i], n[j]], "gap": gap,
                                     "message": f"N{i} and N{j} are {gap:.4g} apart (axis length {scale:.4g})"}))
        elif gap > WARN * scale:
            threshold = "the check warns beyond" if point else "the solver warns beyond"
            found.append(("warnings", {**site, "kind": "joint_nodes_not_coincident", "pair": [n[i], n[j]], "gap": gap,
                                       "message": f"N{i} and N{j} are {gap:.4g} apart; {threshold} "
                                                  f"1e-4 x |N{axis_start}N{axis_end}| = {WARN * scale:.4g}"}))
    if kind == "UNIVERSAL":
        u, v = (p[3] - p[1]) / scale, p[4] - p[2]
        length = math.hypot(*v)
        cos = abs(float(u @ (v / length))) if length else 0.0
        # validated vehicle models (NCAC Econoline) carry |cos| up to 0.005: small deviations are warnings
        if not length or cos > UNIVERSAL_ERROR:
            found.append(("errors", {**site, "kind": "universal_axes_not_perpendicular", "cos": cos,
                                     "message": f"N1-N3 and N2-N4 must be perpendicular (|cos| = {cos:.3g})"}))
        elif cos > UNIVERSAL_WARN:
            found.append(("warnings", {**site, "kind": "universal_axes_not_perpendicular", "cos": cos,
                                       "message": f"N1-N3 and N2-N4 deviate from perpendicular (|cos| = {cos:.3g})"}))
    if 5 in p and kind in ("TRANSLATIONAL", "LOCKING", "ROTATIONAL_MOTOR"):
        u, w = (p[3] - p[1]) / scale, p[5] - p[1]
        length = math.hypot(*w)
        if not length or math.hypot(*np.cross(u, w / length)) <= 1e-6:
            found.append(("errors", {**site, "kind": "joint_collinear_nodes",
                                     "message": "N1, N3 and N5 are collinear; the rotation about N1-N3 is not fixed"}))
    return found


def _sides(bodies: RigidBodies, a_nodes: list[int], b_nodes: list[int], site: dict, *, point: bool = False):
    """(body A, body B, finding) from the bodies shared by the odd and by the even nodes."""
    def common(group: list[int]) -> tuple[set[Body], list[int]]:
        free = [node for node in group if not bodies.of(node)]
        sets = [bodies.of(node) for node in group if bodies.of(node)]
        return (set.intersection(*sets) if sets else set()), free

    a, free_a = common(a_nodes)
    b, free_b = common(b_nodes)
    if point and bodies.unverified:
        return None, None, ("unverified", {
            **site, "reason": f"cannot determine cylindrical point or axis ownership: {bodies.unverified[0]}"
        })
    free = free_b if point else free_a + free_b
    if free:
        finding = {**site, "kind": "joint_node_not_on_rigid_body", "nodes": free}
        if bodies.unverified:
            return None, None, ("unverified", {
                **finding, "reason": f"cannot determine rigid-body ownership for nodes {free}: {bodies.unverified[0]}"
            })
        return None, None, ("errors", {
            **finding, "message": f"nodes {free} belong to no rigid part, extra-node set or nodal rigid body"
        })
    split_a = not a and not point
    if split_a or not b:
        side, group = ("odd (A)", a_nodes) if split_a else ("even (B)", b_nodes)
        owners = {node: sorted(bodies.of(node)) for node in group}
        message = f"the {side} nodes are not on one common rigid body: {owners}"
        if not point:
            message += " (R11 Warning 30485; the joint then holds only N1's body)"
        return None, None, ("errors", {**site, "kind": "joint_side_split", "nodes": group, "owners": owners,
                                       "message": message})
    pick = lambda group: sorted(group)[0] if len(group) == 1 else sorted(group)  # noqa: E731
    if a & b:
        same = sorted(a & b)[0]
        merged = bodies.joined_by_merge(same, a_nodes, b_nodes)
        return pick(a), pick(b), ("warnings", {
            **site, "kind": "joint_same_body", "body": same,
            "message": "both sides belong to the same rigid body" + (" (parts merged by *CONSTRAINED_RIGID_BODIES)"
                                                                     if merged else "") + "; the joint has no effect"})
    if point:
        if a:
            return None, None, ("unverified", {
                **site, "reason": f"cylindrical N3=0 requires a non-rigid point for this check, N1 belongs to {pick(a)}"
            })
        return None, pick(b), None
    return pick(a), pick(b), None


def _axes(joints: list) -> list[tuple[np.ndarray, np.ndarray]]:
    result = []
    for kind, axis, point, _ in joints:
        if kind in ("REVOLUTE", "CYLINDRICAL") and axis is not None:
            length = math.hypot(*axis)
            if length:
                result.append((point, axis / length))
    return result


def _on_one_line(joints: list) -> bool:
    """Revolute / cylindrical axes on one line and spherical points on it: redundant but compatible (a hinge
    with a pin on each side, common in vehicle models), so not reported."""
    lines = _axes(joints)
    if not lines or any(kind not in ("REVOLUTE", "CYLINDRICAL", "SPHERICAL") for kind, _, _, _ in joints):
        return False
    origin, direction = lines[0]
    scale = max(math.dist(point, origin) for _, _, point, _ in joints) or 1.0

    def off(point: np.ndarray) -> float:
        d = (point - origin) / scale
        return math.hypot(*(d - (d @ direction) * direction))

    return all(np.linalg.norm(np.cross(direction, u)) <= 1e-3 and off(p) <= 1e-3 for p, u in lines[1:]) and \
        all(off(point) <= 1e-3 for kind, _, point, _ in joints if kind == "SPHERICAL")


def _overconstrained(pairs: dict, position: dict) -> list[dict]:
    found = []
    for bodies, joints in pairs.items():
        if len(joints) < 2 or _on_one_line(joints):
            continue
        total = sum(RULES[kind][2] for kind, _, _, _ in joints)
        axes = [axis for _, axis in _axes(joints)]
        skew = any(np.linalg.norm(np.cross(axes[0], other)) > 1e-3 for other in axes[1:])
        if total > 6 or skew:
            reason = f"{total} relative DOF constrained" if total > 6 else "revolute/cylindrical axes not collinear"
            found.append({"kind": "joint_overconstrained", "bodies": sorted(bodies),
                          "joints": [s for _, _, _, s in joints],
                          "message": f"{len(joints)} joints between the same two rigid bodies: {reason}"})
    return found


def warning_text(warning: dict) -> str:
    """Identify individual cards even when a conflict spans several keywords or files."""
    sites = warning.get("joints") or [warning]
    locations = []
    for site in sites[:20]:
        jid = f" JID {site['jid']}" if site.get("jid") is not None else ""
        locations.append(f"{site['keyword']}{jid} ({site['file']}:{site['line']})")
    if len(sites) > 20:
        locations.append(f"{len(sites) - 20} more joints")
    return f"{', '.join(locations)}: {warning['message']}"


__all__ = ["FREE", "MOTOR_LAG", "RULES", "RigidBodies", "check_joints", "existing_joint_ids", "joint_instances",
           "joint_kind", "node_set_blocks", "rigid_bodies", "uses_lagrange", "warning_text"]
