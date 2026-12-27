"""Contact definitions from recipes (tasks.yaml P06); the initial-penetration check is :mod:`contact`.

Each side is given as ``{"part": pid}``, ``{"part_set": sid}``, ``{"parts": [...]}`` (a part set
is created), ``{"segment_set": sid}``, ``{"exterior": {...}}`` (a segment set of the outward solid
faces is created), ``{"shell_set": sid}``, ``{"node_set": sid}`` or ``{"nodes"|"select": ...}`` (a
node set is created); a single-surface contact also takes ``"all"``. The surface type codes are
written from the side (R11 Vol I *CONTACT card 1: 0 segment set, 1 shell set, 2 part set, 3 part,
4 node set, 5 all). Friction FS must be given for sliding contacts (0 is a valid choice); every
other field keeps the LS-DYNA default unless given.
"""
from __future__ import annotations

from collections.abc import Mapping
from contextlib import contextmanager
from copy import copy
from dataclasses import replace
from typing import TYPE_CHECKING

from . import geometry, links, sets
from ._identity import exact_integer, identity_sequence
from .blocks import make_blocks
from .cards import insert_card
from .fields import FieldError
from .schema import Unsupported, _pydyna_class

if TYPE_CHECKING:
    from .blocks import Block, SourceFile
    from .deck import KeywordDeck

RECIPES = {
    "automatic_surface_to_surface": "*CONTACT_AUTOMATIC_SURFACE_TO_SURFACE",
    "automatic_single_surface": "*CONTACT_AUTOMATIC_SINGLE_SURFACE",
    "eroding_surface_to_surface": "*CONTACT_ERODING_SURFACE_TO_SURFACE",
    "tied_surface_to_surface_offset": "*CONTACT_TIED_SURFACE_TO_SURFACE_OFFSET",
    "automatic_nodes_to_surface": "*CONTACT_AUTOMATIC_NODES_TO_SURFACE",
}
SIDE_TYPES = {"segment_set": 0, "shell_set": 1, "part_set": 2, "part": 3, "node_set": 4}
_SURFACES = {"segment_set", "shell_set", "part_set", "part"}
# recipe -> (allowed side A kinds, allowed side B kinds; None: no side B)
SIDES = {
    "automatic_surface_to_surface": (_SURFACES, _SURFACES),
    "eroding_surface_to_surface": (_SURFACES, _SURFACES),
    "tied_surface_to_surface_offset": (_SURFACES, _SURFACES),
    "automatic_nodes_to_surface": ({"node_set", "part_set", "part"}, _SURFACES),
    "automatic_single_surface": (_SURFACES - {"segment_set"} | {"all"}, None),
}
NO_FRICTION = {"tied_surface_to_surface_offset"}


def _fields_of_default_cards(keyword: str) -> set[str]:
    """Fields of the cards PyDYNA writes without options (cards 1-3 and type-specific cards)."""
    cls, _ = _pydyna_class(keyword)
    return {field.name.lower() for card in cls()._cards if getattr(card, "active", True)
            and hasattr(card, "_schema") for field in card._schema.fields}


_SELECTIONS = {"parts": "part_set", "exterior": "segment_set", "nodes": "node_set", "select": "node_set"}


def _code(spec: object) -> int | None:
    """Type code a side spec will get, without creating anything."""
    if spec == "all":
        return 5
    if isinstance(spec, dict) and len(spec) == 1:
        key = next(iter(spec))
        return SIDE_TYPES.get(_SELECTIONS.get(key, key))
    return None


def _identity_spec(spec: object, label: str) -> object:
    """Normalize only identities, without allocating a set or changing physical filters."""
    if not isinstance(spec, dict) or len(spec) != 1:
        return spec
    (key, value), = spec.items()
    if key in SIDE_TYPES:
        value = exact_integer(value, f"Side {label}: {key} ID")
    elif key in ("parts", "nodes"):
        value = identity_sequence(value, f"Side {label}: {key} member ID")
    elif key in ("exterior", "select") and isinstance(value, Mapping):
        value = dict(value)
        if value.get("parts") is not None:
            value["parts"] = identity_sequence(value["parts"], f"Side {label}: selected Part ID")
    return {key: value}


def _members_present(report, kind: str, ids: list[int], label: str) -> None:
    """Prove membership in the requested namespace only, including duplicate definitions."""
    if not ids:
        raise FieldError(f"Side {label}: empty {kind} selection")
    available = report.defined.get(kind, set())
    sites = report.definition_sites.get(kind, {})
    for ident in ids:
        if ident <= 0 or ident not in available:
            raise FieldError(f"Side {label}: {kind} {ident} is not defined")
        if len(sites.get(ident, ())) > 1:
            raise FieldError(f"Side {label}: {kind} {ident} has conflicting definitions")


