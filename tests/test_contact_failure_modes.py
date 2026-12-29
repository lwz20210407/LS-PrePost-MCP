"""Contact checks must distinguish malformed references from unsupported geometry."""

import pytest

from ls_prepost_mcp.domain.model import KeywordDeck
from ls_prepost_mcp.domain.model.contact import contact_checks
from ls_prepost_mcp.domain.model.fields import FieldError
from ls_prepost_mcp.domain.model.operations import check_deck

pytest.importorskip("ansys.dyna.core")

from tests.test_keyword_engine_contact import _box  # noqa: E402

SURFACE = "*CONTACT_AUTOMATIC_SURFACE_TO_SURFACE"
SINGLE = "*CONTACT_AUTOMATIC_SINGLE_SURFACE"


def save(folder, lines):
    path = folder / "contact.k"
    path.write_text("*KEYWORD\n" + lines + "*END\n", encoding="ascii")
    return path


def cubes(extra="", shift=0.9):
    rows = [_box(1, 1, 10, (0., 0., 0.), (1., 1., 1.)),
            _box(101, 2, 20, (shift, .25, .25), (shift + 1, .75, .75)),
            _box(201, 3, 1, (101., 0., 0.), (102., 1., 1.))]
    parts = "".join(f"*PART\nSolid {p}\n{p:10}         1         1\n" for p in (1, 10, 20))
    return (parts + "*SECTION_SOLID\n         1         1\n*MAT_ELASTIC\n         1    7.8e-9    210000       0.3\n"
            + "*NODE\n" + "".join(x for x, _ in rows) + "*ELEMENT_SOLID\n" + "".join(y for _, y in rows) + extra)


def estimate(path):
    original = path.read_bytes()
    report = check_deck(str(path), contact_geometry={})["contact_geometry"]
    assert path.read_bytes() == original
    return report


@pytest.mark.parametrize("a, b", [(1.5, .5), (-.5, -.25), (1.02, 1.02)])
def test_outside_open_patch_is_not_a_penetration(tmp_path, a, b):
    result = estimate(save(tmp_path, patch(a, b)))
    assert result["coverage"]["complete"] and not result["candidates"]
    assert result["evaluated"][0]["penetrating"] == 0


def patch(x=.5, y=.5, nodes=(1, 2, 3, 4)):
    points = [(0., 0., 0.), (1., 0., 0.), (1., 1., 0.), (0., 1., 0.), (x, y, -.001)]
    data = "".join(f"{n:8}{a:16}{b:16}{c:16}\n" for n, (a, b, c) in enumerate(points, start=1))
    segment = "".join(f"{n:10}" for n in nodes)
    return ("*NODE\n" + data + "*SET_SEGMENT\n         1\n" + segment + "\n*SET_NODE_LIST\n         2\n"
            "         5\n*CONTACT_AUTOMATIC_NODES_TO_SURFACE\n         2         1         4         0\n")


@pytest.mark.parametrize("a, b", [(.25, .5), (.5, .5), (.5, 0.), (1., 1.)])
def test_direct_projection_on_patch_including_shared_diagonal_and_edge(tmp_path, a, b):
    report = estimate(save(tmp_path, patch(a, b)))
    assert report["evaluated"][0]["penetrating"] == 1
    assert report["candidates"][0]["depth"] == pytest.approx(.001)


@pytest.mark.parametrize("nodes", [(1, 2, 3, 999), (1, 2, 3, -1), (1, 2, 3, -999), (0, 2, 3, 4)])
def test_invalid_segment_members_never_index_a_wrong_node(tmp_path, nodes):
    path = save(tmp_path, patch(nodes=nodes))
    report = estimate(path)
    assert not report["coverage"]["complete"] and not report["candidates"]
    assert "node" in report["not_checked"][0]["reason"].lower()
    assert not contact_checks(KeywordDeck.load(path))[0]["checked"]


def test_nested_part_sets_are_not_part_numbers(tmp_path):
    extra = ("*SET_PART_LIST\n         1\n        10\n*SET_PART_ADD\n         2\n         1\n"
             "*SET_PART_ADD\n         3\n         2         1\n")
    report = estimate(save(tmp_path, cubes(extra + SURFACE + "\n20,3,3,2\n")))
    assert report["coverage"]["complete"]
    assert report["evaluated"][0]["penetrating"] == 4


@pytest.mark.parametrize("child", [2, 77])
def test_part_set_missing_and_cycles_are_visible(tmp_path, child):
    extra = f"*SET_PART_ADD\n         2\n{child:10}\n{SURFACE}\n20,2,3,2\n"
    report = estimate(save(tmp_path, cubes(extra)))
    assert not report["coverage"]["complete"]
    assert "cycle" in report["not_checked"][0]["reason"].lower() if child == 2 else (
        "not found" in report["not_checked"][0]["reason"].lower())


