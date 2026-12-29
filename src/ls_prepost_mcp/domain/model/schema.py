"""Named-field layouts for keyword blocks.

A layout maps field names to exact positions (data line + columns) inside a block.
Two sources are used:

* built-in row specs for ``*NODE`` and plain ``*PART`` (one row per node / part);
* PyDYNA card schemas for keywords made of plain cards, option cards (``_TITLE``,
  ``_ID``, ``_MPP``, ...) and single card sets; for ``*SET_*_GENERAL`` / ``_COLUMN`` /
  ``_GENERATE_INCREMENT`` the PyDYNA data card is repeated per line (:mod:`set_rows`).

Every PyDYNA layout is self-checked: the text found at each computed position must
equal the value PyDYNA itself parsed. Any disagreement raises :class:`Unsupported`, so
an edit is never written to a guessed position. Callers can then fall back to
positional editing.
"""
from __future__ import annotations

import functools
import logging
import math
import re
import threading
import warnings
from collections.abc import Mapping

from . import lists, set_rows, tables, umat
from .blocks import Block
from .fields import (
    FieldError,
    FieldSlot,
    format_value,
    is_free_format,
    long_spans,
    parse_number,
    read_text,
    stray_text,
    write_text,
)
from .layouts import Column, FieldInfo, Layout, ParameterResolutionError, RowMap, Unsupported
from .parameters import classify_parameter_error, field_expression, reference, resolve_field
from .text import body, ending, is_blank

logger = logging.getLogger(__name__)
_REF_TOKEN = re.compile(r"<[^<>]*>|-?&[A-Za-z_][A-Za-z0-9_]*(?:[-+*/^][A-Za-z0-9_.&()]+)*")
NODE_FIELDS = (("nid", "int", 0, 8), ("x", "float", 8, 16), ("y", "float", 24, 16),
               ("z", "float", 40, 16), ("tc", "int", 56, 8), ("rc", "int", 64, 8))
PART_FIELDS = (("pid", "int"), ("secid", "int"), ("mid", "int"), ("eosid", "int"),
               ("hgid", "int"), ("grav", "int"), ("adpopt", "int"), ("tmid", "int"))


def _slot(line: str, index: int, offset: int, width: int, token: int) -> FieldSlot:
    return FieldSlot(index, offset, width, token if is_free_format(line) else None)


def _field_error_entry(block: Block, info: FieldInfo | None, cell: str, message: str, line_index: int) -> dict:
    stripped = cell.strip()
    ref = reference(stripped)
    return {
        "field": info.name if info is not None else "",
        "raw": stripped,
        "parameter": ref[1] if ref else stripped,
        "kind": classify_parameter_error(message),
        "message": message,
        "card": info.card if info is not None else None,
        "line": block.line_number + line_index,
    }


def _row_id(block: Block, line: str, index: int, slot: FieldSlot, field_name: str, card: str,
            lookup: Mapping[str, object] | None, errors: Mapping[str, str] | None) -> int:
    raw = read_text(line, slot)
    if ("&" in raw or "<" in raw) and field_expression(raw) is not None:
        info = FieldInfo(field_name, "int", slot, card)
        try:
            value = resolve_field(raw, lookup or {}, errors)
        except FieldError as error:
            raise ParameterResolutionError(
                f"{block.name} line {index}: {error}",
                candidate_fields=[info],
                field_errors=[_field_error_entry(block, info, raw, str(error), index)],
            ) from error
        if isinstance(value, float) and value.is_integer():
            return int(value)
        if isinstance(value, int) and not isinstance(value, bool):
            return value
        msg = f"{block.name} line {index} has no integer {field_name.upper()}"
        raise ParameterResolutionError(
            msg,
            candidate_fields=[info],
            field_errors=[_field_error_entry(block, info, raw, msg, index)],
        )
    try:
        value = parse_number(raw)
    except FieldError as error:
        raise Unsupported(f"{block.name} line {index}: {error}") from error
    if not isinstance(value, int):
        raise Unsupported(f"{block.name} line {index} has no integer {field_name.upper()}")
    return value


class DuplicateNodeID(Unsupported):
    """The block is ambiguous. Preserve the conflicting rows for a read-only audit."""

    def __init__(self, sites: dict[int, list[int]]):
        super().__init__(f"Duplicate node ID {next(iter(sites))} in one *NODE block")
        self.sites = sites


