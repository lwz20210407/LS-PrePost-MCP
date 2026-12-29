"""Unsupported contact controls must never be silently dropped from plain transforms."""
from pathlib import Path

import numpy as np
import pytest

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.domain.model import KeywordDeck, geometry
from ls_prepost_mcp.service import Service
from tests.test_load_identity_inputs import source_model

pytest.importorskip("ansys.dyna.core")


@pytest.fixture
def sample(tmp_path):
    source = source_model(tmp_path / "source")
    return Service(Settings(tmp_path / "work", allowed_roots=(source.parent,))), source


def _reject(sample, edit, method="mesh_ops"):
    service, path = sample
    original = path.read_bytes()
    result = getattr(service, method)(str(path), [edit])
    assert result["status"] == "failed"
    assert result["error"] and result["data"]["failed_edit"] == 0
    assert "main" not in result["data"] and not result["artifacts"]
    assert path.read_bytes() == original


@pytest.mark.parametrize("extra", [
    {"translate": [0, 0, 0.6], "tolerance": 1e-8},
    {"translate": [0, 0, 0.6], "native_contact": True},
    {"translate": [0, 0, 0.6], "native_contact": False, "tolerance": 1e-8},
    {"rotate": {"axis": [0, 0, 1], "angle_deg": 45, "centre": [2, 3, 4]}},
    {"reflect": {"normal": [0, 0, 1], "origin": [1, 0, 0]}},
    {"reflect": {"normal": [0, 0, 1], "fix_orientation": "false"}},
])
def test_transform_never_implies_a_contact_check(sample, extra):
    _reject(sample, {"op": "transform_nodes", "selector": {
        "entity_type": "node", "predicate": {"kind": "parts", "ids": [1]}}, **extra})


PLANE = {"point": [0, 0, 0], "normal": [0, 0, 1]}


@pytest.mark.parametrize("op", ["copy_elements", "array_elements"])
def test_nested_transform_has_no_silent_copy_options(sample, op):
    edit = {"op": op, "keyword": "*ELEMENT_SOLID", "ids": [1],
            "reflect": {"normal": [1, 0, 0], "fix_orientation": False}}
    if op == "array_elements":
        edit["count"] = 2
    _reject(sample, edit)


@pytest.mark.parametrize("plane", [
    {**PLANE, "tolernce": 0.123}, {**PLANE, "tolerance": True}, {**PLANE, "tolerance": -1},
    {**PLANE, "tolerance": float("inf")}, {**PLANE, "normal": [0, 0, True]},
    {**PLANE, "point": [0]}, {**PLANE, "point": [0, float("nan"), 1]}, None,
    {**PLANE, "normal": [0, 0, 0]}, {"normal": [1, 0, 0]}, {"point": [1, 0, 0]},
])
def test_bad_plane_is_not_a_default_selection(sample, plane):
    target = {"select": {"plane": plane}}
    _reject(sample, {"op": "transform_nodes", **target, "translate": [1, 0, 0]})
    _reject(sample, {"op": "create_set", "kind": "node", **target}, "create_entities")


@pytest.mark.parametrize("normal", [[0, 0, 1e-250], [0, 0, 1e250], np.array([0., 0., 2.])])
def test_plane_boundary_and_direction_are_scale_independent(sample, normal):
    _, path = sample
    original = np.copy(normal)
    deck = KeywordDeck.load(path)
    ids = geometry.select_nodes(deck, plane={**PLANE, "normal": normal, "tolerance": 0})
    assert ids.tolist() == [1, 2, 3, 4]
    np.testing.assert_array_equal(normal, original)


@pytest.mark.parametrize("transform", [
    {"translate": [1, 0, 0]},
    {"rotate": {"axis": [0, 0, 1], "angle_deg": 90, "center": [1, 1, 1]}},
    {"reflect": {"normal": [1, 0, 0], "point": [2, 0, 0], "fix_orientation": False}},
    {"matrix": np.eye(3).tolist(), "offset": [1, 0, 0]},
])
def test_explicit_plain_transform_and_plane_still_work(sample, transform):
    service, path = sample
    before = path.read_bytes()
    result = service.mesh_ops(str(path), [{"op": "transform_nodes", "select": {"plane": PLANE}, **transform}])
    assert result["status"] == "succeeded", result["error"]
    ids, current = geometry.nodes(KeywordDeck.load(Path(result["data"]["main"])))
    original_ids, original = geometry.nodes(KeywordDeck.load(path))
    np.testing.assert_array_equal(ids, original_ids)
    np.testing.assert_array_equal(current[4:], original[4:])
    assert np.any(current[:4] != original[:4])
    assert path.read_bytes() == before
