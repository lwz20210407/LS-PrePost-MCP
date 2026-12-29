"""Bind historical database and inventory readers across the Q03 field-only edit."""

import hashlib
import subprocess
from pathlib import Path

from tests.history_columns_evidence import check_history_source
from tests.native_numeric_evidence import PINS, assert_energy_comparison_source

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


BINOUT = "src/ls_prepost_mcp/native_binout_database.py"


def checked_d84_binout(path):
    """Bind the D84 measurement before the separate typed SPCFORC XY path."""
    assert path == ROOT / BINOUT and path.resolve(strict=True) == path
    d84 = "61da645d725ec064b114a1e21e1fbd2e13ef5b8d"
    old = subprocess.check_output(["git", "show", d84 + ":" + BINOUT], cwd=ROOT)
    current = path.read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(current).hexdigest() == "603cd0388b725dc079c558370f32c37311fbd19a5b6681486f5d64be71e17845"
    xy = path.with_name("native_spcforc_xy.py").read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(xy).hexdigest() == "218f60eb0c37536797012515867b73813eb3db3ca9ae3c64676adb1816592f08"
    assert hashlib.sha256(old).hexdigest() == "222aace52e11746b107ce816746d3feff841493407e0d4b5f0196ce198d4cfe0"
    # Both native formats still use the same tolerances, per-curve peak
    # calculation and stored-ID order. The D84 lexical checks are unchanged.
    for source in (old, current):
        assert source.count(b"def _sample(") == source.count(b"def compare(") == 1
    assert old[old.index(b"def _sample("):old.index(b"def compare(")] == (
        current[current.index(b"def _sample("):current.index(b"def compare(")]
    )
    start, end = b"    if not (np.isfinite(x).all()", b"def verify("
    assert old[old.index(start):old.index(end)] == current[current.index(start):current.index(end)]
    return old


def assert_binout_source(path, expected):
    """Reconstruct D56 from D84, allowing only strict decimal parsing of the two CSVs."""
    assert path == ROOT / BINOUT and path.resolve(strict=True) == path
    old = subprocess.check_output(["git", "show", BEFORE + ":" + BINOUT], cwd=ROOT)
    assert hashlib.sha256(old).hexdigest() == expected == (
        "b451dcdc0f559ee898d3ac19549e45ab6a95c7b450d8a931e60fb0113d6bd8c2"
    )
    current = checked_d84_binout(path)
    numbers = (path.parent / "native_numbers.py").read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(numbers).hexdigest() == PINS["native_numbers.py"]
    start, end = current.index(b"def _sample("), current.index(b"def _reference(")
    previous = current[:start] + current[end:]
    previous = previous.replace(b"from .native_numbers import parse_native_number\n", b"")
    previous = previous.replace(
        b't, values[j, index] = _sample(row[0], row[-1], "reader", j + 1, index + 1)', b"t = float(row[0])"
    )
    previous = previous.replace(
        b'raise ValueError("Unaligned reader times")\n',
        b'raise ValueError("Unaligned reader times")\n                values[j, index] = float(row[-1])\n',
    )
    previous = previous.replace(
        b'_sample(row[3], row[4], "native", j + 1, k + 1)', b"float(row[3]), float(row[4])"
    )
    assert previous == old


def assert_nonfield_module(path, expected):
    if path == ROOT / BINOUT:
        assert_binout_source(path, expected)
    elif path.resolve() == ROOT / READER:
        assert_nonfield_reader(path, expected)
    elif path == ROOT / "src/ls_prepost_mcp/native_energy.py":
        assert_energy_comparison_source(path, expected)
    elif path == ROOT / "src/ls_prepost_mcp/native_results.py":
        check_history_source(path, expected)
    else:
        assert hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest() == expected, path
