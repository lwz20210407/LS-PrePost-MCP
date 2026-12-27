"""Objective contact-card errors remain visible independently of the geometry estimate."""

import pytest

from ls_prepost_mcp.domain.model import KeywordDeck
from ls_prepost_mcp.domain.model.contacts import add_contact
from ls_prepost_mcp.domain.model.fields import FieldError
from ls_prepost_mcp.domain.model.operations import check_deck

pytest.importorskip("ansys.dyna.core")

from tests.test_contact_failure_modes import SURFACE, cubes, save  # noqa: E402


@pytest.mark.parametrize("key", ["fs", "saboxid", "erosop"])
def test_contact_numeric_fields_reject_boolean(tmp_path, key):
    deck = KeywordDeck.load(save(tmp_path, cubes()))
    recipe = "eroding_surface_to_surface" if key == "erosop" else "automatic_surface_to_surface"
    with pytest.raises(FieldError, match="(?i)bool"):
        add_contact(deck, recipe, {"part": 10}, {"part": 20}, params={"fs": .1, key: True})
    assert not deck.blocks("*CONTACT_*")


@pytest.mark.parametrize("line", ["-999,-888,3,3", "0,20,3,3", "10,0,3,3", "10,20,-3,3", "10,20,3,99"])
def test_invalid_surface_id_or_kind_is_an_objective_error(tmp_path, line):
    path = save(tmp_path, cubes(SURFACE + "\n" + line + "\n"))
    report = check_deck(str(path))
    assert not report["ok"] and any(error["kind"] == "invalid_contact_surface" for error in report["errors"])


@pytest.mark.parametrize("line", ["10,20,3,3", "10,0,3,5"])
def test_valid_surface_types_do_not_create_fictitious_references(tmp_path, line):
    path = save(tmp_path, cubes(SURFACE + "\n" + line + "\n"))
    report = check_deck(str(path))
    assert report["ok"] and report["complete"]


def test_parameter_at_start_is_not_a_continuation(tmp_path):
    path = save(tmp_path, cubes("*PARAMETER\nIp_a,10\n" + SURFACE + "\n&p_a,888,3,3\n"))
    result = check_deck(str(path))
    assert not result["ok"]
    missing = next(e for e in result["errors"] if e["kind"] == "dangling_references")
    assert [(x["kind"], x["id"]) for x in missing["sample"]] == [("part", 888)]


@pytest.mark.parametrize("suffix", ["ID", "TITLE"])
def test_commas_in_fixed_heading_do_not_hide_references(tmp_path, suffix):
    path = save(tmp_path, cubes(SURFACE + "_" + suffix + "\n        17Deck, east, end\n10,888,3,3\n"))
    result = check_deck(str(path))
    assert not result["ok"]
    missing = next(e for e in result["errors"] if e["kind"] == "dangling_references")
    assert missing["sample"][0]["id"] == 888


@pytest.mark.parametrize("suffix", ["ID", "TITLE", "ID_MPP", "TITLE_MPP", "MPP_TITLE", "MPP_ID"])
@pytest.mark.parametrize("heading", ["17,Deck, east, end", "        17Deck, east, end"])
def test_heading_round_trip_and_missing_part_with_mpp_options(tmp_path, suffix, heading):
    mpp = "\n" if "MPP" in suffix else ""
    path = save(tmp_path, cubes(f"{SURFACE}_{suffix}\n{heading}\n{mpp}10,888,3,3\n"))
    original = path.read_bytes()
    deck = KeywordDeck.load(path)
    block, = deck.blocks("*CONTACT_*")
    assert deck.get(block, "cid").value == 17 and deck.get(block, "heading").value == "Deck, east, end"
    report = check_deck(str(path))
    assert not report["ok"] and path.read_bytes() == original
    missing = next(x for x in report["errors"] if x["kind"] == "dangling_references")
    assert [(x["kind"], x["id"]) for x in missing["sample"]] == [("part", 888)]


def test_true_mpp_continuation_stays_unchecked(tmp_path):
    path = save(tmp_path, cubes(f"{SURFACE}_MPP\n&         1         2\n10,20,3,3\n"))
    result = check_deck(str(path))
    assert not result["complete"] and result["references"]["unchecked_blocks"][SURFACE + "_MPP"] == 1


def test_missing_surface_card_cannot_be_validated_as_a_header_only_contact(tmp_path):
    path = save(tmp_path, cubes(f"{SURFACE}_ID_MPP\n17,name\n1,2,3,3\n"))
    result = check_deck(str(path))
    assert not result["ok"] and any(row["kind"] == "invalid_contact_surface" for row in result["errors"])


@pytest.mark.parametrize("card", ["10,20,3,4", "10,20,-1,3", "10,20,6,9"])
def test_invalid_type_retains_its_own_diagnostic_not_a_segment_set(tmp_path, card):
    path = save(tmp_path, cubes(f"{SURFACE}\n{card}\n"))
    report = check_deck(str(path))
    details = next(row for row in report["errors"] if row["kind"] == "invalid_contact_surface")
    assert details["count"] == 1 and details["sample"][0]["field"] in {"surfatyp", "surfbtyp"}
    for row in report["errors"]:
        if row["kind"] == "dangling_references":
            assert not any(ref["kind"] == "segment_set" for ref in row["sample"])


def test_branch_selection_is_legal_but_the_tree_is_unverified(tmp_path):
    path = save(tmp_path, cubes(f"{SURFACE}\n10,20,3,7\n"))
    result = check_deck(str(path))
    assert not result["complete"] and result["ok"]
    assert result["references"]["unchecked_blocks"][SURFACE] == 1


@pytest.mark.parametrize("value", [True, False])
def test_card_level_boolean_rejected_and_no_set_created(tmp_path, value):
    deck = KeywordDeck.load(save(tmp_path, cubes()))
    with pytest.raises(FieldError, match="boolean"):
        deck.insert_card(SURFACE, {"surfa": 10, "surfb": 20, "surfatyp": 3, "surfbtyp": 3, "fs": value})
    with pytest.raises(FieldError, match="boolean"):
        add_contact(deck, "automatic_surface_to_surface", {"parts": [10]}, {"parts": [20]}, params={"fs": value})
    assert not deck.changes


def test_unknown_null_parameter_and_new_invalid_card_do_not_write(tmp_path):
    from ls_prepost_mcp.domain.model.operations import edit_deck

    path = save(tmp_path, cubes())
    incoming = path.read_bytes()
    deck = KeywordDeck.load(path)
    with pytest.raises(FieldError, match="typo"):
        add_contact(deck, "automatic_surface_to_surface", {"parts": [10]}, {"parts": [20]},
                    params={"fs": .1, "typo": None})
    assert not deck.changes
    target = tmp_path / "out"
    result = edit_deck(str(path), [{"op": "insert", "text": f"{SURFACE}\n-10,20,3,3\n"}], output_dir=str(target))
    assert result["status"] == "failed" and not result["written"]
    assert not list(target.rglob("*.k")) and path.read_bytes() == incoming
