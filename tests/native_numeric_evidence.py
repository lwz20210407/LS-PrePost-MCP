"""Verify that only the Q12 binout sample reader changed after the D77 measurements."""

import hashlib
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "src/ls_prepost_mcp"
PINS = {
    "native_energy.py": "a99910861885c56cdf2b5267b4310c03945d55da758e569deff04ca3437da649",
    "native_numbers.py": "6a8984a9b9755c3b7e65808fa01466d77102972845fe5f6cbae988caa2522873",
}


def assert_energy_comparison_source(path, checksum):
    """Q06 imported constants and identity functions. ASCII GLSTAT did not call compare."""
    assert path == PACKAGE / "native_energy.py" and path.resolve(strict=True) == path
    current = {}
    for file, token in PINS.items():
        target = PACKAGE / file
        assert target.resolve(strict=True) == target
        current[file] = target.read_bytes().replace(b"\r\n", b"\n")
        assert hashlib.sha256(current[file]).hexdigest() == token
    name = path.relative_to(ROOT).as_posix()
    original = subprocess.check_output(
        ["git", "show", "9b0884447e32078a2b9ca6ec9fec9773be445b4c:" + name], cwd=ROOT
    )
    assert hashlib.sha256(original).hexdigest() == checksum
    old = b"""            time, value = float(raw_time), float(raw_value)
            if not math.isfinite(time) or not math.isfinite(value):
                raise ValueError("Nonfinite native energy sample")"""
    new = b"""            try:
                time, value = parse_native_number(raw_time), parse_native_number(raw_value)
            except ValueError as exc:
                raise ValueError(f"{name} {key} for {uid} at state {state}: {exc}") from exc"""
    assert original.count(old) == 1
    imports = original.replace(b"import math\n", b"").replace(
        b"from .native_results import finish_native",
        b"from .native_numbers import parse_native_number\nfrom .native_results import finish_native",
    )
    assert current[path.name] == imports.replace(old, new)
