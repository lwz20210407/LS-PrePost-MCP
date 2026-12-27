"""G03. Set scope and Part guards must be identical before query, set creation or mesh edits."""

import pytest

from ls_prepost_mcp.domain.model import FieldError, KeywordDeck
from ls_prepost_mcp.domain.model.operations import edit_deck
from ls_prepost_mcp.domain.model.selectors import resolve

pytest.importorskip("ansys.dyna.core")

from tests.test_beam_quality_contract import beam_deck
from tests.test_keyword_engine_selectors import _text

GENERATED = "*SET_SHELL_LIST_GENERATE_TITLE\nOther shells\n4700000\n         3         3\n"


def model(tmp_path, appendix=""):
    path = tmp_path / "geometry.k"
    path.write_text(_text().replace("*END\n", appendix + "*END\n"), encoding="ascii")
    return path, KeywordDeck.load(path)


def by_set(kind, *ids, entity="node"):
    return dict(entity_type=entity, predicate=dict(kind="sets", set_type=kind, ids=list(ids)))


@pytest.mark.parametrize("keyword", ["*SET_BEAM", "*SET_BEAM_LIST", "*SET_BEAM_LIST_TITLE\nBeam ends"])
def test_beam_sets_select_endpoints_not_the_orientation_node(tmp_path, keyword):
    path, _ = beam_deck(tmp_path, coordinates=((101, 0., 0., 0.), (307, 3., 4., 0.), (900, 0., 0., 1.)))
    text = path.read_text().replace("71,11,101,307,0", "71,11,101,307,900")
    path.write_text(text.replace("*END", f"{keyword}\n91\n71\n*END"), encoding="ascii")
    assert resolve(KeywordDeck.load(path), by_set("beam", 91)).tolist() == [101, 307]


@pytest.mark.parametrize("other", [
    GENERATED, "*SET_SHELL_ADD\n5\n9\n", "*SET_SHELL_GENERAL\n8\nALL\n",
    "*SET_SHELL_LIST_COLLECT\n11\n3\n", "*SET_SHELL_LIST_GENERATE_INCREMENT\n15\n3,3,1\n",
])
def test_different_sid_does_not_change_plain_shell_set_members(tmp_path, other):
    _, deck = model(tmp_path, other)
    assert resolve(deck, by_set("shell", 9, entity="shell")).tolist() == [3]
    assert resolve(deck, by_set("shell", 9)).tolist() == [17, 18, 19, 20]


@pytest.mark.parametrize("bad", [GENERATED, GENERATED.replace("4700000", "9"), "*SET_SHELL_LIST\n9\n3\n"])
def test_requested_generation_or_colliding_declarations_are_not_list_sets(tmp_path, bad):
    _, deck = model(tmp_path, bad)
    sid = 4700000 if "4700000" in bad else 9
    with pytest.raises(FieldError, match="not resolved|ambiguous"):
        resolve(deck, by_set("shell", sid))


@pytest.mark.parametrize("extra,kind", [
    ("*SET_PART_LIST\n77\n1,88\n", "part"), ("*SET_SHELL_LIST\n77\n3,88\n", "shell"),
    ("*SET_SOLID\n77\n1,88\n", "solid"), ("*SET_BEAM_LIST\n77\n88\n", "beam"),
])
def test_missing_set_members_cannot_silently_disappear_in_projection(tmp_path, extra, kind):
    _, deck = model(tmp_path, extra)
    with pytest.raises(FieldError, match="not defined"):
        resolve(deck, by_set(kind, 77))


@pytest.mark.parametrize("operand", [dict(kind="parts", ids=[1, 99]), dict(kind="surface", part_ids=[1, 99])])
@pytest.mark.parametrize("nested", [True, False])
def test_invalid_part_operand_never_edits_the_valid_portion(tmp_path, operand, nested):
    path, deck = model(tmp_path)
    original = path.read_bytes()
    pred = dict(kind="boolean", operator="union", operands=[dict(kind="none"), operand]) if nested else operand
    selector = dict(entity_type="node", predicate=pred)
    with pytest.raises(FieldError, match="not defined"):
        resolve(deck, selector)
    for action in (dict(op="create_set", kind="node", sid=75), dict(op="transform_nodes", translate=[1., 0., 0.])):
        dest = tmp_path / action["op"]
        reply = edit_deck(str(path), [dict(selector=selector, **action)], output_dir=str(dest))
        assert reply["status"] == "failed" and "not defined" in reply["error"]
        assert not (dest / path.name).exists() and path.read_bytes() == original


def test_duplicate_part_definition_fails_before_projection(tmp_path):
    _, deck = model(tmp_path, "*PART\nsecond\n1,1,1\n")
    with pytest.raises(FieldError, match="ambiguous|[Dd]uplicate"):
        resolve(deck, dict(entity_type="node", predicate=dict(kind="parts", ids=[1])))
