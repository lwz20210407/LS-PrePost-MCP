"""Fixed layout caption checks using measured intensities, without distributing fonts or images."""
from types import SimpleNamespace

import numpy as np
import pytest

from ls_prepost_mcp import fringe_image as fixed
from ls_prepost_mcp import fringe_window_image as window
from ls_prepost_mcp import fringe_window_title as title

PRINTABLE = "".join(chr(i) for i in range(32, 127))
GRAY = (0, 58, 102, 144, 182, 219, 255)
PAIRS = [("W", 6, (0, 0, 0, 0, 58, 102, 144)), ("A", 18, (0, 0, 58, 102, 144, 182, 219))]


def test_complete_alphabet_keeps_all_previous_keys_unambiguous():
    tables = (*fixed._CELLS, window._MODEL | title._EXTRA)
    assert len(tables) == 4
    for table in tables:
        assert len(table) == 95 and set(table.values()) == set(PRINTABLE)
    assert set(fixed._ALPHABET) == set(title._ALPHABET) == set(PRINTABLE)


@pytest.mark.parametrize("decoder", [fixed, title])
def test_case_and_punctuation_match_both_titles_exactly(decoder):
    for text in (PRINTABLE[:40], PRINTABLE[40:78], PRINTABLE[78:], " Y  @ / Finite-Element.Model_11", "X" * 72):
        name = SimpleNamespace(title=text, title2=text.ljust(72))
        assert decoder.match_title(name, text)["observed"] == text
        for wrong in (text[:-1], " " + text, text + "!", text.swapcase() if text.swapcase() != text else None):
            with pytest.raises(ValueError, match="differ"):
                decoder.match_title(name, wrong)
        name.title2 = text[:-1]
        with pytest.raises(ValueError, match="truncated"):
            decoder.match_title(name, text)
    for bad in ("\x00", "\n", "\f", "\t", "\x7f", "Ω", "模型", "X" * 73):
        with pytest.raises(ValueError, match="Unsupported source title"):
            decoder.match_title(SimpleNamespace(title=bad, title2=bad), bad)


@pytest.mark.parametrize(("previous", "row", "blended"), PAIRS)
def test_only_measured_edge_values_can_precede_a_full_cell_match(previous, row, blended):
    for level, observed in zip(GRAY, blended, strict=True):
        isolated = np.full((23, 11, 3), 255, dtype=np.uint8)
        isolated[row, 0] = level
        table = {window._key(isolated): "B"}
        captured = isolated.copy()
        captured[row, 0] = observed
        before = captured.copy()
        assert title._letter(captured, previous, window._key, table) == "B"
        assert np.array_equal(captured, before)
        for y, x in ((row, 0), (row, 1), (row + 1, 0), (22, 10)):
            fault = captured.copy()
            fault[y, x, 1] ^= 1
            assert title._letter(fault, previous, window._key, table) is None
        captured[row, 0] = (observed + 1) % 256
        assert title._letter(captured, previous, window._key, table) is None


def test_multiple_precursors_must_still_name_exactly_one_complete_character():
    cell = np.full((23, 11, 3), 255, dtype=np.uint8)
    cell[10:12, 0] = 0
    variant = cell.copy()
    variant[10, 0] = 58
    key = window._key
    single = {key(variant): "Q"}
    assert title._letter(cell, "@", key, single) == "Q"
    assert title._letter(cell, "@", key, single | {key(cell): "A"}) is None
    assert title._letter(cell, None, key, single) is None
    assert title._letter(cell, "A", key, single) is None


@pytest.mark.parametrize("previous", sorted(title._OVERHANG))
def test_overhang_required_even_before_padding(previous):
    blank = np.full((23, 11, 3), 255, dtype=np.uint8)
    marked = blank.copy()
    for row, ink in title._OVERHANG[previous]:
        marked[row, 0] = ink
    assert title._letter(marked, previous, window._key, window._MODEL) == " "
    assert title._letter(blank, previous, window._key, window._MODEL) is None
    assert title._letter(marked, None, window._key, window._MODEL) is None
