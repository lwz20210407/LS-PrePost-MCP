"""Bind the registered Q06 entry point across the SPCFORC and RCFORC help updates."""

import hashlib
import subprocess
from pathlib import Path

from tests.export_notice_evidence import SERVICE_PATH, service_before_notice
from tests.mixed_pick_evidence import before_mixed_picks
from tests.native_xy_evidence import checked_d93_source

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "src/ls_prepost_mcp/results_target_tools.py"
D88 = "8d347529ab5bb0f3a8c945791396e19cd263d5f5"
OLD = b"""        direct staged SCLBinout. Requires a uniquely owned branch with no size continuations,
        at most 1000 curves and one million samples. No physical unit or coordinate conversion."""
D90_HELP = b"""        staged LS-PrePost. SPCFORC x_force and x_moment use binaski plot on file versions
        4.10.0.1, 4.11.0.1, 4.12.0.1 and 4.13.0.1 when stored in binout or binout0000.
        Other supported binout checks use SCLBinout. One owning shard, no size continuations,
        at most 1000 curves and one million samples. No physical unit or coordinate conversion."""


NEW = b"""        staged LS-PrePost. On file versions 4.10.0.1, 4.11.0.1, 4.12.0.1 and 4.13.0.1,
        binaski plot checks SPCFORC x_force and x_moment stored in binout or binout0000,
        and RCFORC y_force and x_moment stored in binout0000 by contact ID and side.
        Other supported binout checks use SCLBinout. One owning shard, no size continuations,
        at most 1000 curves and one million samples. No physical unit or coordinate conversion."""


def checked_source(path):
    """Return the recorded LF bytes only after validating the current module."""
    if path == SERVICE_PATH:
        return service_before_notice(path)
    if path == TARGET.parent / "native/versions.py":
        return checked_d93_source(path)
    raw = checked_d93_source(path) if path == TARGET else before_mixed_picks(path)
    if path != TARGET:
        return raw
    name = path.relative_to(ROOT).as_posix()
    old = subprocess.check_output(["git", "show", D88 + ":" + name], cwd=ROOT)
    assert hashlib.sha256(old).hexdigest() == "b96d67f06013a9ce66be87b8a9520f33c50957aab889c390c4452a3831800e5a"
    measured = subprocess.check_output([
        "git", "show", "7fd277db18e96c12f0dc126fcb75edd2b3420b36:" + name,
    ], cwd=ROOT)
    assert hashlib.sha256(measured).hexdigest() == "edc157a4a7b95b6658e530b6a3b84f7542391c3cfe0383538b8354d9a76fdf97"
    assert hashlib.sha256(raw).hexdigest() == "22cad0f3a4f259a7a7e8faec627a3a17edafed5facce6560e9f86c4da71f1b7f"
    assert measured.count(D90_HELP) == 1 and raw.replace(NEW, D90_HELP) == measured
    assert old.count(OLD) == raw.count(NEW) == 1 and raw.replace(NEW, OLD) == old
    return old


def check_entry_source(path, expected):
    assert hashlib.sha256(checked_source(path)).hexdigest() == expected, path
