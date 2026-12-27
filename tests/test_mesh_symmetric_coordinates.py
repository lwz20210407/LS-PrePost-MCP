"""P08: sign symmetry at the fixed-width boundary and unchanged axes."""
from pathlib import Path

import pytest

from ls_prepost_mcp.domain.model import KeywordDeck
from ls_prepost_mcp.domain.model.coordinates import coordinate_noise
from ls_prepost_mcp.domain.model.fields import format_value
from ls_prepost_mcp.domain.model.geometry import nodes
from ls_prepost_mcp.domain.model.mesh import rotate_nodes, translate_nodes


@pytest.mark.parametrize(("width", "value", "expected_exact"), [
    (16, 18.5276937916096, False),  # positive repr fills the whole field
    (16, 19.7214707678728, False),
    (16, 1.23456789012e-9, False),  # only the compact exponent fits the positive field
    (20, 1.23456789012345e-19, False),
    (16, 1.2345678901e-9, True),  # compact exact spelling still fits with the sign
    (16, 10000000000000.0, True),
    (16, 0.0, True),
])
def test_symmetric_coordinate_rounding(width: int, value: float, expected_exact: bool) -> None:
    positive, exact = format_value(value, width, "float", symmetric=True)
    negative, opposite_exact = format_value(-value, width, "float", symmetric=True)
    assert len(negative) <= width and negative == "-" + positive
    assert exact == opposite_exact == expected_exact == (float(positive) == value)
    assert float(negative) == -float(positive)
    # Non-coordinate fields still use every column.
    full, full_exact = format_value(value, width, "float")
    assert full_exact and float(full) == value


def _row(nid: int, x: float, y: float, z: float, comma: bool) -> str:
    if comma:
        return f"{nid},{x},{y},{z}\n"
    return f"{nid:8}{x:16}{y:16}{z:16}\n"


@pytest.mark.parametrize("comma", [False, True])
def test_opposing_leaf_rotations_reopen_with_exact_mirror_pairs(tmp_path: Path, comma: bool) -> None:
    pytest.importorskip("ansys.dyna.core")
    path = tmp_path / "hinges.k"
    rows = [_row(1, -14.52, -5.25, -0.083619, comma), _row(2, 14.52, -5.25, -0.083619, comma),
            _row(3, -13.14, -5.8, 2.34, comma), _row(4, 13.14, -5.8, 2.34, comma),
            _row(5, 11.0, 1.0, 2.0, comma)]
    original = ("*KEYWORD\n*NODE\n" + "".join(rows) + "*END\n").encode()
    path.write_bytes(original)
    for ids, sign in (([1, 3], -1), ([2, 4], 1)):
        deck = KeywordDeck.load(path)
        result = rotate_nodes(deck, ids, axis=(0, 1, 0), angle_deg=sign * 55, center=(sign * 26, 0, 1))
        assert result["nodes"] == 2 and 0 < result["max_rounding"] < 1e-11
        folder = tmp_path / f"step-{sign}"
        deck.save_as(folder)
        path = folder / path.name
    assert (tmp_path / "hinges.k").read_bytes() == original
    assert rows[-1].encode() in path.read_bytes()
    reopened = KeywordDeck.load(path)
    ids, xyz = nodes(reopened)
    assert ids.tolist() == [1, 2, 3, 4, 5]
    for i, expected in ((0, 18.5276937916096), (2, 19.7214707678728)):
        assert xyz[i + 1, 0] == pytest.approx(expected, abs=1e-11)
        assert xyz[i, 0] == -xyz[i + 1, 0]
        assert xyz[i, 1:].tolist() == xyz[i + 1, 1:].tolist()
    assert coordinate_noise(reopened)["nodes_affected"] == 0


@pytest.mark.parametrize("comma", [False, True])
def test_translation_preserves_full_width_unchanged_components(tmp_path: Path, comma: bool) -> None:
    pytest.importorskip("ansys.dyna.core")
    path = tmp_path / "translate.k"
    x = 18.5276937916096
    path.write_bytes(("*KEYWORD\n*NODE\n" + _row(1, x, 0.0, 0.0, comma) + "*END\n").encode())
    deck = KeywordDeck.load(path)
    result = translate_nodes(deck, [1], (0., 0., 2.))
    assert result == {"nodes": 1, "max_rounding": 0.}
    assert nodes(deck)[1].tolist() == [[x, 0., 2.]]
