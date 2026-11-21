"""Expression edits must preserve unverified inline-dollar suffixes by refusing writes."""
import pytest

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.domain.model import FieldError, KeywordDeck
from ls_prepost_mcp.service import Service


def tree_bytes(root):
    return {path.relative_to(root).as_posix(): path.read_bytes()
            for path in root.rglob("*") if path.is_file()}


@pytest.fixture(params=[False, True], ids=["fixed", "free"])
def model(tmp_path, request):
    root = tmp_path / "source"
    root.mkdir()
    (root / "assets").mkdir()
    (root / "assets" / "untouched.bin").write_bytes(b"\x00\xff$unrelated")
    source = root / "main.k"
    source.write_bytes(b"*KEYWORD\r\n*INCLUDE\r\nparameters.k\r\n*INCLUDE\r\nnodes.k\r\n*END\r\n")
    name = b"Rmaxval," if request.param else b"Rmaxval   "
    (root / "parameters.k").write_bytes(b"*PARAMETER_EXPRESSION\r\n" + name
                                        + b"max(2, min(4, 8)) $ retain this suffix, \xff\r\n")
    (root / "nodes.k").write_bytes(b"$ unrelated node card\r\n*NODE\r\n1,0,0,0\r\n")
    return source


def loaded_model(source):
    deck = KeywordDeck.load(source)
    # Read-only inspection retains the entire expression suffix; this test does
    # not assert whether the solver accepts inline dollar syntax.
    definition = next(record.definition for record in deck.parameters if record.definition.name == "maxval")
    assert definition.raw == "max(2, min(4, 8)) $ retain this suffix, \xff"
    return deck


def assert_unchanged(deck, memory_before, source, disk_before):
    assert {str(item.path): item.data() for item in deck.files.values()} == memory_before
    assert not deck.changes and not deck.modified_files()
    assert tree_bytes(source.parent) == disk_before


def test_set_parameter_refuses_inline_dollar_before_changing_the_include_tree(model):
    disk_before = tree_bytes(model.parent)
    deck = loaded_model(model)
    memory_before = {str(item.path): item.data() for item in deck.files.values()}
    with pytest.raises(FieldError, match=r"PARAMETER_EXPRESSION.*\$"):
        deck.set_parameter("maxval", "max(3, min(6, 9))")
    assert_unchanged(deck, memory_before, model, disk_before)


def test_named_set_refuses_inline_dollar_before_changing_the_include_tree(model):
    disk_before = tree_bytes(model.parent)
    deck = loaded_model(model)
    memory_before = {str(item.path): item.data() for item in deck.files.values()}
    block = deck.blocks("*PARAMETER_EXPRESSION")[0]
    with pytest.raises(FieldError, match=r"PARAMETER_EXPRESSION.*\$"):
        deck.set(block, "expression", "max(3, min(6, 9))", row=1)
    assert_unchanged(deck, memory_before, model, disk_before)


@pytest.mark.parametrize("operation", ["set", "set_parameter"])
def test_edit_keywords_refuses_inline_dollar_without_publishing_a_changed_tree(model, tmp_path, operation):
    disk_before = tree_bytes(model.parent)
    workspace = tmp_path / "work"
    service = Service(Settings(workspace, allowed_roots=(model.parent,)))
    edit = ({"op": "set", "keyword": "*PARAMETER_EXPRESSION", "match": {"prmr": "Rmaxval"},
             "field": "expression", "value": "max(3, min(6, 9))"} if operation == "set" else
            {"op": "set_parameter", "name": "maxval", "value": "max(3, min(6, 9))"})
    result = service.edit_keywords(str(model), [edit])
    assert result["status"] == "failed", result
    message = result["error"]["message"]
    assert "PARAMETER_EXPRESSION" in message and "$" in message, message
    assert result["data"]["failed_edit"] == 0
    assert not result["artifacts"] and "main" not in result["data"]
    assert not list(workspace.rglob("*.k"))
    assert tree_bytes(model.parent) == disk_before
