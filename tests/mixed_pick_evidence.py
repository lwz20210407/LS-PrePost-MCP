"""Reconstruct all three readers for historical measurements before the A05 mixed picks fix."""

import hashlib
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "src/ls_prepost_mcp"
QUERY = ROOT / "entity_query.py"
PICKS = ROOT / "macro_picks.py"
PROGRAMS = ROOT / "programs.py"
CHANGES = {
    QUERY: (
        "bc97249fa63de2c1bfab783dcf8b9e57fe6f5b0ba5d3a15ad7f8a20bcc0f4579",
        "f6a4c3b4fa019bda24b2f4845a9621e00095a5735cdcff152c79c4f58cb93211",
    ),
    PICKS: (
        "2e5e962dcc8eb46b1900faf358319edc1f2a334785fbe30862dcdafef9654732",
        "ad3ef8e442ef212ac4494272029675054b3cfa190ebda1f124f3e67cf4156435",
    ),
    PROGRAMS: (
        "9163ad75d8fb690b0eaa4a262f1458b3a5aab941e3f8bbaefc565f8667b39b0f",
        "67b7000515f24d781ca31530fb58d1d74916b0fd200be6430a8c3dde4c30c785",
    ),
}

# G03/G04 measurements used these example clients before the A05 solid replay.
_WORKFLOWS = ROOT.parents[1] / "examples/workflows"
_BEFORE_SOLID = {
    _WORKFLOWS / "mcp_macro_replay.py": (
        "915618ac5e9a82bb92bf0b35a51508e528dd4c09f92aa8831a888c17cae59889",
        "bb4cdbd25d580a84823dfaa28d8bf0e58eca688291d9978c043c2724f7ca98da",
    ),
    _WORKFLOWS / "native_macro_replay.py": (
        "83d5a030b905e37904637a05aa876d494e27d7035ce1cd62a77dfc0280dc439a",
        "9dde173059d3713dfa4462f734fa839f7d27e3eda0933502c8bde8d980074617",
    ),
}


def at_mixed_capture(path):
    """D103 used a literal verb in an error. The parser has already validated that token."""
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    if path == PICKS:
        assert path.resolve(strict=True) == path
        assert hashlib.sha256(raw).hexdigest() == "7aeac34ba9251e159ad1f918f48e4bf198cf28994c0bc61fefdc16576e256cc4"
        start = b'if len(words) != 5 or words[0].lower() != "genselect"'
        assert start in raw and raw.count(b"{words[0].lower()} requires") == 1
        raw = raw.replace(b"{words[0].lower()} requires", b"genselect requires")
        assert hashlib.sha256(raw).hexdigest() == CHANGES[path][1]
    return raw


def before_mixed_picks(path):
    """Check the earlier endpoint loop and the absence of explicit source checks."""
    raw = at_mixed_capture(path)
    if path in _BEFORE_SOLID:
        original, current = _BEFORE_SOLID[path]
        assert path.resolve(strict=True) == path and hashlib.sha256(raw).hexdigest() == current
        ref = "0c560c69f4985539f66a22ad3db11afe666f4641:examples/workflows/" + path.name
        previous = subprocess.check_output(["git", "show", ref], cwd=ROOT, timeout=15)
        assert hashlib.sha256(previous).hexdigest() == original
        return previous
    if path == ROOT.parents[1] / "examples/workflows/paired_identify.py":
        # The old client expected BEAM in the omissions of element queries.
        assert path.resolve(strict=True) == path
        assert hashlib.sha256(raw).hexdigest() == "ae8a4e4ba4c5b27e59712fd822efdb780da89ac076f4893367c02b90e41cda4b"
        ref = "9a9983a75954c9d258dae2ac924f8c8a5ee3e972:examples/workflows/paired_identify.py"
        raw = subprocess.check_output(["git", "show", ref], cwd=ROOT, timeout=15)
        assert hashlib.sha256(raw).hexdigest() == "dcef12d6d184f00a245a4d5e50eeff5315ac5d42ad168d19dd1c26cd63147cec"
        return raw
    if path not in CHANGES:
        return raw
    measured, current = CHANGES[path]
    assert path.resolve(strict=True) == path and hashlib.sha256(raw).hexdigest() == current, path
    if path == QUERY:
        first = raw.index(b"    # A shell or solid pick in a mixed deck")
        loop = raw.index(b"    for family in ", first)
        end = raw.index(b"    parts = np.asarray(", loop)
        indented = b"".join(b"    " + line for line in raw[loop:end].splitlines(keepends=True))
        raw = raw[:first] + b'    if kind in ("node", "part"):\n' + indented + raw[end:]
    elif path == PICKS:
        raw = raw[:raw.index(b"\n    # The (e) suffix denotes any supported element.")]
        raw = raw.replace(b"import NAME, REFERENCE, syntax_error", b"import NAME")
        raw = raw.replace(b"verify_domains(binding, macro, code):", b"verify_domains(binding, macro):")
    else:
        assert path == PROGRAMS
        raw = raw.replace(b"verify_domains(binding, native_macro, code)", b"verify_domains(binding, native_macro)")
    assert hashlib.sha256(raw).hexdigest() == measured, path
    return raw
