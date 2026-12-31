"""Window readback contracts. No native executable, model, image or font assets."""

from types import SimpleNamespace

import numpy as np
import pytest

from ls_prepost_mcp import fringe_window_image as window
from ls_prepost_mcp.fringe_image import compare

VERSION = "4.14.0.1"
SCL = 'SCLFringeDCToModel(SHELL,0,n,v,40,"Von Mises stress");'
HEADER = (
    "Time =38.0006",
    "Contours of Von Mises stress",
    " min=3.25815e-05, at elem# 5",
    " max=0.0109275, at elem# 65",
)
TICKS = (
    "1.093e-02 9.838e-03 8.749e-03 7.659e-03 6.570e-03 5.480e-03 "
    "4.391e-03 3.301e-03 2.212e-03 1.122e-03 3.258e-05"
).split()


def header(title=""):
    return SimpleNamespace(title=title, title2=title.ljust(72))


@pytest.fixture
def blank():
    return np.full((767, 1657, 3), 255, dtype=np.uint8)


def test_untitled_source_requires_an_empty_reserved_area(blank):
    assert window.decode_title(blank, VERSION) is None
    for where in ((0, 19), (22, 810), (23, 39), (14, 18), (13, 811)):
        blank[where] = 254
        with pytest.raises(ValueError, match="glyph|margin"):
            window.decode_title(blank, VERSION)
        blank[where] = 255
    for invalid in (blank[:766], blank.astype(float), blank[:, :, 0]):
        with pytest.raises(ValueError, match="profile"):
            window.decode_title(invalid, VERSION)
    with pytest.raises(ValueError, match="profile"):
        window.decode_title(blank, "4.13.0.1")


def test_missing_named_title_and_inconsistent_headers_are_rejected(blank, monkeypatch):
    monkeypatch.setattr(window, "_pixels", lambda _: blank)
    for source in (header("50 percent rund"), SimpleNamespace(title="", title2="5")):
        with pytest.raises(ValueError, match="titles"):
            window.verify_titles(source, None, VERSION, "von_mises", 40, "shell", SCL)
    with pytest.raises(ValueError, match="caption"):
        window.verify_titles(header(), None, VERSION, "von_mises", 40, "shell", SCL)


def test_reviewed_model_cell_sequence_retains_both_spaces(blank, monkeypatch):
    # Recorded cell identities, no pixel templates. A blank tail is required up to cell 72.
    hashes = (
        "1cae2abf68837f33 744620119232e9c1 e3fecc75fdf6bef9 2ae5465db4f00001 9102c8237705fbe5 "
        "e3d37206a65a9d25 cd05f8eda50ce445 9102c8237705fbe5 a0618ab0b5261287 175830315c27b812 "
        "e3fecc75fdf6bef9 e3d37206a65a9d25 73d7d7856e748ccc a0618ab0b5261287 489064f187810b2b"
    ).split()
    keys = iter(hashes + ["e3fecc75fdf6bef9"] * 57)
    monkeypatch.setattr(window, "_key", lambda _: next(keys))
    assert window.decode_title(blank, VERSION) == "50 percent rund"


def test_scope_and_scl_must_match_before_any_file_access():
    for bad in (
        SCL.replace("40", "39"),
        SCL.replace("SHELL", "SOLID"),
        SCL.replace("Von Mises stress", "x-stress"),
        SCL.replace(",0,n", ",1,n"),
        SCL + "\n" + SCL,
    ):
        with pytest.raises(ValueError, match="caption"):
            window.verify_titles(header(), None, VERSION, "von_mises", 40, "shell", bad)
    for version, qty, state, family, avg in (
        ("4.14", "von_mises", 40, "shell", 0),
        (VERSION, "unmeasured_field", 40, "shell", 0),
        (VERSION, "thickness", 40, "solid", 0),
        (VERSION, "disp_z", 40, "shell", 0),
        (VERSION, "von_mises", True, "shell", 0),
        (VERSION, "von_mises", 40, "node", 0),
        (VERSION, "von_mises", 40, "shell", False),
        (VERSION, "von_mises", 40, "shell", 1),
    ):
        with pytest.raises(ValueError, match="scope|result"):
            window.verify_titles(header(), None, version, qty, state, family, SCL, avg_opt=avg)


