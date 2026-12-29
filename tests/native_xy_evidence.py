"""Bind D93 BINOUT measurements to their original modules across the beam route addition."""

import hashlib
import subprocess
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "src/ls_prepost_mcp"
D93 = "3c0f23f734e02362c47e6c15b6b65d5889f37034"
EXPECTED = {
    "native_binout_database.py": (
        "1eef9d056a78361d8bbde4c1243d09239af804aed37a1ece7dd38d383b903d16",
        "aa1d20538ff1e58bfd2fb87dd269c76363ce21f9e02134a8ca2ffcdb532f6d68",
    ),
    "native_binout_xy.py": (
        "109a9a65e693d73f1e49eb7540312058c219503a17cce431db1e483e15888857",
        "dbc9726477663426dc0f30ea6583348f96c2a335a50a99667d8772de5aaf7123",
    ),
    "native_rcforc_xy.py": (
        "e5015a1d9d3fce3624717c165dd7fec0b4eab3c474ebe36dfd5ec1edf26a1fb1",
        "1312afb6d415e3091461dd63b949512360b98a1276d764029f8f94992af3db36",
    ),
    "native_spcforc_xy.py": (
        "bc1a844a6c5597bbbac43a6a64c97e5115c662a8deb9211bf377b82ecb8673db",
        "288b914918955a25a4401d28a8abb02e6c9b1b62b8766690dfc389ca8a530bf9",
    ),
    "native/versions.py": (
        "016078254d3910a788c51636f68e323019acffe8ea3140f4dbba358e18ff9284",
        "68874752104de25520705aaa0c38a3798d06bb08c8b258b943454d9a57edd2c2",
    ),
    "results_target_tools.py": (
        "22cad0f3a4f259a7a7e8faec627a3a17edafed5facce6560e9f86c4da71f1b7f",
        "70212ca1802e8cedb632fb4fed904d61e1b53d15c275672298751ea92714fe8d",
    ),
}


D94 = "00c2391e4b2ce3ef3d72e3106aa9ded392ade36f"
RBDOUT = {
    "native_binout_database.py": "bd29a4eae137c62149cd3de45f7a54e594fc384745b81874438f4b1afab352e1",
    "native_binout_xy.py": "cfe8a632068c563e5d8d1d6c3b3ef7b35774a9c0c287e14c3389281959442b5c",
    "results_target_tools.py": "c8189d629180c7722452898bdeda2b4accb4449a1219f74e8f110bb65e9fab19",
    "native_rbdout_xy.py": "4f6475ed18fe34719aa873715d5ebab7791761291b10a9f715cbeba5a1991009",
}


D99 = "0921b3a6335e1921d3d1ad03c870603c2a3d8a10"
COMPONENT_ONLY = {
    "native/versions.py": "a22f07af3c13bc41f3fe3c646de9262e6020fb76b2480c759887b48d1e976c5f",
    "native_rbdout_xy.py": "88a8f1b9115ebd13c21d53d72a46954eacd4334c2e35549daa92c6f1c019297f",
    "native_binout_database.py": "54aad0be0f44e0483ffe467a87733ca58cef4ea52bc84eaa206303965ce74637",
    "results_target_tools.py": "5fe0335b50253e4bc8916c5a5e26a5b8ea222ea75c8ddb49129b0995217e8fe5",
}


def checked_d99_source(path):
    """Lock the old four-build RBDOUT reader and the separate exact-resource 4.14 extension."""
    assert path.resolve(strict=True) == path
    name = path.relative_to(PACKAGE).as_posix()
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    if name not in COMPONENT_ONLY:
        return raw
    assert hashlib.sha256(raw).hexdigest() == COMPONENT_ONLY[name]
    prior = subprocess.check_output(["git", "show", D99 + ":src/ls_prepost_mcp/" + name], cwd=ROOT)
    if name == "native/versions.py":
        assert hashlib.sha256(prior).hexdigest() == EXPECTED[name][1]
        start, stop = b"def has_exact_version_resource(", b"# PR #87: relative dependency names"
        assert raw[:raw.index(start)] + raw[raw.index(stop):] == prior
        assert b"def require_rbdout_xy(" in raw[raw.index(start):raw.index(stop)]
    else:
        assert hashlib.sha256(prior).hexdigest() == RBDOUT[name]
    return prior


