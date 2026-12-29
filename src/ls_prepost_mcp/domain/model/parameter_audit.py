"""Read-only audit of numeric parameter uses against the deck's actual per-file scope."""

from __future__ import annotations

import math

from .deck import KeywordDeck
from .fields import FieldError, read_text
from .layouts import ParameterResolutionError, RowMap, Unsupported
from .parameters import classify_parameter_error, field_expression, parse_definitions, reference
from .text import is_comment


def _fields(layout, marked):
    """Build field objects only for rows containing potential expressions."""
    for info in layout.fields:
        if info.slot.line in marked:
            yield None, info
    rows = layout.rows
    if isinstance(rows, RowMap):
        keys = (key for key, indices in rows.lines() if any(index in marked for index in indices))
    else:
        keys = iter(rows)
    for key in keys:
        for info in rows[key]:
            if info.slot.line in marked:
                yield key, info


def _validate(deck, block, raw, kind):
    value = deck.resolve_parameter_text(block, raw)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise FieldError("Parameter value must be a finite number for a numeric field")
    if kind == "int" and isinstance(value, float) and not value.is_integer():
        raise FieldError("Parameter value must be an integer for an integer field")


def audit(deck: KeywordDeck, include_mesh: bool) -> tuple[int, list[dict], list[str]]:
    """Return total, a bounded source sample and unread blocks. Never treat a title as a field."""
    count = 0
    sample = []
    unread = []
    for block in deck.iter_blocks():
        if block.name.startswith("*PARAMETER"):
            # Malformed names are omitted from deck.parameters, but still need a physical site.
            for index, line in block.data():
                _, problems = parse_definitions(block.name, [(index, line)], long=deck._long(block))
                for problem in problems:
                    count += 1
                    if len(sample) < 50:
                        sample.append({"file": str(block.file.path), "keyword": block.name,
                                       "line": block.line_number + index, "row": None, "field": "name",
                                       "raw": line.strip(), "kind": "parameter_error", "message": problem})
            continue
        if block.name.startswith("*INCLUDE"):
            continue
        if not include_mesh and (block.name == "*NODE" or block.name.startswith("*ELEMENT_")):
            continue
        marked = {i for i, line in enumerate(block.lines)
                  if i and ("&" in line or "<" in line) and not is_comment(line)}
        if not marked:
            continue
        site = {"file": str(block.file.path), "keyword": block.name}
        try:
            layout = deck.layout(block)
        except ParameterResolutionError as exc:
            for detail in exc.field_errors:
                count += 1
                if len(sample) < 50:
                    sample.append({**site, "row": None, **detail})
            if not exc.field_errors:
                unread.append(f"Parameter fields not read in {block.name} ({block.file.path}:{block.line_number})")
            continue
        except (Unsupported, FieldError):
            unread.append(f"Parameter fields not read in {block.name} ({block.file.path}:{block.line_number})")
            continue
        for row, info in _fields(layout, marked):
            if info.kind == "str":
                continue
            raw = read_text(block.lines[info.slot.line], info.slot).strip()
            if field_expression(raw) is None:
                continue
            try:
                _validate(deck, block, raw, info.kind)
            except (FieldError, ArithmeticError) as exc:
                count += 1
                if len(sample) < 50:
                    ref = reference(raw)
                    entity = {"pid": "part", "nid": "node", "eid": "element"}.get(layout.key)
                    identity = {"entity": entity, "id": row} if entity and type(row) is int and row > 0 else {}
                    sample.append({**site, **identity, "line": block.line_number + info.slot.line, "row": row,
                                   "field": info.name, "card": info.card, "raw": raw,
                                   "parameter": ref[1] if ref else raw,
                                   "kind": classify_parameter_error(str(exc)), "message": str(exc)})
    return count, sample, unread