def test_cell_tables_reject_unknown_or_misplaced_ink(blank, monkeypatch):
    for table, n in ((window._HEAD, 53), (window._MODEL, 18), (window._SCALE, 15)):
        assert len(table) == len(set(table.values())) == n
    hashes = iter(("ffffffffffffffff", "9f30ed2a395d2f41", "4b4121e44911aa07", "ab4ebdbcd3c5c30a"))
    monkeypatch.setattr(window, "_key", lambda _: next(hashes))
    for count in (1, 1, 2):
        with pytest.raises(ValueError, match="overlap|glyph"):
            window._line(blank[:16, : 9 * count], 9, window._HEAD)


def test_header_and_ticks_must_agree_with_the_independent_reference():
    labels = window._header("von_mises", *HEADER)
    labels.update(ticks=TICKS)
    kw = dict(time=38.0006103515625, values={5: 3.2581465347902849e-05, 65: 0.010927516035735607})
    assert compare(labels, **kw) == []
    for key, bad in (
        ("time", "38.0007"),
        ("min", "3.25e-05"),
        ("max", "0.01093"),
        ("min_id", 65),
        ("max_id", 5),
    ):
        assert compare(dict(labels, **{key: bad}), **kw) == [key]
    for step in range(11):
        ticks = TICKS.copy()
        ticks[step] = "0.000e+00"
        assert compare(dict(labels, ticks=ticks), **kw) == [f"tick[{step}]"]
    with pytest.raises(ValueError, match="Missing legend ticks"):
        compare(dict(labels, ticks=TICKS[:-1]), **kw)
    for index, text in (
        (0, "Time =nan"),
        (1, "Contours of x-stress"),
        (2, " min=3.25815e-05, at node# 5"),
        (3, " max=0.0109275, at elem# 0"),
        (3, " max=0.01092751, at elem# 65"),
    ):
        bad = list(HEADER)
        bad[index] = text
        with pytest.raises(ValueError):
            window._header("von_mises", *bad)


@pytest.mark.parametrize("offset", [0, 1])
def test_discrete_bands_markers_and_reserved_sign_cells(blank, offset, monkeypatch):
    # Synthetic color rectangles and tick marks. Text parsing has its own tests.
    hi, lo = 226 + offset, 56 + offset
    palette = [
        [255, 0, 0],
        [255, 113, 0],
        [255, hi, 0],
        [170, 255, 0],
        [lo, 255, 0],
        [0, 255, lo],
        [0, 255, 170],
        [0, hi, 255],
        [0, 113, 255],
        [0, 0, 255],
    ]
    edges = [65, 94, 122, 150, 179, 207, 236, 264, 292, 321, 349]
    for start, end, color in zip(edges[:-1], edges[1:], palette, strict=True):
        blank[start:end, 1596:1614] = color
        blank[start + 2, 1596] = np.rint(np.asarray(color) * 144 / 255)
    for y in edges:
        blank[y + 2, 1586:1596] = 0
    blank[351, 1596] = 144

    def check(labels):
        it = iter(labels)
        monkeypatch.setattr(window, "_line", lambda *_: next(it))
        return window._legend(blank)

    values = [" " + label for label in TICKS]
    assert check(values) == (TICKS, palette)
    with pytest.raises(ValueError, match="Malformed"):
        check(["+1.093e-02", *values[1:]])
    assert check(["-1.093e-02", *values[1:]])[0][0] == "-1.093e-02"
    for y, x in ((52, 1464), (65, 1477), (68, 1598), (67, 1590), (349, 1573), (351, 1586), (143, 1600)):
        before = blank[y, x].copy()
        blank[y, x] = [5, 5, 5]
        with pytest.raises(ValueError, match="legend|bands"):
            check(values)
        blank[y, x] = before


def test_twelve_pixel_edge_guard_reserves_only_the_decoded_model_band(blank):
    window._check_frame(blank)
    for y, x in ((324, 11), (410, 1645), (755, 120), (11, 830), (0, 1150)):
        blank[y, x] = [10, 82, 255]
        with pytest.raises(ValueError, match="edge"):
            window._check_frame(blank)
        blank[y, x] = 255
    blank[9, 230] = 0
    window._check_frame(blank)
    with pytest.raises(ValueError, match="glyph"):
        window.decode_title(blank, VERSION)


def test_solid_label_scope_rejects_shell_import_and_keeps_element_ids():
    with pytest.raises(ValueError, match="caption"):
        window.verify_titles(header(), None, VERSION, "von_mises", 40, "solid", SCL)
    result = window._header(
        "von_mises",
        "Time =70.0279",
        "Contours of Von Mises stress",
        " min=3.60164e-05, at elem# 305",
        " max=0.0178122, at elem# 1722",
    )
    assert (result["min_id"], result["max_id"]) == (305, 1722)
    assert set(window._MODEL.values()) == set("50 percent rundProjectile Penetrating Plate")
