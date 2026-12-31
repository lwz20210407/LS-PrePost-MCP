"""Legal unsupported INCLUDE variants are product gaps, not unavailable inputs."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import tests.test_public_corpus_native as runner
from tools.public_corpus_preflight import input_classification


def tree():
    return dict(ok=True, problems=[], unsupported_native_variants=["*INCLUDE_AUTO_OFFSET"])


@pytest.mark.parametrize("fault", ["none", "modified", "reserved", "redirected"])
def test_raw_reference_uses_a_verbatim_private_tree_even_for_sibling_includes(tmp_path, fault):
    source = tmp_path / "source"
    folder = source / "model"
    folder.mkdir(parents=True)
    main = folder / "main.k"
    mesh = folder / "Inventory.JSON" if fault == "reserved" else source / "mesh.k"
    relative = "Inventory.JSON" if fault == "reserved" else "../mesh.k"
    main.write_bytes(f"*KEYWORD\n*INCLUDE\n{relative}\n*END\n".encode())
    mesh.write_bytes(b"*NODE\r\n1,0,0,0\r\n")
    original, identities = runner.input_tree(main, [main], keyword=True, allowed_roots=(source,))
    assert original["ok"] and len(identities) == 2
    dest = tmp_path / "isolated"
    if fault == "modified":
        mesh.write_bytes(b"*NODE\n2,0,0,0\n")
    if fault == "redirected":
        original["main_relative"] = "other.k"
    if fault != "none":
        error = {"modified": "source changed", "reserved": "reserved job file", "redirected": "changed the INCLUDE tree"}
        with pytest.raises(ValueError, match=error[fault]):
            runner._raw_reference_copy(main, original, identities, dest)
        return
    staged, copies = runner._raw_reference_copy(main, original, identities, dest)
    assert staged == dest / "model/main.k"
    assert set(copies) == {staged, dest / "mesh.k"}
    assert staged.read_bytes() == main.read_bytes() and (dest / "mesh.k").read_bytes() == mesh.read_bytes()
    assert not staged.samefile(main) and not (dest / "mesh.k").samefile(mesh)


def test_legal_variant_is_classified_as_a_product_gap():
    assert input_classification(tree()) == "product_unsupported_include_variant"


@pytest.mark.parametrize("admitted", [True, False])
def test_transform_raw_read_must_be_followed_by_admission_and_real_round_trip(monkeypatch, admitted):
    raw, round_trip, settings = Mock(), Mock(), Mock()
    monkeypatch.setattr(runner, "keyword_variant_reference", raw)
    monkeypatch.setattr(runner, "keyword_round_trip", round_trip)
    service = SimpleNamespace(settings=settings)
    record = dict(input_tree=dict(tree(), unsupported_native_variants=["*INCLUDE_TRANSFORM"]),
                  tree_sha256="input", checks=[])
    args = (service, "main.k", record)
    if admitted:
        settings.native_keyword_report.return_value = {"tree_sha256": "input"}
        runner.test_public_corpus({"kind": "keyword"}, args, None)
        round_trip.assert_called_once_with(*args)
    else:
        settings.native_keyword_report.side_effect = ValueError("Undefined transformation ID")
        with pytest.raises(pytest.fail.Exception, match="product_unsupported_include_variant"):
            runner.test_public_corpus({"kind": "keyword"}, args, None)
        round_trip.assert_not_called()
    raw.assert_called_once_with(*args)


def test_legal_variant_runs_native_reference_then_remains_a_failed_product_case(monkeypatch):
    calls = []

    def native(service, source, record):
        calls.append(source)
        record["checks"].append(dict(name="native_variant_reference", status="succeeded"))

    monkeypatch.setattr(runner, "keyword_variant_reference", native, raising=False)
    record = dict(input_tree=tree(), checks=[])
    request = SimpleNamespace(node=SimpleNamespace(user_properties=[]))
    with pytest.raises(pytest.fail.Exception, match="product_unsupported_include_variant"):
        runner.test_public_corpus({"kind": "keyword"}, (object(), "owned-source", record), request)
    assert calls == ["owned-source"]
    assert record["input_classification"] == "product_unsupported_include_variant"
    assert not request.node.user_properties  # no evidence_only/xfail exemption


def test_failed_native_reference_is_not_replaced_by_an_input_exemption(monkeypatch):
    def native(*args):
        raise AssertionError("native read failed")

    monkeypatch.setattr(runner, "keyword_variant_reference", native, raising=False)
    request = SimpleNamespace(node=SimpleNamespace(user_properties=[]))
    record = dict(input_tree=tree(), checks=[])
    try:
        with pytest.raises(AssertionError, match="native read failed"):
            runner.test_public_corpus({"kind": "keyword"}, (object(), "owned-source", record), request)
    except pytest.xfail.Exception:
        pytest.fail("Product failure was exempted before running the native reference")
    assert not request.node.user_properties
