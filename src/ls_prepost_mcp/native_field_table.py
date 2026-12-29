"""Validate native SCL fields before conversion can hide duplicate or malformed tokens."""

import csv
import re
from collections.abc import Sequence, Set
from typing import TextIO

from .native_numbers import parse_native_number


class NativeFieldTimeError(ValueError):
    """A native field table contains an invalid state time."""


def read_native_fields(
    stream: TextIO, fields: Sequence[str], *, deleted: Set[tuple[int, int]] = frozenset(),
) -> list[dict[str, str]]:
    """Keep original decimal spellings and require one column per requested quantity."""
    expected = {"state", "time", "entity_id", *fields}
    reader = csv.reader(stream, strict=True)
    names = next(reader, [])
    if len(names) != len(expected) or set(names) != expected:
        raise ValueError("Native field table has missing, unexpected or duplicate columns")
    rows = []
    for record in reader:
        if len(record) != len(names):
            raise ValueError("Native field row does not match its column count")
        row = dict(zip(names, record, strict=True))
        for name in ("state", "entity_id"):
            if not re.fullmatch(r"[1-9][0-9]*", row[name]):
                raise ValueError(f"Invalid native {name}")
        try:
            parse_native_number(row["time"])
        except ValueError as exc:
            raise NativeFieldTimeError(f"Invalid field time at row {reader.line_num}: {exc}") from exc
        # A deleted element may have no field values. Keep its row for ID, time
        # and duplicate checks, then let the caller remove it before tensor math.
        inactive = (int(row["state"]), int(row["entity_id"])) in deleted
        for name in fields:
            if inactive and re.fullmatch(r"[+-]?nan", row[name], re.ASCII | re.IGNORECASE):
                continue
            parse_native_number(row[name])
        rows.append(row)
    return rows
