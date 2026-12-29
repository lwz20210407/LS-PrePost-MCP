"""Bind the registered Q06 entry point across the SPCFORC command help update."""

import hashlib
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "src/ls_prepost_mcp/results_target_tools.py"
D88 = "8d347529ab5bb0f3a8c945791396e19cd263d5f5"
OLD = b"""        direct staged SCLBinout. Requires a uniquely owned branch with no size continuations,
        at most 1000 curves and one million samples. No physical unit or coordinate conversion."""
NEW = b"""        staged LS-PrePost. SPCFORC x_force and x_moment use binaski plot on file versions
        4.10.0.1, 4.11.0.1, 4.12.0.1 and 4.13.0.1 when stored in binout or binout0000.
        Other supported binout checks use SCLBinout. One owning shard, no size continuations,
        at most 1000 curves and one million samples. No physical unit or coordinate conversion."""


def checked_source(path):
    """Return the recorded LF bytes only after validating the current module."""
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    if path != TARGET:
        return raw
    name = path.relative_to(ROOT).as_posix()
    old = subprocess.check_output(["git", "show", D88 + ":" + name], cwd=ROOT)
    assert hashlib.sha256(old).hexdigest() == "b96d67f06013a9ce66be87b8a9520f33c50957aab889c390c4452a3831800e5a"
    assert hashlib.sha256(raw).hexdigest() == "edc157a4a7b95b6658e530b6a3b84f7542391c3cfe0383538b8354d9a76fdf97"
    assert old.count(OLD) == raw.count(NEW) == 1 and raw.replace(NEW, OLD) == old
    return old


def check_entry_source(path, expected):
    assert hashlib.sha256(checked_source(path)).hexdigest() == expected, path
