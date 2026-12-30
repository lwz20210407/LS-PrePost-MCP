"""A09 historical evidence predates the final readback of original K and INCLUDE files."""

import hashlib
from pathlib import Path

from tests.export_notice_evidence import SERVICE_NAME, check_nonexport_service
from tests.mixed_pick_evidence import before_mixed_picks

ROOT = Path(__file__).resolve().parents[1]
SWEEP = "src/ls_prepost_mcp/automation/sweeps.py"
MEASURED = "690c68d14eb295620880254703373d6df865f6c26c5b2f64cf0a40bbd9ee20bc"
CURRENT = "7906a383f1beb1134d26bf6c0eb36f44c5d55678de6e2beb5b9ccb813ef5aa49"


def check_sweep_sources(bindings):
    """Only reverse the pinned original-input readback, including its one call before commit."""
    assert bindings[SWEEP] == MEASURED
    for path, digest in bindings.items():
        if path == SERVICE_NAME:
            check_nonexport_service(ROOT / path, digest)
            continue
        raw = before_mixed_picks(ROOT / path)
        if path == SWEEP:
            assert hashlib.sha256(raw).hexdigest() == CURRENT
            start = raw.index(b"def _check_source_files(plan, checked):")
            end = raw.index(b"def _matches(path, data):", start)
            assert raw[start:end].count(b"\n") == 16
            raw = raw[:start] + raw[end:]
            call = b"        _check_source_files(plan, checked)\n"
            assert raw.count(call) == 1
            raw = raw.replace(call, b"")
        assert hashlib.sha256(raw).hexdigest() == digest, path