def _check_set(deck: KeywordDeck, report, kind: str, sid: int, label: str) -> None:
    """Validate the selected LIST, COLLECT and ADD graph before either new set is created."""
    from bisect import bisect_left

    from . import lists

    entity = kind.removesuffix("_set")
    prefix = "*SET_" + entity.upper()
    definitions = {}
    for block in deck.blocks(prefix + "*"):
        key = exact_integer(deck.get(block, "sid").value, f"{block.name} SID")
        definitions.setdefault(key, []).append(block)
    pending, active, done = [(sid, False)], set(), set()
    ordered = None
    while pending:
        child, leaving = pending.pop()
        if leaving:
            active.remove(child)
            done.add(child)
            continue
        if child in done:
            continue
        if child in active:
            raise FieldError(f"Side {label}: {kind} ADD cycle at {child}")
        blocks = definitions.get(child)
        if child <= 0 or not blocks:
            raise FieldError(f"Side {label}: {kind} {child} is not defined")
        if len(blocks) > 1 and not all(lists.collected(block.name) for block in blocks):
            raise FieldError(f"Side {label}: {kind} {child} has conflicting definitions")
        active.add(child)
        pending.append((child, True))
        for block in blocks:
            base, _ = lists.base_name(block.name)
            if base == prefix + "_ADD":
                children = deck.members(block)
                if not children:
                    raise FieldError(f"Side {label}: empty {kind} ADD {child}")
                pending.extend((item, False) for item in children)
            elif base == "*SET_SEGMENT":
                rows = deck.layout(block).rows
                if not rows:
                    raise FieldError(f"Side {label}: empty segment set {child}")
                for row in rows:
                    nodes = [deck.get(block, name, row=row).value for name in ("n1", "n2", "n3", "n4")]
                    if nodes[-1] in (None, 0):
                        nodes.pop()  # Triangle with a blank/zero fourth node.
                    _members_present(report, "node", identity_sequence(nodes, "Segment node"), label)
            elif base in lists.RANGE_SETS:
                # Select existing IDs in each inclusive range. Never expand a sparse ID space.
                if ordered is None:
                    ordered = sorted(report.defined.get(entity, set()))
                ranges = lists.ranges(block, deck._long(block))
                if not ranges or any(lo <= 0 or lo > hi for lo, hi in ranges):
                    raise FieldError(f"Side {label}: invalid {kind} range in {child}")
                for lo, hi in ranges:
                    pos = bisect_left(ordered, lo)
                    if pos == len(ordered) or ordered[pos] > hi:
                        raise FieldError(f"Side {label}: empty {kind} range in {child}")
            elif base in (prefix, prefix + "_LIST"):
                _members_present(report, entity, deck.members(block), label)
            else:
                raise FieldError(f"Side {label}: cannot verify members of {block.name} {child}")


def _plan_side(deck: KeywordDeck, spec: object, allowed: set[str], label: str, report=None) -> tuple[str, int | list]:
    """Bind every existing reference against the input deck, without allocating any set."""
    spec = _identity_spec(spec, label)
    if spec == "all":
        if "all" not in allowed:
            raise FieldError(f"Side {label} cannot be 'all'")
        return "all", 0
    if not isinstance(spec, dict) or len(spec) != 1:
        raise FieldError(f"Side {label} needs exactly one of part, part_set, parts, segment_set, exterior, "
                         "shell_set, node_set, nodes, select")
    (key, value), = spec.items()
    kind = _SELECTIONS.get(key, key)
    if kind not in SIDE_TYPES or kind not in allowed:
        raise FieldError(f"Side {label} cannot be a {kind}; allowed: {sorted(allowed)}")
    if report is None:
        report = deck.references(kind in ("shell_set", "segment_set", "node_set"))
    if key in SIDE_TYPES:
        if value <= 0 or value not in report.defined.get(kind, set()):
            raise FieldError(f"Side {label}: {kind} {value} is not defined")
        if kind == "node_set":
            from .node_sets import NodeSets

            ids = NodeSets(deck, allow_collect_lists=True).resolve(value)
            _members_present(report, "node", ids, label)
        elif kind == "part":
            _members_present(report, kind, [value], label)
        else:
            _check_set(deck, report, kind, value, label)
        return kind, value
    if key == "parts":
        _members_present(report, "part", value, label)
    elif key == "exterior":
        value = geometry.exterior_segments(deck, **value).tolist()
        if not value:
            raise FieldError(f"Side {label}: empty exterior selection")
    else:
        value = value if key == "nodes" else geometry.select_nodes(deck, **value).tolist()
        _members_present(report, "node", value, label)
    return kind, value


