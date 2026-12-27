"""A contact and its generated sets belong to the same INCLUDE edit."""

import pytest

from ls_prepost_mcp.domain.model import KeywordDeck, contacts
from ls_prepost_mcp.domain.model.fields import FieldError
from tests.test_contact_target_identities import MODEL_TEXT, source_model

ARGS = dict(recipe="automatic_surface_to_surface", a={"parts": [1]}, b={"parts": [2]},
            params={"fs": .15}, cid=17, title="接触")


@pytest.fixture
def sample(tmp_path):
    pytest.importorskip("ansys.dyna.core")
    main = source_model(tmp_path / "source")
    child = main.with_name("child.k")
    child.write_bytes(b"*SET_PART_LIST\n        20\n         2")  # No trailing newline.
    main.write_text(MODEL_TEXT.replace("*END\n", "*INCLUDE\nchild.k\n*END\n"), encoding="ascii")
    deck = KeywordDeck.load(main)
    target = deck.includes[0].child
    assert target is not None
    return deck, target


def test_sets_and_contact_go_into_the_selected_include_only(sample, tmp_path):
    deck, target = sample
    old = deck.main.data()
    report = contacts.add_contact(deck, file=target, **ARGS)
    assert report["sides"] == {"a": [21, 2], "b": [22, 2]}
    assert report["file"] == str(target.path)
    assert old == deck.main.data() == deck.main.path.read_bytes()
    assert target.data().startswith(target.path.read_bytes() + b"\n*SET_PART_LIST")
    deck.save_as(tmp_path / "copy")
    reopened = KeywordDeck.load(tmp_path / "copy" / deck.main.path.name)
    blocks = [*reopened.blocks("*SET_PART_*"), *reopened.blocks("*CONTACT_*")]
    assert len(blocks) == 5 and blocks[0].file is reopened.main
    assert all(block.file is reopened.includes[0].child for block in blocks[1:])
    assert [reopened.members(block) for block in blocks[:4]] == [[1, 2], [2], [1], [2]]
    assert reopened.get(blocks[-1], "heading").value == "接触"
    assert not reopened.references().invalid_contact_count


@pytest.mark.parametrize("point", ["second_set", "contact", "heading"])
def test_insert_rollback_preserves_earlier_edits_no_newline_and_object_identity(sample, monkeypatch, point):
    deck, target = sample
    deck.insert("*SET_PART_LIST\n         7\n         1\n")
    changes = list(deck.changes)
    originals = [(file, file.data(), list(file.blocks)) for file in (deck.main, target)]
    obj, name = {"second_set": (contacts.sets, "create_set"), "contact": (contacts, "insert_card"),
                 "heading": (deck, "set")}[point]
    real = getattr(obj, name)

    def fault(*args, **kwargs):
        result = real(*args, **kwargs)
        if point == "second_set" and result[0] == 21:
            return result
        raise FieldError("failure after insertion")

    with monkeypatch.context() as context:
        context.setattr(obj, name, fault)
        with pytest.raises(FieldError, match="failure after insertion"):
            contacts.add_contact(deck, file=target, **ARGS)
    assert deck.changes == changes
    for source, before, blocks in originals:
        assert source.data() == before
        assert all(a is b for a, b in zip(blocks, source.blocks, strict=True))
    assert [deck.get(b, "sid").value for b in deck.blocks("*SET_PART_*")] == [1, 20, 7]
    assert not deck.blocks("*CONTACT_*")
    assert contacts.add_contact(deck, file=target, **ARGS)["sides"] == {"a": [21, 2], "b": [22, 2]}
