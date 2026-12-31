"""P02 review cases for preserving source bytes and identifying individual table rows."""
from codecs import BOM_UTF8

import pytest

from ls_prepost_mcp.domain.model import KeywordDeck
from ls_prepost_mcp.domain.model.operations import edit_deck

PARTS = b"*PART\nfirst\n1,1,1\n$ between rows\nsecond\n2,1,1\n"
NODES = b"*NODE\n11,0,0,0\n$ retained\n37,1,1,1\n"


def run(tmp_path, data, **edit):
    source = tmp_path / "model.k"
    source.write_bytes(data)
    output = tmp_path / "out"
    result = edit_deck(str(source), [edit], output_dir=str(output))
    assert source.read_bytes() == data
    if not result["written"]:
        assert not output.exists()
    return result, output / source.name


@pytest.mark.parametrize(("block", "match", "expected"), [
    (NODES, {"nid": 37}, b"*NODE\n11,0,0,0\n$ retained\n"),
    (PARTS, {"pid": 2}, b"*PART\nfirst\n1,1,1\n$ between rows\n"),
])
def test_matching_one_row_cannot_remove_its_neighbors(tmp_path, block, match, expected):
    result, copy = run(tmp_path, block + b"*END\n", op="delete",
                       keyword=block.splitlines()[0].decode(), match=match)
    assert result["status"] == "succeeded", result
    assert copy.read_bytes() == expected + b"*END\n"


def test_delete_checks_only_the_selected_part_against_element_references(tmp_path):
    deck = PARTS + NODES + b"*ELEMENT_BEAM\n3,1,11,37\n*END\n"
    result, _ = run(tmp_path, deck, op="delete", keyword="*PART", match={"pid": 1})
    assert result["status"] == "failed" and "ReferencedError" in result["error"]
    assert "part 1 used by *ELEMENT_BEAM.pid" in result["error"]
    result, copy = run(tmp_path, deck, op="delete", keyword="*PART", match={"pid": 2})
    assert result["status"] == "succeeded"
    assert copy.read_bytes() == deck.replace(b"second\n2,1,1\n", b"")


@pytest.mark.parametrize("op", ["insert", "delete"])
def test_bom_belongs_to_the_file_after_changing_its_first_keyword(tmp_path, op):
    data = BOM_UTF8 + NODES + PARTS + b"*END\n"
    edits = {"before": {"keyword": "*NODE"}, "text": "*TITLE\nsample\n"} if op == "insert" else {"keyword": "*NODE"}
    result, copy = run(tmp_path, data, op=op, **edits)
    assert result["status"] == "succeeded"
    expected = b"*TITLE\nsample\n" + NODES if op == "insert" else b""
    assert copy.read_bytes() == BOM_UTF8 + expected + PARTS + b"*END\n"
    assert len(list(KeywordDeck.load(copy).blocks("*NODE"))) == int(op == "insert")


def test_insert_rejects_a_different_anchor_file(tmp_path):
    include = tmp_path / "child.k"
    include.write_bytes(NODES)
    result, _ = run(tmp_path, b"*INCLUDE\nchild.k\n*END\n", op="insert", text="*TITLE\nwrong\n",
                    file="child.k", before={"keyword": "*END"})
    assert result["status"] == "failed" and not result["written"]
    assert include.read_bytes() == NODES


@pytest.mark.parametrize("field", ["mid", "secid"])
@pytest.mark.parametrize("value", [0, "", -3])
def test_part_binding_cannot_be_cleared_with_set(tmp_path, field, value):
    result, _ = run(tmp_path, PARTS + b"*END\n", op="set", keyword="*PART",
                    match={"pid": 1}, field=field, value=value)
    assert result["status"] == "failed" and not result["written"]


def test_free_format_material_fields_still_use_their_declared_width(tmp_path):
    pytest.importorskip("ansys.dyna.core")
    result, copy = run(tmp_path, b"*MAT_ELASTIC\n1,1,1,0.3\n*END\n", op="set", keyword="*MAT_ELASTIC",
                       field="e", value=1.2345678901234567)
    assert result["status"] == "succeeded", result
    token = copy.read_bytes().splitlines()[1].split(b",")[2]
    assert len(token) <= 10 and float(token) == pytest.approx(1.2345678901234567)
    assert result["changes"][0]["exact"] is False


@pytest.mark.parametrize("extra", [{"row": 1}, {"force": "false"}, {"row": True}])
def test_delete_rejects_inconsistent_or_ambiguous_selection(tmp_path, extra):
    result, _ = run(tmp_path, PARTS + b"*END\n", op="delete", keyword="*PART", match={"pid": 2}, **extra)
    assert result["status"] == "failed" and not result["written"]


def test_explicit_delete_row_is_a_user_id(tmp_path):
    result, copy = run(tmp_path, NODES + b"*END\n", op="delete", keyword="*NODE", row=37)
    assert result["status"] == "succeeded"
    assert copy.read_bytes() == b"*NODE\n11,0,0,0\n$ retained\n*END\n"


def test_two_insertion_anchors_are_rejected_before_saving(tmp_path):
    result, _ = run(tmp_path, NODES + b"*END\n", op="insert", text="*TITLE\nsample\n",
                    after={"keyword": "*NODE"}, before={"keyword": "*END"})
    assert result["status"] == "failed" and not result["written"]
