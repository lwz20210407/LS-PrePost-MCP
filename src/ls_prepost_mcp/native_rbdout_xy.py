"""One global RBDOUT displacement from an unsharded binout with per-state body IDs."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np

from . import native_binout_xy as xy
from .native import commands
from .native.versions import uses_binout_xy
from .native_energy import digest

SYMBOL = "rbdout/global_dy"


@dataclass(frozen=True)
class Request:
    body_id: int
    column: int
    component = "global_dy"

    def __post_init__(self):
        if type(self.body_id) is not int or not 1 <= self.body_id <= 2_000_000_000:
            raise ValueError("Invalid RBDOUT body ID")
        if type(self.column) is not int or self.column < 0:
            raise ValueError("Invalid RBDOUT stored column")

    @property
    def header(self):
        return f"Time,global_dy @ {self.body_id},"

    def write(self, directory: Path) -> None:
        commands.write_cfile(directory / "commands.cfile", [
            "new",
            "binaski init;",
            'binaski load "binout"',
            'binaski fileswitch "binout";',
            "binaski loadblock /rbdout",
            f'binaski plot "binout" rbdout 1 1 global {self.body_id} global_dy ;',
            'xyplot 1 savefile ms_csv "database-native.csv" 1 all',
            "exit",
        ])


def select(plan, data):
    if (
        not uses_binout_xy(plan.file_version)
        or plan.owner.name != "binout"
        or plan.symbol != SYMBOL
        or data["database"] != "rbdout"
        or data["branch"] is not None
        or data["component"] != "global_dy"
        or len(data["ids"]) != 1
        or len(data["stored_columns"]) != 1
    ):
        raise ValueError("Native RBDOUT needs one global_dy ID in binout on a supported build")
    return Request(data["ids"][0], data["stored_columns"][0])


def registry(owner: Path, request: Request, states: int) -> dict:
    stored = xy.metadata(owner, "rbdout", ["title", "ids"])
    title, ids = stored["title"], stored["ids"]
    if not isinstance(title, str) or len(title) != 80 or not title.strip():
        raise ValueError("Missing or incomplete RBDOUT metadata title")
    xy.format_title(title)
    if (
        ids.ndim != 2 or ids.shape[0] != states or ids.shape[1] <= request.column
        or ids.dtype.kind not in {"i", "u"}
        or not (ids == ids[0]).all()
        or np.unique(ids[0]).size != ids.shape[1]
        or not ((ids[0] > 0) & (ids[0] <= 2_000_000_000)).all()
        or ids[0, request.column] != request.body_id
    ):
        raise ValueError("RBDOUT body ID must match the selected column in every stored state")
    return dict(source_title=title, body_id=request.body_id, body_id_states=states, stored_column=request.column)


def read_xy(path: Path, request: Request, states: int, expected: dict):
    """This layout omits the model title. Verify the actual replay and the staged LSDA registry."""
    folder = path.parent
    if registry(folder / "binout", request, states) != expected:
        raise ValueError("Staged RBDOUT title or body registry differs from the source")
    replay = folder / "lspost.cfile"
    if replay.resolve(strict=True) != replay or not 0 < replay.stat().st_size <= 8192:
        raise ValueError("Missing or invalid RBDOUT replay log")
    lines = replay.read_text(encoding="ascii").splitlines()
    if (
        len(lines) < 2 or not lines[0].startswith("$# LS-PrePost command file created by ")
        or not lines[1].startswith("$# Created on ")
        or lines[2:] != (folder / "commands.cfile").read_text(encoding="ascii").splitlines()
    ):
        raise ValueError("Recorded RBDOUT plot does not match the requested body and direction")
    x, y = xy.read_table(path, ",global_dy", request.header, states, 1)
    return x, y, dict(**expected, native_title_present=False, replay_sha256=digest(replay))
