"""Q02 inspection of raw nodal extrema and display-only outward ranges."""

import math
from copy import deepcopy
from fractions import Fraction

import numpy as np
import pytest

from ls_prepost_mcp.fringe_node_precision import (
    NodalImageMismatch,
    check_image,
    extrema_ids,
    legend_range,
)

LOW = -15.000000953674316
EXPANDED = -15.000004768371582


def deciles(low):
    values = [low]
    for _ in range(10):
        values.append(values[-1] - low / 10)
    return values


def exact(values):
    start = Fraction(values[0])
    return all(Fraction(v) == start * (10 - i) / 10 for i, v in enumerate(values))


def picture(quantity, live, min_id, max_id):
    lo, hi = min(live.values()), max(live.values())
    return dict(
        quantity=quantity,
        time="0.1",
        time_digits=6,
        min=f"{lo:.5e}",
        max=f"{hi:.5e}",
        min_id=min_id,
        max_id=max_id,
        ticks=[f"{((10 - i) * hi + i * lo) / 10:.3e}" for i in range(11)],
    )


def test_physical_lower_bound_is_preserved_with_the_first_float32_exact_tenths():
    assert deciles(LOW)[-1] == -2.220446049250313e-15
    step = math.ulp(LOW)
    divide_only = LOW - 3 * step
    assert Fraction(divide_only / 10) == Fraction(divide_only) / 10
    assert deciles(divide_only)[-1] != 0
    exact64 = LOW - 8 * step
    assert exact(deciles(exact64)) and float(np.float32(exact64)) == LOW
    plan = legend_range("disp_z", LOW, 0.0)
    assert plan["data_min"] == LOW and plan["display_min"] == EXPANDED
    assert plan["display_max"] == plan["data_max"] == 0
    assert plan["outward_steps"] == 4 and plan["divisions"] == 10
    candidate = np.float32(LOW)
    for i in range(1, 5):
        candidate = np.nextafter(candidate, np.float32(-np.inf))
        assert exact(deciles(float(candidate))) == (i == 4)
    assert float(candidate) == EXPANDED and deciles(EXPANDED)[-1] == 0


@pytest.mark.parametrize(
    "quantity,low,high",
    [
        ("velo_z", LOW, 0.0),
        ("disp_magnitude", 0.0, -LOW),
        ("disp_z", LOW, 1e-13),
        ("disp_z", LOW, -1e-13),
        ("disp_z", -15.0, 0.0),
        ("disp_y", -15.0000001, 0.0),  # projected grid already reaches zero
        ("disp_y", -64.0937499, 0.0),  # projection changes a four-digit label
        ("disp_y", -4.0259591937065125, 1e-30),
        ("velo_y", -4.0259591937065125, 0.0),
        ("disp_z", -1e-45, 0.0),
        # Changed bounds would round a halfway decimal in another direction.
        ("disp_z", -64.09375, 0.0),
        ("disp_z", -512.4375, 0.0),
        ("disp_z", -4099.5, 0.0),
    ],
)
def test_other_fields_and_nonzero_or_unrepresentable_bounds_are_untouched(quantity, low, high):
    plan = legend_range(quantity, low, high)
    assert plan["policy"] == "raw_extrema" and plan["outward_steps"] == 0
    assert plan["display_min"] == low and plan["display_max"] == high


@pytest.mark.parametrize("low,high", [(0, 0), (1, 0), (-math.inf, 0), (float("nan"), 0), (False, 1)])
def test_invalid_ranges_are_refused(low, high):
    with pytest.raises(ValueError):
        legend_range("disp_z", low, high)


def test_dyadic_grid_never_moves_a_nonzero_four_digit_label():
    changed = 0
    for p in range(-15, 16, 3):
        for m in (1, 3, 7, 12, 37, 83, 101, 120, 245):
            low = -math.ldexp(float(np.float32(1.0 + m / 8192)), p)
            result = legend_range("disp_z", low, 0.0)
            if result["outward_steps"] == 0:
                continue
            changed += 1
            actual = result["display_min"]
            assert 1 <= result["outward_steps"] <= 5
            assert actual < low and float(np.float32(actual)) == actual
            assert exact(deciles(actual))
            assert all(f"{actual * i / 10:.3e}" == f"{low * i / 10:.3e}" for i in range(1, 11))
    assert changed > 20