def _node_layout(block: Block, long: bool = False, lookup: Mapping[str, object] | None = None,
                 errors: Mapping[str, str] | None = None) -> Layout:
    spans = long_spans([w for _, _, _, w in NODE_FIELDS]) if long else [(o, w) for _, _, o, w in NODE_FIELDS]
    columns = [Column(n, k, o, w) for (n, k, _, _), (o, w) in zip(NODE_FIELDS, spans)]
    rows: dict[int, tuple[int, ...]] = {}
    duplicates: dict[int, list[int]] = {}
    for index, line in block.data():
        if is_blank(line):
            continue
        nid = _row_id(block, line, index, _slot(line, index, columns[0].offset, columns[0].width, 0),
                      "nid", "node", lookup, errors)
        if nid in rows:
            duplicates.setdefault(nid, [rows[nid][0]]).append(index)
        else:
            rows[nid] = (index,)
    if duplicates:
        raise DuplicateNodeID(duplicates)
    return Layout(block.name, rows=RowMap(block, [columns], ["node"], rows), key="nid", source="builtin")


def _part_layout(block: Block, long: bool = False, lookup: Mapping[str, object] | None = None,
                 errors: Mapping[str, str] | None = None) -> Layout:
    width = 20 if long else 10
    template = [[Column("heading", "str", 0, 80)],
                [Column(n, k, width * t, width) for t, (n, k) in enumerate(PART_FIELDS)]]
    data = [(i, line) for i, line in block.data()]
    while data and is_blank(data[-1][1]):
        data.pop()
    if len(data) % 2:
        raise Unsupported("*PART block does not consist of heading/card line pairs")
    rows: dict[int, tuple[int, ...]] = {}
    for (h_index, _), (c_index, line) in zip(data[0::2], data[1::2]):
        pid = _row_id(block, line, c_index, _slot(line, c_index, 0, width, 0),
                      "pid", "card1", lookup, errors)
        rows[pid] = (h_index, c_index)
    return Layout(block.name, rows=RowMap(block, template, ["heading", "card1"], rows), key="pid", source="builtin")


BUILTIN_KEYWORDS = frozenset({"*KEYWORD", "*END", "*TITLE", "*COMMENT", "*NODE", "*PART", "*LOAD_SEGMENT"})


@functools.lru_cache(maxsize=None)
def recognized(name: str) -> bool:
    """Whether the engine knows keyword ``name`` (builtin layout or a PyDYNA class).

    Unknown keywords cannot be scanned for references, so callers treat them as unchecked.
    """
    if (name in BUILTIN_KEYWORDS or name.startswith(("*PARAMETER", "*INCLUDE")) or umat.is_umat(name)
            or lists.is_define_table(name) or lists.is_list_set(name) or lists.is_curve(name)):
        return True
    try:
        _pydyna_class(name)
    except Unsupported:
        return False
    return True


def _pydyna_class(name: str) -> tuple[type, str]:
    try:
        from ansys.dyna.core import keywords
        from ansys.dyna.core.keywords.keyword_classes.type_mapping import TypeMapping
    except ImportError as error:  # optional dependency
        raise Unsupported("PyDYNA (ansys-dyna-core) is required for named fields of this keyword") from error
    tokens = name.split("_")
    while tokens:
        type_name = TypeMapping.get("_".join(tokens))
        if type_name is not None:
            return getattr(keywords, type_name), "_".join(tokens)
        tokens = tokens[:-1]
    raise Unsupported(f"PyDYNA has no definition for {name}")


def _kind(python_type: type) -> str:
    return "int" if python_type is int else "float" if python_type is float else "str"


class _SeriesLine:
    """One data line of a PyDYNA SeriesCard: values ``start .. start + count - 1``."""

    def __init__(self, series: object, start: int, count: int) -> None:
        self.series, self.start, self.count = series, start, count


def _series_lines(card: object) -> list[tuple[str, object]]:
    import dataclasses
    if dataclasses.is_dataclass(card._type):
        raise Unsupported("Structured series cards are not supported for named fields yet")
    total, per = len(card), int(card._fields_per_card)
    return [(card._name.lower(), _SeriesLine(card, start, min(per, total - start))) for start in range(0, total, per)]


