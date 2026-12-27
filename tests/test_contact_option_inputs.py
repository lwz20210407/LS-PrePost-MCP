"""P06 contact type options and heading validation must precede all side allocations."""

import pytest

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.domain.model import KeywordDeck, contacts
from ls_prepost_mcp.domain.model.fields import FieldError
from ls_prepost_mcp.service import Service
from tests.test_contact_target_identities import source_model

PAIR = dict(recipe="eroding_surface_to_surface", a={"parts": [1]}, b={"parts": [2]})
SINGLE = dict(recipe="automatic_single_surface", a={"part": 1})


@pytest.fixture
def model(tmp_path):
    pytest.importorskip("ansys.dyna.core")
    return source_model(tmp_path / "source")


@pytest.mark.parametrize("field,value", [
    ("ISYM", -5), ("erosop", 99), ("iadj", 42), ("iadj", .5), ("erosop", "1.1"),
])
def test_erosion_options_reject_without_leaving_new_sets_or_jobs_without_results(model, field, value):
    deck = KeywordDeck.load(model)
    params = {"fs": .2, field: value}
    with pytest.raises(FieldError, match="(?i)" + field):
        contacts.add_contact(deck, **PAIR, params=params)
    assert not deck.changes and deck.main.data() == model.read_bytes()
    folder = model.parent
    service = Service(Settings(folder))
    result = service.create_entities(str(model), [dict(op="add_contact", **PAIR, params=params)])
    assert result["status"] == "failed" and field.lower() in result["error"]["message"].lower()
    assert not result["artifacts"] and not list((folder / "jobs").glob("*/deck"))
    assert all((job / "job.json").is_file() for job in (folder / "jobs").iterdir())


@pytest.mark.parametrize("value", [0, 1, 0., 1.])
def test_binary_options_are_preserved_on_the_written_card(model, value):
    deck = KeywordDeck.load(model)
    params = {"fs": .15, "ISYM": value, "erosop": value, "iadj": value}
    contacts.add_contact(deck, **PAIR, params=params)
    block, = deck.blocks("*CONTACT_*")
    assert [deck.get(block, name).value for name in ("isym", "erosop", "iadj")] == [value] * 3


@pytest.mark.parametrize("title", ["a\tb\a", "a\x7fb", "a\x85b", "one\u2028two", "text\n*END", 1, [], "x" * 71])
def test_nonprintable_or_oversize_contact_title_is_rejected_before_edit(model, title):
    deck = KeywordDeck.load(model)
    with pytest.raises(FieldError, match="title"):
        contacts.add_contact(deck, **PAIR, cid=17, title=title, params={"fs": .2})
    assert not deck.changes and deck.main.data() == model.read_bytes()


@pytest.mark.parametrize("title", ["plate, impact", "接触"])
def test_title_matches_target_file_encoding_and_preserves_commas(model, title):
    deck = KeywordDeck.load(model)
    contacts.add_contact(deck, **PAIR, cid=17, title=title, params={"fs": .2})
    data = deck.main.data()
    assert title.encode("utf-8") in data and data.count(b"*CONTACT_") == 1
    assert not deck.references().invalid_contact_count


@pytest.mark.parametrize("side,option", [({"shell_set": 1}, "sboxid"), ({"part": 1}, "mboxid")])
def test_single_surface_box_requires_a_present_and_supported_side(model, side, option):
    deck = KeywordDeck.load(model)
    with pytest.raises(FieldError, match=option.upper()):
        contacts.add_contact(deck, **dict(SINGLE, a=side), params={"fs": .2, option: 1})
    assert not deck.changes and deck.main.data() == model.read_bytes()


@pytest.mark.parametrize("a", [{"part": 1}, {"parts": [1, 2]}, "all"])
def test_legal_single_surface_box_and_zero_defaults_still_round_trip(model, a):
    deck = KeywordDeck.load(model)
    contacts.add_contact(deck, **dict(SINGLE, a=a), params={"fs": .2, "sboxid": 1, "mboxid": 0})
    block, = deck.blocks("*CONTACT_*")
    assert [deck.get(block, name).value for name in ("sboxid", "mboxid")] == [1, 0]
