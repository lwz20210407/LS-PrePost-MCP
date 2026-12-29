"""P06. Validate contact identity and caller fields before mutating a deck or allocating side sets."""

from collections import UserDict
from copy import deepcopy

import pytest

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.domain.model import KeywordDeck, contacts
from ls_prepost_mcp.domain.model.fields import FieldError
from ls_prepost_mcp.service import Service
from tests.test_contact_target_identities import MODEL_TEXT, source_model

METHOD = "automatic_surface_to_surface"
CARD = dict(op="add_contact", recipe=METHOD, a={"part": 1}, b={"part": 2}, params={"fs": 0.0})
PAIR = {"a": {"parts": [1]}, "b": {"parts": [2]}}
PLAIN = "*CONTACT_AUTOMATIC_SURFACE_TO_SURFACE\n1,2,3,3\n.2,.1\n\n"


def identified(cid, suffix="ID"):
    return PLAIN.replace("SURFACE\n", f"SURFACE_{suffix}\n{cid},contact title\n")


@pytest.fixture
def host(tmp_path):
    pytest.importorskip("ansys.dyna.core")
    original = source_model(tmp_path / "input")
    service = Service(Settings(tmp_path / "jobs", allowed_roots=(original.parent,)))
    return original, service


@pytest.mark.parametrize("params", [False, 0, .5, "", "fs", [], ["fs"], {}, {"fs": .2, "FS": .3},
                                   {"FS": 0, "fs": 0}, {"Fs": .2, "fS": None}, {"fs": .2, "fd": .1, "FD": .2}])
def test_contact_params_must_be_an_unambiguous_object(host, tmp_path, params):
    path, service = host
    incoming = [dict(CARD, **PAIR, params=params)]
    before = deepcopy(incoming), path.read_bytes()
    result = service.create_entities(str(path), incoming)
    assert result["status"] == "failed" and result["error"]
    message = result["error"]["message"]
    assert ("Duplicate" if params and isinstance(params, dict) else "fs" if params == {} else "object") in message
    assert not result["artifacts"] and not list((tmp_path / "jobs").rglob("*.k"))
    assert (incoming, path.read_bytes()) == before


@pytest.mark.parametrize("changes, reason", [
    ({"params": {"FS": .2, "fs": .3}}, "Duplicate"), ({"params": []}, "object"),
    ({"params": {1: .5}}, "field name"), ({"cid": -1}, "CID"), ({"cid": "-5"}, "CID"),
    ({"title": "orphan"}, "needs a contact ID"),
])
def test_invalid_metadata_precedes_schema_or_set_access(monkeypatch, changes, reason):
    def forbidden(*args, **kwargs):
        pytest.fail("Provider accessed before preflight")
    monkeypatch.setattr(contacts.links, "field_names", forbidden)
    values = dict(recipe=METHOD, **PAIR, params={"fs": 0.})
    values.update(changes)
    with pytest.raises(FieldError, match=reason):
        contacts.add_contact(object(), **values)


@pytest.mark.parametrize("first, second", [
    ({"cid": 9}, {"cid": "9"}), ({"cid": 9}, {"cid": 9., "recipe": "eroding_surface_to_surface"}),
    ({}, {"cid": 1}), ({"cid": 2}, {}), ({"cid": 0.}, {"cid": 0}),
])
def test_new_contact_cannot_reuse_explicit_or_sequential_id(host, tmp_path, first, second):
    path, service = host
    result = service.create_entities(str(path), [dict(CARD, **first), dict(CARD, **PAIR, **second)])
    assert result["status"] == "failed" and "CID" in result["error"]["message"]
    assert not result["artifacts"] and not list((tmp_path / "jobs").rglob("*.k"))
    assert path.read_text(encoding="ascii") == MODEL_TEXT


