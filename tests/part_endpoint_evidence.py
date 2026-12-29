"""Bind earlier G03/G04 measurements to the source before endpoint handoff changes."""
import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
QUERY = "src/ls_prepost_mcp/entity_query.py"
SELECTORS = "src/ls_prepost_mcp/domain/model/selectors.py"
OWNERSHIP = "src/ls_prepost_mcp/domain/model/endpoint_ownership.py"
PICKS = "src/ls_prepost_mcp/macro_picks.py"
SOURCE_PAIRS = {
    PICKS: (
        "fe16c49f84b4f01c885452c9a9dce1878f983ccb14a35b534c4ace7fe8af312d",
        "2e5e962dcc8eb46b1900faf358319edc1f2a334785fbe30862dcdafef9654732",
    ),
    QUERY: (
        "e4ae32d3ea9f34ce37935974c4e89c507ee7bbfb0a364ee84b45f2b52d0c2b9b",
        "bc97249fa63de2c1bfab783dcf8b9e57fe6f5b0ba5d3a15ad7f8a20bcc0f4579",
    ),
    SELECTORS: (
        "d5c29027bde59c3fd6ed299d9f8117149cdcf5f463f4b2de5a073d1bd5cce8c3",
        "acedf76d2a4f43a6c57416980cecbef341be7b9346bd921e2f2099ee4935adbc",
    ),
}
OWNERSHIP_HASH = "713302b12c2b3e723143d8124ce4adac6fc5fb054ba5deca558dd31b4acc2b64"


def digest(path):
    return hashlib.sha256((ROOT / path).read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def check_endpoint_source(path, measured):
    """Keep the measured digest and independently verify the post-change modules."""
    if path in SOURCE_PAIRS:
        prior, current = SOURCE_PAIRS[path]
        assert measured == prior and prior != current, path
        assert digest(OWNERSHIP) == OWNERSHIP_HASH
        assert digest(path) == current, path
    else:
        assert digest(path) == measured, path
