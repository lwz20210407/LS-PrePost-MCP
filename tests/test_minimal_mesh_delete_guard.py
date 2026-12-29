"""Keep Part and node deletion safe without the optional PyDYNA keyword layouts."""
import pytest

from ls_prepost_mcp.domain.model import basic_elements, schema
from ls_prepost_mcp.domain.model.layouts import Unsupported
from tests.test_keyword_structural_review import NODES, PARTS, run


@pytest.fixture
def without_pydyna(monkeypatch):
    def missing(_):
        raise Unsupported("PyDYNA unavailable")

    monkeypatch.setattr(schema, "_pydyna_class", missing)
    monkeypatch.setattr(basic_elements, "named_elements_available", lambda: False)


@pytest.mark.parametrize("fixed", [True, False])
@pytest.mark.parametrize(("keyword", "ids"), [
    ("BEAM", [11, 37]), ("BEAM", [11, 37, 53]),
    ("SHELL", [11, 37, 53, 0]), ("SOLID", [11, 37, 53, 54, 55, 56, 57, 58]),
])
def test_block_referenced_part_but_allow_unreferenced_neighbor(without_pydyna, tmp_path, keyword, ids, fixed):
    values = [71, 1, *ids]
    row = "".join(f"{n:8}" for n in values) if fixed else ",".join(map(str, values))
    data = PARTS + NODES + f"*ELEMENT_{keyword}\n$ preserve\n{row}\n*END\n".encode()
    for name, match in (("*PART", {"pid": 1}), ("*NODE", {"nid": 37})):
        result, _ = run(tmp_path, data, op="delete", keyword=name, match=match)
        assert result["status"] == "failed" and not result["written"]
        assert "ReferencedError" in result["error"] and f"*ELEMENT_{keyword}" in result["error"]
    result, output = run(tmp_path, data, op="delete", keyword="*PART", match={"pid": 2})
    assert result["status"] == "succeeded", result
    assert output.read_bytes() == data.replace(b"second\n2,1,1\n", b"")


@pytest.mark.parametrize("card", [
    "*ELEMENT_BEAM\n1,&p,11,37", "*ELEMENT_BEAM\n1,1,11", "*ELEMENT_BEAM\n1,1,11,37,2,3",
    "*ELEMENT_BEAM_ORIENTATION\n1,1,11,37", "*ELEMENT_SOLID\n3,1\n11,37,53,54,55,56,57,58",
    "*ELEMENT_SHELL\n1,1,11,37,53,0\n1,2,11,37,53,0",
])
def test_refuse_unreadable_connectivity_before_writing(without_pydyna, tmp_path, card):
    data = PARTS + NODES + card.encode() + b"\n*END\n"
    result, _ = run(tmp_path, data, op="delete", keyword="*PART", match={"pid": 2})
    assert result["status"] == "failed" and "ReferencedError" in result["error"]
    assert not result["written"]
