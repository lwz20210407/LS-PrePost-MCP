"""G03 paired selections. The tiny synthetic arrays deliberately use a different node order."""
import asyncio
import json
from pathlib import Path

import numpy as np
import pytest

from examples.workflows.selector_states import Selector, history, selections
from ls_prepost_mcp.domain.model import KeywordDeck

MODEL = """*KEYWORD
*NODE
11,0,0,0
23,1,0,0
35,1,1,0
47,0,1,0
51,0,0,1
62,1,0,1
78,1,1,1
89,0,1,1
*PART
cube
2,1,1
*ELEMENT_SOLID
97,2,11,23,35,47,51,62,78,89
*SET_NODE_LIST
7
11,23
*END
"""


def choose(**predicate):
    return Selector(entity_type="node", predicate=predicate)


@pytest.fixture
def pair(tmp_path):
    pytest.importorskip("ansys.dyna.core")
    path = tmp_path / "example.k"
    path.write_text(MODEL, encoding="ascii")
    xyz = np.array([[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0],
                    [0, 0, 1], [1, 0, 1], [1, 1, 1], [0, 1, 1]], dtype=np.float32)[::-1].copy()
    current = xyz.copy()
    current[-1, 2] = 0.75
    current[0, 2] = 0.25
    return KeywordDeck.load(path), dict(node_ids=np.array([89, 78, 62, 51, 47, 35, 23, 11]),
        node_coordinates=xyz, node_displacement=np.stack([xyz, current]), timesteps=np.array([0., 0.5]),
        part_ids=np.array([2]), element_solid_ids=np.array([97]),
        element_solid_part_indexes=np.array([0]), element_solid_node_indexes=np.arange(7, -1, -1)[None, :])


@pytest.mark.parametrize("predicate,ref,current", [
    (dict(kind="ids", ids=[78, 11]), [11, 78], [11, 78]),
    (dict(kind="sets", set_type="node", ids=[7]), [11, 23], [11, 23]),
    (dict(kind="sphere", center=[0, 0, 0.7], radius=0.31), [51], [11, 51]),
    (dict(kind="box", minimum=[0, 0, 0.5], maximum=[1, 1, 1]), [51, 62, 78, 89], [11, 51, 62, 78]),
    (dict(kind="boolean", operator="intersection", operands=[
        dict(kind="parts", ids=[2]), dict(kind="surface", part_ids=[2]),
        dict(kind="plane", origin=[0, 0, 0.5], normal=[0, 0, 1], tolerance=0., side="positive")]),
     [51, 62, 78, 89], [11, 51, 62, 78]),
])
def test_reuse_selector_on_reordered_mesh(pair, predicate, ref, current):
    chosen = choose(**predicate)
    summary = selections(*pair, chosen, 2)
    assert summary["reference_ids"] == ref
    assert summary["deformed_ids"] == current
    assert summary["entered"] == sorted(set(current)-set(ref))
    assert summary["left"] == sorted(set(ref)-set(current))
    assert summary["time"] == 0.5
    assert pair[0].main.path.read_text(encoding="ascii") == MODEL


def test_last_node_left_selection_no_history_job(pair):
    summary = selections(*pair, choose(kind="sphere", center=[0, 0, 0], radius=0.01), 2)
    assert summary["left"] == [11] and summary["deformed_ids"] == []
    result = asyncio.run(history(None, "full", None, None, [], {}, "x"))
    assert result == dict(job_id=None, quantity="displacement_x", files=[], samples=0, status="empty_selection")


def test_public_reference_pairs_and_curves():
    folder = Path(__file__).resolve().parents[1] / "docs/decisions/evidence/g03-selector-states"
    data = json.loads((folder / "evidence.json").read_bytes())
    sources = json.loads((folder / "source-check.json").read_bytes())
    assert sources.keys() == data["sources"].keys()
    assert sum(v["file_count"] for v in sources.values() if v["every_blob_matched"]) == 113
    assert len(data["mismatches"]) == 2 and len(data["runs"]) == 10
    assert sum(r["samples"] for r in data["runs"]) == data["samples"] == 22482
    assert sum(r["curves"] for r in data["runs"]) == data["curves"] == 279
    groups = {}
    for row in data["runs"]:
        assert row["deformed"] == row["reference"] + row["entered"] - row["left"] == row["curves"]
        assert row["curves"] * row["state_count"] == row["samples"]
        key = row["case"], json.dumps(row["selector"], sort_keys=True), row["state"], row["quantity"]
        pair = groups.setdefault(key, {})
        assert row["profile"] not in pair
        pair[row["profile"]] = row["csv_sha256"]
    pairs = [p for p in groups.values() if len(p) == 2]
    assert len(pairs) == data["profile_pairs"] == 3
    assert all(pair["full"] == pair["compact"] for pair in pairs)


