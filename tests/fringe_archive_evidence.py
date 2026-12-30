"""D70 source checks for the retained Q02 and Q09 archives.

The new shell camera accepts selected-part averaging. The archived requests
either disabled averaging or projected the entire sheet at zoom 1. Their
programs and images are checked separately in test_fringe_archive_programs.
"""

import hashlib
import subprocess
from functools import lru_cache
from pathlib import Path

from tests.export_notice_evidence import SERVICE_PATH, check_nonexport_service
from tests.history_columns_evidence import check_history_source
from tests.version_policy_evidence import before_binout_policy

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


@lru_cache(maxsize=1)
def _tensor_history():
    """Only the numeric reader in _table may differ from the D65–D79 sources."""
    path = "src/ls_prepost_mcp/fringe_sampling.py"
    sources = (
        "bbd99685d45173795822b1aff599f5c12858c045",  # D65
        "ee5d35c810e1eec60c47a9795940f082dfe33741",  # D68
        AFTER,  # D70
        "1eaed4d067d96b1bd1e193b4f7d521990288713e",  # D76
        "ecfc14c6f4c1d07c3f37e2a2da76cbe507d22858",  # D79
    )
    blobs = {
        subprocess.check_output(["git", "--no-optional-locks", "show", rev + ":" + path], cwd=ROOT)
        for rev in sources
    }
    original, = blobs
    assert _digest(original) == "8ae32b0aedc6b77bc381e1c84429266cac332b4664cbf7fbbd1096d369f9da41"
    return original


def assert_current_sampling(path, expected):
    assert path == PACKAGE / "fringe_sampling.py" and path.resolve(strict=True) == path
    original = _tensor_history()
    assert _digest(original) == expected
    current = path.read_bytes().replace(b"\r\n", b"\n")
    assert _digest(current) == "ca6177344417cbe320876d04861dacf247ad04c8deb51632eb27aeeae8f96e36"
    start = current.index(b"def _native_number(token):")
    end = current.index(b"def _table(", start)
    restored = current[:start] + current[end:]
    assert restored.count(b"_native_number(") == 2
    assert restored.replace(b"_native_number(", b"float(") == original


@lru_cache(maxsize=1)
def _prior_window_reader():
    revision = "76d4aff0815fcca9292c0b0eeda88cc1c5389560"
    name = "src/ls_prepost_mcp/fringe_window_image.py"
    original = subprocess.check_output(["git", "--no-optional-locks", "show", revision + ":" + name], cwd=ROOT)
    assert _digest(original) == "7b33a59aee47f671ff7a197525422170e316c378caf7ba8adca911b6ab76e9cd"
    return original


def assert_current_window_reader(path, expected):
    """D82 added one guarded mixed solid EPS label. Preserve the four original rows."""
    assert path == PACKAGE / "fringe_window_image.py" and path.resolve(strict=True) == path
    original = _prior_window_reader()
    assert _digest(original) == expected
    current = path.read_bytes().replace(b"\r\n", b"\n")
    assert _digest(current) == "b8aa439010db18bf8dd72cf1af0eadbdd1097d05dd9f031ab0de55018b7e1fc8"
    # Reconstruct the exact reader used by the D70 and D76 shell runs,
    # the paired control, earlier variable matrices and Q09 movie frames.
    for start, end in (
        (b"    # In a mixed model,", b"    result = _header(quantity,"),
        (b"    if reference:\n", b"    ticks, palette = _legend(rgb)"),
        (b"    mixed_solid_eps = (\n", b"    return labels, _read(rgb,"),
    ):
        assert current.count(start) == 1
        begin = current.index(start)
        current = current[:begin] + current[current.index(end, begin):]
    assert current.count(b", mixed_solid_eps=") == 2
    current = current.replace(b", mixed_solid_eps=False", b"")
    assert current.replace(b", mixed_solid_eps=mixed_solid_eps", b"") == original


# These native recordings predate the printable ASCII calibration. Check both
# readers against their old bytes and the current implementation separately.
_TITLE_READERS = {
    PACKAGE / "fringe_image.py": (
        "8207c4e8c7a324bc40a29182a24de49b100da54a179d7d94dee671288c0425a6",
        "c16110891dd13830a57015209fd5993c0b85bbd3f4ee4071cbaf3063dbca1643",
    ),
    PACKAGE / "fringe_window_title.py": (
        "5a2f2ec914bd4ec92a8187af3804914644f7c1710141ac7c272c751679949c12",
        "888452f8358fd6e0186ceb295531c5f462bb122f160491b9da1d948e30d16d3e",
    ),
}


def before_printable_titles(path):
    if path not in _TITLE_READERS:
        return before_binout_policy(path)
    original, current = _TITLE_READERS[path]
    assert path.resolve(strict=True) == path and _digest(path.read_bytes().replace(b"\r\n", b"\n")) == current
    ref = "44ac085a2ef88c3593db8240d7f19bae32cc9414:" + path.relative_to(ROOT).as_posix()
    measured = subprocess.check_output(["git", "show", ref], cwd=ROOT, timeout=20)
    assert _digest(measured) == original
    return measured


def assert_archive_module(path, expected):
    """Match every module exactly, including both revisions of the four projection files."""
    assert path.resolve(strict=True) == path
    if path in {PACKAGE / "history_tools.py", PACKAGE / "native_results.py"}:
        return check_history_source(path, expected)
    if path == PACKAGE / "fringe_window_image.py":
        return assert_current_window_reader(path, expected)
    if path == PACKAGE / "fringe_sampling.py":
        return assert_current_sampling(path, expected)
    if path.parent == PACKAGE and path.name in MEASURED:
        _history()
        assert expected == MEASURED[path.name]
        expected = UPDATED[path.name]
        if path.name == "fringe_render.py":
            return assert_current_render(path, expected)
    if path == SERVICE_PATH:
        return check_nonexport_service(path, expected)
    assert _digest(before_printable_titles(path)) == expected, path