@pytest.mark.parametrize(
    "low",
    [
        -4.0259591937065125,  # reader low in Bolt_B_Explicit, before projection to a less negative value
        -4.025958895683289,  # projection to a more negative value
    ],
)
def test_nonrepresentable_displacement_uses_first_complete_projected_grid(low):
    expected = -4.0259599685668945
    projected = float(np.float32(low))
    assert low != projected == -4.025959014892578
    assert deciles(projected)[-1] == -5.551115123125783e-16
    assert not exact(deciles(float(np.nextafter(np.float32(low), np.float32(-np.inf)))))
    plan = legend_range("disp_y", low, 0.0)
    assert plan["data_min"] == low and plan["float32_origin"] == projected
    assert plan["display_min"] == expected < min(low, projected)
    assert plan["outward_steps"] == 2 and exact(deciles(expected))
    assert plan["display_max"] == plan["data_max"] == 0
    labels = [f"{expected * i / 10:.3e}" for i in range(1, 11)]
    for bound in (low, projected):
        assert labels == [f"{bound * i / 10:.3e}" for i in range(1, 11)]


def test_one_ulp_difference_is_kept_in_the_reader_and_cannot_hide_a_clipped_native_minimum():
    low = LOW - math.ulp(LOW)
    live = {65: low, 87: 0.0}
    image = picture("disp_z", live, 65, 87)
    plan = legend_range("disp_z", low, 0.0)
    assert plan["data_min"] == low and plan["float32_origin"] == LOW
    assert plan["display_min"] == EXPANDED
    native = {65: LOW, 87: 0.0}
    verified = check_image(image, 0.1, live, native, "disp_z")
    assert verified["min"]["reader_value"] == low and verified["min"]["native_value"] == LOW
    native[65] = math.nextafter(EXPANDED, -math.inf)
    with pytest.raises(NodalImageMismatch, match="outside range"):
        check_image(image, 0.1, live, native, "disp_z")


def test_real_equal_extrema_accept_an_exact_member_without_replacing_the_printed_id():
    original = {65: LOW, 89: LOW, 90: LOW, 61: 0.0, 87: 0.0, 88: 0.0, 62: -2.0}
    image = picture("disp_z", original, 65, 87)
    before = deepcopy(image)
    details = check_image(image, 0.1, original, dict(reversed(list(original.items()))), "disp_z")
    assert image == before
    assert details["min"]["reader_ids"] == [65, 89, 90]
    assert details["max"]["reader_ids"] == details["max"]["native_ids"] == [61, 87, 88]
    assert details["max"]["displayed_id"] == 87
    assert all(value["displayed_id_exact_in_both"] for value in details.values())


@pytest.mark.parametrize("index,label", [(0, "-2.220e-15"), (0, "1e-100"), (7, "-9.111e+00")])
def test_no_arithmetic_correction_can_turn_a_wrong_native_label_into_a_pass(index, label):
    live = {65: LOW, 87: 0.0}
    image = picture("disp_z", live, 65, 87)
    image["ticks"][index] = label
    with pytest.raises(NodalImageMismatch, match=rf"tick\[{index}\]"):
        check_image(image, 0.1, live, live, "disp_z")
    assert image["ticks"][index] == label


def test_float32_projection_cannot_substitute_for_exact_maximum_id():
    live = {27: 0.0, 8: 15.705794674351, 5: 15.705794587017497}
    image = picture("disp_magnitude", live, 27, 5)
    with pytest.raises(NodalImageMismatch, match="max_id") as caught:
        check_image(image, 0.1, live, dict(live), "disp_magnitude")
    detail = caught.value.extremum_diagnostics["max"]
    assert not detail["displayed_id_exact_in_both"]
    assert detail["reader_ids"] == detail["native_ids"] == [8]
    assert detail["displayed_id"] == 5 and detail["reader_at_displayed_id"] < detail["reader_value"]
    assert detail["float32_projection"] == dict(
        value=15.705794334411621, ids_in_both=[5, 8], diagnostic_only=True
    )


def test_bad_id_cannot_borrow_a_near_tie_or_an_absent_node():
    live = {27: 0.0, 8: 15.705794674351, 5: 15.705794587017497, 22: 1.0}
    image = picture("disp_magnitude", live, 27, 22)
    with pytest.raises(NodalImageMismatch) as caught:
        check_image(image, 0.1, live, live, "disp_magnitude")
    assert "float32_projection" not in caught.value.extremum_diagnostics["max"]
    with pytest.raises(ValueError, match="outside"):
        extrema_ids(dict(image, max_id=999), live, live)
    with pytest.raises(ValueError, match="invalid"):
        extrema_ids(image, live, {27: 0.0})
