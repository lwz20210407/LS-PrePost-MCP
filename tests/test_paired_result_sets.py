"""G03 explicit keyword sets on a d3plot. No solver or LS-PrePost is launched."""

import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from ls_prepost_mcp import entity_query
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.service import Service

MESH = """*NODE
5,0,0,1
1,0.1,0,0
2,1,0,0
3,1,1,0
4,0,1,0
6,1,0,1
7,1,1,1
8,0,1,1
*ELEMENT_SHELL
100,20,1,2,3,0
*ELEMENT_SOLID
101,21,1,2,3,4,5,6,7,8
*ELEMENT_BEAM
102,22,5,7,0
*PART
plate
20,1,1
*PART
base
21,2,2
*PART
rod
22,3,3
*SET_NODE_LIST
20
8,1
*SET_PART_LIST
20
22
*SET_SHELL_LIST
20
100
*SET_SOLID_LIST
20
101
*SET_BEAM_LIST
20
102
*SET_SEGMENT
20
8,7,6,5
"""


def sets(family="node", sid=20):
    return {"kind": "sets", "set_type": family, "ids": [sid]}


@pytest.fixture
def scene(tmp_path, monkeypatch):
    pytest.importorskip("ansys.dyna.core")
    root = tmp_path / "allowed"
    root.mkdir()
    d3plot = root / "d3plot"
    d3plot.write_bytes(b"mocked binary reader, real family confinement and identity checks")
    main, mesh = root / "main.k", root / "mesh.k"
    main.write_text("*KEYWORD\n*INCLUDE\nmesh.k\n*END\n")
    mesh.write_text(MESH)
    xyz = np.array([[.1, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0],
                    [0, 0, 1], [1, 0, 1], [1, 1, 1], [0, 1, 1]], dtype=np.float32)
    arrays = dict(
        node_ids=np.arange(1, 9), node_coordinates=xyz, timesteps=np.array([.03]),
        node_displacement=xyz[None] + np.array([3., 0., 0.]), part_ids=np.array([22, 20, 21]),
        element_beam_ids=np.array([102]), element_beam_part_indexes=np.array([0]),
        element_beam_node_indexes=np.array([[4, 6, 6, -99, -42]]),
        element_solid_ids=np.array([101]), element_solid_part_indexes=np.array([2]),
        element_solid_node_indexes=np.arange(8)[None],
        element_shell_ids=np.array([100]), element_shell_part_indexes=np.array([1]),
        element_shell_node_indexes=np.array([[0, 1, 2, 2]]), element_shell_is_alive=np.array([[0]]),
    )
    db = SimpleNamespace(arrays=arrays, header=SimpleNamespace(n_parts=3))

    def read(source, states, keys):
        assert source == d3plot and states == [3]
        return db, {3: 0}

    monkeypatch.setattr(entity_query, "selected_database", read)
    service = Service(Settings(tmp_path / "work", allowed_roots=(root,)))

    def query(kind="node", predicate=None, keyword=main, quantity=None, **selection):
        return service.query_entities(
            str(d3plot), dict(entity_type=kind, predicate=predicate or sets(), **selection),
            source_kind="d3plot", state=3, keyword_model=None if keyword is None else str(keyword),
            quantity=quantity, units="mm" if quantity else None,
        )

    return SimpleNamespace(query=query, arrays=arrays, service=service, main=main, mesh=mesh, d3plot=d3plot)


def ids(result):
    assert result["status"] == "partial", result.get("error")
    assert any(c["name"] == "paired_reference_mesh" and c["status"] == "passed" for c in result["checks"])
    assert any("material/section" in w for w in result["warnings"])
    assert result["data"]["read_only"] and result["data"]["paired_keyword"]["files"] == 2
    return [row["entity_id"] for row in result["data"]["entities"]]


def rejected(result, reason):
    assert result["status"] == "failed" and not result["data"]
    assert reason.casefold() in result["error"]["message"].casefold(), result["error"]


@pytest.mark.parametrize("family,entity,expected", [
    ("node", "node", [1, 8]), ("part", "node", [5, 7]), ("part", "part", [22]),
    ("part", "beam", [102]), ("part", "solid", []), ("shell", "node", [1, 2, 3]),
    ("solid", "node", list(range(1, 9))), ("beam", "node", [5, 7]),
    ("shell", "shell", [100]), ("beam", "beam", [102]), ("solid", "solid", [101]),
    ("segment", "node", [5, 6, 7, 8]),
])
def test_typed_sets_resolve_to_user_ids_and_preserve_the_entire_read_set(scene, family, entity, expected):
    paths = [scene.d3plot, scene.main, scene.mesh]
    initial = {p: p.read_bytes() for p in paths}
    result = scene.query(entity, sets(family))
    assert ids(result) == expected
    proof = result["data"]["paired_keyword"]
    assert proof["mesh"] == dict(nodes=8, beams=1, solids=1, shells=1, parts=3, part_move=None, coordinate_dtype="float32")
    assert proof["resolved_sets"][0]["set_type"] == family and proof["resolved_sets"][0]["ids"] == [20]
    directory = scene.service.settings.workspace / "jobs" / result["job_id"]
    job = json.loads((directory / "job.json").read_bytes())
    assert job["result"] == result and job["parameters"]["keyword_model"] == str(scene.main)
    assert {Path(i["path"]): i["sha256"] for i in job["inputs"]} == {
        path: hashlib.sha256(data).hexdigest() for path, data in initial.items()
    }
    assert {p: p.read_bytes() for p in paths} == initial


