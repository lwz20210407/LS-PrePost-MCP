"""P08 and P09 must agree on proximity without numeric coercion or partial edits."""

import math
from pathlib import Path

import numpy as np
import pytest

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.domain.model import KeywordDeck, quality, renumber
from ls_prepost_mcp.domain.model.geometry import nodes
from ls_prepost_mcp.service import Service

BODY = b"*KEYWORD\n*NODE\n11,0,0,0\n12,0.5,0,0\n13,4,0,0\n14,4,0,0\n*END\n"


@pytest.mark.parametrize("bad", [True, False, 0, -1, "inf", "-inf", "nan", "1", None, 10**360])
def test_merge_rejects_invalid_tolerance_before_modifying_any_node(tmp_path, bad):
    pytest.importorskip("ansys.dyna.core")
    path = tmp_path / "source.k"
    path.write_bytes(BODY)
    service = Service(Settings(tmp_path))
    result = service.mesh_ops(str(path), [{"op": "merge_duplicate_nodes", "tolerance": bad}])
    assert result["status"] == "failed" and not result["artifacts"]
    assert "positive finite" in result["error"]["message"]
    assert path.read_bytes() == BODY and list(tmp_path.rglob("*.k")) == [path]


@pytest.mark.parametrize("bad", [True, 0., -1., math.inf, -math.inf, math.nan, "1e-9", None])
def test_direct_merge_rejects_invalid_tolerance_even_with_empty_scope(tmp_path, bad):
    pytest.importorskip("ansys.dyna.core")
    path = tmp_path / "source.k"
    path.write_bytes(BODY)
    deck = KeywordDeck.load(path)
    with pytest.raises(ValueError, match="positive finite"):
        renumber.merge_duplicate_nodes(deck, bad, [])
    assert nodes(deck)[0].tolist() == [11, 12, 13, 14] and path.read_bytes() == BODY


@pytest.mark.parametrize("tolerance,expected", [(1e-9, [11, 12, 13]), (1, [11, 13])])
def test_real_tolerances_are_accepted_and_the_original_stays_unchanged(tmp_path, tolerance, expected):
    pytest.importorskip("ansys.dyna.core")
    path = tmp_path / "source.k"
    path.write_bytes(BODY)
    result = Service(Settings(tmp_path)).mesh_ops(str(path), [{"op": "merge_duplicate_nodes", "tolerance": tolerance}])
    assert result["status"] == "succeeded" and path.read_bytes() == BODY
    assert nodes(KeywordDeck.load(Path(result["data"]["main"])))[0].tolist() == expected


@pytest.mark.parametrize("distance,tolerance,count", [
    (5e199, 1e200, 1), (1.5e-200, 1e-200, 0), (5e-200, 1e-200, 0), (3e-201, 1e-200, 1), (.5, .5, 1),
])
def test_extreme_scales_do_not_invert_distance_comparisons(distance, tolerance, count):
    xyz = np.array([[0., 0., 0.], [distance, 0., 0.]])
    with np.errstate(all="raise"):
        pairs = quality.coincident_nodes(np.array([1, 2]), xyz, tolerance)
    assert pairs == ([(1, 2, distance)] if count else [])


def test_coordinates_out_of_grid_and_dense_neighbors_are_never_silently_merged(monkeypatch):
    ids = np.arange(1, 5)
    xyz = np.zeros((4, 3))
    xyz[-1, 2] = np.finfo(float).max
    with pytest.raises(ValueError, match="grid range"):
        quality.coincident_nodes(ids, xyz, 1e-12)
    xyz[2:, 2] = 1.
    # Each of two adjacent cells has two nodes. Eight self-cell candidates fit,
    # but including four cross-cell candidates would exceed this budget.
    monkeypatch.setattr(quality, "PROXIMITY_PAIR_BUDGET", 10)
    with pytest.raises(ValueError, match="candidate budget"):
        quality.coincident_nodes(ids, xyz, 1.)
    report = quality._check_coincident_nodes(ids, xyz, 1., False)
    assert report["mode"] == "unchecked" and report["count"] is None
    assert "candidate budget" in report["reason"]
