"""AGY P02/P03 regressions for typed inserts, unit labels and Part links."""
import pytest

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.domain.model import FieldError, KeywordDeck, materials
from ls_prepost_mcp.domain.model.cards import card_text
from ls_prepost_mcp.domain.model.operations import edit_deck
from ls_prepost_mcp.service import Service

STEEL = {"ro": 7.8e-9, "e": 210000.0, "pr": 0.3}
JC = {**STEEL, "a": 350.0, "b": 275.0, "n": 0.36, "c": .022}


def load(tmp_path, body="", header="*KEYWORD"):
    source = tmp_path / "original.k"
    source.write_bytes(f"{header}\n{body}*END\n".encode("ascii"))
    return KeywordDeck.load(source)


@pytest.mark.parametrize("insert", [
    {"text": "*HOURGLASS\n1,5\n"},
    {"card": {"keyword": "*HOURGLASS", "fields": {"hgid": 1, "ihq": 5}}},
])
def test_hourglass_insert_without_units_never_writes(tmp_path, insert):
    deck = load(tmp_path)
    output = tmp_path / "edited"
    result = edit_deck(str(deck.main.path), [{"op": "insert", **insert}],
                       require_property_units=True, output_dir=str(output))
    assert result["status"] == "failed" and "units" in result["error"]
    assert not result["written"] and not output.exists()


@pytest.mark.parametrize("operation", ["compose", "elastic"])
def test_multiline_units_are_rejected_before_creating_a_job(tmp_path, operation):
    work = tmp_path / "work"
    service = Service(Settings(work))
    with pytest.raises(ValueError, match="unit"):
        if operation == "elastic":
            service.create_elastic_material(1, STEEL["ro"], STEEL["e"], STEEL["pr"], "mm\n-t-s")
        else:
            service.compose_keyword_deck([{"class_name": "MatElastic", "fields": {"mid": 1, **STEEL}}], "mm\n-t-s")
    assert not work.exists()


def test_zero_is_not_a_curve(tmp_path):
    deck = load(tmp_path)
    with pytest.raises(FieldError, match="[Ll][Cc][Ss][Ss]"):
        materials.add_material(deck, "piecewise_linear_plasticity", {**STEEL, "lcss": 0})
    assert not deck.changes


@pytest.mark.parametrize("key", ["mid", "e"])
def test_card_boolean_is_not_a_number(key):
    pytest.importorskip("ansys.dyna.core")
    with pytest.raises(FieldError, match="boolean"):
        card_text("*MAT_ELASTIC", {"mid": 42, **STEEL, key: True})


def test_long_deck_generates_long_cards_and_part_rows(tmp_path):
    pytest.importorskip("ansys.dyna.core")
    deck = load(tmp_path, header="*KEYWORD LONG=Y")
    materials.add_material(deck, "elastic", STEEL, mid=42, title="coupon")
    materials.add_section(deck, "solid", {"elform": 1}, secid=7)
    materials.add_part(deck, title="bracket", secid=7, mid=42, pid=73)
    path = tmp_path / "copy.k"
    path.write_bytes(deck.main.data())
    saved = KeywordDeck.load(path)
    for name, key, expected, row in [
        ("*MAT_ELASTIC_TITLE", "mid", 42, None),
        ("*SECTION_SOLID", "secid", 7, None),
        ("*PART", "pid", 73, 73),
    ]:
        block = saved.blocks(name)[0]
        value = saved.get(block, key, row=row)
        assert len(value.raw) == 20 and value.value == expected
    assert saved.get(saved.blocks("*PART")[0], "mid", row=73).value == 42
    assert saved.get(saved.blocks("*MAT_ELASTIC_TITLE")[0], "ro").value == STEEL["ro"]


@pytest.mark.parametrize("keyword", ["*MAT_SIMPLIFIED_JOHNSON_COOK", "*MAT_098"])
@pytest.mark.parametrize("extra", [{}, {"epso": .002, "sigmax": 503., "sigsat": 456.}])
def test_unset_dimensional_material_values_stay_blank(tmp_path, keyword, extra):
    pytest.importorskip("ansys.dyna.core")
    deck = load(tmp_path)
    block = deck.insert_card(keyword, {"mid": 1, **JC, **extra})[0]
    for name in ("epso", "sigmax", "sigsat"):
        field = deck.get(block, name)
        if name in extra:
            assert field.value == extra[name]
        else:
            assert field.raw.strip() == ""


def test_reassign_contact_part_preserves_its_extra_card(tmp_path):
    pytest.importorskip("ansys.dyna.core")
    extra = "0.2,0.1,0,0,0,0,0,0\n"
    deck = load(tmp_path, "*PART_CONTACT\nbracket\n17,32,48\n" + extra)
    materials.add_material(deck, "elastic", STEEL, mid=61)
    result = materials.set_part(deck, 17, mid=61)
    block = deck.blocks("*PART_CONTACT")[0]
    assert result["keyword"] == "*PART_CONTACT"
    assert deck.get(block, "mid").value == 61
    assert deck.get(block, "secid").value == 32
    assert block.text() == "*PART_CONTACT\nbracket\n17,32,61\n" + extra


def test_repeated_pid_in_contact_and_standard_part_is_ambiguous(tmp_path):
    pytest.importorskip("ansys.dyna.core")
    deck = load(tmp_path, "*PART\nbody\n17,32,48\n*PART_CONTACT\nbracket\n17,32,48\n0.2,0.1,0,0,0,0,0,0\n")
    materials.add_material(deck, "elastic", STEEL, mid=61)
    before = deck.main.data()
    with pytest.raises(FieldError, match="multiple definitions"):
        materials.set_part(deck, 17, mid=61)
    assert deck.main.data() == before
