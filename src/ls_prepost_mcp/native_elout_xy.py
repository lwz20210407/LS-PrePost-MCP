"""Single, stable beam resultants in the recorded ELOUT binaski layout."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from . import native_binout_xy as xy
from .native import commands
from .native.versions import uses_binout_xy

_FIELDS = {"axial", "moment_s"}
_ID_SOURCE = "ids (identical at every stored state)"


@dataclass(frozen=True)
class Request:
    owner: str
    component: str
    beam_id: int

    def __post_init__(self):
        if self.owner != "binout0004" or self.component not in _FIELDS:
            raise ValueError("Unsupported ELOUT beam XY owner or component")
        if type(self.beam_id) is not int or not 1 <= self.beam_id <= 2_000_000_000:
            raise ValueError("Invalid ELOUT beam ID")

    @property
    def header(self):
        return f"Time,{self.component} @ {self.beam_id},"

    def write(self, directory: Path) -> None:
        name = commands.quoted_path(self.owner)
        commands.write_cfile(directory / "commands.cfile", [
            "new",
            "binaski init;",
            f"binaski load {name}",
            f"binaski fileswitch {name};",
            "binaski loadblock /elout/beam",
            f"binaski plot {name} elout/beam 1 1 {self.beam_id} {self.component} ;",
            'xyplot 1 savefile ms_csv "database-native.csv" 1 all',
            "exit",
        ])


def title(owner: Path, request: Request, states: int) -> str:
    """Check the staged single-beam ID independently at every saved state."""
    stored = xy.metadata(owner, "elout/beam", ["title", "ids"])
    ids = stored["ids"]
    if (
        ids.shape != (states,)
        or ids.dtype.kind not in {"i", "u"}
        or not (ids == request.beam_id).all()
    ):
        raise ValueError("ELOUT XY requires one matching beam ID at every stored state")
    return xy.format_title(stored["title"])


def select(plan, data):
    if (
        not uses_binout_xy(plan.file_version)
        or plan.owner.name != "binout0004"
        or data["database"] != "elout"
        or data["branch"] != "beam"
        or data["component"] not in _FIELDS
        or data["entity_metadata"].get("entity_id_source") != _ID_SOURCE
        or len(data["ids"]) != 1
        or data["stored_columns"] != [0]
    ):
        return None
    return Request(plan.owner.name, data["component"], data["ids"][0])
