"""Boundary spellings for time and result columns in native numeric tables."""

import math

import pytest

from ls_prepost_mcp.native_numbers import parse_native_number


@pytest.mark.parametrize(
    "token, expected",
    [
        ("0", 0.0),
        ("+0.0E-999", 0.0),
        ("-0e+999", -0.0),
        ("-.000E-999", -0.0),
        ("-42", -42.0),
        ("+0001.", 1.0),
        (".5", 0.5),
        ("-2.5e+03", -2500.0),
        ("1.7976931348623157e308", 1.7976931348623157e308),
        ("5E-324", 5e-324),
        ("-4.9406564584124654e-324", -5e-324),
    ],
)
def test_native_numbers_preserve_binary64_values_and_signed_zero(token, expected):
    value = parse_native_number(token)
    assert value == expected and math.copysign(1, value) == math.copysign(1, expected)


@pytest.mark.parametrize(
    "token",
    [
        "",
        ".",
        "+",
        "1.0e",
        "0e+",
        " 1",
        "2 ",
        "1\n",
        "1\t2",
        "1,0",
        "1_0e-1",
        "0_0",
        "\uff11",
        "\u0660",
        "1e\u0661",
        "1.0D+02",
        "NaN",
        "inf",
        "-Infinity",
        "1e999",
        "1e-999",
        "-1e-999",
        "+.0001e-322",
        "2e-324",
        None,
        1,
        False,
        b"1",
    ],
)
def test_invalid_or_underflowed_native_tokens_are_rejected(token):
    with pytest.raises(ValueError, match="native"):
        parse_native_number(token)
