"""Raw, nodal and MinMax comparisons need independently distinguishable colors."""
import numpy as np
import pytest

from examples.workflows import fringe_averaging as avg
from examples.workflows.fringe_readback import _RGB


def test_uqpy_node_59_uses_neighbor_extrema_only_in_minmax():
    # State 40, mid-layer y stress on shells 63, 65, 66, 68.
    raw = np.array([-.00009829160990193486, -.0002105645544361323, -.0004391689726617187,
                    -.001102943322621286])
    conn = np.arange(1, 17).reshape(4, 4)
    conn[:, 0] = 59
    values = avg.vertex_values(conn, raw)
    np.testing.assert_array_equal(values[:, 0, 0], raw)
    np.testing.assert_allclose(values[:, 0, 1], -.00046274211490526795, rtol=1e-14)
    np.testing.assert_allclose(values[:, 0, 2], -.0006006174662616104, rtol=1e-14)
    np.testing.assert_array_equal(values[:, 1, 2], raw)
    conn[1, 2] = 59
    with pytest.raises(ValueError, match="distinct"):
        avg.vertex_values(conn, raw)


@pytest.mark.parametrize("mode", avg.MODES)
def test_mode_setting_is_after_scalar_import_with_fixed_raw_limits(mode):
    scl, program = avg.averaging_program(40, 38., [-1., .1], "stress_y", "mid", 1, mode)
    assert 'SCLFringeDCToModel(SHELL,0,n,v,40,"y-stress");' in scl
    assert program.count("range avgfrng ") == 1
    token = "node" if mode == "nodal" else mode
    assert program.index("runscript") < program.index("range avgfrng " + token + "\n") < program.index("range userdef")


def test_selection_depends_only_on_geometry_and_predicted_bands():
    quad = np.array([[0., 0.], [120., 0.], [120., 120.], [0., 120.]])
    xy = np.stack([quad, quad + [120., 0.]])
    values = np.repeat(np.array([[[0., .33, .75]], [[1., .65, .55]]]), 4, axis=1)
    sites, predictions = avg.candidate_pixels(xy, values)
    assert len(sites) > 4 and len(sites) == len(np.unique(sites, axis=0))
    assert set(map(tuple, predictions)) == {(9, 6, 2), (0, 3, 4)}
    result = avg.classify(predictions, predictions[:, 2], "minmax")
    assert result["status"] == "succeeded" and result["distinct"] == len(sites)
    wrong = avg.classify(predictions, predictions[:, 0], "nodal")
    assert (wrong["status"], wrong["observed"]) == ("rejected", "none")
    bad = predictions[:, 2].copy()
    bad[0] = 1
    with pytest.raises(ValueError, match="No unique"):
        avg.classify(predictions, bad, "minmax")


def test_equal_neighbor_predictions_are_not_averaging_evidence():
    # With two incident elements, Nodal and MinMax cannot be distinguished.
    expected = np.array([[1, 4, 4], [7, 4, 4]])
    with pytest.raises(ValueError, match="distinguish"):
        avg.classify(expected, np.array([4, 4]), "minmax")


def test_observations_require_every_pixel_in_an_interior_patch_to_agree():
    rgb = np.full((40, 40, 3), 255, dtype=np.uint8)
    palette = np.asarray(_RGB)
    points = np.array([[10, 20], [30, 15]])
    rgb[19:22, 9:12] = [100, 0, 0]
    rgb[14:17, 29:32] = [0, 0, 120]
    assert avg.measure(rgb, points, palette).tolist() == [0, 9]
    rgb[19, 9] = [100, 1, 0]
    with pytest.raises(ValueError, match="Mixed"):
        avg.measure(rgb, points, palette)
    rgb[19:22, 9:12] = [100, 0, 100]
    with pytest.raises(ValueError, match="Unrecognized"):
        avg.measure(rgb, points, palette)


def test_native_average_and_later_display_command_are_independent():
    args = 40, 38., [-1., .1], "stress_y", "mid", 1
    scl, commands = avg.averaging_program(*args, "default", avg_opt=1)
    assert 'SCLFringeDCToModel(SHELL,1,n,v,40,"y-stress");' in scl
    assert scl.index("fclose(fp);") < scl.index("SCLFringeDCToModel(")
    assert "range avgfrng" not in commands
    current, program = avg.averaging_program(*args, "nodal", avg_opt=1)
    previous, control = avg.averaging_program(*args, "nodal", avg_opt=1, legacy_spelling=True)
    assert current == previous == scl
    assert "range avgfrng node\n" in program and "range avgfrng nodal\n" in control
    with pytest.raises(ValueError):
        avg.averaging_program(*args, "none", legacy_spelling=True)
    with pytest.raises(ValueError):
        avg.averaging_program(*args, "nodal", avg_opt=True)
