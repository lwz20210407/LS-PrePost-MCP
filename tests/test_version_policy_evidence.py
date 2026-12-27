"""A historical Native/versions.py binding can cross only the recorded G01 append."""

from pathlib import Path

import pytest

from tests.version_policy_evidence import CURRENT, MEASURED, MODULE, assert_version_extension


def test_version_extension_requires_the_archived_digest_and_its_own_file(tmp_path):
    assert_version_extension(MODULE, MEASURED)
    with pytest.raises(AssertionError):
        assert_version_extension(MODULE, CURRENT)
    copy = tmp_path / "versions.py"
    copy.write_bytes(MODULE.read_bytes())
    with pytest.raises(AssertionError):
        assert_version_extension(copy, MEASURED)


@pytest.mark.parametrize("offset", [0, 10282, 10283, 10715])
def test_version_extension_rejects_single_byte_changes_in_both_sections(monkeypatch, offset):
    changed = bytearray(MODULE.read_bytes().replace(b"\r\n", b"\n"))
    changed[offset] ^= 1
    read = Path.read_bytes
    monkeypatch.setattr(Path, "read_bytes", lambda path: bytes(changed) if path == MODULE else read(path))
    with pytest.raises(AssertionError):
        assert_version_extension(MODULE, MEASURED)
