"""Generated, standalone sequential shell d3plot. No native requests or solver."""
import asyncio
import json

import numpy as np
import pytest

from examples.workflows import paired_part_inventory as workflow

DECK = """*KEYWORD
*MAT_ELASTIC
71,1,1000,.25
*SECTION_SHELL
51,2
.2,.2,.2,.2
*PART
Triangle
2,51,71
*PART
Panel
1,51,71
*NODE
85,2,0,0
73,0,1,0
57,1,1,0
28,1,0,0
11,0,0,0
*ELEMENT_SHELL
501,1,11,28,57,73
305,2,28,85,57,0
*END
"""


def pair(folder):
    pytest.importorskip("lasso.dyna")
    pytest.importorskip("ansys.dyna.core")
    from lasso.dyna import D3plot

    folder.mkdir()
    keyword, plot = folder / "mesh.k", folder / "d3plot"
    keyword.write_text(DECK, encoding="ascii")
    db = D3plot()
    # LASSO writer leaves NSORT at zero by default. Use an explicit positive sequential pointer.
    db._numbering_info.ptr_node_ids = 17
    xyz = np.array([[0., 0, 0], [1., 0, 0], [1., 1, 0], [0., 1, 0], [2., 0, 0]])
    db.arrays.update(node_coordinates=xyz, node_ids=np.array([11, 28, 57, 73, 85]),
                     element_shell_node_indexes=np.array([[1, 4, 2, 2], [0, 1, 2, 3]]),
                     element_shell_part_indexes=np.array([1, 0]), element_shell_ids=np.array([305, 501]),
                     part_titles_ids=np.array([83, 17]),
                     part_titles=np.array([b"Panel".ljust(72), b"Triangle".ljust(72)]),
                     timesteps=np.array([0., 1.]), node_displacement=np.repeat(xyz[None], 2, axis=0),
                     element_shell_stress=np.zeros((2, 2, 3, 6)),
                     element_shell_effective_plastic_strain=np.zeros((2, 2, 3)),
                     element_shell_is_alive=np.array([[2., 1.], [0., 1.]]))
    db.write_d3plot(str(plot))
    return keyword, plot


@pytest.mark.parametrize(("profile", "n4"), [("compact", 0), ("full", 57)])
def test_actual_reader_roundtrip(tmp_path, profile, n4):
    model, plot = pair(tmp_path / "input")
    model.write_text(DECK.replace(",57,0\n", f",57,{n4}\n"), encoding="ascii")
    output = tmp_path / "out"
    before = {p: p.read_bytes() for p in model.parent.iterdir()}
    result = asyncio.run(workflow.run(model, plot, output, profile=profile))
    assert {p: p.read_bytes() for p in model.parent.iterdir()} == before
    saved = json.loads((output / "summary.json").read_bytes())
    assert saved == json.loads(json.dumps(result))
    assert saved["native_run"] is False and saved["reader_status"] == "partial"
    assert saved["reader_part_id_scope"] == "unconfirmed_title_ids"
    assert saved["reader_title_mapping"] == "unconfirmed" and saved["unconfirmed_title_labels"] == [17, 83]
    assert saved["mesh"]["triangles"] == 1 and saved["mesh"]["shells"] == 2 and saved["mesh"]["nodes"] == 5
    assert saved["last_state"] == dict(
        state=2, state_index_base=1, time=1., units="as_stored", active=1, deleted=1, parts=[
            dict(pid=1, active=1, deleted=0, active_eids=[501], deleted_eids=[]),
            dict(pid=2, active=0, deleted=1, active_eids=[], deleted_eids=[305])])
    declarations = saved["declarations"]
    assert declarations["sha256"] == saved["keyword_sha256"]
    assert declarations["parts"]["2"]["keyword_line"] == 7
    assert declarations["sections"]["51"]["t4"] == pytest.approx(.2)
    assert declarations["materials"]["71"]["keyword"] == "*MAT_ELASTIC"
    assert set(saved["family_sha256"]) == {"d3plot", "d3plot01"}


@pytest.fixture
def example(tmp_path):
    from ls_prepost_mcp.domain.results import lasso_backend as lb

    keyword, plot = pair(tmp_path / "input")
    data = lb.overview(plot)
    db, _ = workflow.selected_database(plot, [2], ["element_shell_is_alive"])
    return keyword, plot, db, data


