"""Q02 mixed-element 4.14 window readback. Text fixtures reflect the observed labels."""

from types import SimpleNamespace

import numpy as np
import pytest

from ls_prepost_mcp import fringe_window_image as window
from ls_prepost_mcp.fringe_image import compare

FIELD = "effective_plastic_strain"
TICKS = "5.208e-02 4.687e-02 4.166e-02 3.645e-02 3.125e-02 2.604e-02 2.083e-02 1.562e-02 1.042e-02 5.208e-03 0.000e+00"
HEADER = [
    "Time =5.00007",
    "Contours of Effective Plastic Strain",
    "reference shell surface",
    " min=0, at elem# 100028",
    " max=0.0520778, at elem# 100640",
]
SCL = (
    "SCLSwitchStateTo(102);\n"
    'k=SCLGetDataCenterFloatArray("effective_plastic_strain",SOLID,0,&v);\n'
    "uid=SCLGetUserId(j,SOLID);\n"
    'fprintf(fp,"state,time,entity_id,part_id,effective_plastic_strain\\n");\n'
)


@pytest.fixture
def inspect(monkeypatch):
    rgb = np.full((767, 1657, 3), 255, dtype=np.uint8)
    monkeypatch.setattr(window, "_pixels", lambda _: rgb)
    monkeypatch.setattr(window, "_key", lambda _: window._BUILTIN_CAPTIONS[FIELD])
    monkeypatch.setattr(window, "_legend", lambda _: (TICKS.split(), []))
    monkeypatch.setattr(window, "_region_pixels", lambda _: 500)
    monkeypatch.setattr(window, "decode_title", lambda *_: None)

    def read(lines=HEADER, *, shells=556, solids=784, scl=SCL, stray=False):
        labels = iter(lines)
        if stray:
            rgb[107, 41] = 0
        monkeypatch.setattr(window, "_line", lambda *_: next(labels))
        source = SimpleNamespace(title="", title2=" " * 72, n_shells=shells, n_solids=solids)
        return window.verify_titles(source, None, "4.14.0.1", FIELD, 102, "solid", scl, builtin=7)[1]

    return read


def disagreements(image):
    return compare(
        image, time=5.00006628036499, values={100028: 0.0, 100640: 0.052077796310186386}, quantity=FIELD
    )


def test_mixed_solid_surface_label_preserves_extrema_and_ids(inspect):
    result = inspect()
    assert result["reference_surface_label"] == HEADER[2]
    assert (result["min_id"], result["max_id"]) == (100028, 100640)
    assert not disagreements(result)
    plain = inspect([*HEADER[:2], *HEADER[3:]], shells=0)
    assert plain == {k: v for k, v in result.items() if k != "reference_surface_label"}


@pytest.mark.parametrize(
    "options",
    [
        {"shells": 0},
        {"solids": 0},
        {"stray": True},
        {"scl": SCL.replace("SOLID,0", "SHELL,0")},
        {"scl": SCL.replace("SOLID,0", "SOLID,2")},
    ],
)
def test_surface_annotation_needs_the_exact_supported_context(inspect, options):
    with pytest.raises(ValueError):
        inspect(**options)


@pytest.mark.parametrize(
    "index, bad",
    [
        (2, "reference shell surfaces"),
        (2, " reference shell surface"),
        (3, HEADER[2]),
        (3, HEADER[4]),
        (4, HEADER[3]),
        (4, ""),
    ],
)
def test_reference_row_never_hides_bad_or_duplicate_labels(inspect, index, bad):
    lines = HEADER.copy()
    lines[index] = bad
    with pytest.raises(ValueError):
        inspect(lines)


@pytest.mark.parametrize(
    "index, bad, reason",
    [
        (3, " min=0.1, at elem# 100028", "min"),
        (4, " max=0.0520779, at elem# 100640", "max"),
        (3, " min=0, at elem# 100640", "min_id"),
        (4, " max=0.0520778, at elem# 100028", "max_id"),
    ],
)
def test_mixed_solid_still_checks_both_values_and_element_numbers(inspect, index, bad, reason):
    lines = HEADER.copy()
    lines[index] = bad
    assert reason in disagreements(inspect(lines))
