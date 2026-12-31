"""Test caption rejection without redistributing images or glyph assets."""
from types import SimpleNamespace

import numpy as np
import pytest

from examples.workflows import fringe_titles as titles


def header(name):
    return SimpleNamespace(title=name, title2=name.ljust(72))


def test_model_name_must_match_exactly_and_differ_from_an_untitled_result():
    name = "Bolted Connection Type b"
    assert titles.match_title(header(name), name)["status"] == "named"
    assert titles.match_title(header(""), None)["status"] == "empty_source_placeholder"
    for wrong in (None, name.lower(), "50 percent rund", name + " b", name.replace(" ", "  ")):
        with pytest.raises(ValueError):
            titles.match_title(header(name), wrong)
    with pytest.raises(ValueError):
        titles.match_title(header(""), name)
    with pytest.raises(ValueError):
        titles.match_title(SimpleNamespace(title=name, title2="50 percent rund"), name)
    with pytest.raises(ValueError):
        titles.match_title(header(name + "?"), name)
    assert titles.match_title(header(name + "?"), name + "?")["status"] == "named"
    for suffix in ("中", "\x7f", "\t", "\0"):
        with pytest.raises(ValueError, match="Unsupported source title"):
            titles.match_title(header(name + suffix), name + suffix)


def test_only_an_exact_empty_placeholder_is_admitted():
    rgb = np.full((2550, 3300, 3), 255, dtype=np.uint8)
    with pytest.raises(ValueError, match="Missing model title"):
        titles.decode_title(rgb, "4.13.0.1")
    rgb[6:46, 40:1552] = 0
    assert titles.decode_title(rgb, "4.13.0.1") is None
    with pytest.raises(ValueError, match="profile"):
        titles.decode_title(rgb, "4.14.0.1")
    rgb[24, 100] = 1
    with pytest.raises(ValueError, match="Unknown model-title glyph"):
        titles.decode_title(rgb, "4.12.0.1")
    rgb[24, 39] = 0
    with pytest.raises(ValueError, match="background"):
        titles.decode_title(rgb, "4.13.0.1")


def test_wrong_scl_label_or_state_is_rejected_before_reading_pixels(tmp_path):
    args = header("50 percent rund"), tmp_path / "missing.png", "4.13.0.1", "stress_y", 40, "shell"
    scl = 'SCLFringeDCToModel(SHELL,0,n,v,40,"y-stress");'
    for wrong in (scl.replace("y-stress", "x-stress"), scl.replace("40", "39"),
                  scl.replace("SHELL", "SOLID"), scl + "\n" + scl):
        with pytest.raises(ValueError, match="caption"):
            titles.verify_titles(*args, wrong)


def test_known_cell_tables_are_individually_unambiguous():
    for table in titles._CELLS:
        assert len(table) == len(set(table.values())) == 95
        assert set(table.values()) == set(titles._ALPHABET)