def checked_d94_source(path):
    """Lock both the original beam modules and the exact RBDOUT addition."""
    assert path.resolve(strict=True) == path
    name = path.relative_to(PACKAGE).as_posix()
    raw = checked_d99_source(path)
    if name not in RBDOUT:
        return raw
    assert hashlib.sha256(raw).hexdigest() == RBDOUT[name]
    if name == "native_rbdout_xy.py":
        return raw
    checked_d94_source(PACKAGE / "native_rbdout_xy.py")
    prior = subprocess.check_output(["git", "show", D94 + ":src/ls_prepost_mcp/" + name], cwd=ROOT)
    assert hashlib.sha256(prior).hexdigest() == EXPECTED[name][1]
    if name == "native_binout_xy.py":
        # Same numeric reader and clock bounds. Only the two literal header lines are supplied separately.
        assert prior.split(b"for index in range(states):", 1)[1] == raw.split(b"for index in range(states):", 1)[1]
    if name == "native_binout_database.py":
        assert prior.split(b"def _columns", 1)[1].split(b"def verify", 1)[0] == (
            raw.split(b"def _columns", 1)[1].split(b"def verify", 1)[0]
        )
    return prior


@lru_cache(maxsize=None)
def recorded(name):
    path = "src/ls_prepost_mcp/" + name
    return subprocess.check_output(["git", "show", D93 + ":" + path], cwd=ROOT)


def checked_d93_source(path):
    """Reconstruct the active module exactly from the D93 Git blob and these limited edits."""
    assert path.resolve(strict=True) == path
    name = path.relative_to(PACKAGE).as_posix()
    raw = checked_d94_source(path)
    if name not in EXPECTED:
        return raw
    prior = recorded(name)
    assert hashlib.sha256(prior).hexdigest() == EXPECTED[name][0]
    assert hashlib.sha256(raw).hexdigest() == EXPECTED[name][1]
    current = prior
    if name in {"native_rcforc_xy.py", "native_spcforc_xy.py"}:
        current = current.replace(
            b"from .native import commands",
            b"from .native import commands\nfrom .native.versions import uses_binout_xy",
        ).replace(b"plan.file_version not in xy.LEGACY", b"not uses_binout_xy(plan.file_version)")
    elif name == "native_binout_xy.py":
        current = current.replace(
            b'LEGACY = {"4.10.0.1", "4.11.0.1", "4.12.0.1", "4.13.0.1"}\n\n', b""
        ).replace(b"reader.read(database, name)", b'reader.read(*database.split("/"), name)')
    elif name == "native_binout_database.py":
        current = current.replace(
            b"from . import native_rcforc_xy as rc",
            b"from . import native_elout_xy as beam\nfrom . import native_rcforc_xy as rc",
        ).replace(
            b"or rc.select(plan, data, columns)", b"or rc.select(plan, data, columns) or beam.select(plan, data)"
        ).replace(
            b"""    symbol = f"{data['database']}/{request.component}" if request else plan.symbol""",
            b'''    group = "elout/beam" if isinstance(request, beam.Request) else data["database"]
    symbol = f"{group}/{request.component}" if request else plan.symbol''',
        ).replace(
            b"                registry = dict(contact_columns=[list(pair) for pair in columns])",
            b'''                registry = dict(contact_columns=[list(pair) for pair in columns])
            elif isinstance(request, beam.Request):
                title = beam.title(staged, request, len(times))
                registry = dict(beam_id=request.beam_id, beam_id_states=len(times))''',
        )
        added = PACKAGE / "native_elout_xy.py"
        assert added.resolve(strict=True) == added
        assert hashlib.sha256(added.read_bytes().replace(b"\r\n", b"\n")).hexdigest() == (
            "a52c4626212c713fb64b6aef1279f90814b9f9cffa95255306719f20cf7f3a8d"
        )
        checked_d93_source(PACKAGE / "native/versions.py")
    elif name == "results_target_tools.py":
        current = current.replace(
            b"        and RCFORC y_force and x_moment stored in binout0000 by contact ID and side.",
            b"""        RCFORC y_force and x_moment stored in binout0000 by contact ID and side, and
        ELOUT beam axial and moment_s in binout0004 with one fixed beam at every state.""",
        )
    elif name == "native/versions.py":
        start, end = b"# Q06: ID-sensitive", b"# PR #87: relative dependency names"
        addition = raw[raw.index(start):raw.index(end)]
        assert b'def uses_binout_xy(file_version):' in addition
        assert b'frozenset(("4.10.0.1", "4.11.0.1", "4.12.0.1", "4.13.0.1"))' in addition
        current = current.replace(end, addition + end)
    assert current == raw
    return prior
