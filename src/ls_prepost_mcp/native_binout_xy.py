"""Shared fixed-width binaski titles and strict native XY table decoding."""

from pathlib import Path

import numpy as np

from .domain.results import mpp_shards
from .domain.results.lasso_backend import _lasso
from .native_numbers import parse_native_number


def metadata(owner: Path, database: str, names):
    _, binout, _ = _lasso()
    reader = mpp_shards._open(binout, owner)
    try:
        return {name: reader.read(*database.split("/"), name) for name in names}
    finally:
        reader.lsda.close()


def format_title(source: str) -> str:
    if not isinstance(source, str) or not source.isascii() or any(not c.isprintable() or c == "," for c in source):
        raise ValueError("Unverifiable binout XY title")
    return source[:60].ljust(60)


def read_xy(path: Path, request, expected_title: str, states: int, width: int):
    """Keep entity identity, layout and clock independent of numerical agreement."""
    if "," in expected_title or len(expected_title) != 60 or not expected_title.isascii() or not expected_title.isprintable():
        raise ValueError("Invalid source title width or characters")
    return read_table(path, f"{expected_title},{request.component}", request.header, states, width)


def read_table(path: Path, title_line: str, header: str, states: int, width: int):
    """Both header lines must match the complete layout specified by the selected reader."""
    if (
        type(width) is not int or not 1 <= width <= 1000
        or type(states) is not int or not 1 <= states * width <= 1_000_000
    ):
        raise ValueError("Invalid binout XY matrix size")
    times = np.empty(states)
    values = np.empty((width, states))
    with path.open("r", encoding="ascii", newline=None) as stream:
        if stream.readline() != title_line + "\n":
            raise ValueError("Unexpected binout XY title or component")
        if stream.readline() != header + "\n":
            raise ValueError("Unexpected binout XY time label, axis, entity IDs or ordering")
        for index in range(states):
            fields = stream.readline().removesuffix("\n").split(",")
            if len(fields) != width + 2 or fields[-1] != "":
                raise ValueError(f"Invalid binout XY width at state {index + 1}")
            try:
                times[index] = parse_native_number(fields[0].strip(" "))
                for col, value in enumerate(fields[1:-1]):
                    values[col, index] = parse_native_number(value.strip(" "))
            except ValueError as exc:
                raise ValueError(f"Invalid binout XY number at state {index + 1}: {exc}") from exc
        if stream.readline():
            raise ValueError("Unexpected trailing binout XY data")
    if not np.all(np.diff(times) > 0):
        raise ValueError("Non-increasing binout XY time")
    return np.broadcast_to(times, values.shape), values
