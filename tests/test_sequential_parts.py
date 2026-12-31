"""Synthetic sequential and arbitrary-numbering controls. No native executable is needed."""

import asyncio
import copy
import json
import os
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from examples.workflows.paired_inventory import _group, run
from examples.workflows.sequential_parts import register
from ls_prepost_mcp.domain.model import KeywordDeck
from ls_prepost_mcp.domain.results import lasso_backend as lb

NODES = np.arange(10, 170, 10, dtype=np.int64)
ELEMENTS = np.array([91, 102], dtype=np.int64)


def pair(folder, word=8):
    geometry = np.array([[x, y, z] for x0 in (0, 2) for z in (0, 1)
                         for x, y in ((x0, 0), (x0+1, 0), (x0+1, 1), (x0, 1))], dtype=f"<f{word}")
    solids = np.column_stack((np.arange(1, 17).reshape(2, 8), [2, 1])).astype(f"<i{word}")
    # Node, element, Part card and title record order all differ from binary storage order.
    cards = ["*KEYWORD", "*PART", "second", "2,5,4", "first", "1,5,3", "*NODE"]
    cards.extend(f"{uid},{x},{y},{z}" for uid, (x, y, z) in reversed(list(zip(NODES, geometry, strict=True))))
    cards.append("*ELEMENT_SOLID")
    for eid, row in reversed(list(zip(ELEMENTS, solids, strict=True))):
        cards.append(",".join(map(str, [eid, row[-1], *NODES[row[:8]-1]])))
    model = folder / "paired.k"
    model.write_text("\n".join([*cards, "*END", ""]), encoding="ascii")
    header = np.zeros(64, dtype=f"<i{word}")
    header[[11, 15, 16, 23, 24, 39, 51]] = [1, 4, 16, 2, 2, 34, 2]
    # Last six words are never a trusted material map for NSORT > 0.
    words = np.array([17, 33, 35, 35, 35, 16, 2, 0, 0, 0, *NODES, *ELEMENTS, 90, 90, 0, 1, -1, -2],
                     dtype=f"<i{word}")
    source = folder / "d3plot"
    source.write_bytes(header.tobytes() + geometry.tobytes() + solids.tobytes() + words.tobytes())
    h = SimpleNamespace(n_nodes=16, n_solids=2, n_parts=2, wordsize=word, has_numbering_section=True,
                        n_adapted_element_pairs=0, n_beams=0, n_shells=0, n_thick_shells=0,
                        n_numbering_section_words=34)
    arrays = dict(node_ids=NODES.copy(), node_coordinates=geometry, element_solid_ids=ELEMENTS.copy(),
                  element_solid_node_indexes=solids[:, :8]-1, element_solid_part_indexes=solids[:, 8]-1,
                  part_titles_ids=np.array([2, 1]), part_titles=np.array([b"second   ", b"first   "]))
    return model, source, SimpleNamespace(header=h, arrays=arrays)


@pytest.mark.parametrize("word", [4, 8])
def test_material_assignment_follows_the_deck_at_every_eid_even_when_padding_is_junk(tmp_path, word):
    model, source, database = pair(tmp_path, word)
    summary, mapping = register(KeywordDeck.load(model), source, database)
    assert mapping == {102: 1, 91: 2} and summary["titles"] == {1: "first", 2: "second"}
    assert summary["sequential"] == dict(nsort=17, narbs=34, word_bytes=word, numbering_offset_bytes=130*word)
    assert "part_ids" not in database.arrays
    with pytest.raises(lb.ResultsError, match="unconfirmed"):
        lb._part_ids(database.arrays)


@pytest.mark.parametrize("old,new", [
    ("first", "wrong"), ("1,5,3", "2,5,3"), ("91,2,", "91,1,"), ("102,1,", "103,1,"),
    ("10,20,30,40", "10,30,20,40"), ("10,0.0,0.0,0.0", "10,0.125,0.0,0.0"),
    ("*END", "*PART_MOVE\n1,0,0,0\n*END"),
])
def test_similar_or_renumbered_deck_cannot_certify_an_owner(tmp_path, old, new):
    model, source, database = pair(tmp_path)
    text = model.read_text()
    assert old in text
    model.write_text(text.replace(old, new))
    with pytest.raises(ValueError):
        register(KeywordDeck.load(model), source, database)


