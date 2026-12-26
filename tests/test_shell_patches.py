"""Projection and failure controls with synthetic arrays. No native executable or image fixture."""

import json
from types import SimpleNamespace

import numpy as np
import pytest

from examples.workflows import shell_patches as patches
from examples.workflows.fringe_readback import _RGB


def cell():
    # 100 x 100 projected pixel square, black boundary, fixed shaded red interior.
    rgb = np.full((420, 500, 3), 255, dtype=np.uint8)
    rgb[200:301, 100:201] = 0
    rgb[201:300, 101:200] = [145, 0, 0]
    xy = np.array([[[100., 200.], [200., 200.], [200., 300.], [100., 300.]]])
    return rgb, xy


def test_shading_changes_intensity_and_preserves_band():
    rgb, xy = cell()
    centers, n = patches.mesh_centers(rgb, xy, 99**2)
    assert centers.tolist() == [[150, 250]] and n == 16
    palette = np.asarray(_RGB)
    bands, colors = patches.patch_bands(rgb, centers, palette)
    assert bands.tolist() == [0] and colors.tolist() == [[145, 0, 0]]
    rgb[250, 150] = [146, 0, 0]
    with pytest.raises(patches.PatchError, match="Mixed") as failure:
        patches.patch_bands(rgb, centers, palette)
    assert failure.value.code == "unreadable"
    rgb[241:260, 141:160] = [150, 0, 105]
    with pytest.raises(patches.PatchError, match="unique"):
        patches.patch_bands(rgb, centers, palette)


def test_scale_from_silhouette_is_independent_of_field_hues():
    rgb, xy = cell()
    quads = xy @ np.linalg.pinv(patches.PROJECTION)
    a, _, scale, offset = patches.register(rgb, quads)
    rgb[201:300, 101:200] = [0, 0, 190]
    b, _, blue_scale, blue_offset = patches.register(rgb, quads)
    np.testing.assert_array_equal(a, b)
    np.testing.assert_array_equal(offset, blue_offset)
    assert scale == blue_scale
    np.testing.assert_allclose(a.mean(axis=1), [[150, 250]])
    with pytest.raises(patches.PatchError, match="Aspect"):
        patches.register(rgb, quads * [2, 1, 1])


def test_occlusion_clipping_and_absent_mesh_edges_are_unreadable():
    rgb, xy = cell()
    with pytest.raises(patches.PatchError, match="Occluding"):
        patches.mesh_centers(rgb, np.concatenate([xy, xy]), 2 * 99**2)
    with pytest.raises(patches.PatchError, match="Visible area"):
        patches.mesh_centers(rgb, xy, 22)
    rgb[197:204, 97:104] = 255
    with pytest.raises(patches.PatchError, match="mesh line"):
        patches.mesh_centers(rgb, xy, 99**2)
    with pytest.raises(patches.PatchError, match="silhouette"):
        patches.register(np.full_like(rgb, 255), xy @ np.linalg.pinv(patches.PROJECTION))


def test_wrong_frame_is_not_inferred_from_matching_scalar_values(tmp_path):
    summary = tmp_path / "summary.json"
    summary.write_text(json.dumps({"state": 15}), encoding="utf-8")
    with pytest.raises(patches.PatchError) as failure:
        patches.check(tmp_path / "d3plot", summary, 16)
    assert failure.value.code == "frame_mismatch"
    with pytest.raises(patches.PatchError) as failure:
        patches.frame(16, 16, 69.97762525, 70.02789653)
    assert failure.value.code == "frame_mismatch"


def test_user_id_join_accepts_row_permutation_and_detects_interior_id_swaps():
    ids = np.array([11, 27, 91, 105])
    expected = {11: -5., 27: 1.1, 91: 3., 105: 11.}
    result = patches.align(ids, expected, dict(reversed(list(expected.items()))))
    assert result.tolist() == [-5., 1.1, 3., 11.]
    for wrong in ({11: -5., 27: 3., 91: 1.1, 105: 11.}, {11: -5., 28: 1.1, 91: 3., 105: 11.}):
        with pytest.raises(patches.PatchError) as failure:
            patches.align(ids, expected, wrong)
        assert failure.value.code == "id_mismatch"
    with pytest.raises(patches.PatchError) as failure:
        patches.align(ids, expected, expected | {27: 2.2})
    assert failure.value.code == "field_mismatch"


