"""Renderer-independent checks. The positive values match the public Bolt_B_Explicit final state."""

import json
import sys

import numpy as np
import pytest

from examples.workflows import fringe_readback as fringe

TIME = 5.00006628036499
VALUES = {100028: 0.009083875104884568, 100248: 0.19085297961436082}
DISPLAY = {
    "quantity": "von_mises", "time": "5.00007", "time_digits": 6,
    "min": "0.00908388", "min_id": 100028, "max": "0.190853", "max_id": 100248,
    "ticks": [
        "1.909e-01", "1.727e-01", "1.545e-01", "1.363e-01", "1.181e-01",
        "9.997e-02", "8.179e-02", "6.361e-02", "4.544e-02", "2.726e-02", "9.084e-03",
    ],
}


def test_two_time_precisions_and_tied_ids():
    for digits, label in ((5, "5.0001"), (6, "5.00007")):
        data = dict(DISPLAY, time_digits=digits, time=label)
        assert fringe.compare(data, time=TIME, values=VALUES) == []
    tied = {**VALUES, 11: VALUES[100028]}
    assert fringe.compare(dict(DISPLAY, min_id=11), time=TIME, values=tied) == []


def test_foreign_element_and_wrong_time_cannot_hide_behind_matching_ticks():
    data = dict(DISPLAY, min_id=200000, min="0")
    assert fringe.compare(data, time=TIME, values=VALUES) == ["min", "min_id"]
    assert fringe.compare(DISPLAY, time=TIME + 0.00001, values=VALUES) == ["time"]
    assert fringe.compare(dict(DISPLAY, max_id=100028), time=TIME, values=VALUES) == ["max_id"]


def test_rounded_ticks_must_include_interior_values():
    ticks = list(DISPLAY["ticks"])
    ticks[5] = "9.998e-02"
    assert fringe.compare(dict(DISPLAY, ticks=ticks), time=TIME, values=VALUES) == ["tick[5]"]
    with pytest.raises(ValueError, match="Missing"):
        fringe.compare(dict(DISPLAY, ticks=ticks[:-1]), time=TIME, values=VALUES)


@pytest.mark.parametrize("values", [{}, {1: 0}, {1: float("nan")}, {True: 1}, {1: -1, 2: 2}])
def test_invalid_or_flat_reference(values):
    with pytest.raises(ValueError):
        fringe.compare(DISPLAY, time=TIME, values=values)


def test_reject_unknown_ink_and_invalid_file(tmp_path):
    with pytest.raises(ValueError, match="Unrecognized glyph"):
        fringe._read(np.ones((4, 4), dtype=bool), fringe._HEAD)
    with pytest.raises(ValueError, match="overlap"):
        fringe._read(np.ones((5, 65), dtype=bool), fringe._SCALE)
    path = tmp_path / "broken.png"
    path.write_bytes(b"invalid")
    with pytest.raises(ValueError, match="Unreadable"):
        fringe.read_fringe(path)


def test_cli_reference_exit_codes(tmp_path, monkeypatch, capsys):
    reference = tmp_path / "ref.json"
    reference.write_text(json.dumps({"time": TIME, "values": VALUES}), encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["read", "x.png", "--reference", str(reference)])
    for element, status in ((100028, 0), (200000, 1)):
        monkeypatch.setattr(fringe, "read_fringe", lambda path: dict(DISPLAY, min_id=element))
        assert fringe.main() == status
        assert bool(json.loads(capsys.readouterr().out)["mismatches"]) == bool(status)


def test_positive_exponents_and_large_user_values():
    values = {9: 6233.461119935491, 391: 73876.91088113612}
    ticks = [
        "7.388e+04", "6.711e+04", "6.035e+04", "5.358e+04", "4.682e+04",
        "4.006e+04", "3.329e+04", "2.653e+04", "1.976e+04", "1.300e+04", "6.233e+03",
    ]
    data = dict(DISPLAY, time="0.00100016", min="6233.46", min_id=9, max="73876.9", max_id=391, ticks=ticks)
    assert fringe.compare(data, time=0.0010001613991335034, values=values) == []


@pytest.mark.parametrize("color", [(255, 255, 255), (0, 0, 0), (100, 140, 221), (45, 45, 45)])
def test_blank_region_and_tiny_accent_are_rejected(color):
    patch = np.full((20, 20, 3), color, dtype=np.uint8)
    patch[0, 0] = 0, 0, 150
    with pytest.raises(ValueError, match="colored pixels"):
        fringe._region_pixels(patch)
    patch[1, 0] = 180, 0, 0
    assert fringe._region_pixels(patch) == 2


def test_small_minus_sign_and_scientific_minimum():
    assert fringe._read(np.ones((1, 14), dtype=bool), fringe._HEAD) == "-"
    data = dict(
        DISPLAY, time="70.0279", min="3.60164e-05", min_id=305, max="0.0178122", max_id=1722,
        ticks=[
            "1.781e-02", "1.603e-02", "1.426e-02", "1.248e-02", "1.070e-02",
            "8.924e-03", "7.146e-03", "5.369e-03", "3.591e-03", "1.814e-03", "3.602e-05",
        ],
    )
    values = {305: 3.601636143939994e-5, 1722: 0.01781219129349309}
    assert fringe.compare(data, time=70.02789652944806, values=values) == []
