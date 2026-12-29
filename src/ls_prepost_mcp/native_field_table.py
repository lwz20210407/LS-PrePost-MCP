"""Validate native SCL fields before conversion can hide duplicate or malformed tokens."""

import csv
import re
from collections.abc import Sequence
from typing import TextIO

from .native_numbers import parse_native_number


def read_native_fields(stream: TextIO, fields: Sequence[str]) -> list[dict[str, str]]:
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
        for name in ("time", *fields):
            parse_native_number(row[name])
        rows.append(row)
    return rows
