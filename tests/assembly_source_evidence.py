"""Check pre-guard mesh sources without attributing their measurements to the new code."""
import hashlib
from pathlib import Path

from tests.export_notice_evidence import SERVICE_NAME, check_nonexport_service
from tests.material_enum_evidence import CARDS_PATH, before_enum_setter
from tests.shell_segment_evidence import before_shell_segments
from tests.version_policy_evidence import before_binout_policy

ROOT = Path(__file__).resolve().parents[1]
OPERATIONS = "src/ls_prepost_mcp/domain/model/operations.py"
BEFORE = "26ccf7465d197412f73904f5eb0abf7844c7eab00ab8238ebeb1189fd0f7e34f"
AFTER = "be9cc19552be0cd6976dc130f0eb7ece428b0cbfbb726fd5ec922020ea613f69"


def check_assembly_source(path, measured):
    """Recover the exact pre-guard mesh, export and enum sources used for the earlier runs."""
    if path == SERVICE_NAME:
        return check_nonexport_service(ROOT / path, measured)
    raw = before_enum_setter(ROOT / path) if path == CARDS_PATH else before_binout_policy(ROOT / path)
    if path == OPERATIONS:
        raw = before_shell_segments(path)
        assert measured == BEFORE and hashlib.sha256(raw).hexdigest() == AFTER
        start = raw.index(b"def _require_assembly_mesh(")
        stop = raw.index(b"def _mesh_op(", start)
        guard = raw[start:stop]
        original = guard[guard.index(b"    for block in deck.iter_blocks():"):].rstrip() + b"\n"
        assert original.count(b"{operation}") == 1
        raw = raw[:start] + raw[stop:]
        raw = raw.replace(b'    _require_assembly_mesh(deck, edit["op"])\n', b"")
        raw = raw.replace(b'    _require_assembly_mesh(deck, "check_model")\n',
                          original.replace(b"{operation}", b"check_model"))
    assert hashlib.sha256(raw).hexdigest() == measured, path
