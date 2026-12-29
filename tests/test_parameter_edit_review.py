"""P02 parameter edits preserve the source scope, physical widths and reference safety."""
import pytest

from ls_prepost_mcp.domain.model import FieldError, KeywordDeck
from ls_prepost_mcp.domain.model.operations import edit_deck


def load(tmp_path, text):
    p = tmp_path / "example.k"
    p.write_bytes(text.encode("ascii"))
    return KeywordDeck.load(p)


@pytest.mark.parametrize(("header", "option"), [("*KEYWORD LONG=Y", ""), ("*KEYWORD", "+")])
def test_long_parameters_use_twenty_columns_per_name_and_value(tmp_path, header, option):
    line = f"{'R rate':20}{2.5:20}{'I nsteps':20}{22:20}"
    deck = load(tmp_path, f"{header}\n*PARAMETER{option}\n{line}\n*END\n")
    assert [(r.definition.name, r.definition.value) for r in deck.parameters] == [("rate", 2.5), ("nsteps", 22)]
    deck.set_parameter("rate", 3.5)
    assert deck.main.text().splitlines()[2] == f"{'R rate':20}{3.5:20}{'I nsteps':20}{22:20}"


def test_long_expression_is_preserved_as_text_and_recomputed(tmp_path):
    line = f"{'R thirdvalue':20}1.0/3.0"
    deck = load(tmp_path, f"*KEYWORD LONG=Y\n*PARAMETER_EXPRESSION\n{line}\n*END\n")
    definition = deck.parameters[0].definition
    assert definition.raw == "1.0/3.0" and definition.value == 1 / 3
    deck.set_parameter("thirdvalue", "2.0/3.0")
    assert deck.main.text().splitlines()[2][:20] == line[:20]
    assert deck.parameters[0].definition.value == 2 / 3


def test_rounded_parser_input_does_not_replace_evaluated_parameter(tmp_path):
    pytest.importorskip("ansys.dyna.core")
    deck = load(tmp_path, "*KEYWORD\n*PARAMETER_EXPRESSION\nR third   1.0/3.0\n*CONTROL_TERMINATION\n    &third\n*END\n")
    control = deck.blocks("*CONTROL_TERMINATION")[0]
    value = deck.get(control, "endtim")
    assert value.raw.strip() == "&third" and value.value == 1 / 3
    deck.set_parameter("third", "2.0/3.0")
    assert deck.get(control, "endtim").value == 2 / 3
    assert control.text() == "*CONTROL_TERMINATION\n    &third\n"


@pytest.mark.parametrize("prior_edit", [False, True])
def test_rollback_restores_exact_dirty_state_and_log(tmp_path, prior_edit):
    deck = load(tmp_path, "*PARAMETER_EXPRESSION\nR factor  1.0/2.0\n*END\n")
    if prior_edit:
        deck.set_parameter("factor", "1.0/3.0")
    before = (deck.main.data(), list(deck.changes), deck.main.modified)
    with pytest.raises(FieldError):
        deck.set_parameter("factor", "1.0/0.0")
    assert (deck.main.data(), deck.changes, deck.main.modified) == before


@pytest.mark.parametrize("consumer", [
    "*NODE\n11,&span,0,0\n",
    "*PARAMETER_EXPRESSION\nR total   span*2\n",
])
def test_parameter_delete_reports_the_remaining_consumer(tmp_path, consumer):
    data = "*KEYWORD\n*PARAMETER\nR span,2.0\n" + consumer + "*END\n"
    deck = load(tmp_path, data)
    out = tmp_path / "out"
    result = edit_deck(str(deck.main.path), [{"op": "delete", "keyword": "*PARAMETER"}], output_dir=str(out))
    assert result["status"] == "failed" and not result["written"]
    assert "ReferencedError" in result["error"] and "span" in result["error"].lower()
    assert not out.exists() and deck.main.path.read_bytes() == data.encode()


def test_a_parameter_in_a_comment_or_title_is_not_a_numeric_consumer(tmp_path):
    deck = load(tmp_path, "*PARAMETER\nR span,2.0\n*TITLE\nrun &span\n$ &span\n*END\n")
    deck.delete(deck.blocks("*PARAMETER")[0])
    assert deck.main.text() == "*TITLE\nrun &span\n$ &span\n*END\n"
