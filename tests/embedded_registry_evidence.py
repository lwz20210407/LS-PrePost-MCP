"""Verify older measurements against their actual embedded code across both empty-array guards."""

import hashlib
import subprocess
from pathlib import Path

from tests.version_policy_evidence import before_binout_policy

ROOT = Path(__file__).resolve().parents[1]
BRIDGE = "src/ls_prepost_mcp/embedded.py"
PREVIOUS = "cf44648d60addcd9d855e334d1b8db2527072d17"
REGISTRY = "2ba7572ac74be016795711e78f59dadff105883f"
EMPTY = "9e8f162e3f2ff48338015cde91cf2e191a518966"


def _blob(revision, digest):
    raw = subprocess.check_output(["git", "show", revision + ":" + BRIDGE], cwd=ROOT)
    assert hashlib.sha256(raw).hexdigest() == digest
    return raw


def _outside(source, start, end):
    assert source.count(start) == 1
    left, body = source.split(start)
    assert end in body
    return left, body.split(end, 1)[1]


def before_registry_guards(path):
    """Only for archived observations. Current native runs must bind the updated script directly."""
    if path != ROOT / BRIDGE:
        return before_binout_policy(path)
    assert path.resolve(strict=True) == path
    old = _blob(PREVIOUS, "bf8b03e605128a874c46c9afe1834b2e788440e2066dc5044fb1582c675b9512")
    tables = _blob(REGISTRY, "26f78f2d6a7dc03b0b300f99e6fb8c7d590640079d6e2f8edba4b608287318db")
    selection = _blob(EMPTY, "3b8a47fef3975a0ad35f1de8abfabdb1d6b6c847b8b94af1bca75bf35701a179")
    assert path.read_bytes().replace(b"\r\n", b"\n") == selection
    guards = b"class BeamSafeDataCenter:", b"def shell_orientation_cycle("
    assert _outside(old, *guards) == _outside(tables, *guards)
    stop = b'        array = get("selection_ids", type=0)'
    assert _outside(tables, b'\n    selection_count = int(get("num_selection"))', stop) == _outside(
        selection, b'\n    selection_count = get("num_selection")', stop,
    )
    return old
