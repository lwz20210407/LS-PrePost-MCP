"""P04. Normal checks must identify the solid face, even with padded corner IDs."""

import pytest

from ls_prepost_mcp.domain.model import KeywordDeck
from ls_prepost_mcp.domain.model.geometry import check_segment_normals
from ls_prepost_mcp.domain.model.operations import edit_deck
from ls_prepost_mcp.domain.model.sets import create_set
from tests.test_keyword_engine_geometry import _deck, _node, _solid, _two_hex

pytest.importorskip("ansys.dyna.core")


def two_tets():
    # The lower tet shares only vertex 1 with the upper tet. Its repeated apex
    # (1,1,1,1,1) must not make it the owner of the upper base (1,2,3).
    nodes = [(0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1), (-1, 0, -1), (0, -1, -1), (0, 0, -1)]
    return ("*KEYWORD\n*NODE\n" + "".join(_node(i, *p) for i, p in enumerate(nodes, 1))
            + "*ELEMENT_SOLID\n" + _solid(1, 1, 5, 6, 7, 1, 1, 1, 1, 1) + _solid(2, 1, 1, 2, 3, 4, 4, 4, 4, 4)
            + "*PART\nPair\n         1         1         1\n*END\n")


def inspect(deck, face):
    _, (block,) = create_set(deck, "segment", [face])
    return check_segment_normals(deck, block)


def test_shared_padded_apex_cannot_reverse_the_real_face(tmp_path):
    deck = _deck(tmp_path, two_tets())
    assert inspect(deck, [1, 2, 3, 3])["failures"] == [1]
    assert inspect(deck, [1, 3, 2, 2])["outward"] == 1


def test_two_tets_generated_exterior_is_readable(tmp_path):
    _deck(tmp_path, two_tets())
    result = edit_deck(str(tmp_path / "main.k"), [dict(op="create_set", kind="segment", select={})],
                       output_dir=str(tmp_path / "out"))
    assert result["status"] == "succeeded", result
    assert "normals checked on 8 sampled segments: all outward" in result["changes"][0]["description"]


@pytest.mark.parametrize("face", [
    [1, 4, 5, 5],  # three of four corners
    [1, 4, 4, 5],  # not a padded triangle
    [1, 4, 2, 5],  # crossed quad edges
    [2, 5, 11, 8],  # shared interior face has two owners
    [1, 4, 5, 99],  # undefined node in a hand-authored set
])
def test_partial_unknown_or_ambiguous_faces_cannot_pass_as_outward(tmp_path, face):
    report = inspect(_deck(tmp_path, _two_hex()), face)
    assert report["failures"] == [face[0]] and report["outward"] == 0  # segment key is n1


def test_part_filtered_request_uses_its_own_owner_on_a_shared_interface(tmp_path):
    _deck(tmp_path, _two_hex().replace("\nright\n", "\n*PART\nright\n"))
    select = dict(parts=[2], direction=[-1, 0, 0], angle=5)
    result = edit_deck(str(tmp_path / "main.k"), [dict(op="create_set", kind="segment", select=select)],
                       output_dir=str(tmp_path / "out"))
    assert result["status"] == "succeeded", result
    assert "normals checked on 1 sampled segments: all outward, within 0.0 deg" in result["changes"][0]["description"]
    deck = KeywordDeck.load(tmp_path / "out" / "main.k")
    segment, = deck.blocks("*SET_SEGMENT")
    row, = deck.layout(segment).rows
    assert sorted(deck.get(segment, f"n{i}", row=row).value for i in range(1, 5)) == [2, 5, 8, 11]