def _arrange(cards: list[object], active_options: set[str]) -> list[tuple[str, object]]:
    """Active plain cards in file order: pre-options (outermost first), main, post-options."""
    pre: list[tuple[int, list[tuple[str, object]]]] = []
    post: list[tuple[int, list[tuple[str, object]]]] = []
    main: list[tuple[str, object]] = []
    for number, card in enumerate(cards, 1):
        kind = type(card).__name__
        if kind == "Card":
            if card.active:
                main.append((f"card{number}", card))
        elif kind == "OptionCardSet":
            spec = card._option_spec
            if spec.name not in active_options:
                continue
            inner = []
            for sub in card._cards:
                if type(sub).__name__ != "Card":
                    raise Unsupported(f"Option {spec.name} contains {type(sub).__name__} cards")
                if sub.active:
                    inner.append((spec.name.lower(), sub))
            placement = str(spec.position.placement.value)
            (pre if placement == "pre" else post).append((spec.position.index, inner))
        elif kind == "CardSet":
            items = card._base_items
            if len(items) != 1:
                raise Unsupported(f"{len(items)} repeated card sets in one block")
            main.extend(_arrange(items[0]._cards, active_options))
        elif kind == "SeriesCard":
            if card.active:
                main.extend(_series_lines(card))
        elif getattr(card, "active", True):
            raise Unsupported(f"Active {kind} cards are not supported for named fields yet")
    ordered = [c for _, group in sorted(pre, key=lambda p: -p[0]) for c in group]
    ordered += main
    ordered += [c for _, group in sorted(post, key=lambda p: p[0]) for c in group]
    return ordered


def _ordered_cards(keyword: object) -> list[tuple[str, object]]:
    return _arrange(keyword._cards, set(getattr(keyword, "_active_options", set())))


def title_alias(name: str) -> str:
    """Keyword name as PyDYNA should read it.

    *CONTACT_..._TITLE is read by LS-DYNA like _ID (first line CID, HEADING): with CID 77 on
    that line the R11 solver reports contact interface ID 77. The manual lists only ID.
    """
    if name.startswith("*CONTACT_") and "_ID_" not in name:
        if name.endswith("_TITLE"):
            return name.removesuffix("_TITLE") + "_ID"
        if name.endswith("_TITLE_MPP"):
            return name.removesuffix("_TITLE_MPP") + "_ID_MPP"
    return name


def pydyna_title(block: Block, long: bool) -> str:
    """Keyword line for PyDYNA: upper case, ``+`` when the block is in long format."""
    keyword = block.keyword
    text = title_alias(keyword.name) + ("+" if long else "") + ((" " + keyword.extra) if keyword.extra else "")
    return text + ending(block.lines[0])


def _parser_line(block: Block, index: int, long: bool) -> str:
    """Protect literal commas in CONTACT CID/HEADING without touching the original field cells."""
    line = block.lines[index]
    if ("," not in line or not block.name.startswith("*CONTACT_") or
            not title_alias(block.name).endswith(("_ID", "_ID_MPP")) or block.data()[0][0] != index):
        return line
    width = 20 if long else 10
    # In fixed width only the text after the CID is a heading. In CSV the
    # first delimiter separates CID from the remainder of the line.
    start = line.index(",") + 1 if "," in line[:width] else width
    return line[:start] + line[start:].replace(",", "_")


def _substituted_text(block: Block, indices: list[int], lookup: Mapping[str, object],
                      slots: dict[int, list[FieldInfo]] | None, long: bool = False,
                      errors: Mapping[str, str] | None = None,
                      candidate_fields: list[FieldInfo] | None = None) -> str:
    """Text of the selected block lines for PyDYNA.

    The keyword line is upper-cased (PyDYNA matches titles case-sensitively) and
    ``&name`` references are blanked (first pass) or replaced by their values. The
    result is only parsed, never written back.
    """
    out = []
    field_errors: list[dict] = []
    for index in indices:
        if index == -1:
            out.append("\n")  # placeholder for an option-only card that the block does not have
            continue
        if index == 0:
            out.append(pydyna_title(block, long))
            continue
        line = _parser_line(block, index, long)
        if line.startswith("$") or ("&" not in line and "<" not in line):
            out.append(line)
            continue
        if slots is None or index not in slots:
            # first pass: no value yet; PyDYNA reads an empty comma field but not one of spaces
            blank = (lambda m: "") if is_free_format(line) else (lambda m: " " * len(m.group(0)))
            out.append(_REF_TOKEN.sub(blank, line))
            continue
        new = line
        for info in slots[index]:
            if info.kind == "str":
                continue
            slot = info.slot
            cell = read_text(new, slot)
            if field_expression(cell) is None:
                continue
            try:
                value = resolve_field(cell, lookup, errors)
            except FieldError as error:
                field_errors.append(_field_error_entry(block, info, cell, str(error), index))
                continue
            if not isinstance(value, (int, float)):
                field_errors.append(_field_error_entry(
                    block, info, cell, f"Parameter expression {cell.strip()!r} has no numeric value", index))
                continue
            text, _ = format_value(value, slot.width if slot.token is None else 40)
            new = write_text(new, slot, text)
        out.append(new)
    if field_errors:
        first = field_errors[0]
        raise ParameterResolutionError(
            f"Parameter expression {first['raw']!r}: {first['message']}",
            candidate_fields=candidate_fields or [],
            field_errors=field_errors,
        )
    return "".join(out)