def check(example):
    keyword, plot, db, data = example
    deck = workflow._load(keyword)
    return workflow.shells.register(deck, plot, db, data, workflow.shells.declarations(deck), ({305, 501}, {501}))


@pytest.mark.parametrize(("before", "after"), [
    ("11,0,0,0", "11,0,,0"), ("11,0,0,0", "11,0,0"),
    ("305,2", "306,2"), ("305,2", "501,2"), ("305,2", "305,1"), ("501,1", "501,2"),
    ("28,85,57,0", "85,28,57,0"), ("28,85,57,0", "28,85,57,28"),
    ("28,85,57,0", "28,85,57,73"), ("28,85,57,0", "28,85,57,"),
    ("28,57,73", "28,57,11"), ("11,0,0,0", "12,0,0,0"), ("11,0,0,0", "11,0,1,0"),
    ("11,0,0,0", "11,0,0,0\n11,0,0,0"), ("*ELEMENT_SHELL", "*ELEMENT_SHELL_THICKNESS"),
    ("*END", "*ELEMENT_SOLID\n301,1,11,28,57,73,11,28,57,73\n*END"),
    ("*END", "*END\n*NODE\n42,1,1,1"), ("*END", "*PART_MOVE\n1,1\n*END"),
    ("*MAT_ELASTIC", "*MAT_RIGID"), ("*SECTION_SHELL", "*SECTION_SOLID"),
    ("51,2", "51,2,1"), ("51,2", "51,16"), (".2,.2,.2,.2", ".2,.2,.2"),
    ("1,51,71", "1,51,99"), ("1,51,71", "1,54,71"), ("1,51,71", "1,51,71,1"),
    ("1,51,71", "1,51,71\n*PART\nOther\n1,51,71"), ("Panel", "Unknown"),
    ("*MAT_ELASTIC", "*MAT_ELASTIC\n71,1,1000,.25\n*MAT_ELASTIC"),
    ("*MAT_ELASTIC\n71,1,1000,.25\n", ""), ("71,1,1000,.25", "71,1,,.25"),
    ("*SECTION_SHELL\n51,2\n.2,.2,.2,.2\n", ""),
])
def test_bad_deck(example, before, after):
    assert before in DECK
    example[0].write_text(DECK.replace(before, after), encoding="ascii")
    with pytest.raises(ValueError):
        check(example)


@pytest.mark.parametrize(("key", "bad"), [
    ("part_ids", [1, 2]), ("part_titles_ids", [1, 2]), ("part_titles_ids", [17, 17]),
    ("part_titles_ids", [83., 17.]), ("part_titles", [b"Triangle", b"Triangle"]),
    ("element_shell_ids", [501, 305]), ("element_shell_ids", [305., 501.]),
    ("element_shell_part_indexes", [0, 1]), ("element_shell_part_indexes", [1., 0.]),
    ("element_shell_part_indexes", [1, 2]), ("node_ids", [11, 28, 57, 73, 86]),
    ("element_shell_node_indexes", [[1, 4, 2, -1], [0, 1, 2, 3]]),
    ("element_shell_node_indexes", [[1, 4, 2, 2], [0, 1, 3, 2]]),
    ("element_shell_is_alive", [[False, True]]), ("element_shell_is_alive", [[-1, 1]]),
    ("element_shell_is_alive", [[0., 1.5]]), ("element_shell_is_alive", [[0., np.inf]]),
    ("element_shell_is_alive", [[np.nan, 1]]), ("element_shell_is_alive", [0., 1]),
    ("element_shell_is_alive", [[0., 1], [0., 1]]), ("element_shell_is_alive", [[1, 1]]),
    ("timesteps", [.25]), ("timesteps", [True]), ("timesteps", [0., 1.]),
    ("element_solid_ids", [123]),
])
def test_bad_selected_database(example, key, bad):
    example[2].arrays[key] = np.asarray(bad)
    with pytest.raises(ValueError):
        check(example)