def test_center_colors_detect_a_spatial_swap_with_the_same_extrema_and_histogram():
    ids = np.array([11, 27, 91, 105])
    values = np.array([-10., -3., 3., 10.])
    patches.check_bands(ids, values, np.array([9, 6, 3, 0]))
    with pytest.raises(patches.PatchError, match="27, 91") as failure:
        patches.check_bands(ids, values, np.array([9, 3, 6, 0]))
    assert failure.value.code == "color_mismatch"


def test_boundary_only_still_requires_foreground_and_does_not_fallback():
    rgb, xy = cell()
    rgb[(rgb == 0).all(axis=2)] = 255
    centers, count = patches.mesh_centers(rgb, xy, 99**2, boundary_only=True)
    assert count == 16 and centers.tolist() == [[150, 250]]
    with pytest.raises(patches.PatchError, match="mesh line"):
        patches.mesh_centers(rgb, xy, 99**2)
    rgb[196:206, 96:106] = 255
    with pytest.raises(patches.PatchError, match="mesh line"):
        patches.mesh_centers(rgb, xy, 99**2, boundary_only=True)


def test_unsupported_job_or_foreign_output_rejected_before_model_read(tmp_path):
    path = tmp_path / "summary.json"
    report = dict(state=1, quantity="stress_x", reader_quantity="sxx", part_id=None, family="shell",
                  layer="mid", stored_point=1, native_selector="MID", status="succeeded",
                  averaging="none", mask="stored_alive", units="as_stored", view="front")
    path.write_text(json.dumps(report), encoding="utf8")
    with pytest.raises(patches.PatchError, match="isometric"):
        patches.check(tmp_path / "d3plot", path, 1)
    report.update(view="isometric-fit", jobs={"render": "../other", "overview": "0"*32})
    path.write_text(json.dumps(report), encoding="utf8")
    with pytest.raises(patches.PatchError, match="job ID"):
        patches.check(tmp_path / "d3plot", path, 1)



def test_time_request_and_offset_must_still_resolve_to_recorded_state():
    info = SimpleNamespace(operation="result_info", status="succeeded", error=None,
                           checks=[SimpleNamespace(name="backends_agree", status="passed")],
                           data=dict(times=[0., 1., 4.], states=3, state_index_base=1))
    report = dict(requested_time=1.25, time=1., part_id=None, time_offset=-.25)
    patches.verify_request(info, report, 2)
    for updates in (dict(requested_time=3.5), dict(time_offset=.25), dict(time=1.25)):
        with pytest.raises(patches.PatchError) as failure:
            patches.verify_request(info, {**report, **updates}, 2)
        assert failure.value.code == "frame_mismatch"


def test_reconstruct_the_camera_and_layer_from_the_receipt(tmp_path):
    report = dict(view="isometric", zoom=1.2, part_id=3000, state=2, time=1.,
                  quantity="stress_x", stored_point=1, layer="mid")
    script, program = patches.make_program(2, 1., 3000, -1., 3., "isometric", family="shell",
                                           quantity="stress_x", stored_point=1, layer="mid", zoom=1.2)
    (tmp_path / "program.cfile").write_text(program, encoding="utf8")
    (tmp_path / "field.scl").write_text(script, encoding="utf8")
    patches.verify_program(tmp_path, report, [-1., 3.])
    for updates in (dict(zoom=1.1), dict(layer="outer"), dict(part_id=3001)):
        with pytest.raises(patches.PatchError) as failure:
            patches.verify_program(tmp_path, {**report, **updates}, [-1., 3.])
        assert failure.value.code == "artifact_mismatch"
