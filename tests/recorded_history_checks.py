"""Prove the exact A07 history selector change without relabelling older GUI captures."""

import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RECORDER = "src/ls_prepost_mcp/automation/recorded_recipes.py"
BEFORE = "9717863c0ab4dc4b6be0be9a2449d92558e21a8e915f1c9d3351cb2c5e78ee9e"
AFTER = "0cc9d895cce57ec7f4745d3789d2b2430951130d5d8afb1062cb31d8d07414c8"


def check_recorder_extension(path, measured):
    """Only three added lines. Existing GUI conversions must still reproduce their exact bytes."""
    assert path == RECORDER and measured == BEFORE
    raw = (ROOT / path).read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == AFTER
    for line in (
        b"# Native node history uses a literal /0 suffix. Bind only the ID, never a general slash expression.",
        rb'HISTORY_PICK = re.compile(r"genselect[ \t]+node[ \t]+add[ \t]+node[ \t]+([1-9][0-9]{0,9})/0", re.I | re.ASCII)',
        b'                                 (HISTORY_PICK, "selection", ("entity_id",)),',
    ):
        assert raw.count(line + b"\n") == 1
        raw = raw.replace(line + b"\n", b"")
    assert hashlib.sha256(raw).hexdigest() == measured