@pytest.mark.parametrize("key", ["node_ids", "node_coordinates", "element_solid_ids", "part_ids",
                                 "element_solid_node_indexes", "element_solid_part_indexes", "node_displacement"])
def test_refuse_mismatched_pair_or_missing_state(pair, key):
    _, arrays = pair
    if key == "node_displacement":
        arrays.pop(key)
    else:
        arrays[key].flat[0] += 1
    with pytest.raises(ValueError):
        selections(*pair, choose(kind="ids", ids=[11]), 2)


@pytest.mark.parametrize("state", [0, True, 3])
def test_positive_stored_state_only(pair, state):
    with pytest.raises(ValueError, match="1-based"):
        selections(*pair, choose(kind="ids", ids=[11]), state)


def test_reject_selector_on_unmatched_part_or_unsupported_surface(pair):
    with pytest.raises(ValueError, match="Part"):
        selections(*pair, choose(kind="parts", ids=[90]), 2)
    with pytest.raises(ValueError, match="feature angle"):
        selections(*pair, choose(kind="surface", part_ids=[2], feature_angle_degrees=45.), 2)


def test_result_beam_padding_requires_the_exact_second_endpoint(tmp_path):
    pytest.importorskip("ansys.dyna.core")
    from examples.workflows.selector_states import check_beams

    path = tmp_path / "beam.k"
    path.write_text("*KEYWORD\n*ELEMENT_BEAM\n116,5,11,22,0\n*END\n", encoding="ascii")
    deck = KeywordDeck.load(path)
    a = dict(element_beam_ids=np.array([116]), element_beam_node_indexes=np.array([[0, 1, 1, 99, 88]]),
             element_beam_part_indexes=np.array([0]))
    assert check_beams(deck, a, np.array([11, 22]), np.array([5])) == 1
    a["element_beam_node_indexes"][0, 2] = 0
    with pytest.raises(ValueError, match="connectivity"):
        check_beams(deck, a, np.array([11, 22]), np.array([5]))


def test_part_move_only_exact_unshared_global_translation(pair):
    from examples.workflows.selector_states import normalize_move, paired_mesh

    deck, arrays = pair
    deck.main.path.write_text(MODEL.replace("*END", "*PART_MOVE\n2,0,0,30,0,0\n*END"), encoding="ascii")
    deck = KeywordDeck.load(deck.main.path)
    with pytest.raises(ValueError, match="coordinates differ"):
        paired_mesh(deck, arrays)
    arrays["node_coordinates"][:, 2] += 30
    tables, counts = paired_mesh(deck, arrays)
    assert counts["part_move"] == dict(part_id=2, translation=[0., 0., 30.], node_count=8)
    with pytest.raises(ValueError, match="moved Part"):
        selections(deck, arrays, choose(kind="ids", ids=[11]), 1)
    tables["shell"] = (np.array([19]), np.array([3]), np.array([[11, 23, 35, 47]]))
    with pytest.raises(ValueError, match="shared"):
        normalize_move(deck, tables, arrays["node_ids"], arrays["node_coordinates"], 0)


@pytest.mark.parametrize("suffix", ["1,0", "0,1"])
def test_reject_local_or_set_based_part_move(pair, suffix):
    deck, arrays = pair
    deck.main.path.write_text(MODEL.replace("*END", f"*PART_MOVE\n2,0,0,30,{suffix}\n*END"), encoding="ascii")
    with pytest.raises(ValueError, match="global"):
        selections(KeywordDeck.load(deck.main.path), arrays, choose(kind="ids", ids=[11]), 1)
