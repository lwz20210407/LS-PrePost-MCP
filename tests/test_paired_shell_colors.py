"""RGB values and rival predictions come from native renders, never a PNG drawn by the test."""

import numpy as np
import pytest

from examples.workflows.paired_shell_colors import _uniform, measure_pair
from ls_prepost_mcp import fringe_shell as shell
from ls_prepost_mcp.fringe_image import _RGB

PALETTE = np.array(_RGB, dtype=np.uint8)


def test_retain_single_image_failure_and_compare_two_fields_independently():
    # Center of shell 200329 in the Bolt B thickness and Y-stress renders.
    control = np.array([[4, 195, 132]], dtype=np.uint8)
    target = np.array([[195, 89, 4]], dtype=np.uint8)
    for rgb in (control, target):
        with pytest.raises(shell.PatchError, match="Unrecognized or ambiguous color"):
            shell.measure(np.broadcast_to(rgb, (3, 3, 3)), np.array([[1, 1]]), PALETTE)
    a, b, stats = measure_pair(control, target, PALETTE)
    assert (a.item(), b.item()) == (6, 1)
    for key in ("control", "target"):
        assert stats[key]["max_error"] <= 3 and stats[key]["min_second"] > 20


@pytest.mark.parametrize(
    "control,target,message",
    [
        ([4, 195, 132], [195, 89, 3], "lighting"),
        ([4, 195, 132], [196, 89, 4], "lighting"),
        ([13, 195, 132], [195, 89, 13], "contrast"),
        ([0, 63, 42], [63, 28, 0], "contrast"),
        ([4, 195, 132], [195, 92, 4], "ambiguous"),
        ([4, 195, 137], [195, 89, 4], "ambiguous"),
    ],
)
def test_mismatched_or_ambiguous_site_rejects_the_whole_pair(control, target, message):
    reference = np.array([[0, 128, 28], control], dtype=np.uint8)
    stress = np.array([[128, 0, 0], target], dtype=np.uint8)
    with pytest.raises(shell.PatchError, match=message):
        measure_pair(reference, stress, PALETTE)


def test_second_band_must_be_well_separated_and_mixed_pixels_are_terminal():
    palette = PALETTE.copy()
    palette[2] = [255, 133, 0]
    control = np.array([[0, 255, 170]], dtype=np.uint8)
    stress = np.array([[255, 113, 0]], dtype=np.uint8)
    with pytest.raises(shell.PatchError, match="ambiguous"):
        measure_pair(control, stress, palette)
    block = np.broadcast_to(control, (9, 9, 3)).copy()
    block[0, 0] = [0, 255, 169]
    with pytest.raises(shell.PatchError, match="Mixed"):
        _uniform(block, np.array([[4, 4]]), 4)


def test_wrong_valid_hue_still_fails_by_user_id():
    control = np.array([[0, 255, 170], [255, 0, 0]], dtype=np.uint8)
    stress = np.array([[0, 0, 255], [0, 0, 255]], dtype=np.uint8)
    _, observed, _ = measure_pair(control, stress, PALETTE)
    with pytest.raises(shell.PatchError, match="200350") as error:
        shell.check_bands(np.array([200350, 200306]), np.array([0.04, -0.03]), observed)
    assert error.value.code == "color_mismatch"