"""Q02 regression controls from the public 16-state projectile, including rejection cases."""

import json
import math
import sys

import pytest

from ls_prepost_mcp.fringe_diagnostics import MAX_EXAMPLES, FieldMismatch, check_legend, check_values
from ls_prepost_mcp.fringe_validation import compare_rows


def test_rounded_zx_label_perfectly_matches_native_but_not_the_reader():
    # Both sources use the same extremum IDs. The minimum straddles a six-digit midpoint.
    reader = {1722: -0.005071555198747957, 1033: 0.004920924183587063}
    native = {1722: -0.00507155479863286, 1033: 0.004920924082398415}
    assert 0 < check_values(reader, native) < 5e-10
    image = dict(
        quantity="stress_zx", time_digits=6, time="70.0279", min="-0.00507155", min_id=1722,
        max="0.00492092", max_id=1033,
        ticks=["4.921e-03", "3.922e-03", "2.922e-03", "1.923e-03", "9.239e-04", "-7.532e-05",
               "-1.075e-03", "-2.074e-03", "-3.073e-03", "-4.072e-03", "-5.072e-03"],
    )
    args = dict(time=70.02789652944806, quantity="stress_zx", native=native)
    check_legend(image, **args, reader=native)
    with pytest.raises(FieldMismatch, match="Image disagrees with reader") as exc:
        check_legend(image, **args, reader=reader)
    info = exc.value.details
    assert info["errors"] == {"reader": ["min"], "native": []}
    assert info["extrema"]["min"] == {
        "displayed_label": "-0.00507155", "displayed_id": 1722,
        "reader": reader[1722], "native": native[1722],
        "reader_at_displayed_id": reader[1722], "native_at_displayed_id": native[1722],
    }
    assert json.loads(json.dumps(info, allow_nan=False)) == info
    with pytest.raises(FieldMismatch, match="Image disagrees with native") as exc:
        check_legend(image, time=args["time"], quantity="stress_zx", reader=native, native=reader)
    assert exc.value.details["errors"] == {"reader": [], "native": ["min"]}


def test_pressure_collects_all_exceptions_keeps_worst_and_never_counts_deletions():
    reader = {303: 6.077872924921726e-7, 11: None, 12: 1.0}
    rows = [(16, 70.0, 11, 1, 900.0), (16, 70.0, 12, 1, 1.0),
            (16, 70.0, 303, 1, 6.077880243537931e-7)]
    for uid in range(401, 401 + MAX_EXAMPLES + 2):
        reader[uid] = 1.0
        rows.append((16, 70.0, uid, 1, 1.000002))
    reader[3095] = 1.4106561906755918e-7
    rows.append((16, 70.0, 3095, 1, 1.410541396277556e-7))
    with pytest.raises(FieldMismatch, match="Native field differs at element 303") as exc:
        compare_rows(rows[::-1], reader)
    d = exc.value.details
    assert d["compared"] == len(reader) - 1 and d["mismatches"] == len(reader) - 2
    assert len(d["examples"]) == MAX_EXAMPLES and d["examples"][0]["id"] == 303
    assert d["worst"]["id"] == 3095 and d["worst"] not in d["examples"]
    assert d["worst"]["relative_error"] == pytest.approx(8.13765953708856e-5)
    assert d["relative_tolerance"] == 1e-6 and d["absolute_tolerance"] == 0.0
    assert json.loads(json.dumps(d, allow_nan=False)) == d


def test_finite_limits_remain_serializable_and_zero_has_no_absolute_tolerance():
    value = sys.float_info.max
    with pytest.raises(FieldMismatch) as exc:
        check_values({1: 0.0, 2: -value}, {1: math.ulp(0.0), 2: value})
    assert exc.value.details["mismatches"] == 2
    assert exc.value.details["worst"]["relative_error"] == 2.0
    json.dumps(exc.value.details, allow_nan=False)
    assert check_values({1: 1.0}, {1: 1.0000009}) == 1.0000009 - 1.0
    with pytest.raises(FieldMismatch):
        check_values({1: 1.0}, {1: 1.0000011})


@pytest.mark.parametrize("reader,native", [({}, {}), ({1: 0}, {2: 0}),
                                            ({1: float("inf")}, {1: 1}), ({1: 0}, {1: float("nan")})])
def test_inconsistent_population_has_no_numeric_comparison(reader, native):
    with pytest.raises(ValueError, match="Expected"):
        check_values(reader, native)
