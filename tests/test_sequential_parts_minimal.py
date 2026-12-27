"""A deck-scoped Part assignment has the same identity checks with or without PyDYNA."""

import pytest

from examples.workflows.sequential_parts import register
from ls_prepost_mcp.domain.model import KeywordDeck, basic_elements, geometry
from tests.test_sequential_parts import pair


@pytest.fixture
def standard_reader(monkeypatch):
    monkeypatch.setattr(basic_elements, "named_elements_available", lambda: False)

    def unexpected_named_reader(*args):
        pytest.fail("Standard solid pairing must not require PyDYNA")

    monkeypatch.setattr(geometry, "elements", unexpected_named_reader)


@pytest.mark.parametrize("word", [4, 8])
@pytest.mark.parametrize("fixed", [False, True])
def test_standard_single_line_solids_retain_keyword_order(standard_reader, tmp_path, word, fixed):
    model, source, database = pair(tmp_path, word)
    if fixed:
        cards = model.read_text(encoding="ascii").splitlines()
        for index in range(cards.index("*NODE") + 1, cards.index("*ELEMENT_SOLID")):
            nid, *xyz = cards[index].split(",")
            cards[index] = f"{nid:>8}" + "".join(f"{x:>16}" for x in xyz)
        for index in range(cards.index("*ELEMENT_SOLID") + 1, cards.index("*END")):
            cards[index] = "".join(f"{value:>8}" for value in cards[index].split(","))
        model.write_text("\n".join(cards) + "\n", encoding="ascii")
    summary, owners = register(KeywordDeck.load(model), source, database)
    assert owners == {102: 1, 91: 2}
    assert summary["nodes"] == 16 and summary["solids"] == 2
    assert summary["titles"] == {1: "first", 2: "second"}


@pytest.mark.parametrize("old,new", [
    ("*ELEMENT_SOLID", "*ELEMENT_SOLID_ORTHO"),
    ("*ELEMENT_SOLID", "*ELEMENT_SOLID\n*ELEMENT_SOLID"),
    ("91,2,10", "91,2\n10"),
    ("70,80\n", "70,80,90\n"),
    ("70,80\n", "70\n"),
    ("91,2,10", "91,2.9,10"),
    ("91,2,10", "91,2.0,10"),
    ("91,2,10", "91,1,10"),
    ("10,20,30,40", "10,30,20,40"),
    ("*END", "*ELEMENT_SOLID\n91,2,10,20,30,40,50,60,70,80\n*END"),
    ("*NODE", "*NODE_TRANSFORM"),
    ("1,5,3", "2,5,3"),
])
def test_standard_reader_rejects_unsupported_or_inconsistent_mesh(standard_reader, tmp_path, old, new):
    model, source, database = pair(tmp_path)
    text = model.read_text(encoding="ascii")
    assert old in text
    model.write_text(text.replace(old, new), encoding="ascii")
    with pytest.raises(ValueError):
        register(KeywordDeck.load(model), source, database)


def test_named_layout_failure_cannot_fall_back_to_standard_solids(tmp_path, monkeypatch):
    model, source, database = pair(tmp_path)
    deck = KeywordDeck.load(model)
    original = deck.layout

    def reject_solid(block):
        if block.name == "*ELEMENT_SOLID":
            raise ValueError("Named validation failed")
        return original(block)

    monkeypatch.setattr(basic_elements, "named_elements_available", lambda: True)
    monkeypatch.setattr(deck, "layout", reject_solid)
    with pytest.raises(ValueError, match="Named validation failed"):
        register(deck, source, database)