@pytest.mark.parametrize("mutation", [
    lambda r: r.update(part_id_scope="stored_user_ids"),
    lambda r: r.update(part_title_mapping="internal_ordinal"),
    lambda r: r["parts"][0].update(title="Panel"),
    lambda r: r["parts"][0].update(id=17),
    lambda r: r.update(times=[0., True]),
    lambda r: r.update(times=[2., 1.]),
    lambda r: r.update(states=2.),
    lambda r: r["elements"].update(solid={"count": 1}),
    lambda r: r["elements"]["shell"].update(deleted_at_last_state=True),
    lambda r: r["elements"]["shell"].pop("deleted_at_last_state"),
    lambda r: r["elements"]["shell"].update(count=3),
])
def test_bad_overview(example, mutation):
    mutation(example[3])
    with pytest.raises(ValueError):
        check(example)


@pytest.mark.parametrize(("index", "value"), [
    (23, 1), (31, 200001), (36, 3), (39, 29), (50, 1), (55, 1), (57, 64),
    (79, 1), (83, 1), (89, -17), (92, 38), (99, 12), (104, 304),
])
def test_changed_raw_geometry(example, index, value):
    plot = example[1]
    content = bytearray(plot.read_bytes())
    np.frombuffer(content, dtype="<i4")[index] = value
    plot.write_bytes(content)
    with pytest.raises(ValueError):
        check(example)


def test_no_shell_native_preflight(tmp_path, monkeypatch):
    keyword, plot = pair(tmp_path / "input")
    monkeypatch.setattr(workflow, "opened", lambda *args: pytest.fail("Opened a session"))
    with pytest.raises(ValueError, match="reader-only"):
        asyncio.run(workflow.run(keyword, plot, tmp_path / "out", native_executable=tmp_path / "no.exe"))
    assert not (tmp_path / "out").exists()


def test_bad_match_never_publishes(tmp_path):
    keyword, plot = pair(tmp_path / "input")
    keyword.write_text(DECK.replace("305,2", "306,2"), encoding="ascii")
    with pytest.raises(ExceptionGroup) as caught:
        asyncio.run(workflow.run(keyword, plot, tmp_path / "out"))
    assert caught.group_contains(ValueError, match="shell IDs not in the result")
    assert not (tmp_path / "out" / "summary.json").exists()


def test_equal_count_swapped_activity_rejected(example):
    example[2].arrays["element_shell_is_alive"] = np.array([[2., 0.]])
    with pytest.raises(ValueError, match="Final active shell EIDs"):
        check(example)


def test_missing_deletion_provenance(example):
    example[2].header.has_element_deletion_data = False
    with pytest.raises(ValueError, match="provenance"):
        check(example)


@pytest.mark.parametrize("change", ["truncated", "wrong_count", "wrong_base"])
def test_clock_must_cover_reader_states(example, change):
    _, plot, _, data = example
    data["state_index_base"] = 1
    if change == "truncated":
        data.update(times=[1.], states=1)
    elif change == "wrong_count":
        data["states"] = 3
    else:
        data["state_index_base"] = True
    with workflow.reading_family(plot) as family, pytest.raises(ValueError, match="clock"):
        workflow.shells.last_membership(data, family)


def test_padding_and_label_order_do_not_supply_ownership(example):
    _, plot, db, data = example
    content = bytearray(plot.read_bytes())
    np.frombuffer(content, dtype="<i4")[106:112] = [22, 22, 1, 1, 1, -1]
    plot.write_bytes(content)
    db.arrays["part_titles_ids"] = db.arrays["part_titles_ids"][::-1]
    data["parts"].reverse()
    mesh, last = check(example)
    assert mesh["triangles"] == 1 and last["parts"][0]["active_eids"] == [501]
    assert "part_ids" not in db.arrays


def test_changed_family_during_selection_fails(tmp_path, monkeypatch):
    keyword, plot = pair(tmp_path / "input")
    select = workflow.selected_database

    def changed(*args):
        db, mapping = select(*args)
        with plot.open("ab") as stream:
            stream.write(b"x")
        return db, mapping

    monkeypatch.setattr(workflow, "selected_database", changed)
    with pytest.raises(ValueError, match="changed"):
        asyncio.run(workflow.run(keyword, plot, tmp_path / "out"))
    assert not (tmp_path / "out" / "summary.json").exists()