@pytest.mark.parametrize("card", ["20,5,3,6", "6,10,6,3"])
def test_exempted_part_set_uses_only_the_non_exempt_solids(tmp_path, card):
    extra = ("*SET_PART_LIST\n         5\n         1        20\n"
             "*SET_PART_LIST\n         6\n         1        10\n")
    report = estimate(save(tmp_path, cubes(extra + SURFACE + "\n" + card + "\n")))
    assert report["coverage"]["complete"]
    assert report["evaluated"][0]["penetrating"] == 4


def test_exempted_set_leaving_shared_nodes_is_not_a_clear_contact(tmp_path):
    extra = "*SET_PART_LIST\n         5\n         1\n"
    report = estimate(save(tmp_path, cubes(extra + SURFACE + "\n20,5,3,6\n")))
    assert not report["coverage"]["complete"] and not report["evaluated"]


def test_completely_separated_solids_have_a_proven_axis_gap(tmp_path):
    path = save(tmp_path, cubes(SURFACE + "\n20,10,3,3\n", shift=20.))
    report = estimate(path)
    assert report["coverage"]["complete"] and not report["candidates"]
    result, = report["evaluated"]
    assert result["penetrating"] == 0 and result["coverage"]["nearest_feature_evaluated"] == 0
    assert result["coverage"]["separated_by_bounds"] == 8


@pytest.mark.parametrize("keyword", ["*INCLUDE_TRANSFORM", "*INCLUDE_AUTO_OFFSET"])
def test_include_transform_prevents_untransformed_geometry(tmp_path, keyword):
    from ls_prepost_mcp.config import Settings
    from ls_prepost_mcp.domain.model import contact_report
    from ls_prepost_mcp.service import Service

    (tmp_path / "piece.k").write_text("*KEYWORD\n*END\n", encoding="ascii")
    path = save(tmp_path, cubes(SURFACE + f"\n20,10,3,3\n{keyword}\npiece.k\n"))
    before = path.read_bytes()
    with pytest.raises(ValueError, match="cannot apply"):
        check_deck(str(path), contact_geometry={})
    reply = Service(Settings(tmp_path)).check_model(str(path), contact_geometry={})
    assert reply["status"] == "failed" and keyword in reply["error"]["message"]
    assert reply["data"]["read_only"] and not reply["data"]["ok"] and not reply["data"]["complete"]
    # Preserve the independent geometry guard even when a caller has already loaded the deck.
    result = contact_report.estimate(KeywordDeck.load(path), contact_report.options({}, True))
    assert not result["coverage"]["complete"]
    assert keyword in result["not_checked"][0]["reason"]
    assert not result["evaluated"] and not result["candidates"] and path.read_bytes() == before


def test_only_explicit_solid_pair_may_exclude_unsearched_nodes_by_bounds(tmp_path):
    from ls_prepost_mcp.domain.model.contact import HARD_LIMITS, GeometryBudget, check_penetration
    from tests.test_contact_correction import penetration

    deck = KeywordDeck.load(penetration(tmp_path / "case"))
    slave, master = {"parts": [1]}, {"parts": [2]}
    before = check_penetration(deck, slave, master, budget=GeometryBudget(HARD_LIMITS))
    assert before["coverage"]["unsearched_slave_nodes"] == 32
    after = check_penetration(deck, slave, master, budget=GeometryBudget(HARD_LIMITS),
                              exclude_outside_bounds=True)
    assert after["coverage"] == {"slave_nodes": 50, "nearest_feature_evaluated": 18,
                                  "separated_by_bounds": 32, "unsearched_slave_nodes": 0}
    assert after["nodes"] == before["nodes"] and after["penetrating"] == 1
    for side in ({"parts": [1]}, {"part_set": 2}, {"node_set": 2}):
        with pytest.raises(FieldError, match="distinct solid"):
            check_penetration(deck, slave, side, budget=GeometryBudget(HARD_LIMITS), exclude_outside_bounds=True)
    with pytest.raises(FieldError, match="bounded"):
        check_penetration(deck, slave, master, exclude_outside_bounds=True)


def test_spotweld_exclusion_is_not_silently_ignored(tmp_path):
    extra = "*MAT_SPOTWELD\n         7\n*SET_PART_LIST\n         5\n         1        20\n"
    report = estimate(save(tmp_path, cubes(extra + SURFACE + "\n20,5,3,6\n")))
    assert not report["coverage"]["complete"] and not report["candidates"]
    assert "spot weld" in report["not_checked"][0]["reason"]


def test_invalid_solid_node_does_not_use_the_last_node(tmp_path):
    from ls_prepost_mcp.domain.model.geometry import exterior_segments

    path = save(tmp_path, cubes())
    lines = path.read_text().splitlines()
    pos = lines.index("*ELEMENT_SOLID") + 1
    assert lines[pos][16:24].strip() == "1"
    lines[pos] = lines[pos][:16] + f"{-1:8}" + lines[pos][24:]
    path.write_text("\n".join(lines) + "\n", encoding="ascii")
    with pytest.raises(FieldError, match="nodes"):
        exterior_segments(KeywordDeck.load(path), parts=[10])
