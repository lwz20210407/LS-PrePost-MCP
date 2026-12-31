"""Synthetic orthographic desktop captures. No LS-PrePost process or recorded images."""

import numpy as np
import pytest
from PIL import Image

from ls_prepost_mcp import fringe_shell, fringe_window_shell
from ls_prepost_mcp.fringe_image import _RGB

PAL = np.asarray(_RGB, dtype=np.uint8)
TICKS = [65, 94, 122, 150, 179, 207, 236, 264, 292, 321]
VERSION = "4.14.0.1"


def sheet(mode="none"):
    """Nine 40px squares. Render using one diagonal and independent nodal averages."""
    raw = np.array([[9.0, 2.0, 6.0], [1.0, 0.0, 4.0], [0.5, 8.5, 3.0]])
    ids = np.array([143, 4, 101, 90, 123, 33, 201, 77, 8])
    field = dict(zip(ids, raw.ravel(), strict=True))
    image = np.full((767, 1657, 3), 255, dtype=np.uint8)
    image[TICKS, 1600] = PAL
    nodes = np.empty((4, 4))
    for row, col in np.ndindex(nodes.shape):
        around = raw[max(0, row - 1) : row + 1, max(0, col - 1) : col + 1]
        nodes[row, col] = around.mean() if mode == "nodal" else (around.min() + around.max()) / 2
    quads = []
    conn = []
    for row, col in np.ndindex(raw.shape):
        x, y = 700 + col * 40, 300 + row * 40
        quads.append([[x, y], [x + 40, y], [x + 40, y + 40], [x, y + 40]])
        start = 4 * row + col + 1
        conn.append([start, start + 1, start + 5, start + 4])
        face = image[y : y + 41, x : x + 41]
        face[:] = 0
        v, u = np.mgrid[1:40, 1:40] / 40
        if mode == "none":
            values = raw[row, col]
        else:
            # Linear interpolation in the two triangles about top-left to bottom-right.
            values = (1 - np.maximum(u, v)) * nodes[row, col] + np.minimum(u, v) * nodes[row + 1, col + 1]
            values += (
                np.maximum(u - v, 0) * nodes[row, col + 1] + np.maximum(v - u, 0) * nodes[row + 1, col]
            )
        band = np.floor((raw.max() - values) * 10 / np.ptp(raw)).clip(0, 9).astype(int)
        face[1:-1, 1:-1] = PAL[band]
    mesh = ids, np.asarray(quads) @ np.linalg.pinv(fringe_shell.PROJECTION), np.asarray(conn)
    return image, mesh, field


def inspect(path, image, mesh, field, mode="none", *, version=VERSION, native=None):
    Image.fromarray(image).save(path)
    return fringe_window_shell.inspect_display(
        path, dict(palette=PAL.tolist()), version, mode, mesh, field, field if native is None else native
    )


@pytest.mark.parametrize("mode", ["none", "minmax", "nodal"])
def test_native_bands_and_projected_averaging(tmp_path, mode):
    result = inspect(tmp_path / "sheet.png", *sheet(mode), mode)
    assert result["status"] == "succeeded" and result["observed"] == mode
    assert result["colored_pixels"] == 9 * 39**2 and result["elements"] == 9
    if mode != "none":
        assert result["distinct"] > 0 and result["mismatches"][mode] == 0
        assert result["incompatible_pixels"][mode] == 0


def test_a_nodal_request_must_not_accept_unaveraged_or_minmax_pixels(tmp_path):
    for mode in ("none", "minmax"):
        result = inspect(tmp_path / "sheet.png", *sheet(mode), "nodal")
        assert result["status"] == "rejected" and result["observed"] == mode
        assert result["mismatches"]["nodal"] > 0


@pytest.mark.parametrize(
    "error", ["wrong_color", "hole", "occlusion", "wrong_ids", "bars", "line", "aspect", "foreign"]
)
def test_geometry_and_identity_tampering(tmp_path, error):
    rgb, mesh, field = sheet()
    ids, quads, _ = mesh
    native = field.copy()
    if error == "wrong_color":
        rgb[301, 701] = PAL[9]
    elif error == "hole":
        rgb[317, 717] = 255
    elif error == "occlusion":
        quads[0] = quads[1]
    elif error == "wrong_ids":
        native[111111] = native.pop(ids[4])
    elif error == "bars":
        rgb[TICKS[2], 1600] = PAL[1]
    elif error == "line":
        rgb[304:320, 740] = PAL[0]
    elif error == "aspect":
        quads[:, :, 2] *= 1.3
    elif error == "foreign":
        rgb[599, 1100] = PAL[2]
    with pytest.raises(fringe_shell.PatchError):
        inspect(tmp_path / "bad.png", rgb, mesh, field, native=native)


def test_tampering_near_edge_outside_averaging_samples(tmp_path):
    rgb, mesh, field = sheet("nodal")
    rgb[301, 701] = PAL[9]
    with pytest.raises(fringe_shell.PatchError, match="interval"):
        inspect(tmp_path / "corrupt.png", rgb, mesh, field, "nodal")


