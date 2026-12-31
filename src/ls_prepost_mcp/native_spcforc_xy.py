"""Strict SPCFORC binaski XY on builds with unusable typed SCLBinout IDs."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from . import native_binout_xy as xy
from .native import commands
from .native.versions import uses_binout_xy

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
    return xy.format_title(xy.metadata(owner, "spcforc", ["title"])["title"])


def read_xy(path: Path, request: Request, expected_title: str, states: int):
    return xy.read_xy(path, request, expected_title, states, len(request.ids))


def select(plan, data):
    """Choose one native route before launch. Never retry a failed comparison."""
    if (
        not uses_binout_xy(plan.file_version)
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