def _load(cls: type, text: str) -> object:
    keyword = cls()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        try:
            keyword.loads(text)
        except Exception as error:  # PyDYNA raises many exception types on malformed input
            raise Unsupported(f"PyDYNA could not parse the block: {error}") from error
    return keyword


def _same(text: str, expected: object, kind: str, default: object, lookup: Mapping[str, object],
          slot: FieldSlot) -> bool:
    stripped = text.strip()
    if not stripped:
        return expected is None or expected == default or (isinstance(expected, float) and math.isnan(expected))
    if kind == "str":
        return str(expected or "").strip() == stripped
    try:
        if field_expression(stripped):
            # PyDYNA parses a width-limited substitution. Verify that exact input here.
            # The deck still resolves the original expression at its full precision.
            resolved = resolve_field(stripped, lookup)
            rendered, _ = format_value(resolved, slot.width if slot.token is None else 40)
            value = parse_number(rendered)
        else:
            value = parse_number(stripped)
    except (KeyError, TypeError, FieldError):
        return False
    if expected is None:
        return value == 0  # PyDYNA reads 0 in optional ID/link fields (e.g. LCID) as "not set"
    if value is None:
        return False
    return math.isclose(float(value), float(expected), rel_tol=1e-9, abs_tol=1e-30)


_TABLE_CARDS = {"TableCard", "TableCardGroup", "TextCard"}


class _ExtraLines(Unsupported):
    def __init__(self, lines: int, cards: int) -> None:
        super().__init__(f"{lines} data lines but PyDYNA expects {cards} cards")
        self.cards = cards


