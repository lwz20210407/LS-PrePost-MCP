"""Verify the export-only diagnostic when checking older non-export operations."""
import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERVICE_NAME = "src/ls_prepost_mcp/service.py"
SERVICE_PATH = ROOT / SERVICE_NAME
PREVIOUS = "f87a8d8ab09ba47b98afa8c16df8945a98672d251c54b60faa74fe91c62352ab"
CURRENT = "8cd804ba8b3daedba826da1120c54fe806124b68c67afe8069bd4a15dd64be9f"
ADDITION = "39e92f1cfbff9ccef25080be6539116ac5fdbf28d1fdb1c3d5f492af7a0e2379"


def service_before_notice(path):
    """Recover exactly the previous service. Never use for a current export_keyword claim."""
    assert path == SERVICE_PATH and path.resolve(strict=True) == SERVICE_PATH
    source = path.read_bytes().replace(b"\r\n", b"\n")
    assert len(source) == 42664 and hashlib.sha256(source).hexdigest() == CURRENT
    branch = b'            if source and action == "export_keyword":\n'
    assert source.count(branch) == 1
    start = source.index(branch)
    end = source.index(b'            manifest["status"] = "succeeded"\n', start)
    extra = source[start:end]
    assert extra.count(b"\n") == 18 and hashlib.sha256(extra).hexdigest() == ADDITION
    old = source[:start] + source[end:]
    assert len(old) == 41523 and hashlib.sha256(old).hexdigest() == PREVIOUS
    return old


def check_nonexport_service(path, recorded):
    assert recorded == PREVIOUS
    assert hashlib.sha256(service_before_notice(path)).hexdigest() == recorded
