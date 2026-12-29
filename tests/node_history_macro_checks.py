"""Check the compiler used for the original A05/A07 captures and its two node selector extensions."""

import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMPILER = "src/ls_prepost_mcp/native_macros.py"


def check_compiler_extension(path, measured):
    """Reverse the two exact measurement and history selector changes against all three pinned files."""
    assert path == COMPILER
    assert measured == "e8ecf63b59fd4af765a3cf0c30c7f2a40fbb0da8ae2528423f2eaa293d58009e"
    raw = (ROOT / path).read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == "80b0f5e424bb6e415b35ff34f622c38d981a490384fc5ecc8f004ef649841fe6"
    start = raw.index(b"def _distance_node_arguments(")
    raw = raw[:start] + raw[raw.index(b"def bind_line(", start):]
    guard = (b"if key in bound_picks and not (\n"
             b'                    pick == "n" and _distance_node_arguments(line, parameters, defaults, bound_picks)):')
    assert raw.count(guard) == 1
    raw = raw.replace(guard, b"if key in bound_picks:")
    assert hashlib.sha256(raw).hexdigest() == "50118e7a3dd204071c9e927004624315b21199c070a7d0d7ce6b458d1e9cb583"
    start = raw.index(b"def _history_node_argument(")
    raw = raw[:start] + raw[raw.index(b"def bind_line(", start):]
    raw = raw.replace(
        b"        if _history_node_argument(prefix, suffix):",
        rb'''        if (re.fullmatch(r"[ \t]*genselect[ \t]+node[ \t]+add[ \t]+node[ \t]+", prefix, re.I | re.ASCII)
                and re.fullmatch(r"/0[ \t]*", suffix)):''',
    )
    raw = raw.replace(b'                node_slot = pick == "n" and _history_node_argument(prefix, suffix)\n', b"")
    raw = raw.replace(b" and not node_slot):", b"):")
    assert hashlib.sha256(raw).hexdigest() == measured