def _chunk_fields(cls: type, block: Block, lookup: Mapping[str, object],
                  chunk: list[tuple[int, str]], long: bool = False,
                  omit: int | None = None,
                  errors: Mapping[str, str] | None = None) -> tuple[list[FieldInfo], list[str]]:
    """Fields of one card instance (``chunk`` = its data lines), self-checked against PyDYNA.

    ``omit``: index of a PyDYNA card the block does not have (an option-only ID card that
    PyDYNA reads unconditionally); PyDYNA gets a blank line in its place.
    """
    data_indices = [i for i, _ in chunk]
    if omit is None:
        indices = [0] + data_indices
    else:
        indices = [0] + data_indices[:omit] + [-1] + data_indices[omit:]

    def build(keyword: object) -> tuple[list[FieldInfo], list[str], list[tuple[object, int]], list]:
        cards = _ordered_cards(keyword)
        if omit is not None:
            cards = cards[:omit] + cards[omit + 1:]
        if len(chunk) > len(cards):
            raise _ExtraLines(len(chunk), len(cards))
        infos, sources, coverage = [], [], []
        for (card_name, card), (index, line) in zip(cards, chunk):
            line = _parser_line(block, index, long)
            if isinstance(card, _SeriesLine):
                series = card.series
                width = 20 if long else int(series._element_width)
                coverage.append((card_name, index, [(j * width, width) for j in range(card.count)], True))
                kind = _kind(series._type)
                for j in range(card.count):
                    slot = _slot(line, index, j * width, width, j)
                    infos.append(FieldInfo(f"{card_name}{card.start + j + 1}", kind, slot, card_name))
                    sources.append((series, card.start + j))
                continue
            schemas = card._schema.fields
            spans = long_spans([s.width for s in schemas]) if long else [(s.offset, s.width) for s in schemas]
            # A card holding one text field (title/heading) is never comma separated: commas are text.
            title_card = len(schemas) == 1 and _kind(schemas[0].type) == "str"
            if not title_card:  # one text field: commas and any column are part of the text
                coverage.append((card_name, index, list(spans), None))
            seen: dict[str, int] = {}
            for token, (schema, (offset, width)) in enumerate(zip(schemas, spans)):
                name = schema.name.lower()
                if name.startswith("unused"):
                    continue  # ignored by LS-DYNA; PyDYNA does not keep its text
                seen[name] = seen.get(name, 0) + 1
                if seen[name] > 1:
                    name = f"{name}_{seen[name]}"  # PyDYNA repeats some names (x/y/z curve IDs)
                slot = FieldSlot(index, offset, width) if title_card else _slot(line, index, offset, width, token)
                if name == "heading" and slot.token == 1 and line != block.lines[index]:
                    slot = FieldSlot(index, line.index(",") + 1, width)
                infos.append(FieldInfo(name, _kind(schema.type), slot, card_name, schema.default))
                sources.append((card, token))
        return infos, [name for name, _ in cards[len(chunk):]], sources, coverage

    first, _, _, _ = build(_load(cls, _substituted_text(block, indices, lookup, None, long)))
    slots: dict[int, list[FieldInfo]] = {}
    for info in first:
        slots.setdefault(info.slot.line, []).append(info)
    infos, missing, sources, coverage = build(
        _load(cls, _substituted_text(block, indices, lookup, slots, long, errors=errors, candidate_fields=first)))
    for card_name, index, spans, tolerant in coverage:
        stray = stray_text(_parser_line(block, index, long), spans, long, tolerant)
        if stray:
            raise Unsupported(f"Text outside the fields of {card_name} on line {index} ({stray[:40]!r}): "
                              "the PyDYNA cards do not match this block")
    for info, (card, position) in zip(infos, sources):
        if type(card).__name__ == "SeriesCard":
            expected = card[position] if position < len(card) else None
        else:
            expected = card._values[position] if position < len(card._values) else None
        text = read_text(_parser_line(block, info.slot.line, long), info.slot)
        if _comma_title(card, text, expected):
            continue  # PyDYNA cuts a title at its first comma; the engine keeps the whole title line
        if not _same(text, expected, info.kind, info.default, lookup, info.slot):
            raise Unsupported(f"Layout self-check failed for {info.name!r} on line {info.slot.line} "
                              f"({text!r} vs PyDYNA {expected!r})")
    return infos, missing


def _comma_title(card: object, text: str, expected: object) -> bool:
    """A one-text-field (title) card whose PyDYNA value is the text before the first comma."""
    fields = getattr(getattr(card, "_schema", None), "fields", None)
    if not fields or len(fields) != 1 or _kind(fields[0].type) != "str" or "," not in text:
        return False
    return str(expected or "").strip() == text.split(",", 1)[0].strip()


# Keywords whose ID/TITLE card exists only with the _ID/_TITLE option (LS-DYNA manual) while PyDYNA
# reads it unconditionally (ansys/pydyna#1347). Plain blocks are read without that card.
OPTION_ONLY_ID = (
    "*AIRBAG_PARTICLE", "*ALE_COUPLING_NODAL_DRAG", "*ALE_COUPLING_NODAL_PENALTY", "*ALE_FAIL_SWITCH_MMG",
    "*ALE_FSI_SWITCH_MMG", "*ALE_STRUCTURED_FSI", "*CONSTRAINED_BEAM_IN_SOLID", "*CONSTRAINED_GENERALIZED_WELD",
    "*CONSTRAINED_NODE_SET",  # CNSID card only with ID (R17 Vol I 10-162)
    "*CONSTRAINED_LAGRANGE_IN_SOLID", "*CONSTRAINED_LOCAL", "*CONSTRAINED_SHELL_IN_SOLID",
    "*CONSTRAINED_SOLID_IN_SOLID", "*CONSTRAINED_SPOTWELD", "*CONTACT_GUIDED_CABLE",
    "*DEFINE_ADAPTIVE_SOLID_TO_DES", "*DEFINE_ADAPTIVE_SOLID_TO_SPH", "*DEFINE_SPH_DE_COUPLING",
    "*INTERFACE_COMPONENT", "*LOAD_ALE_CONVECTION", "*LOAD_NURBS_SHELL", "*LOAD_SEGMENT_NONUNIFORM",
    "*LOAD_SEGMENT_SET_NONUNIFORM", "*LOAD_SHELL",
)