@pytest.mark.parametrize("offset,value", [
    (11, 2), (39, 40), (130, -17), (130, 0), (131, 45), (135, 8),
    (64, 1), (112, 0), (120, 1), (140, 50), (156, 103),
])
def test_wrong_file_type_numbering_coordinates_or_solid_connectivity_are_rejected(tmp_path, offset, value):
    model, source, database = pair(tmp_path)
    raw = bytearray(source.read_bytes())
    np.frombuffer(raw, dtype="<i8")[offset] = value
    source.write_bytes(raw)
    with pytest.raises(ValueError):
        register(KeywordDeck.load(model), source, database)


@pytest.mark.parametrize("changed", ["explicit", "duplicate", "bad_title", "unknown_ids", "beam", "truncated"])
def test_existing_user_ids_incomplete_titles_or_mixed_families_are_out_of_scope(tmp_path, changed):
    model, source, db = pair(tmp_path)
    if changed == "explicit":
        db.arrays["part_ids"] = np.array([100, 200])
    elif changed == "duplicate":
        db.arrays["part_titles_ids"] = np.array([1, 1])
    elif changed == "bad_title":
        db.arrays["part_titles"][0] = b"\xff"
    elif changed == "unknown_ids":
        db.arrays["part_titles_ids"] = np.array([100, 200])
    elif changed == "beam":
        db.header.n_beams = 1
    elif changed == "truncated":
        source.write_bytes(source.read_bytes()[:-1])
    with pytest.raises(ValueError):
        register(KeywordDeck.load(model), source, db)


def test_owner_groups_do_not_drop_a_fully_deleted_part_or_assign_stress_to_it(tmp_path):
    model, source, db = pair(tmp_path)
    summary, owners = register(KeywordDeck.load(model), source, db)
    db.arrays.update(element_solid_is_alive=np.array([[0., 1.]]), timesteps=np.array([2.]),
                     element_solid_stress=np.array([[[[0.]*6], [[12., 0., 0., 0., 0., 0.]]]]))
    meta = dict(family="solid", quantity="stress", components=list(lb.STRESS), time=2., state=3,
                state_index_base=1, units="as_stored", coordinate_system="as stored",
                mask_policy=dict(mode="alive", deletion_status="stored"), sampling=dict(kind="stored_point", index=1))
    saved = dict(ids=np.array([102]), values=np.array([[12., 0., 0., 0., 0., 0.]]), alive=np.array([True]), meta=meta)
    live, gone = _group(summary, owners, db.arrays, 3, 1, saved)
    assert live["declared_pid"] == 1
    assert live["max_von_mises"] == {"element_id": 102, "value": 12., "equal_maxima": 1}
    assert gone["declared_pid"] == 2 and gone["active"] == 0 and gone["deleted"] == 1
    assert gone["max_von_mises"] is None
    for field, value in (("ids", [91]), ("alive", [False]), ("values", [[0.] * 6])):
        bad = copy.deepcopy(saved)
        bad[field] = np.asarray(value)
        with pytest.raises(ValueError):
            _group(summary, owners, db.arrays, 3, 1, bad)


@pytest.mark.parametrize("profile", ["full", "compact"])
def test_real_deck_scoped_mcp_stress_and_inventory(profile, tmp_path):
    model = os.getenv("LSPP_PROJECTILE_DECK")
    corpus = os.getenv("LSPP_CORPUS_DIR")
    if not model or not corpus:
        pytest.skip("Set LSPP_PROJECTILE_DECK and LSPP_CORPUS_DIR for the paired public example")
    pytest.importorskip("lasso.dyna")
    from tools.fetch_corpus import entries, load_registry, plain_path, resolve

    item = entries(load_registry())["result.ansys__example-data.result_files.d3plot_projectile"]
    path = plain_path(resolve(item, Path(corpus)))
    source = path / "d3plot" if path.is_dir() else path
    out = tmp_path / profile
    report = asyncio.run(run(Path(model), source, out, state=16, profile=profile))
    assert report == json.loads((out / "inventory.json").read_bytes())
    assert report["input_status"] == "partial" and not list(out.rglob("engine-result.json"))
    assert report["keyword_sha256"] == "1cb05cf9205f4c107d77d7bdda8d5878d5ea10deeac5aa971b413340143a4183"
    assert [(g["declared_pid"], g["active"], g["deleted"]) for g in report["parts"]] == [
        (1, 1491, 373), (2, 3559, 241)]
    assert len((out / report["csv"]).read_text().splitlines()) == 5051
    assert report["sha256"] == "b81593f8a4019def00e85dbf83fcd8f6de6aa4d55e72a13b729f9e8ef0239347"