@contextmanager
def _contact_insertions(deck: KeywordDeck, target: SourceFile):
    """Restore only the insertion site if a side set, card or heading fails verification."""
    # KeywordDeck.insert appends before *END and may terminate a preceding
    # line. No existing block is otherwise modified during this transaction.
    blocks = target.blocks[:]
    end = next((i for i, block in enumerate(blocks) if block.name == "*END"), len(blocks))
    previous = blocks[end - 1].lines if end else []
    last_line = previous[-1] if previous else None
    start = len(deck.changes)
    try:
        yield
    except Exception:
        target.blocks[:] = blocks
        if last_line is not None:
            previous[-1] = last_line
        target.invalidate_line_numbers()
        del deck.changes[start:]
        deck._layouts.clear()
        raise


def _allocate(deck: KeywordDeck, planned: tuple[str, int | list], label: str, created: list[dict],
              *, file: SourceFile | None = None) -> tuple[int, int]:
    kind, value = planned
    if kind == "all":
        return 0, 5
    if isinstance(value, list):
        value = sets.create_set(deck, kind.removesuffix("_set"), value, file=file)[0]
        created.append({"side": label, "kind": kind, "id": value})
    return value, SIDE_TYPES[kind]


def _side(deck: KeywordDeck, spec: object, allowed: set[str], label: str, created: list[dict]) -> tuple[int, int]:
    """Bind and create a single side."""
    return _allocate(deck, _plan_side(deck, spec, allowed, label), label, created)


def _parameters(params: object) -> dict[str, object]:
    if params is None:
        return {}
    if not isinstance(params, Mapping):
        raise FieldError("Contact params must be an object")
    values = {}
    for key, value in params.items():
        if not isinstance(key, str):
            raise FieldError("A contact field name must be text")
        field = key.lower()
        if field in values:
            raise FieldError(f"Duplicate contact field {field!r} in params (case-insensitive)")
        if isinstance(value, bool):
            raise FieldError(f"Contact parameter {field} cannot be a boolean")
        values[field] = value
    return values


def _validate_title(title: object, target: SourceFile) -> None:
    """Card ID uses ten columns for CID and seventy bytes for the heading."""
    if title is None:
        return
    if not isinstance(title, str) or not title.isprintable():
        raise FieldError("Contact title must be printable text without control characters")
    try:
        encoded = target.to_text(title)
    except ValueError as exc:
        raise FieldError(f"Cannot encode contact title in destination file: {exc}") from exc
    if len(encoded) > 70:
        raise FieldError("Contact title exceeds 70 bytes in the destination file")


def _contact_order(deck: KeywordDeck, file: SourceFile | None) -> list[Block | None]:
    """Preview the contact insertions in expanded deck order without changing any source."""
    if file is None or file is deck.main:
        return [*deck.blocks("*CONTACT_*"), None]
    # Reuse the deck walker so nested includes, repeated files and cycles follow
    # the same rules as reading. Only the target's block list needs a new slot.
    marker, = make_blocks("*CONTACT_AUTOMATIC_SINGLE_SURFACE", "\n")
    target = replace(file, blocks=[*file.blocks, marker])
    preview = copy(deck)
    preview.includes = [replace(ref, parent=target if ref.parent is file else ref.parent,
                                child=target if ref.child is file else ref.child) for ref in deck.includes]
    blocks = preview.blocks("*CONTACT_*")
    if marker not in blocks:
        raise FieldError("Contact destination is not in the expanded keyword deck")
    return [None if block is marker else block for block in blocks]


def _check_cid(deck: KeywordDeck, cid: int | None, file: SourceFile | None) -> None:
    """R16 Vol I, CONTACT 11-18. Undefined IDs follow contact order, including explicit-ID cards."""
    seen = set()
    for index, block in enumerate(_contact_order(deck, file), start=1):
        value = None
        if block is None:
            value = cid
        elif "ID" in block.name.split("_") or block.name.endswith("_TITLE"):
            try:
                field = deck.get(block, "cid")
            except (KeyError, Unsupported) as exc:
                raise FieldError(f"Cannot verify {block.name} CID") from exc
            if field.raw.strip():
                value = exact_integer(field.value, f"{block.name} CID")
        effective = index if value is None else value
        if effective in seen:
            raise FieldError(f"Duplicate contact CID {effective} at contact {index} (including sequential IDs)")
        seen.add(effective)