def _id_card(keyword: object) -> tuple[int, bool] | None:
    """``(index, has_title)`` of the first card holding only an ID (optionally with a title/heading)."""
    for index, (_, card) in enumerate(_ordered_cards(keyword)):
        if isinstance(card, _SeriesLine):
            continue
        names = [s.name.lower() for s in card._schema.fields if not s.name.lower().startswith("unused")]
        if names and names[0].endswith("id") and len(names) <= 2 and names[1:] in ([], ["title"], ["heading"]):
            return index, len(names) == 2
    return None


def _leading_id_card(keyword: object) -> bool:
    found = _id_card(keyword)
    return found is not None and found[0] == 0


# Option cards that LS-DYNA defines and PyDYNA lacks, placed around the PyDYNA cards.
# (keyword prefix, option) -> (position, cards); "first" precedes the PyDYNA cards, "after" cards follow
# them in this table's order. *CONSTRAINED_JOINT (R11 Vol I 10-54..10-58, R17 10-62): [ID], card 1,
# [PARM card of MOTOR/GEARS/RACK_AND_PINION/PULLEY/SCREW], [LOCAL], [FAILURE x2].
SYNTHETIC_OPTIONS = {
    ("*CONSTRAINED_JOINT_", "ID"): ("first", ((("jid", "int", 0, 10), ("heading", "str", 10, 70)),)),
    ("*CONSTRAINED_JOINT_", "LOCAL"): ("after", ((("raid", "int", 0, 10), ("lst", "int", 10, 10)),)),
    ("*CONSTRAINED_JOINT_", "FAILURE"): ("after", (
        (("cid", "int", 0, 10), ("tfail", "float", 10, 10), ("coupl", "float", 20, 10)),
        tuple((name, "float", 10 * i, 10) for i, name in enumerate(("nxx", "nyy", "nzz", "mxx", "myy", "mzz"))))),
}


def _synthetic(block: Block, base: str) -> dict[str, tuple]:
    tokens = [token for token in block.name[len(base):].split("_") if token]
    return {token: spec for (prefix, option), spec in SYNTHETIC_OPTIONS.items()
            for token in tokens if token == option and base.startswith(prefix)}


def _split_synthetic(block: Block, data: list[tuple[int, str]], synthetic: dict[str, tuple],
                     long: bool, pydyna_cards: int) -> tuple[list[tuple[int, str]], list[FieldInfo]]:
    """Remove the synthesised option lines from ``data`` and describe their fields.

    ``pydyna_cards`` is the number of PyDYNA cards; "after" cards are counted from the front, so a
    blank last card (all defaults) is still found.
    """
    if long:
        raise Unsupported(f"{block.name}: long format with synthesised option cards is not supported")
    lines, infos = list(data), []
    for wanted in ("first", "after"):
        for option, (position, cards) in synthetic.items():
            if position != wanted:
                continue
            for number, fields in enumerate(cards):
                at = 0 if position == "first" else pydyna_cards
                if len(lines) <= at:
                    raise Unsupported(f"{block.name}: the {option} card is missing")
                index, line = lines.pop(at)
                stray = stray_text(line, [(offset, width) for _, _, offset, width in fields], tolerant=False)
                if stray and not any(kind == "str" for _, kind, _, _ in fields):
                    raise Unsupported(f"{block.name}: text outside the {option} card on line {index} ({stray[:40]!r})")
                free = is_free_format(line)
                card = option.lower() + (str(number + 1) if number else "")
                for token, (name, kind, offset, width) in enumerate(fields):
                    infos.append(FieldInfo(name, kind, FieldSlot(index, offset, width, token if free else None), card))
    return lines, infos


def _omitted_id_card(block: Block, cls: type, base: str, long: bool) -> int | None:
    """Index of the PyDYNA ID card to skip for a plain block of an OPTION_ONLY_ID keyword."""
    if not base.startswith(OPTION_ONLY_ID):
        return None
    tokens = {token for token in block.name[len(base):].split("_") if token}
    if tokens & {"ID", "TITLE"}:
        return None
    found = _id_card(_load(cls, pydyna_title(block, long)))
    return None if found is None else found[0]


