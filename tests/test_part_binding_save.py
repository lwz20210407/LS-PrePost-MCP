"""Allow incomplete AST edits while keeping invalid CARD references out of saved models."""
import pytest

from ls_prepost_mcp.domain.model import FieldError, KeywordDeck
from ls_prepost_mcp.domain.model.operations import edit_deck


def model(tmp_path, keyword="*PART"):
    source = tmp_path / "source.k"
    source.write_bytes(f"*KEYWORD\n{keyword}\nbracket\n1,4,7\n*END\n".encode())
    return source


@pytest.mark.parametrize("method", ["save_as", "save_in_place"])
@pytest.mark.parametrize("field", ["mid", "secid"])
def test_clear_in_memory_requires_repair_before_writing(tmp_path, method, field):
    source = model(tmp_path)
    before = source.read_bytes()
    deck = KeywordDeck.load(source)
    block = deck.blocks("*PART")[0]
    link = deck.get(block, field, row=1).value
    deck.set(block, field, "", row=1)
    assert not deck.get(block, field, row=1).raw.strip()
    deck.set(block, "pid", 5, row=1)
    output = tmp_path / "copy"
    with pytest.raises(FieldError, match=field):
        deck.save_as(output) if method == "save_as" else deck.save_in_place()
    assert list(tmp_path.iterdir()) == [source] and source.read_bytes() == before
    deck.set(block, field, link, row=5)
    if method == "save_as":
        deck.save_as(output)
        assert source.read_bytes() == before
        destination = output / source.name
    else:
        deck.save_in_place()
        destination = source
    saved = KeywordDeck.load(destination)
    assert saved.get(saved.blocks("*PART")[0], field, row=5).value == link


@pytest.mark.parametrize("keyword", ["*PART", "*PART_CONTACT"])
@pytest.mark.parametrize("field", ["mid", "secid"])
def test_public_set_refuses_even_temporary_blank_links(tmp_path, keyword, field):
    if keyword == "*PART_CONTACT":
        pytest.importorskip("ansys.dyna.core")
    source = model(tmp_path, keyword)
    before = source.read_bytes()
    output = tmp_path / "copy"
    edit = dict(op="set", keyword=keyword, match={"pid": 1}, field=field)
    result = edit_deck(str(source), [dict(edit, value="  "), dict(edit, value=3)],
                       output_dir=str(output), allow_new_dangling=True)
    assert result["status"] == "failed" and not result["written"]
    assert "positive ID" in result["error"] and field in result["error"]
    assert not output.exists() and source.read_bytes() == before


def test_deleted_row_no_longer_blocks_a_save(tmp_path):
    source = model(tmp_path)
    deck = KeywordDeck.load(source)
    block = deck.blocks("*PART")[0]
    deck.set(block, "mid", "", row=1)
    deck.delete(block)
    deck.save_as(tmp_path / "copy")
    assert not KeywordDeck.load(tmp_path / "copy" / source.name).blocks("*PART")
