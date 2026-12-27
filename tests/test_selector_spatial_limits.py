"""Reference and binary selectors must agree on scaled geometric predicates."""

import numpy as np
import pytest

from ls_prepost_mcp.domain.model import FieldError, KeywordDeck
from ls_prepost_mcp.domain.model.selectors import resolve, selector
from ls_prepost_mcp.result_entities import select_result


@pytest.fixture
def geometry(tmp_path):
    nodes = np.array([2, 4, 6, 8], dtype=np.int64)
    points = np.array([[-3., 0., 1.], [0., 0., 0.], [3., 4., 0.], [3., 4., 1.]])
    source = tmp_path / "strip.k"
    lines = ["*KEYWORD", "*NODE"]
    for uid, point in zip(nodes, points, strict=True):
        lines.append(f"{uid:8d}" + "".join(f"{v:16.8f}" for v in point))
    source.write_text("\n".join([*lines, "*END", ""]), encoding="ascii")
    return KeywordDeck.load(source), nodes, points


def check(geometry, predicate, expected):
    deck, ids, points = geometry
    request = selector(dict(entity_type="node", predicate=predicate))
    with np.errstate(all="raise"):
        assert select_result(request, ids, points, {}, None).tolist() == expected
        assert resolve(deck, request).tolist() == expected


@pytest.mark.parametrize("scale", [1., 1e-200, 1e200])
@pytest.mark.parametrize("side,expected", [("positive", [6, 8]), ("on", [4]), ("negative", [2])])
def test_plane_normal_magnitude_does_not_change_selection(geometry, scale, side, expected):
    check(geometry, dict(kind="plane", origin=[0., 0., 0.], normal=[scale, 0., 0.],
                        side=side, tolerance=1.), expected)


@pytest.mark.parametrize("center,radius,expected", [
    ([0., 0., 0.], 5., [2, 4, 6]),
    ([1e200, 0., 0.], 1.1e200, [2, 4, 6, 8]),
    ([1e-200, 0., 0.], 0.5e-200, []),
])
def test_closed_sphere_avoids_squaring_overflow_and_underflow(geometry, center, radius, expected):
    check(geometry, dict(kind="sphere", center=center, radius=radius), expected)


def test_nonfinite_plane_distance_does_not_turn_into_an_empty_pick(geometry):
    deck, _, _ = geometry
    request = dict(entity_type="node", predicate=dict(kind="plane", origin=[1.6e308, 1.6e308, 0.],
                                                      normal=[1., 1., 0.], tolerance=0.))
    with pytest.raises(FieldError, match="signed distance"):
        resolve(deck, request)
