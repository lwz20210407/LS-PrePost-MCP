"""Write and verify node, part, element and segment sets in the deck format."""
from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING

from ._identity import exact_integer, identity_sequence
from .blocks import Block, SourceFile
from .fields import FieldError, format_value, single_line
from .layouts import Unsupported

if TYPE_CHECKING:
    from .deck import KeywordDeck

SET_KINDS = {"node": ("*SET_NODE_LIST", "node_set"), "part": ("*SET_PART_LIST", "part_set"),
             "shell": ("*SET_SHELL_LIST", "shell_set"), "solid": ("*SET_SOLID", "solid_set"),
             "segment": ("*SET_SEGMENT", "segment_set")}


def require_assembly_ids(deck: KeywordDeck) -> None:
    if any(block.name in {"*INCLUDE_TRANSFORM", "*INCLUDE_AUTO_OFFSET"} for block in deck.iter_blocks()):
        raise Unsupported("Set creation for transformed/offset Includes requires resolved assembly IDs")


def segment_rows(items: list, *, validate_corners: bool = True) -> list[list[int]]:
    """Reject sentinel IDs and repeated corners except the LS-DYNA triangular pad."""
    if isinstance(items, (Mapping, str, bytes, bytearray)):
        raise FieldError("Segments need a sequence of node ID rows")
    try:
        iterator = iter(items)
    except TypeError as error:
        raise FieldError("Segments need a sequence of node ID rows") from error
    rows = []
    for item in iterator:
        row = identity_sequence(item, "Segment node ID")
        if len(row) != 4:
            raise FieldError("Segments need 4 node IDs (repeat the third for triangles)")
        if min(row) <= 0:
            raise FieldError("Segment node IDs must be positive")
        if validate_corners and len(set(row)) != (3 if row[2] == row[3] else 4):
            raise FieldError("Segment corners must be distinct except for the third node repeated in a triangle")
        rows.append(row)
    return rows


def next_id(deck: KeywordDeck, kind: str) -> int:
    """Smallest unused set ID above every existing set of the same kind."""
    defined = deck.references(include_mesh=False).defined.get(SET_KINDS[kind][1], set())
    return max(defined, default=0) + 1


def set_text(kind: str, sid: int, items: list, title: str | None = None, *, long=False) -> str:
    """Keyword text of a set; segments are 4-node rows (triangles repeat the third node)."""
    keyword = SET_KINDS[kind][0] + ("_TITLE" if title else "")
    width = 20 if long else 10
    lines = [keyword] + ([single_line(title, "Set title")] if title else []) + [format_value(sid, width, "int")[0].rjust(width)]
    if kind == "segment":
        for segment in items:
            lines.append("".join(format_value(n, width, "int")[0].rjust(width) for n in segment))
    else:
        values = [int(i) for i in items]
        lines += ["".join(format_value(v, width, "int")[0].rjust(width) for v in values[k:k + 8])
                  for k in range(0, len(values), 8)]
    return "\n".join(lines) + "\n"


def create_set(deck: KeywordDeck, kind: str, items: list, *, sid: int | None = None, title: str | None = None,
               file: SourceFile | None = None) -> tuple[int, list[Block]]:
    """Insert a new set and verify its members (or segment rows) by reading them back."""
    if kind not in SET_KINDS:
        raise FieldError(f"Unknown set kind {kind!r}; use one of {sorted(SET_KINDS)}")
    require_assembly_ids(deck)
    if kind == "segment":
        # The low-level AST writer can retain malformed corner order for
        # inspection by check_segment_normals. Public edits validate corners.
        items = segment_rows(items, validate_corners=False)
    else:
        items = identity_sequence(items, f"{kind} set member")
        if any(value <= 0 for value in items):
            raise FieldError(f"{kind} set members must be positive")
    if not items:
        raise FieldError("The selection is empty; no set created")
    if kind == "node":
        from .node_sets import allocate_sid

        sid = allocate_sid(deck, sid)
    elif sid is not None:
        sid = exact_integer(sid, f"{kind} set SID")
        if sid <= 0:
            raise FieldError(f"{kind} set SID must be positive")
    existing = deck.references(include_mesh=False).defined.get(SET_KINDS[kind][1], set())
    if sid is None:
        sid = max(existing, default=0) + 1
    elif sid in existing:
        raise FieldError(f"{SET_KINDS[kind][1]} {sid} already exists")
    target = file or deck.main
    blocks = deck.insert(set_text(kind, sid, list(items), target.to_text(title) if title else None,
                                  long=deck.format == "long"), file=target)
    block = blocks[0]
    try:
        if kind == "segment":
            found = [[deck.get(block, f"n{i}", row=row).value for i in range(1, 5)]
                     for row in deck.layout(block).rows]
        else:
            found = deck.members(block)
        if found != items or deck.get(block, "sid").value != sid:
            raise FieldError(f"New {SET_KINDS[kind][0]} failed verification")
        if kind == "node":
            from .node_sets import NodeSets

            NodeSets(deck).resolve(sid)
    except (FieldError, ValueError):
        deck.delete(block, force=True)
        raise
    return sid, blocks
