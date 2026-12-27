"""Read-only connectivity for simple, standard-format meshes without PyDYNA."""

from __future__ import annotations

import re
from importlib.util import find_spec

import numpy as np

from .fields import FieldSlot, is_free_format, read_text
from .layouts import Unsupported
from .schema import block_format
from .tables import _SOLID_ONE_LINE
from .text import body


def named_elements_available() -> bool:
    """Use the named layout engine whenever installed, including for all its error checks."""
    try:
        return find_spec("ansys.dyna.core") is not None
    except ModuleNotFoundError as error:
        if error.name not in {"ansys", "ansys.dyna"}:
            raise
        return False


def read_standard_elements(deck, keyword: str, width: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Read one EID, one PID and exactly four or eight explicit node IDs per data row.

    This is intentionally read-only. No partial meshes, continuation cards, parameter
    substitution or implied element order are accepted by this restricted reader.
    """
    if {"*ELEMENT_SOLID": 8, "*ELEMENT_SHELL": 4}.get(keyword) != width:
        raise Unsupported("Expected standard four-node shell or eight-node solid connectivity")
    # Both single-line cards use the same leading 8-column integer fields.
    columns = _SOLID_ONE_LINE[:width + 2]
    rows = []
    seen = set()
    for block in deck.iter_blocks():
        if block.name != keyword and not block.name.startswith(keyword + "_"):
            continue
        if (block.name != keyword or block.keyword.extra or block_format(block, deck.format) != "standard"
                or not block.data()):
            raise Unsupported(f"{block.name} requires PyDYNA for this card format")
        for index, line in block.data():
            free = is_free_format(line)
            text = body(line)
            if (free and text.count(",") != len(columns) - 1) or (not free and text[8 * len(columns):].strip()):
                raise Unsupported(f"{keyword} has unexpected fields on data line {index + 1}")
            row = []
            for i, column in enumerate(columns):
                slot = FieldSlot(index, column.offset, column.width, i if free else None)
                value = read_text(line, slot).strip()
                if not re.fullmatch(r"[0-9]{1,8}", value):
                    raise Unsupported(f"{keyword} requires explicit integer {column.name} on data line {index + 1}")
                row.append(int(value))
            # A zero N4 is an explicit triangle in the standard shell card.
            if 0 in row[:-1] or (row[-1] == 0 and keyword != "*ELEMENT_SHELL"):
                raise Unsupported(f"{keyword} contains an invalid zero identifier on data line {index + 1}")
            if row[0] in seen:
                raise Unsupported(f"Duplicate {keyword} element ID {row[0]}")
            seen.add(row[0])
            rows.append(row)
    data = np.asarray(rows, dtype=np.int64).reshape(-1, width + 2)
    return data[:, 0], data[:, 1], data[:, 2:]
