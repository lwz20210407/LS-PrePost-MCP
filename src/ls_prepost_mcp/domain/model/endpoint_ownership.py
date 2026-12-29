"""Shared Part definitions and checked endpoint ownership for keyword selections."""

import numpy as np

from .fields import FieldError


def _uid(value):
    return (
        int(value)
        if isinstance(value, (int, np.integer)) and not isinstance(value, (bool, np.bool_)) and value > 0
        else None
    )


def keyword_part_rows(deck, info):
    """Complete the Part inventory from the same loaded snapshot, including explicit PART_CONTACT."""
    parts = [dict(row, source="model_info") for row in info["parts"]]
    contacts = {}
    for block in deck.blocks("*PART_CONTACT"):
        if block.name != "*PART_CONTACT":
            raise ValueError("Unsupported *PART_CONTACT variant")
        ids = {key: _uid(deck.get(block, key).value) for key in ("pid", "mid", "secid")}
        if None in ids.values() or ids["pid"] in contacts:
            raise ValueError("Invalid or duplicate *PART_CONTACT identity")
        contacts[ids["pid"]] = dict(
            **ids,
            keyword=block.name,
            heading=deck.get(block, "title").value,
            file=str(block.file.path),
            line=block.line_number,
            source="KeywordDeck.get",
        )
    # If the upstream overview also supplies this card, bind it to the
    # actual declaration and keep just one copy. Never overwrite a collision.
    for row in parts:
        if row["keyword"] != "*PART_CONTACT":
            continue
        match = contacts.pop(row["pid"], None)
        if not match or any(row.get(k) != match[k] for k in ("mid", "secid", "file", "line")):
            raise ValueError("Inconsistent *PART_CONTACT declaration")
    parts.extend(contacts.values())
    if len({row["pid"] for row in parts}) != len(parts):
        raise ValueError("Duplicate Part IDs cannot be identified unambiguously")
    return parts


def _endpoint_table(deck, info, definitions, node_ids, family):
    """Read only ordinary two-endpoint connectivity through the shared keyword layouts."""
    keyword = "*ELEMENT_" + family.upper()
    section_kind = "*SECTION_" + family.upper()
    rows, seen = [], set()
    for block in deck.blocks(keyword):
        if block.name != keyword:
            raise ValueError(f"Only plain {keyword} endpoint connectivity is supported")
        for row in deck.layout(block).rows:
            values = tuple(_uid(deck.get(block, k, row=row).value) for k in ("eid", "pid", "n1", "n2"))
            eid, pid, _, _ = values
            if None in values or eid in seen or pid not in definitions:
                raise ValueError(f"Invalid {family} ID, Part or endpoint")
            rows.append(values)
            seen.add(eid)
    if not rows or len(rows) != info["elements"].get(keyword):
        raise ValueError(f"Incomplete {family} endpoint inventory")
    sections = {}
    for section in info["sections"]:
        sections.setdefault(section.get("secid"), []).append(section["keyword"].removesuffix("_TITLE"))
    for pid in {row[1] for row in rows}:
        secid = _uid(definitions[pid].get("secid"))
        if secid is None or sections.get(secid) != [section_kind]:
            raise ValueError(f"{family.title()} Part requires a unique {family} section")
    table = np.asarray(rows, dtype=np.int64)
    if not np.isin(table[:, 2:], node_ids).all():
        raise ValueError(f"{family.title()} references missing endpoint node")
    return table[:, 0], table[:, 1], table[:, 2:]


def part_endpoints(deck, parts, node_ids):
    """Reject ambiguous endpoint connectivity before an edit can silently narrow a Part."""
    from .operations import inspect_loaded_deck

    families = []
    for family in ("beam", "discrete"):
        keyword = "*ELEMENT_" + family.upper()
        blocks = deck.blocks(keyword + "*")
        if any(block.name != keyword for block in blocks):
            raise FieldError(f"Only plain {keyword} endpoint connectivity is supported")
        if blocks:
            families.append(family)
    if not families:
        return []
    info = inspect_loaded_deck(deck)
    try:
        definitions = {row["pid"]: row for row in keyword_part_rows(deck, info)}
        selected = []
        for family in families:
            _, owners, conn = _endpoint_table(deck, info, definitions, node_ids, family)
            selected.append(conn[np.isin(owners, parts)].ravel())
        return selected
    except (ValueError, KeyError, OverflowError) as error:
        raise FieldError(f"Part endpoint selection is unverified: {error}") from error
