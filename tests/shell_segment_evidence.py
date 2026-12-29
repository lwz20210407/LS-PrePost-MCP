"""Verify D86 shell dispatch and reverse its two exact source edits for historical checks."""
import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODEL = "src/ls_prepost_mcp/domain/model/"
DISPATCH = MODEL + "operations.py"
PROPAGATION = MODEL + "shell_propagation.py"
CURRENT = {
    DISPATCH: "5f97c0928ca75bd8997ad435387557e0f2c0d73f8f27152a679062fa1d895bce",
    PROPAGATION: "e2dfca483a65908595959e711cd15111be319e26d2960a66af0ffcb94d30571c",
    MODEL + "shell_segments.py": "3407f5ac0d2b295b9637ea21f8a06b3f7e85cf25cbcff6c83055dcf8f7dffff1",
}
PRIOR = {
    DISPATCH: "be9cc19552be0cd6976dc130f0eb7ece428b0cbfbb726fd5ec922020ea613f69",
    PROPAGATION: "ccb0b09fd59b37ec3b0d4a91a6ddcffbc7b66b8a5344e0810da8d0d583e72b93",
}


def before_shell_segments(path):
    """Keep old captures bound to exactly their own dispatch and propagation bytes."""
    assert path in PRIOR, path
    current = {}
    for name, expected in CURRENT.items():
        raw = (ROOT / name).read_bytes().replace(b"\r\n", b"\n")
        assert hashlib.sha256(raw).hexdigest() == expected, name
        current[name] = raw
    raw = current[path]
    if path == DISPATCH:
        raw = raw.replace(b"    A shell Selector keeps each selected shell face in ascending user EID order.\n", b"")
        start = raw.index(b'            chosen = selectors.selector(edit["selector"])\n')
        stop = raw.index(b'            nodes = np.asarray(_selected(deck, chosen, "node")', start)
        raw = raw[:start] + raw[stop:].replace(b'_selected(deck, chosen, "node")',
                                            b'_selected(deck, edit["selector"], "node")', 1)
    else:
        start = raw.index(b'    validate_linear_shells(deck, "Feature angle")\n')
        stop = raw.index(b'    for block in deck.blocks("*NODE*"):', start)
        dispatch = raw[start:stop].splitlines()[1]
        raw = raw[:start] + raw[stop:].replace(b'FieldError(f"{purpose} needs plain', b'FieldError("Feature angle needs plain')
        raw = raw.replace(b"\n\n\ndef _registry(", b"\n" + dispatch + b"\n\n\ndef _registry(")
        body, helper = raw.split(b"\n\n\ndef checked_faces(")
        check = helper[helper.index(b"    corners, tri ="):helper.index(b"    return corners, normals")]
        raw = body.replace(b"    corners, normals = checked_faces(node_ids, xyz, connectivity[scope])\n",
                           check.replace(b"_shell_corners(connectivity)", b"_shell_corners(connectivity[scope])")) + b"\n"
    assert hashlib.sha256(raw).hexdigest() == PRIOR[path], path
    return raw