def _check_options(block: Block, cls: type, base: str, long: bool, synthetic: set[str] = frozenset()) -> None:
    """Every keyword-name token after the PyDYNA class name must be an option PyDYNA knows."""
    suffix = [token for token in title_alias(block.name)[len(base):].split("_") if token and token not in synthetic]
    if not suffix:
        return
    probe = _load(cls, pydyna_title(block, long))
    known = {token for option in getattr(probe, "_active_options", set()) for token in str(option).split("_")}
    unknown = [token for token in suffix if token not in known]
    found = _id_card(probe)
    if found is not None and (unknown == ["ID"] or (unknown == ["TITLE"] and found[1])):
        unknown = []  # PyDYNA keeps the option-only ID/TITLE card unconditionally (ansys/pydyna#1347)
    if unknown:
        raise Unsupported(f"PyDYNA {base} has no option {'_'.join(unknown)}; its cards would be misplaced")


def _pydyna_layout(block: Block, lookup: Mapping[str, object], long: bool = False,
                   errors: Mapping[str, str] | None = None) -> Layout:
    cls, base = _pydyna_class(block.name)
    if _TABLE_CARDS & {type(card).__name__ for card in cls()._cards}:
        return tables.table_layout(block, cls, base, long=long, title=pydyna_title(block, long))
    synthetic = _synthetic(block, base)
    _check_options(block, cls, base, long, set(synthetic))
    data = [(i, line) for i, line in block.data()]
    extra_infos: list[FieldInfo] = []
    if synthetic:
        cards = sum(1 for card in _load(cls, pydyna_title(block, long))._cards if getattr(card, "active", True))
        data, extra_infos = _split_synthetic(block, data, synthetic, long, cards)
    while data and is_blank(data[-1][1]):
        data.pop()
    omit = _omitted_id_card(block, cls, base, long)
    try:
        infos, missing = _chunk_fields(cls, block, lookup, data, long, omit=omit, errors=errors)
        return Layout(block.name, fields=extra_infos + infos, source="pydyna", missing_cards=missing)
    except _ExtraLines as extra:
        size = extra.cards
        if size == 0 or len(data) % size or synthetic:
            raise
    # Several instances of the keyword cards follow one keyword line (e.g. many vectors).
    result = Layout(block.name, key="instance", source="pydyna")
    count = len(data) // size
    templates: dict[bool, list[FieldInfo]] = {}  # free format? -> fields of a fully self-checked row
    for number, begin in enumerate(range(0, len(data), size), 1):
        chunk = data[begin:begin + size]
        if size == 1 and number % SELF_CHECK_EVERY and number != count:
            fast = _from_template(templates.get(is_free_format(chunk[0][1])), chunk[0], long)
            if fast is not None:
                result.rows[number] = fast
                continue
        infos, missing = _chunk_fields(cls, block, lookup, chunk, long, omit=omit, errors=errors)
        if missing:
            raise Unsupported(f"Instance {number} of {block.name} has a different card count")
        if size == 1:
            templates[is_free_format(chunk[0][1])] = infos
        result.rows[number] = infos
    return result


# One-line instances (*INITIAL_VELOCITY_NODE with 564000 rows): PyDYNA parsing every row took
# about 400 s per layout. Rows shaped like an already self-checked row (same format, no parameter
# reference, no text outside its fields) reuse its field positions; every SELF_CHECK_EVERY-th row
# and the last row still get the full PyDYNA self-check.
SELF_CHECK_EVERY = 1000


def _from_template(template: list[FieldInfo] | None, row: tuple[int, str], long: bool) -> list[FieldInfo] | None:
    if not template:
        return None
    index, line = row
    if "&" in body(line) or "<" in body(line):
        return None
    spans = [(info.slot.offset, info.slot.width) for info in template]
    if stray_text(line, spans, long, None):
        return None
    infos = [FieldInfo(info.name, info.kind, FieldSlot(index, info.slot.offset, info.slot.width, info.slot.token),
                       info.card, info.default) for info in template]
    for info in infos:  # every numeric cell must read as a number, as the full self-check requires
        if info.kind != "str":
            try:
                parse_number(read_text(line, info.slot).strip())
            except FieldError:
                return None
    return infos


def _title_layout(block: Block) -> Layout:
    data = [(i, line) for i, line in block.data() if not is_blank(line)]
    if not data:
        raise Unsupported("*TITLE has no title line")
    title = FieldInfo("title", "str", FieldSlot(data[0][0], 0, 80), "title")
    return Layout(block.name, fields=[title], source="builtin")


