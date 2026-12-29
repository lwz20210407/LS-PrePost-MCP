"""Strict SPCFORC binaski XY on builds with unusable typed SCLBinout IDs."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .domain.results import mpp_shards
from .domain.results.lasso_backend import _lasso
from .native import commands
from .native_numbers import parse_native_number

# T and R are the distinct LS-PrePost labels for translations and rotations.
_FIELDS = {"x_force": ("force_ids", "T"), "x_moment": ("moment_ids", "R")}
_OWNERS = {"binout0000", "binout"}


@dataclass(frozen=True)
class Request:
    owner: str
    component: str
    ids: tuple[int, ...]

    def __post_init__(self):
        if self.owner not in _OWNERS or self.component not in _FIELDS:
            raise ValueError("Unsupported SPCFORC XY owner or component")
        if type(self.ids) is not tuple or not 1 <= len(self.ids) <= 1000 or any(
            type(i) is not int or not 1 <= i <= 2_000_000_000 for i in self.ids
        ):
            raise ValueError("SPCFORC XY requires positive integer node IDs")
        if len(set(self.ids)) != len(self.ids):
            raise ValueError("Duplicate SPCFORC XY node ID")

    @property
    def header(self):
        prefix = _FIELDS[self.component][1]
        return "Time," + "".join(f"{self.component} @ {prefix}-{uid}," for uid in self.ids)

    def write(self, directory: Path) -> None:
        name = commands.quoted_path(self.owner)
        selected = " ".join(map(str, self.ids))
        commands.write_cfile(directory / "commands.cfile", [
            "new",
            "binaski init;",
            f"binaski load {name}",
            f"binaski fileswitch {name};",
            "binaski loadblock /spcforc",
            f"binaski plot {name} spcforc {len(self.ids)} 1 {selected} {self.component} ;",
            'xyplot 1 savefile ms_csv "database-native.csv" 1 all',
            "exit",
        ])


def title(owner: Path) -> str:
    """Read the exact source title for the fixed-width first line."""
    _, binout, _ = _lasso()
    reader = mpp_shards._open(binout, owner)
    try:
        source = reader.read("spcforc", "title")
    finally:
        reader.lsda.close()
    if not isinstance(source, str) or not source.isascii() or any(not c.isprintable() or c == "," for c in source):
        raise ValueError("Unverifiable SPCFORC XY title")
    return source[:60].ljust(60)


def read_xy(path: Path, request: Request, expected_title: str, states: int):
    """Keep node identity, layout and clock independent of numerical agreement."""
    if type(states) is not int or not 1 <= states * len(request.ids) <= 1_000_000:
        raise ValueError("Invalid SPCFORC XY matrix size")
    if "," in expected_title or len(expected_title) != 60 or not expected_title.isascii() or not expected_title.isprintable():
        raise ValueError("Invalid source title width or characters")
    times = np.empty(states)
    values = np.empty((len(request.ids), states))
    with path.open("r", encoding="ascii", newline=None) as stream:
        if stream.readline() != f"{expected_title},{request.component}\n":
            raise ValueError("Unexpected SPCFORC XY title or component")
        if stream.readline() != request.header + "\n":
            raise ValueError("Unexpected SPCFORC XY time label, axis, node IDs or ordering")
        for index in range(states):
            fields = stream.readline().removesuffix("\n").split(",")
            if len(fields) != len(request.ids) + 2 or fields[-1] != "":
                raise ValueError(f"Invalid SPCFORC XY width at state {index + 1}")
            try:
                times[index] = parse_native_number(fields[0].strip(" "))
                for col, value in enumerate(fields[1:-1]):
                    values[col, index] = parse_native_number(value.strip(" "))
            except ValueError as exc:
                raise ValueError(f"Invalid SPCFORC XY number at state {index + 1}: {exc}") from exc
        if stream.readline():
            raise ValueError("Unexpected trailing SPCFORC XY data")
    if not np.all(np.diff(times) > 0):
        raise ValueError("Non-increasing SPCFORC XY time")
    return np.broadcast_to(times, values.shape), values


def select(plan, data):
    """Choose one native route before launch. Never retry a failed comparison."""
    if (
        plan.file_version not in {"4.10.0.1", "4.11.0.1", "4.12.0.1", "4.13.0.1"}
        or plan.owner.name not in _OWNERS
        or data["database"] != "spcforc"
        or data["branch"] is not None
        or data["component"] not in _FIELDS
    ):
        return None
    component = data["component"]
    axis = _FIELDS[component][0]
    metadata = data["entity_metadata"]
    positions = data["stored_columns"]
    labels = metadata.get(axis)
    if (
        metadata.get("entity_id_source") != axis
        or not labels
        or not positions
        or any(type(index) is not int or not 0 <= index < len(labels) for index in positions)
        or [labels[i] for i in positions] != data["ids"]
    ):
        raise ValueError("SPCFORC XY requires the matching stored node registry")
    return Request(plan.owner.name, component, tuple(data["ids"]))
