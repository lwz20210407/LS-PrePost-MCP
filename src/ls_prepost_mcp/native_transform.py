"""Admission and round-trip identity for native *INCLUDE_TRANSFORM instances.

The keyword engine owns paths and lexical parsing. LS-PrePost alone applies the
transforms. Never infer transformed node IDs from the unexpanded keyword deck.
"""
import re
from collections import defaultdict
from math import isfinite
from pathlib import Path

from .domain.model.blocks import SourceFile
from .domain.model.fields import FieldSlot, is_free_format, parse_number, read_text
from .domain.model.includes import identity

TRANSFORM = "*INCLUDE_TRANSFORM"
GEOMETRY_KEYS = ("node_ids", "coordinates", "connectivity", "part_membership")


def _fields(line, count):
    free = is_free_format(line)
    if (free and any(t.strip() for t in line.split(",")[count:])) or (not free and line[count * 10:].strip()):
        raise ValueError("Unexpected trailing transformation fields")
    return [read_text(line, FieldSlot(0, i * 10, 10, i if free else None)).strip() for i in range(count)]


def _integer(text):
    if not text:
        return 0
    if not text.lstrip("+-").isascii() or not text.lstrip("+-").isdigit():
        raise ValueError("Transformation IDs and offsets must be literal integers")
    return int(text)


def _number(text):
    number = parse_number(text)
    if number is None or not isfinite(number):
        raise ValueError("Transformation parameters must be finite numbers")
    return number


def _instance(block):
    rows = [line for _, line in block.data()]
    if len(rows) < 5 or any(line.strip() for line in rows[5:]) or rows[0].rstrip().endswith(" +"):
        raise ValueError("INCLUDE_TRANSFORM requires one filename and four transform cards")
    offsets = tuple(_integer(token) for token in _fields(rows[1], 7))
    other = _fields(rows[2], 4)
    _integer(other[0])
    if any(other[1:]):
        raise ValueError("INCLUDE_TRANSFORM prefix/suffix fields are not verified")
    for token in _fields(rows[3], 6):
        if token:
            _number(token)
    tranid = _integer(_fields(rows[4], 1)[0])
    if tranid < 0:
        raise ValueError("Unsupported negative transformation ID")
    return tranid, offsets


def _definition(block):
    rows = [line for _, line in block.data() if line.strip()]
    if len(rows) < 2:
        raise ValueError("Incomplete DEFINE_TRANSFORMATION")
    tranid = _integer(_fields(rows[0], 1)[0])
    for line in rows[1:]:
        operation, *fields = _fields(line, 8)
        operation = operation.upper()
        if operation not in ("TRANSL", "ROTATE"):
            raise ValueError("Unsupported DEFINE_TRANSFORMATION operation: " + operation)
        values = [_number(t) if t else 0 for t in fields]
        if operation == "ROTATE" and not any(values[:3]):
            raise ValueError("Rotation requires a nonzero axis")
        if operation == "TRANSL" and any(values[3:]):
            raise ValueError("Unsupported translation parameters")
    return tranid


def validate_instances(report):
    """Validate only admitted local trees. Keep each reference, including shared files."""
    definitions, instances = set(), {}
    for item in report["files"]:
        source = SourceFile.read(Path(item["path"]))
        if source.original_sha256 != item["sha256"]:
            raise ValueError("Input changed during transform validation")
        for block in source.keyword_blocks():
            if block.name == "*DEFINE_TRANSFORMATION":
                tranid = _definition(block)
                if tranid <= 0 or tranid in definitions:
                    raise ValueError("Invalid or duplicate DEFINE_TRANSFORMATION ID")
                definitions.add(tranid)
            elif block.name == TRANSFORM:
                instances[identity(source.path), block.line_number] = _instance(block)
    used = defaultdict(lambda: (set(), set(), set()))
    repeats = []
    for ref in report["references"]:
        if ref["kind"] != "file":
            continue
        key = identity(Path(ref["path"]))
        if ref["keyword"] == TRANSFORM:
            instance = instances.pop((identity(Path(ref["file"])), ref["line"]), None)
            if instance is None:
                raise ValueError("Missing INCLUDE_TRANSFORM instance")
            tranid, offsets = instance
            if tranid and tranid not in definitions:
                raise ValueError("Undefined transformation ID: " + str(tranid))
        else:
            offsets = (0,) * 7
        registries = used[key]
        if registries[0]:
            if ref["keyword"] != TRANSFORM or any(offsets[i] in seen for i, seen in enumerate(registries)):
                raise ValueError("Repeated transformed inputs require distinct node, element and Part offsets")
            repeats.append(f"{ref['name']!r} is included more than once; LS-DYNA reads it each time")
        for i, seen in enumerate(registries):
            seen.add(offsets[i])
    if instances:
        raise ValueError("Unresolved INCLUDE_TRANSFORM cards")
    return repeats


def verify_transform_log(text):
    """Retain a specific unresolved S-ALE reference for partial diagnostic readback.

    Never accept data loss (e.g. last-definition-wins) or unfamiliar warnings.
    Preserve the two IDs so a change during raw reopen cannot go unnoticed.
    """
    if not text.strip():
        raise ValueError("Missing native log for transformed input")
    unresolved = []
    lines = text.splitlines()
    for i, line in enumerate(lines):
        diagnostic = re.fullmatch(
            r"Warning\s*-\s*ALE_STRUCTURED_(MESH|MULMAT_GROUP)\s+[0-9]+\s+not found:", line.strip())
        referring_card = {"MESH": "SET_NODE_GENERAL", "MULMAT_GROUP": "INITIAL_VOLUME_FRACTION_GEOMETRY"}
        if (diagnostic and i + 1 < len(lines)
                and re.fullmatch(r"Referenced in \*" + referring_card[diagnostic[1]] + r" ID\s*=\s*[0-9]+",
                                 lines[i + 1].strip())):
            unresolved.append(line.strip() + " " + lines[i + 1].strip())
            continue
        if re.match(r"^\s*(?:\*+\s*)?(?:warning\b|error\b|last one will be used\b)", line, re.I):
            raise ValueError("Native transformed input diagnostic: " + line.strip()[:500])
    return unresolved


def verify_saved_references(original, saved, reopened):
    """Match each original file and ordered reference to the actual saved destination."""
    if saved["external_unchanged"]:
        raise ValueError("Transformed trees with external dependencies cannot be verified as independent copies")
    mapping = {identity(Path(row["source"])): identity(Path(row["dest"])) for row in saved["files"]}
    expected = {mapping.get(identity(Path(row["path"]))): row["sha256"] for row in original["files"]}
    actual = {identity(Path(row["path"])): row["sha256"] for row in reopened["files"]}
    if len(mapping) != len(original["files"]) or None in expected or expected != actual:
        raise ValueError("Saved transformed files differ from source bytes or file membership")

    def edges(report, destinations):
        for ref in report["references"]:
            if ref["kind"] == "file":
                parent, child = identity(Path(ref["file"])), identity(Path(ref["path"]))
                yield (destinations.get(parent, parent), ref["line"], ref["keyword"], ref["name"],
                       destinations.get(child, child))

    if list(edges(original, mapping)) != list(edges(reopened, {})):
        raise ValueError("Saved transformed references differ from the source graph")
