"""4.14 title identities, without native images, binary results or font files."""
from types import SimpleNamespace

import numpy as np
import pytest

from ls_prepost_mcp import fringe_window_image as window
from ls_prepost_mcp import fringe_window_title as title

BOLT = "Bolted Connection Type b"
CELLS = (
    "eedf801125facae7 04a7a34ac8a02ec0 a95de2faad7833d3 175830315c27b812 9102c8237705fbe5 "
    "489064f187810b2b e3fecc75fdf6bef9 3f873605a80c98d4 04a7a34ac8a02ec0 a0618ab0b5261287 "
    "a0618ab0b5261287 9102c8237705fbe5 cd05f8eda50ce445 175830315c27b812 2099a03b204eedb0 "
    "04a7a34ac8a02ec0 a0618ab0b5261287 e3fecc75fdf6bef9 3d29c2ca3c6a73c9 855e8b67a21d8f01 "
    "2ae5465db4f00001 9102c8237705fbe5 e3fecc75fdf6bef9 10edc03d35eb258a"
).split() + ["e3fecc75fdf6bef9"] * 48


def decode(cells):
    block = np.full((23, 792, 3), 255, dtype=np.uint8)
    sequence = iter(cells)
    return title.decode_cells(block, lambda _: next(sequence), window._MODEL)


def header(name):
    return SimpleNamespace(title=name, title2=name.ljust(72))


def test_bolt_title_requires_every_cell_and_agreement_with_both_headers():
    assert not window._MODEL.keys() & title._EXTRA.keys()
    assert not set(window._MODEL.values()) & set(title._EXTRA.values())
    assert set((window._MODEL | title._EXTRA).values()) == title._ALPHABET
    assert decode(CELLS) == BOLT
    assert title.match_title(header(BOLT), decode(CELLS)) == dict(status="named", source=BOLT, observed=BOLT)
    for index in range(72):
        altered = CELLS.copy()
        altered[index] = "0" * 16
        with pytest.raises(ValueError, match=f"glyph at column {index + 1}$"):
            decode(altered)
        altered[index] = CELLS[0] if CELLS[index] != CELLS[0] else CELLS[1]
        with pytest.raises(ValueError, match="titles differ"):
            title.match_title(header(BOLT), decode(altered))


def test_rejects_mismatched_titles_and_missing_or_excess_ink():
    for primary, secondary, observed in (
        (BOLT, BOLT[:-1], BOLT), (BOLT, BOLT, None), ("", "", BOLT), ("", "", ""),
        ("B" * 73, "B" * 73, "B" * 73), ("模型", "模型", "模型"), ("B\0", "B\0", "B\0"),
        (BOLT, " " + BOLT, BOLT), (BOLT, BOLT, BOLT.replace(" ", "  ")),
    ):
        with pytest.raises(ValueError, match="title"):
            title.match_title(SimpleNamespace(title=primary, title2=secondary), observed)
    for wrong in (np.zeros((23, 792, 3)), np.zeros((23, 791, 3), dtype=np.uint8), None):
        with pytest.raises(ValueError, match="cells"):
            title.decode_cells(wrong, window._key, window._MODEL)
    assert title.match_title(header(""), None)["status"] == "empty_source_placeholder"