@pytest.mark.parametrize("cid", [-2, "-3", -1.0])
def test_negative_id_refused_by_entry_without_saving(host, tmp_path, cid):
    path, service = host
    result = service.create_entities(str(path), [dict(CARD, **PAIR, cid=cid)])
    assert result["status"] == "failed" and "CID" in result["error"]["message"]
    assert not result["artifacts"] and not list((tmp_path / "jobs").rglob("*.k"))
    assert path.read_text(encoding="ascii") == MODEL_TEXT


@pytest.mark.parametrize("prior, cid", [
    (PLAIN, 1), (identified(9), 9), (identified(9, "TITLE"), 9), (identified(2), None),
    ("*PARAMETER\nIunique,9\n" + identified("&unique"), 9),
])
def test_collision_detection_leaves_in_memory_deck_unchanged(host, monkeypatch, prior, cid):
    path, _ = host
    path.write_text(MODEL_TEXT.replace("*END\n", prior + "*END\n"), encoding="ascii")
    deck = KeywordDeck.load(path)
    before = deck.main.data(), tuple(deck.main.blocks), tuple(deck.changes)

    def forbidden(*args, **kwargs):
        pytest.fail("ID collision created a dependent set")
    monkeypatch.setattr(contacts, "_side", forbidden)
    with pytest.raises(FieldError, match="CID"):
        contacts.add_contact(deck, METHOD, **PAIR, cid=cid, params={"fs": 0.})
    assert (deck.main.data(), tuple(deck.main.blocks), tuple(deck.changes)) == before


def test_append_to_include_uses_expanded_order_not_root_order(host):
    path, _ = host
    part = path.parent / "part.k"
    part.write_text(PLAIN, encoding="ascii")
    original = part.read_bytes()
    # Insert after one child contact. This pushes the root plain card from position 2 to 3.
    path.write_text(MODEL_TEXT.replace("*END\n", "*INCLUDE\npart.k\n" + PLAIN + "*END\n"), encoding="ascii")
    deck = KeywordDeck.load(path)
    target = deck.includes[0].child
    assert target is not None
    with pytest.raises(FieldError, match="CID"):
        contacts.add_contact(deck, METHOD, **PAIR, cid=3, params={"fs": .2}, file=target)
    assert not deck.changes and target.data() == part.read_bytes() == original
    response = contacts.add_contact(deck, METHOD, {"part": 1}, {"part": 2}, cid=2, params={"FS": 0.}, file=target)
    assert response["keyword"].endswith("_ID")
    assert [b.file for b in deck.blocks("*CONTACT_*")] == [target, target, deck.main]


def test_omitted_identifier_and_explicit_zero_keep_their_card_shape(host):
    path, _ = host
    deck = KeywordDeck.load(path)
    params = UserDict({"FS": 0, "Fd": None})
    expected = deepcopy(params)
    for cid in (None, 0, "77"):
        contacts.add_contact(deck, METHOD, {"part": 1}, {"part": 2}, params=params, cid=cid)
    plain, zero, explicit = deck.blocks("*CONTACT_*")
    assert plain.name == "*CONTACT_AUTOMATIC_SURFACE_TO_SURFACE"
    assert zero.name == explicit.name == plain.name + "_ID"
    assert deck.get(zero, "cid").value == 0 and deck.get(explicit, "cid").value == 77
    assert all(deck.get(b, "fs").value == 0 for b in (plain, zero, explicit))
    assert params == expected


def test_tied_contact_can_omit_params_but_rejects_empty_nonobjects(host):
    path, _ = host
    deck = KeywordDeck.load(path)
    inputs = dict(recipe="tied_surface_to_surface_offset", a={"part": 1}, b={"part": 2})
    for invalid in (False, [], "", 0):
        with pytest.raises(FieldError, match="object"):
            contacts.add_contact(deck, **inputs, params=invalid)
    assert not deck.changes
    for value in (None, {}):
        contacts.add_contact(deck, **inputs, params=value)
    assert len(deck.blocks("*CONTACT_*")) == 2