def test_set_operands_preserve_deformed_positions_deletion_flags_and_real_result_samples(scene):
    box = dict(kind="box", minimum=[3.05, -1, -1], maximum=[3.2, 1, 1])
    union = dict(kind="boolean", operator="union", operands=[sets(), sets("beam")])
    predicate = dict(kind="boolean", operator="intersection", operands=[union, box])
    assert ids(scene.query(predicate=predicate)) == []
    result = scene.query(predicate=predicate, configuration="deformed", state=3, quantity="displacement_x")
    assert ids(result) == [1]
    assert result["data"]["predicate"] == predicate
    assert result["data"]["entities"][0]["result"]["value"] == pytest.approx(3.)
    assert ids(scene.query("shell", sets("shell"), validity="alive")) == []
    assert ids(scene.query("shell", sets("shell"), validity="deleted")) == [100]


@pytest.mark.parametrize("before,after,reason", [
    ("1,0.1,0,0", "1,0.10001,0,0", "coordinates differ"),
    ("1,0.1,0,0", "9,0.1,0,0", "node IDs"),
    ("1,0.1,0,0", "2,0.1,0,0", "duplicate node ID"),
    ("20,1,1", "24,1,1", "part IDs"),
    ("100,20,1,2", "110,20,1,2", "shell IDs"),
    ("100,20,1,2", "100,21,1,2", "ownership"),
    ("100,20,1,2", "100,20,2,1", "connectivity"),
    ("101,21,1,2", "101,21,1,3", "connectivity"),
    ("101,21,1,2", "101,21,1,2.25", "*ELEMENT_SOLID"),
    ("102,22,5,7,0", "102,22,5,7,8", "orientation"),
    ("102,22,5,7,0", "102,22,7,5,0", "connectivity"),
    ("*ELEMENT_BEAM", "*ELEMENT_BEAM_OFFSET", "plain"),
    ("*PART\nrod", "*PART_MOVE\n21,1,0,0,0,0\n*PART\nrod", "isolated"),
])
def test_wrong_reference_mesh_never_supplies_even_an_empty_intersection(scene, before, after, reason):
    assert MESH.count(before) == 1
    scene.mesh.write_text(MESH.replace(before, after))
    predicate = dict(kind="boolean", operator="intersection", operands=[dict(kind="none"), sets()])
    rejected(scene.query(predicate=predicate, configuration="deformed", state=3), reason)


def test_explicit_model_is_required_and_cannot_be_ignored_or_guessed(scene, tmp_path):
    rejected(scene.query(keyword=None), "explicit paired keyword")
    rejected(scene.query(predicate=sets("node", 99)), "99")
    rejected(scene.query("solid", sets("shell")), "does not select")
    with pytest.raises(ValueError, match="keyword_model"):
        scene.query(predicate=dict(kind="all"))
    with pytest.raises(ValueError, match="keyword_model"):
        scene.service.query_entities(str(scene.main), dict(entity_type="node", predicate=sets()),
                                     keyword_model=str(scene.main))
    outside = tmp_path / "outside.k"
    outside.write_text(MESH)
    with pytest.raises(ValueError):
        scene.query(keyword=outside)
    scene.main.write_text("*KEYWORD\n*INCLUDE\n../outside.k\n*END\n")
    assert scene.query()["status"] == "failed"


def test_unconfirmed_part_ordinals_and_wrong_coordinates_cannot_substitute_for_reference(scene):
    scene.arrays["part_titles_ids"] = scene.arrays.pop("part_ids")
    rejected(scene.query(), "stored Part user IDs")
    scene.arrays["part_ids"] = scene.arrays.pop("part_titles_ids")
    scene.arrays["node_coordinates"][1, 1] = np.nan
    rejected(scene.query(configuration="deformed", state=3), "reference coordinates")


def test_changed_paired_include_invalidates_the_result(scene, monkeypatch):
    original = entity_query.select_result

    def changed(*args):
        selected = original(*args)
        scene.mesh.write_text(MESH + "$ changed\n")
        return selected

    monkeypatch.setattr(entity_query, "select_result", changed)
    rejected(scene.query(), "source files changed")


def test_single_isolated_translation_requires_exact_global_reference_coordinates(scene):
    simple = MESH.replace("*ELEMENT_BEAM\n102,22,5,7,0\n", "")
    simple = simple.replace("*ELEMENT_SHELL\n100,20,1,2,3,0\n", "")
    scene.mesh.write_text(simple + "*PART_MOVE\n21,4,0,0,0,0\n")
    for key in list(scene.arrays):
        if key.startswith(("element_beam_", "element_shell_")):
            del scene.arrays[key]
    rejected(scene.query(), "coordinates differ")
    scene.arrays["node_coordinates"][:, 0] += 4
    result = scene.query()
    assert ids(result) == [1, 8]
    assert result["data"]["paired_keyword"]["mesh"]["part_move"] == dict(
        part_id=21, translation=[4, 0, 0], node_count=8
    )
