"""Registered optional public inputs, never copied into the repository."""
import os
from pathlib import Path

import pytest

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.service import Service
from tools.fetch_corpus import entries, load_registry, plain_path, resolve
from tools.verify_ascii_nodout_corpus import CASES, components_for, literal_reference, verify_case


@pytest.mark.parametrize("case", CASES, ids=[c[0] for c in CASES])
def test_public_nodout_all_nine_literal_components(tmp_path, case):
    location = os.environ.get("LSPP_CORPUS_DIR")
    if not location:
        pytest.skip("Set LSPP_CORPUS_DIR to existing registered public NODOUT inputs")
    result = verify_case(plain_path(Path(location)), tmp_path, case)
    assert result["source_unchanged"] and result["source_directory_unchanged"]


@pytest.mark.parametrize("case", CASES, ids=[c[0] for c in CASES])
def test_public_nodout_all_nine_literal_rotation_components(tmp_path, case):
    location = os.environ.get("LSPP_CORPUS_DIR")
    if not location:
        pytest.skip("Set LSPP_CORPUS_DIR to existing registered public NODOUT inputs")
    result = verify_case(plain_path(Path(location)), tmp_path, case, table_kind="rotation")
    assert result["table_kind"] == "rotation"
    assert result["source_unchanged"] and result["source_directory_unchanged"]


@pytest.mark.parametrize("corpus_id,reason", [
    ("result.node997__dyna_pladebuk.Plade_300_150_4.BB", "No NODOUT"),
    ("result.mlp6__fem.tests", "underflows"),
])
def test_public_nodout_explicit_no_data_or_unrepresentable_number_limit(tmp_path, corpus_id, reason):
    location = os.environ.get("LSPP_CORPUS_DIR")
    if not location:
        pytest.skip("Set LSPP_CORPUS_DIR to existing registered public NODOUT inputs")
    corpus = plain_path(Path(location))
    source = plain_path(resolve(entries(load_registry())[corpus_id], corpus) / "nodout")
    result = Service(Settings(tmp_path, allowed_roots=(corpus,))).extract_database(
        str(source), "nodout", "z_displacement", "declared_source")
    assert result["status"] == "failed" and not result["artifacts"]
    assert reason in result["error"]["message"]


def test_independent_reference_does_not_use_the_fixed_width_slicer(tmp_path):
    from tests.test_ascii_nodout_database import TEXT

    source = tmp_path / "nodout"
    source.write_text(TEXT)
    times, ids, data = literal_reference(source)
    assert times == [0., 2.] and ids == [90, 10]
    assert data[0., 90] == [1., -2., 3., -4., 5., -6., 7., -8., 9.]


def test_rotation_reference_uses_handwritten_fields_and_whole_numeric_rows(tmp_path):
    from tests.test_ascii_nodout_rotations import TEXT

    assert components_for("rotation") == [
        "x_rotation", "y_rotation", "z_rotation",
        "x_angular_velocity", "y_angular_velocity", "z_angular_velocity",
        "x_angular_acceleration", "y_angular_acceleration", "z_angular_acceleration",
    ]
    source = tmp_path / "nodout"
    source.write_text(TEXT, encoding="utf8")
    times, ids, data = literal_reference(source, "rotation")
    assert times == [0., 2.] and ids == [1200000, 1100002]
    assert data[0., 1200000] == [1.25, -2.5, 3.75, -4.25, 5.5, -6.75, 7.25, -8.5, 9.75]
    assert data[2., 1100002] == [-31.25, 32.5, -33.75, 34.25, -35.5, 36.75, -37.25, 38.5, -39.75]


@pytest.mark.parametrize("suffix", [" 3.0", " bad"])
def test_rotation_reference_rejects_extra_tokens_instead_of_slicing_them(tmp_path, suffix):
    from tests.test_ascii_nodout_rotations import ROTATION, TEXT

    lines = TEXT.splitlines(True)
    index = lines.index(ROTATION + "\n") + 1
    lines[index] = lines[index].rstrip() + suffix + "\n"
    source = tmp_path / "nodout"
    source.write_text("".join(lines), encoding="utf8")
    with pytest.raises(AssertionError):
        literal_reference(source, "rotation")


def test_reference_table_kind_is_explicit(tmp_path):
    with pytest.raises(ValueError, match="table_kind"):
        literal_reference(tmp_path / "not-opened", "all")


@pytest.mark.parametrize("table_kind", ["translation", "rotation"])
def test_independent_verifier_compares_service_output_for_each_table_family(tmp_path, monkeypatch, table_kind):
    import hashlib

    from tests.test_ascii_nodout_rotations import TEXT
    from tools import verify_ascii_nodout_corpus as verifier

    corpus = tmp_path / "corpus"
    corpus.mkdir()
    source = corpus / "nodout"
    source.write_text(TEXT, encoding="utf8")
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    monkeypatch.setattr(verifier, "load_registry", lambda: {})
    monkeypatch.setattr(verifier, "entries", lambda registry: {"synthetic": {}})
    monkeypatch.setattr(verifier, "resolve", lambda entry, root: corpus)
    monkeypatch.setattr(verifier, "read_catalogs", lambda registry, root: ({"nodout": {"sha256": digest}}, {}))
    result = verify_case(corpus, tmp_path / "output", ("synthetic", 2, 2), table_kind=table_kind)
    assert result["stored_ids"] == [1200000, 1100002] and result["table_kind"] == table_kind
    assert len(result["curves"]) == 9 and sum(curve["compared_values"] for curve in result["curves"]) == 36