def add_contact(deck: KeywordDeck, recipe: str, a: object, b: object = None, *, params: dict | None = None,
                cid: int | None = None, title: str | None = None, file: SourceFile | None = None) -> dict:
    """Insert one contact from :data:`RECIPES`; ``params`` are further fields of the default cards."""
    if recipe not in RECIPES:
        raise FieldError(f"Unknown contact recipe {recipe!r}; use one of {sorted(RECIPES)}")
    keyword = RECIPES[recipe]
    allowed_a, allowed_b = SIDES[recipe]
    if (b is None) != (allowed_b is None):
        raise FieldError(f"{keyword} needs {'no' if allowed_b is None else 'a'} side B")
    # Normalize identities on both sides and CID before allocating dependencies.
    # Remaining target-shape, reference and physical checks keep their stages.
    a, b = _identity_spec(a, "A"), _identity_spec(b, "B")
    cid = exact_integer(cid, "Contact CID") if cid is not None else None
    if cid is not None and cid < 0:
        raise FieldError("Negative Contact CID is unsupported by add_contact")
    if cid is None and title:
        raise FieldError("A contact title needs a contact ID (cid)")
    if title is not None:
        _validate_title(title, file or deck.main)
    values = _parameters(params)
    names = links.field_names(keyword)
    side_a, type_a, side_b, type_b = (("surfa", "surfatyp", "surfb", "surfbtyp") if "surfa" in names
                                      else ("ssid", "sstyp", "msid", "mstyp"))
    unknown = sorted(set(values) - (_fields_of_default_cards(keyword) - {side_a, type_a, side_b, type_b}))
    if unknown:
        raise FieldError(f"{keyword}: fields {unknown} are not on its default cards (or are set from the sides)")
    values = {k: v for k, v in values.items() if v is not None}
    if recipe not in NO_FRICTION and "fs" not in values:
        raise FieldError(f"{keyword}: give the static friction coefficient fs (0 is a valid choice)")
    # R17 Vol I 11-25: SABOXID/SBBOXID only with a part, part set or "all" side, never for ERODING
    # (checked before any set is created, so a refusal leaves the deck unchanged)
    if recipe == "eroding_surface_to_surface":
        # The SDK raises a bare Exception for out-of-range erosion options.
        for key in ("isym", "erosop", "iadj"):
            if key in values:
                values[key] = exact_integer(values[key], f"Contact {key}")
                if values[key] not in (0, 1):
                    raise FieldError(f"Contact {key} must be 0 or 1")
    for box, spec in (("saboxid", a), ("sbboxid", b), ("sboxid", a), ("mboxid", b)):
        if values.get(box) and (recipe == "eroding_surface_to_surface" or _code(spec) not in (2, 3, 5, 6)):
            raise FieldError(f"{box.upper()} needs that side as a part, part set or all, and is not "
                             "available for ERODING contacts")
    _check_cid(deck, cid, file)
    report = deck.references(any(_code(spec) in (0, 1, 4) for spec in (a, b)))
    plan_a = _plan_side(deck, a, allowed_a, "A", report)
    plan_b = _plan_side(deck, b, allowed_b, "B", report) if allowed_b is not None else None
    created: list[dict] = []
    target = file or deck.main
    with _contact_insertions(deck, target):
        fields = dict(values)
        fields[side_a], fields[type_a] = _allocate(deck, plan_a, "A", created, file=target)
        if plan_b is not None:
            fields[side_b], fields[type_b] = _allocate(deck, plan_b, "B", created, file=target)
        # PyDYNA emits characters, while a keyword file holds one byte per slot.
        # Route multilingual titles through KeywordDeck's target-file encoder.
        encoded_title = bool(title and not title.isascii())
        if cid is not None:
            heading = "" if encoded_title else title or ""
            keyword, fields = keyword + "_ID", {"cid": cid, "heading": heading, **fields}
        block = insert_card(deck, keyword, fields, file=target)[0]
        if encoded_title:
            deck.set(block, "heading", title)
    return {"keyword": keyword, "file": str(block.file.path), "line": block.line_number, "created_sets": created,
            "sides": {"a": [fields[side_a], fields[type_a]],
                      "b": [fields[side_b], fields[type_b]] if allowed_b is not None else None}}


__all__ = ["RECIPES", "SIDES", "SIDE_TYPES", "add_contact"]
