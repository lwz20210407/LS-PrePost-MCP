"""Synthetic invariance, mask partition and negative evidence cases for the independent client."""
import math
from copy import deepcopy

import pytest

pytest.importorskip("numpy")
from examples.workflows.check_metrics import QUANTITIES, check_masks, compare, spectrum


@pytest.mark.parametrize("scale", [1., 1e-90, 1e90])
@pytest.mark.parametrize("axis", [0, 1, 2])
@pytest.mark.parametrize("sign", [-1, 1])
def test_uniaxial_sign_and_scale(axis, scale, sign):
    tensor = [0.] * 6
    tensor[axis] = sign * scale
    result = spectrum(tensor)
    assert tuple(result) == QUANTITIES
    assert result["triaxiality"] == pytest.approx(sign / 3)
    assert result["lode_parameter"] == pytest.approx(-sign)
    assert result["lode_angle_parameter"] == pytest.approx(sign)
    assert result["lode_angle_rad"] == pytest.approx(0 if sign == 1 else math.pi/3, abs=1e-7)
    assert result["von_mises"]/scale == pytest.approx(1)
    for i, expected in enumerate(sorted([sign, 0., 0.], reverse=True), 1):
        assert result[f"principal_{i}"]/scale == pytest.approx(expected, abs=1e-7)


@pytest.mark.parametrize("shift", [-30., 0., 17.])
@pytest.mark.parametrize("index", [3, 4, 5])
def test_pressure_shift_and_shear_plane(shift, index):
    tensor = [shift]*3 + [0.]*3
    tensor[index] = 2
    result = spectrum(tensor)
    assert result["lode_parameter"] == pytest.approx(0, abs=1e-13)
    assert result["lode_angle_rad"] == pytest.approx(math.pi/6)
    assert result["triaxiality"] == pytest.approx(shift / math.sqrt(12))
    assert result["principal_1"] == pytest.approx(shift + 2)
    assert result["principal_3"] == pytest.approx(shift - 2)


@pytest.mark.parametrize("pressure", [-10., 0., 12.])
def test_hydrostatic_is_not_a_zero_triaxiality(pressure):
    row = spectrum([pressure]*3+[0.]*3)
    assert row["von_mises"] == 0
    assert all(row[k] is None for k in QUANTITIES[4:])
    meta = dict(extrema=dict(count=0, min=None, max=None), finite_count=0)
    assert compare({999: math.nan}, {999: row}, meta, "triaxiality", 2)["undefined"] == 1
    with pytest.raises(ValueError):
        compare({999: 0.}, {999: row}, meta, "triaxiality", 2)


@pytest.mark.parametrize("bad", [[0]*5, [0]*7, [math.inf]*6, [1.]*5+[math.nan]])
def test_incomplete_or_nonfinite_tensor(bad):
    with pytest.raises(ValueError):
        spectrum(bad)


def test_extremum_must_belong_to_the_right_user_id_and_state():
    expected = {27: {"von_mises": 14.}, 442: {"von_mises": 2.}}
    values = {442: 2., 27: 14.}
    meta = {"finite_count": 2, "extrema": {"count": 2, "min": dict(id=442, value=2., state=8),
                                          "max": dict(id=27, value=14., state=8)}}
    assert compare(values, expected, meta, "von_mises", 8)["max_abs_error"] == 0
    for change in (dict(id=442), dict(state=9), dict(value=2.)):
        changed = deepcopy(meta)
        changed["extrema"]["max"].update(change)
        with pytest.raises(ValueError):
            compare(values, expected, changed, "von_mises", 8)
    for wrong in ({27: 14.}, {442: 14., 27: 2.}, {27: 14., 442: math.nan}):
        with pytest.raises(ValueError):
            compare(wrong, expected, meta, "von_mises", 8)


def test_deleted_values_may_be_undefined_but_ids_and_flags_must_partition():
    good = {3: (True, 2.4)}
    deleted = {79: (False, float("nan"))}
    all_elements = {3: (True, 2.4), 79: (False, float("nan"))}
    check_masks(good, deleted, all_elements)
    check_masks(good, {}, good)
    for invalid in ({}, {3: (False, 2.4)}, {79: (True, math.nan)}, {79: (False, 0.)}):
        with pytest.raises(ValueError):
            check_masks(good, invalid, all_elements)
