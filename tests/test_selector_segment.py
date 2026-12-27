"""Project G03 node predicates to complete, outward solid faces for P04."""

import asyncio

import numpy as np
import pytest

from examples.workflows.engineering_request import connect
from examples.workflows.ordered_node_sets import create
from ls_prepost_mcp.domain.model import KeywordDeck
from ls_prepost_mcp.domain.model.operations import edit_deck
from tests.test_keyword_engine_geometry import _node, _outward, _solid, _two_hex

pytest.importorskip("ansys.dyna.core")

TOP = dict(kind="plane", origin=[0, 0, 1], normal=[0, 0, 1], tolerance=1e-9)
LEFT = dict(kind="surface", part_ids=[1])
LEFT_TOP = dict(kind="boolean", operator="intersection", operands=[TOP, LEFT])
PROPERTIES = "*SECTION_SOLID\n         1         1\n*MAT_ELASTIC\n         1       1.0     100.0       0.3\n"


def make_model(root, text=None):
    path = root / "mesh.k"
    content = text or _two_hex().replace("\nright\n", "\n*PART\nright\n")
    path.write_bytes(content.replace("*END\n", PROPERTIES + "*END\n").encode())
    assert not KeywordDeck.load(path).references(True).dangling()
    return path


def operation(predicate, **kwargs):
    selector = dict(entity_type="node", predicate=predicate)
    selector.update(kwargs)
    return dict(op="create_set", kind="segment", selector=selector, sid=74)


def check(path, original, expected, inside):
    deck = KeywordDeck.load(path)
    assert not deck.includes and not deck.warnings and not deck.references(True).dangling()
    segment, = deck.blocks("*SET_SEGMENT")
    assert deck.get(segment, "sid").value == 74
    before = [b.text() for b in KeywordDeck.load(original).iter_blocks()]
    assert before == [b.text() for b in deck.iter_blocks() if b is not segment]
    faces = [[deck.get(segment, f"n{i}", row=r).value for i in range(1, 5)] for r in deck.layout(segment).rows]
    assert sorted(map(sorted, faces)) == expected
    assert _outward(deck, np.asarray(faces), np.asarray(inside))
    return faces


@pytest.mark.parametrize("profile", ["full", "compact"])
def test_boolean_selector_to_segment_over_stdio(tmp_path, profile):
    model = make_model(tmp_path)
    before = model.read_bytes()

    async def run():
        async with connect(tmp_path, profile) as session:
            path, _ = await create(session, profile, tmp_path, model, [operation(LEFT_TOP)])
        return path

    saved = asyncio.run(run())
    assert model.read_bytes() == before
    check(saved, model, [[7, 8, 10, 11]], [0.5, 0.5, 0.5])


def test_all_selected_nodes_exclude_shared_interior_face(tmp_path):
    model = make_model(tmp_path)
    result = edit_deck(str(model), [operation(LEFT)], output_dir=str(tmp_path / "copy"))
    assert result["status"] == "succeeded", result
    assert "normals checked on 5 sampled segments: all outward" in result["changes"][0]["description"]
    check(tmp_path / "copy" / model.name, model,
          [[1, 2, 4, 5], [1, 2, 7, 8], [1, 4, 7, 10], [4, 5, 10, 11], [7, 8, 10, 11]], [0.5, 0.5, 0.5])


def test_selected_triangle_repeats_third_vertex(tmp_path):
    text = ("*KEYWORD\n*NODE\n" + _node(1, 0, 0, 0) + _node(2, 1, 0, 0) + _node(3, 0, 1, 0) + _node(4, 0, 0, 1)
            + "*ELEMENT_SOLID\n" + _solid(1, 1, 1, 2, 3, 4, 4, 4, 4, 4)
            + "*PART\nTet\n         1         1         1\n*END\n")
    model = make_model(tmp_path, text)
    result = edit_deck(str(model), [operation(dict(kind="ids", ids=[1, 2, 3]))], output_dir=str(tmp_path / "copy"))
    assert result["status"] == "succeeded", result
    face, = check(tmp_path / "copy" / model.name, model, [[1, 2, 2, 3]], [0.25, 0.25, 0.25])
    assert face[2] == face[3]


@pytest.mark.parametrize(("op", "reason"), [
    (operation(dict(kind="ids", ids=[7, 8, 10])), "empty"),
    (operation(dict(kind="ids", ids=[2, 5, 8, 11])), "empty"),
    (operation(dict(kind="none")), "empty"),
    (operation(dict(kind="parts", ids=[1, 99])), "not defined"),
    (operation(TOP, configuration="deformed", state=2), "reference"),
    (operation(TOP, entity_type="solid"), "does not match"),
    (dict(operation(TOP), ids=[[7, 8, 11, 10]]), "Choose one"),
    (dict(operation(TOP), select={"parts": [1]}), "Choose one"),
])
def test_invalid_or_empty_request_never_exports_a_partial_copy(tmp_path, op, reason):
    model = make_model(tmp_path)
    original = model.read_bytes()
    dst = tmp_path / "copy"
    result = edit_deck(str(model), [dict(op="create_set", kind="node", ids=[7]), op], output_dir=str(dst))
    assert result["status"] == "failed" and reason in result["error"], result
    assert model.read_bytes() == original and not dst.exists()
