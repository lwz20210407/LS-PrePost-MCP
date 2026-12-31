"""Structural selections on existing decks use Part definitions, not the PID allocation pool."""

import pytest

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.domain.model import FieldError, KeywordDeck
from ls_prepost_mcp.domain.model.selectors import resolve
from ls_prepost_mcp.service import Service
from tests.test_keyword_engine_geometry import _two_hex

BODY = "*SET_NODE_LIST\n        77\n         3         6\n*CONSTRAINED_NODAL_RIGID_BODY\n         1         0        77\n"
PART = "*PART\nleft\n         1         1         1\n"
CONTACT = "*PART_CONTACT\nleft\n         1         1         1\n         0\n"
INERTIA = "*PART_INERTIA\nleft\n         1         1         1\n"
CESE = "*CESE_PART\n         1         1         1\n"
SET = "*SET_PART_LIST\n        42\n         1\n"
LEFT = [1, 2, 4, 5, 7, 8, 10, 11]


def deck(tmp_path, declaration):
    path = tmp_path / "overlap.k"
    source = _two_hex().replace(PART, declaration + "*PART\n").replace("*END", SET + "*END")
    path.write_bytes(source.encode("ascii"))
    return path, KeywordDeck.load(path)


@pytest.mark.parametrize("predicate", [
    dict(kind="parts", ids=[1]),
    dict(kind="sets", set_type="part", ids=[42]),
    dict(kind="surface", part_ids=[1]),
])
def test_existing_body_does_not_supply_or_hide_structural_connectivity(tmp_path, predicate):
    path, model = deck(tmp_path, PART + BODY)
    before = path.read_bytes()
    refs = model.references(False)
    assert refs.reserved_pids() == {1, 2}
    assert refs.defined["cnrb"] == {1} and refs.defined["part"] == {1, 2}
    assert len(refs.definition_sites["part"][1]) == len(refs.definition_sites["cnrb"][1]) == 1
    assert [(v["kind"], v["id"]) for v in refs.duplicates()] == [("part", 1)]
    selection = dict(entity_type="node", predicate=predicate)
    assert resolve(model, selection).tolist() == LEFT
    result = Service(Settings(tmp_path)).query_entities(str(path), selection)
    assert result["status"] in {"partial", "succeeded"}
    assert [row["entity_id"] for row in result["data"]["entities"]] == LEFT
    assert result["data"]["read_only"] and path.read_bytes() == before


@pytest.mark.parametrize("declaration", [PART, CONTACT, INERTIA, CESE])
def test_other_recognized_part_cards_still_define_one_mesh_part(tmp_path, declaration):
    _, model = deck(tmp_path, declaration + BODY)
    refs = model.references(False)
    assert len(refs.definition_sites["part"][1]) == 1
    assert resolve(model, dict(entity_type="solid", predicate=dict(kind="parts", ids=[1]))).tolist() == [1]


@pytest.mark.parametrize("extra", [PART, CONTACT, INERTIA, CESE])
def test_mixed_part_declarations_with_the_same_id_remain_ambiguous(tmp_path, extra):
    _, model = deck(tmp_path, PART + extra + BODY)
    assert len(model.references(False).definition_sites["part"][1]) == 2
    with pytest.raises(FieldError, match="Duplicate Part IDs"):
        resolve(model, dict(entity_type="node", predicate=dict(kind="surface", part_ids=[1])))


@pytest.mark.parametrize("extra", ["", BODY, BODY + BODY])
def test_body_id_alone_never_resolves_a_missing_part(tmp_path, extra):
    _, model = deck(tmp_path, extra)
    assert 1 not in model.references(False).defined["part"]
    with pytest.raises(FieldError, match="Part IDs not defined"):
        resolve(model, dict(entity_type="node", predicate=dict(kind="parts", ids=[1])))
