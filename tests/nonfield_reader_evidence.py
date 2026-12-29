"""Bind historical database and inventory readers across the Q03 field-only edit."""

import hashlib
import subprocess
from pathlib import Path

from tests.history_columns_evidence import check_history_source
from tests.native_numeric_evidence import assert_energy_comparison_source

ROOT = Path(__file__).resolve().parents[1]
READER = "src/ls_prepost_mcp/domain/results/lasso_backend.py"
BEFORE = "9d77ff8f0070e80a7162c399969cc46dbb07ad93"
AFTER = "bbd99685d45173795822b1aff599f5c12858c045"
MEASURED = "0d12a8b01b1f58c02f908ba742daba46858d169da97159b6cdd832a16cff8869"
CURRENT = "bd887ee0dff227d2c7c436a87d941b4b4310b7b14a6a7f12354e9c03d946a344"


def assert_nonfield_reader(path, archived_sha):
    """Only for routes that never call field() or field_mask()."""
    assert path.resolve() == ROOT / READER
    old, new = (subprocess.check_output(["git", "show", rev + ":" + READER], cwd=ROOT)
                for rev in (BEFORE, AFTER))
    assert hashlib.sha256(old).hexdigest() == archived_sha == MEASURED
    assert hashlib.sha256(new).hexdigest() == CURRENT
    assert path.read_bytes().replace(b"\r\n", b"\n") == new
    assert new.count(b"def field_mask(") == old.count(b"def field(") == 1
    assert new.count(b"def binout_curves(") == old.count(b"def binout_curves(") == 1
    assert new.split(b"def field_mask(")[0] == old.split(b"def field(")[0]
    assert new.split(b"def binout_curves(")[1] == old.split(b"def binout_curves(")[1]


def assert_nonfield_module(path, expected):
    if path.resolve() == ROOT / READER:
        assert_nonfield_reader(path, expected)
    elif path == ROOT / "src/ls_prepost_mcp/native_energy.py":
        assert_energy_comparison_source(path, expected)
    elif path == ROOT / "src/ls_prepost_mcp/native_results.py":
        check_history_source(path, expected)
    else:
        assert hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest() == expected, path
