"""Editing a subset must not silently expand a malformed target to the whole model."""
from pathlib import Path

import pytest

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.domain.model import KeywordDeck
from ls_prepost_mcp.service import Service
from tests.test_joint_identity_inputs import setup
from tests.test_load_identity_inputs import source_model

pytest.importorskip("ansys.dyna.core")


@pytest.fixture
def cube(tmp_path):
    source = source_model(tmp_path / "source")
    return Service(Settings(tmp_path / "work", allowed_roots=(source.parent,))), source


def _reject(cube, operation, method="create_entities"):
    service, path = cube
    original = path.read_bytes()
    result = getattr(service, method)(str(path), [operation])
    assert result["status"] == "failed", (operation, result["data"].get("summaries"))
    assert result["error"] and result["data"]["failed_edit"] == 0
    assert "main" not in result["data"] and not result["artifacts"]
    assert path.read_bytes() == original


@pytest.mark.parametrize("target", [
    {"node": 2}, {"part": 1}, {"title": "west end"}, {}, {"select": None}, {"select": []},
    {"nodes": "12"}, {"nodes": {"1": True, "2": False}}, {"select": {"parts": "1"}},
    {"nodes": [3, 4], "node_set": 1}, {"selector": {"entity_type": "node", "predicate": {"kind": "all"}},
                                       "nodes": [3, 4]},
])
def test_spc_rejects_unrecognized_or_contradictory_targets(cube, target):
    _reject(cube, dict(op="add_boundary", units="mm-ms-kg", kind="spc", dofs="all", target=target))


@pytest.mark.parametrize("target", [
    {"segment": [1, 2, 3, 4]}, {"nodes": [1]}, {"segments": ["1234"]},
    {"segments": [{"1": 1, "2": 2, "3": 3, "4": 4}]}, {"exterior": None}, {"exterior": {"parts": "1"}},
    {"segment_set": 1, "exterior": {}},
])
def test_face_loads_reject_misspelled_or_ambiguous_selectors(cube, target):
    _reject(cube, dict(op="add_boundary", units="mm-ms-kg", kind="pressure", target=target, curve={"lcid": 1}))


@pytest.mark.parametrize("spec", [
    dict(kind="initial_velocity", target={"part": 1, "nodes": [1]}, velocity=[1, 2, 3]),
    dict(kind="initial_velocity", target={"part": 1, "part_set": 1}, velocity=[1, 2, 3]),
    dict(kind="prescribed_motion", target={"rigid_part": 1, "nodes": [2]}, dof="z", motion="velocity",
         curve={"lcid": 1}),
    dict(kind="gravity", direction="z", curve={"lcid": 1, "points": [[0, 3], [1, 2]]}),
])
def test_conflicting_special_targets_and_curve_sources(cube, spec):
    _reject(cube, dict(op="add_boundary", units="mm-ms-kg", **spec))


@pytest.mark.parametrize("kwargs", [
    {"id": 2}, {"node_ids": [2]}, {"select": None}, {"select": []}, {"ids": [1], "select": {"parts": [1]}},
    {"selector": {"entity_type": "node", "predicate": {"kind": "all"}}, "ids": [1]},
])
def test_create_set_rejects_unknown_or_conflicting_selection(cube, kwargs):
    _reject(cube, dict(op="create_set", kind="node", **kwargs))


@pytest.mark.parametrize("operation", [
    dict(op="transform_nodes", ids=[1], select={"parts": [1]}, translate=[1, 2, 3]),
    dict(op="transform_nodes", ids=[1], translate=[1, 2, 3], rotate=dict(axis=[0, 0, 1], angle_deg=30)),
    dict(op="transform_nodes", ids=[1], reflect=dict(normal=[1, 0, 0]), translate=[1, 2, 3]),
    dict(op="copy_elements", keyword="*ELEMENT_SOLID", ids=[1], offset=[1, 2, 3]),
    dict(op="merge_duplicate_nodes", node_ids=[1, 2], tolerance=1.e-6),
    dict(op="unify_shell_normals", shell_ids=[1, 2]),
    dict(op="renumber", kind="node", mapping={"1": 9}, first=4, last=5, start=20),
])
def test_ambiguous_mesh_operations_are_not_applied(cube, operation):
    _reject(cube, operation, "mesh_ops")


@pytest.mark.parametrize("target", [{"nodes": {"205": 1, "206": 2, "207": 3, "208": 4}},
                                     {"select": {"parts": {"3": 1}}}])
def test_joint_rejects_a_mapping_instead_of_ids(tmp_path, target):
    service, source, edit = setup(tmp_path, "nodes")
    _reject((service, source), {**edit, "b": target})


def test_joint_exact_string_part_ids_match_integral_selection(tmp_path):
    service, source, edit = setup(tmp_path, "nodes")
    results = [service.create_entities(str(source), [{**edit, "b": {"select": {"parts": [pid]}}}])
               for pid in (3, "3", 3.0)]
    assert all(item["status"] == "succeeded" for item in results)
    assert len({Path(item["data"]["main"]).read_bytes() for item in results}) == 1


def test_explicit_global_and_node_set_targets_are_preserved(cube):
    service, source = cube
    edits = [
        dict(op="create_set", kind="node", select={}, sid=2),
        dict(op="add_boundary", kind="spc", units="mm-ms-kg", dofs="all", target={"node_set": 1}),
        dict(op="add_boundary", kind="pressure", units="mm-ms-kg", target={"exterior": {}}, curve={"lcid": 1}),
    ]
    out = service.create_entities(str(source), edits)
    assert out["status"] == "succeeded", out.get("error")
    deck = KeywordDeck.load(out["data"]["main"])
    assert [deck.members(b) for b in deck.blocks("*SET_NODE_LIST")] == [[1, 2], list(range(1, 9))]
    assert [len(deck.layout(b).rows) for b in deck.blocks("*SET_SEGMENT")] == [1, 6]
    assert deck.references(True).dangling_count == 0
