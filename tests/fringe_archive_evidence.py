"""D70 source checks for the retained Q02 and Q09 archives.

The new shell camera accepts selected-part averaging. The archived requests
either disabled averaging or projected the entire sheet at zoom 1. Their
programs and images are checked separately in test_fringe_archive_programs.
"""

import hashlib
import subprocess
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BEFORE = "ac0032ef9c150d93397ac839c71ffc1e3eca97bd"
AFTER = "bb06f980b681093288a4f177687020adc46d2e6e"
PACKAGE = ROOT / "src/ls_prepost_mcp"
MEASURED = {
    "fringe_tools.py": "c9813b11de9f87f75696075b3ea4fab7079bcc91b94e083f90e0610ab7915773",
    "fringe_render.py": "f13fd3484eb2710a93633a30e031daa009db6fd6218fc9644cee116629dfc8f3",
    "fringe_presentation.py": "eff5919cafebe0f58a72fbe9b303c716f54d1488f298275f55e5adbb98276473",
    "fringe_shell.py": "a98c4a3e1812e7b9428fca2fa3ecad1763d190f34a77642d6ac8dc7c06a15b2f",
}
UPDATED = {
    "fringe_tools.py": "d2e3b5c624fbedbd2b99db71c2e9bd9d7dbf92595002a4d6b4ac575835cf55df",
    "fringe_render.py": "b7e1a4d47d9d1214af84b19673034494b49d87e5ceed65fc9220edc72a4938f1",
    "fringe_presentation.py": "a647f43b0489254059a8671c740ef55572f90f7aaaf7334f0f28b66385fdccbb",
    "fringe_shell.py": "de7add8e113afb8d2a948a52c6c26c4884edcb7b599113bd073476697c9aa955",
}


def _digest(data):
    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()


@lru_cache(maxsize=1)
def _history():
    def git(*args):
        return subprocess.check_output(["git", "--no-optional-locks", *args], cwd=ROOT, timeout=30)

    assert git("rev-parse", AFTER + "^").decode().strip() == BEFORE
    paths = {name: (PACKAGE / name).relative_to(ROOT).as_posix() for name in MEASURED}
    assert set(git("diff", "--name-only", BEFORE, AFTER, "--", "src").decode().splitlines()) == set(paths.values())
    for revision, pins in [(BEFORE, MEASURED), (AFTER, UPDATED)]:
        assert {name: _digest(git("show", revision + ":" + path)) for name, path in paths.items()} == pins


def assert_current_render(path, expected):
    """No existing path may change except dispatch for selected, averaged 4.14 shells."""
    _history()
    assert path == PACKAGE / "fringe_render.py" and path.resolve(strict=True) == path
    assert expected == UPDATED[path.name]
    original = subprocess.check_output(
        ["git", "--no-optional-locks", "show", AFTER + ":src/ls_prepost_mcp/fringe_render.py"], cwd=ROOT
    )
    assert _digest(original) == expected
    marker = b'            display = inspect_display(files["fringe.png"], image, version, averaging, mesh, live, active)'
    replacement = b"""            if private and part_id is not None and averaging != "none":
                from .fringe_dense_control import inspect_part

                display = inspect_part(service, snapshot, output, exe, summary, files["fringe.png"], mesh, live, active)
            else:
                display = inspect_display(files["fringe.png"], image, version, averaging, mesh, live, active)"""
    assert original.count(marker) == 1
    assert path.read_bytes().replace(b"\r\n", b"\n") == original.replace(marker, replacement)


def assert_archive_module(path, expected):
    """Match every module exactly, including both revisions of the four projection files."""
    assert path.resolve(strict=True) == path
    if path.parent == PACKAGE and path.name in MEASURED:
        _history()
        assert expected == MEASURED[path.name]
        expected = UPDATED[path.name]
        if path.name == "fringe_render.py":
            return assert_current_render(path, expected)
    assert _digest(path.read_bytes()) == expected, path
