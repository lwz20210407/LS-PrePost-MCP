"""Verify the exact change between the archived and current quality readers."""
import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def check_after_d75(path, measured):
    """Reconstruct the archived caller and its tests. All other modules are unchanged."""
    raw = (ROOT / path).read_bytes().replace(b"\r\n", b"\n")
    if path == "examples/workflows/solid_keyword_audit.py":
        # The caller learned to expect the missing-node case after the D75 run.
        assert measured == "b6463294b842de0625f52acc153963d52df55d00afae2e773787fb59868cc222"
        assert hashlib.sha256(raw).hexdigest() == "fa898df6fb250323dc7ebc6d141e4c5469580ccfa7c96f6df18a9c83d1adbea0"
        prefix, rest = raw.split(b"def _host_coverage(")
        raw = prefix + b"def host_findings(" + rest.split(b"def host_findings(")[1]
        raw = raw.replace(b'host["mesh_checked"] is True', b'host["mesh_checked"] is host["complete"] is True')
        raw = raw.replace(b"    coverage = _host_coverage(name, host)\n", b"")
        raw = raw.replace(b"quality_coverage=coverage, errors=", b"errors=")
    elif path == "tests/test_solid_keyword_audit.py":
        assert measured == "6cfc4c10b3ecbf9d8bf782839e641a47c7c0eddf9db938427c625f180b65f140"
        assert hashlib.sha256(raw).hexdigest() == "97c92e60aa31311651cd4b9fadfb4bc34f045f13f3463cabc4f7bedfdb76ddc8"
        raw, _ = raw.split(b"\n\ndef _coverage_case():")
    assert hashlib.sha256(raw).hexdigest() == measured, path
