"""RCFORC binaski requests using the contact & side syntax recorded on LS-PrePost."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from . import native_binout_xy as xy
from .native import commands
from .native.versions import uses_binout_xy

_FIELDS = {"y_force", "x_moment"}


@dataclass(frozen=True)
class Request:
    owner: str
    component: str
    columns: tuple[tuple[int, int], ...]

    def __post_init__(self):
        if self.owner != "binout0000" or self.component not in _FIELDS:
            raise ValueError("Unsupported RCFORC XY owner or component")
        if type(self.columns) is not tuple or not 1 <= len(self.columns) <= 1000:
            raise ValueError("Invalid RCFORC XY curve count")
        for pair in self.columns:
            if type(pair) is not tuple or len(pair) != 2:
                raise ValueError("Invalid RCFORC XY column")
            uid, side = pair
            if type(uid) is not int or not 1 <= uid <= 2_000_000_000 or type(side) is not int or side not in (0, 1):
                raise ValueError("Invalid RCFORC XY contact ID or side")
        if len(set(self.columns)) != len(self.columns):
            raise ValueError("Repeated RCFORC XY contact and side")

    @property
    def header(self):
        return "Time," + "".join(
            f"{self.component} @ {('Slave', 'Master')[side]}-{uid}," for uid, side in self.columns
        )

    def write(self, directory: Path) -> None:
        name = commands.quoted_path(self.owner)
        # The native list uses S- and M-. Using the expanded XY labels as
        # input can return two identical curves tagged Slave-0, Master-0.
        tokens = " ".join(f"{('S', 'M')[side]}-{uid}" for uid, side in self.columns)
        commands.write_cfile(directory / "commands.cfile", [
            "new",
            "binaski init;",
            f"binaski load {name}",
            f"binaski fileswitch {name};",
            "binaski loadblock /rcforc",
            f"binaski plot {name} rcforc {len(self.columns)} 1 {tokens} {self.component} ;",
            'xyplot 1 savefile ms_csv "database-native.csv" 1 all',
            "exit",
        ])


def title(owner, request, positions):
    """Match each emitted curve to the ID and side actually present in the staged file."""
    registry = xy.metadata(owner, "rcforc", ["title", "ids", "side"])
    ids, sides = registry["ids"].tolist(), registry["side"].tolist()
    if (
        not positions
        or len(ids) != len(sides)
        or any(type(i) is not int or not 0 <= i < len(ids) for i in positions)
        or any(type(ids[i]) is not int or type(sides[i]) is not int for i in positions)
        or tuple((ids[i], sides[i]) for i in positions) != request.columns
    ):
        raise ValueError("RCFORC XY requires the original contact IDs and sides")
    return xy.format_title(registry["title"])


def select(plan, data, columns):
    if (
        not uses_binout_xy(plan.file_version)
        or plan.owner.name != "binout0000"
        or data["database"] != "rcforc"
        or data["branch"] is not None
        or data["component"] not in _FIELDS
    ):
        return None
    return Request(plan.owner.name, data["component"], tuple(columns))
