"""Verify the exact G03 macro reader before and after adding explicit paired-set picks."""

import hashlib
from pathlib import Path

from tests.mixed_pick_evidence import before_mixed_picks

ROOT = Path(__file__).resolve().parents[1]
RESULT_PICKS = "src/ls_prepost_mcp/result_macro_picks.py"
ORIGINAL = "9abc7ac1fde7686f848756196116f8c7c1e74ecfa6b60313b12ab53c4c851e35"
REPLAY = {
    RESULT_PICKS: "55c92c004d92faf3c0a9ef735e62d4c6aff5c9984eb2bb09f0194c6490d67bb0",
    "src/ls_prepost_mcp/paired_sets.py": "45dfacf61ceea5d38943fe4aeb2e893d1c2c13d400cb9f2563e2403c3f315e2c",
    "src/ls_prepost_mcp/result_entities.py": "f972a271fea9e13fe72acc18e315ed49bf7c121394270a5b5fd4ae441ca8d345",
    "src/ls_prepost_mcp/entity_query.py": "bc97249fa63de2c1bfab783dcf8b9e57fe6f5b0ba5d3a15ad7f8a20bcc0f4579",
    "src/ls_prepost_mcp/macro_picks.py": "2e5e962dcc8eb46b1900faf358319edc1f2a334785fbe30862dcdafef9654732",
    "src/ls_prepost_mcp/domain/results/family.py": "f6c432c1d39e3e146c0195f34a6a9207b4ba521cef0789a4e610494c57213d64",
}


def check_result_macro_source(path, measured):
    """Reject drift on either side of the historical unpaired d3plot pick."""
    assert path == RESULT_PICKS and measured == ORIGINAL, path
    assert REPLAY[path] != ORIGINAL
    for name, token in REPLAY.items():
        raw = before_mixed_picks(ROOT / name)
        assert hashlib.sha256(raw).hexdigest() == token, name