def test_foreign_capture_profile(tmp_path):
    rgb, mesh, field = sheet()
    with pytest.raises(fringe_shell.PatchError, match="profile"):
        inspect(tmp_path / "old.png", rgb, mesh, field, version="4.13.0.1")
    with pytest.raises(fringe_shell.PatchError, match="PNG"):
        inspect(tmp_path / "crop.png", rgb[:-1], mesh, field)


def test_ambiguous_constant_plate_is_rejected(tmp_path):
    rgb, mesh, field = sheet()
    with pytest.raises(fringe_shell.PatchError, match="scalar range"):
        inspect(tmp_path / "constant.png", rgb, mesh, dict.fromkeys(field, 4.0), "minmax")


def test_mismatched_user_values_even_when_the_multiset_matches(tmp_path):
    rgb, mesh, field = sheet()
    swapped = field.copy()
    swapped[143], swapped[4] = swapped[4], swapped[143]
    with pytest.raises(fringe_shell.PatchError, match="user ID") as failure:
        inspect(tmp_path / "wrong-id.png", rgb, mesh, field, "none", native=swapped)
    assert failure.value.code == "id_mismatch"


def interval_proof(
    *, contradictions=(0, 9, 6), samples=(0, 1), bad=None, coherent=(0, 9, 6), override=False
):
    expected = np.array([[0, 1, 1], [1, 0, 0]])
    if override:
        expected[0, 0] = 1
    return fringe_window_shell._interval_proof(
        expected,
        np.asarray(samples),
        "nodal",
        np.array(contradictions),
        np.asarray(bad if bad is not None else [[0, 4, 2], [0, 2, 2], [0, 2, 1]]),
        np.array(coherent),
        "a" * 64,
    )


def test_interval_proof_reports_a_conflicting_requested_mode():
    result = interval_proof()
    assert result["status"] == "rejected" and result["observed"] == "none"
    assert result["multi_pixel_elements"] == {"none": 0, "nodal": 3, "minmax": 2}


@pytest.mark.parametrize(
    "kwargs",
    [
        dict(samples=()),
        dict(samples=(0, 0)),
        dict(contradictions=(0, 0, 2)),
        dict(contradictions=(1, 2, 3)),
        dict(bad=[[0, 5, 4], [0, 2, 1], [0, 2, 1]]),
        dict(bad=[[0, 9, 6]]),
        dict(override=True),
        dict(coherent=(1, 9, 6)),
    ],
)
def test_interval_proof_refuses_missing_tied_or_inconsistent_witnesses(kwargs):
    with pytest.raises(fringe_shell.PatchError):
        interval_proof(**kwargs)


@pytest.mark.parametrize("mode", ["nodal", "minmax"])
def test_non_discriminating_patches_need_two_independent_rival_exclusions(mode):
    expected = np.array([[0, 0, 0], [0, 1, 1], [2, 2, 2]])
    interior = np.array([[7, 4, 4], [3, 2, 5], [4, 3, 3]])
    interior[:, fringe_shell.MODES.index(mode)] = 0
    counts = interior.sum(axis=0)
    proof = fringe_window_shell._interval_proof(
        expected, np.array([0, 1, 2]), mode, counts, interior, counts, "f" * 64
    )
    assert proof["status"] == "succeeded" and proof["observed"] == mode
    assert proof["mismatches"] == {"none": 1, "nodal": 0, "minmax": 0}
    assert proof["distinct"] == 0 and proof["multi_pixel_elements"][mode] == 0


def test_mesh_registration_uses_one_common_scale_and_translation():
    rgb, mesh, _ = sheet()
    xy, line, fill = fringe_window_shell._project(rgb, mesh[1])
    assert np.array_equal(xy, fringe_window_shell._register_edges(xy, line))
    # A rounded outer silhouette can displace opposite sides unequally.
    center = xy.mean(axis=(0, 1))
    estimate = center + 0.997 * (xy - center) + [0.03, -0.51]
    with pytest.raises(fringe_shell.PatchError, match="Shifted shell patch"):
        fringe_window_shell._interiors(estimate, line, fill)
    aligned = fringe_window_shell._register_edges(estimate, line)
    np.testing.assert_allclose(aligned, xy, rtol=0, atol=1e-10)
    cells = fringe_window_shell._interiors(aligned, line, fill)
    assert sum(len(pixels) for pixels, _ in cells) == int(fill.sum())
    fill[217, 557] = False
    with pytest.raises(fringe_shell.PatchError, match="Hole"):
        fringe_window_shell._interiors(aligned, line, fill)


@pytest.mark.parametrize("kind", ["large", "damaged", "local", "anisotropic"])
def test_registration_rejects_missing_geometry_and_wrong_strokes(kind):
    rgb, mesh, _ = sheet()
    xy, line, _ = fringe_window_shell._project(rgb, mesh[1])
    estimate = xy + [0.02, -0.6]
    if kind == "large":
        estimate = xy - [1.1, 0.1]
    elif kind == "damaged":
        line[220, 581] = True
    elif kind == "local":
        estimate[2, :, 0] += 1.25
    else:
        estimate = (xy - xy.mean(axis=(0, 1))) * [1.018, 0.982] + xy.mean(axis=(0, 1))
    with pytest.raises(fringe_shell.PatchError, match="registration|strokes"):
        fringe_window_shell._register_edges(estimate, line)
