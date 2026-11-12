"""Small finite files/streams prove verifier budgets without large allocations."""
import io
import json
from pathlib import Path

import pytest

from tests.test_lspp_rbdout_csv_parser import TEXT
from tools import verify_lspp_rbdout_csv as verifier


def test_hash_actual_oversize_is_rejected_before_read(tmp_path, monkeypatch):
    source = tmp_path / "input"
    source.write_bytes(b"a" * 16)
    monkeypatch.setattr(verifier, "MAX_BYTES", 8, raising=False)
    with pytest.raises(AssertionError, match="before hashing"):
        verifier.sha(source)


def test_hash_growth_after_stat_is_bounded_to_one_detection_byte(tmp_path, monkeypatch):
    source = tmp_path / "input"
    source.write_bytes(b"aaaa")
    monkeypatch.setattr(verifier, "MAX_BYTES", 8, raising=False)
    original = Path.open
    # The pathname stat sees 4 bytes, but the opened finite stream has grown to
    # 16. This is deliberately finite on both old and fixed implementations.
    stream = io.BytesIO(b"a" * 16)
    consumed = []

    class Growth:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def readable(self):
            return True

        def read(self, count=-1):
            data = stream.read(count)
            consumed.append(len(data))
            return data

        def readinto(self, buffer):
            count = stream.readinto(buffer)
            consumed.append(count)
            return count

    def opened(path, *args, **kwargs):
        return Growth() if path == source else original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", opened)
    with pytest.raises(AssertionError, match="while hashing"):
        verifier.sha(source)
    assert sum(consumed) == 9  # cap + exactly one EOF/growth detection byte.


def test_reference_actual_oversize_is_rejected_before_parsing(tmp_path, monkeypatch):
    source = tmp_path / "input.csv"
    source.write_text(TEXT, encoding="utf-8")
    monkeypatch.setattr(verifier, "MAX_BYTES", source.stat().st_size - 1, raising=False)
    with pytest.raises(AssertionError, match="byte budget"):
        verifier.literal_reference(source)


def test_reference_growth_after_stat_is_refused_by_open_descriptor(tmp_path, monkeypatch):
    from ls_prepost_mcp.domain.results import ascii_records

    source = tmp_path / "input.csv"
    source.write_text(TEXT, encoding="utf-8")
    monkeypatch.setattr(verifier, "MAX_BYTES", source.stat().st_size + 3, raising=False)
    original = ascii_records.bounded_lines

    def grows(*args, **kwargs):
        source.write_bytes(source.read_bytes() + b"123456789")
        yield from original(*args, **kwargs)

    monkeypatch.setattr(ascii_records, "bounded_lines", grows)
    with pytest.raises(ValueError, match="byte budget"):
        verifier.literal_reference(source)


def test_reference_record_budget_is_independent_of_csv_field_limit(tmp_path, monkeypatch):
    source = tmp_path / "input.csv"
    source.write_text(TEXT, encoding="utf-8")
    monkeypatch.setattr(verifier, "MAX_RECORD_CHARS", 20, raising=False)
    with pytest.raises(ValueError, match="character bound"):
        verifier.literal_reference(source)


def test_reference_row_budget_prevents_retaining_additional_rows(tmp_path, monkeypatch):
    source = tmp_path / "input.csv"
    source.write_text(TEXT, encoding="utf-8")
    monkeypatch.setattr(verifier, "MAX_ROWS", 1, raising=False)
    with pytest.raises(AssertionError, match="data-row budget"):
        verifier.literal_reference(source)


def test_hash_and_reference_admit_exact_byte_and_row_boundaries(tmp_path, monkeypatch):
    source = tmp_path / "input.csv"
    source.write_bytes(TEXT.encode("utf-8"))
    monkeypatch.setattr(verifier, "MAX_BYTES", source.stat().st_size, raising=False)
    monkeypatch.setattr(verifier, "MAX_ROWS", 3, raising=False)
    assert len(verifier.sha(source)) == 64
    assert len(verifier.literal_reference(source)["times"]) == 3


def test_catalog_read_is_independently_size_bounded(tmp_path, monkeypatch):
    source = tmp_path / "manifest.json"
    source.write_text(json.dumps({"p": "123456789"}), encoding="utf-8")
    monkeypatch.setattr(verifier, "MAX_METADATA_BYTES", 8)
    with pytest.raises(AssertionError, match="metadata-size bound"):
        verifier.load_catalog(source)