def _include_layout(block: Block) -> Layout:
    """File-name fields of ``*INCLUDE`` (one per line) and ``*INCLUDE_TRANSFORM`` / ``_AUTO_OFFSET`` (card 1)."""
    data = [(i, line) for i, line in block.data() if not is_blank(line)]
    if any(body(line).rstrip().endswith(" +") for _, line in data):
        raise Unsupported("Include names continued with ' +' need positional editing")
    if block.name != "*INCLUDE":
        data = data[:1]
    infos = [FieldInfo("filename", "str", FieldSlot(index, 0, 80), "filename") for index, _ in data]
    if len(infos) == 1:
        return Layout(block.name, fields=infos, source="builtin-include")
    return Layout(block.name, rows={n: [info] for n, info in enumerate(infos, 1)}, key="row", source="builtin-include")


def layout(block: Block, lookup: Mapping[str, object], deck_format: str = "standard",
           errors: Mapping[str, str] | None = None) -> Layout:
    """Return the named-field layout of ``block`` or raise :class:`Unsupported`."""
    if block.kind != "keyword" or block.keyword is None:
        raise Unsupported("Not a keyword block")
    if any("BEGIN PGP MESSAGE" in line for line in block.lines):
        raise Unsupported("Encrypted block: content cannot be read or edited")
    fmt = block_format(block, deck_format)
    if fmt == "i10":
        raise Unsupported("i10 format blocks support positional editing only")
    long = fmt == "long"
    if block.name == "*NODE":
        return _node_layout(block, long, lookup, errors)
    if block.name == "*PART":
        return _part_layout(block, long, lookup, errors)
    if block.name == "*TITLE":
        return _title_layout(block)
    if block.name in ("*INCLUDE", "*INCLUDE_TRANSFORM", "*INCLUDE_AUTO_OFFSET"):
        return _include_layout(block)
    if umat.is_umat(block.name):
        return umat.umat_layout(block, lookup, long)
    if lists.is_define_table(block.name):
        return lists.define_table_layout(block, long)
    if block.name == "*LOAD_SEGMENT":
        return lists.load_segment_layout(block, long)
    if block.name == "*INTEGRATION_SHELL":
        return lists.integration_shell_layout(block, long)
    if block.name == "*BOUNDARY_FLUX_SEGMENT":
        return lists.flux_segment_layout(block, long)
    base, titled = lists.base_name(block.name)
    if set_rows.is_row_set(base):
        return set_rows.row_set_layout(block, _pydyna_class(base)[0], base, titled, long)
    if lists.is_list_set(block.name) or lists.is_curve(block.name):
        try:
            headers = lists.header_fields(block, long)
        except FieldError as error:
            raise Unsupported(str(error)) from error
        return Layout(block.name, fields=[FieldInfo(n, k, slot, card) for n, k, slot, card in headers],
                      source="builtin-list")
    if block.name.startswith("*CONTACT"):
        for _, line in block.data():
            if body(line).startswith("&"):
                first = line.partition(",")[0] if is_free_format(line) else line[:20 if long else 10]
                if not _REF_TOKEN.fullmatch(first.strip()):
                    raise Unsupported("MPP continuation cards starting with '&' need positional editing")
    return _pydyna_layout(block, lookup, long, errors=errors)


def block_format(block: Block, deck_format: str = "standard") -> str:
    """``standard``, ``long`` or ``i10`` for one block (its ``+``/``-``/``%`` flag overrides the deck)."""
    flag = block.keyword.flag if block.keyword else ""
    return {"-": "standard", "+": "long", "%": "i10"}.get(flag, deck_format)


__all__ = ["FieldInfo", "Layout", "ParameterResolutionError", "Unsupported", "block_format", "layout", "pydyna_title",
           "recognized", "warm_up"]


def warm_up(background: bool = True) -> threading.Thread | None:
    """Import PyDYNA keyword classes before the first named-field request.

    The first import takes roughly 15-20 s (thousands of keyword modules). Call this when
    a server starts; a later import on another thread waits for it instead of repeating it.
    """
    def load() -> None:
        try:
            import ansys.dyna.core.keywords  # noqa: F401
            from ansys.dyna.core.keywords.keyword_classes.type_mapping import TypeMapping  # noqa: F401
        except ImportError:
            logger.info("PyDYNA not installed; named fields fall back to builtin layouts only")

    if not background:
        load()
        return None
    thread = threading.Thread(target=load, name="pydyna-warm-up", daemon=True)
    thread.start()
    return thread
