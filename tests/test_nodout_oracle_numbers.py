"""Independent numeric-oracle regressions for full printed NODOUT rows."""
import pytest

from tests.test_ascii_nodout_rotations import TEXT, row
from tools.verify_ascii_nodout_corpus import literal_reference

ORIGINAL = row(1200000, [1.25, -2.5, 3.75, -4.25, 5.5, -6.75, 7.25, -8.5, 9.75])


def source_with_first_rotation_row(tmp_path, replacement):
    source = tmp_path / "nodout"
    assert TEXT.count(ORIGINAL) == 1
    source.write_text(TEXT.replace(ORIGINAL, replacement), encoding="utf8")
    return source


@pytest.mark.parametrize("table_kind,expected", [(None, 101.), ("rotation", 1e100)])
def test_implicit_rotation_is_accepted_by_default_and_rotation_reference(tmp_path, table_kind, expected):
    source = source_with_first_rotation_row(tmp_path, ORIGINAL[:10] + " 1.00000+100" + ORIGINAL[22:])
    data = literal_reference(source) if table_kind is None else literal_reference(source, table_kind)
    assert data[0] == [0., 2.] and data[1] == [1200000, 1100002]
    assert data[2][0., 1200000][0] == expected
    assert data[2][2., 1200000][0] == (401. if table_kind is None else 21.25)


def test_full_width_adjacent_numeric_fields_cannot_merge_ids_signs_or_exponents(tmp_path):
    fields = ["1.000000+100", "-2.00000+100", "3.000000+100", "-4.00000+100", "5.000000+100",
              "-6.00000+100", "7.000000+100", "-8.00000+100", "9.000000+100"]
    assert all(len(field) == 12 for field in fields)
    source = source_with_first_rotation_row(tmp_path, f"{1200000:10d}" + "".join(fields) + "\n")
    assert literal_reference(source, "rotation")[2][0., 1200000] == [
        1e100, -2e100, 3e100, -4e100, 5e100, -6e100, 7e100, -8e100, 9e100,
    ]
    assert literal_reference(source)[2][0., 1200000] == [101., -102., 103., -104., 105., -106., 107., -108., 109.]


@pytest.mark.parametrize("token,expected", [("1.00000+100", 1e100), ("-1.00000-100", -1e-100),
                                           ("1.23456D+02", 123.456), ("-1.23456d-02", -.0123456),
                                           (".5", .5), ("-0.00000-999", -0.)])
def test_numeric_forms_are_normalized_independently(tmp_path, token, expected):
    source = source_with_first_rotation_row(tmp_path, ORIGINAL[:10] + f"{token:>12}" + ORIGINAL[22:])
    assert literal_reference(source, "rotation")[2][0., 1200000][0] == expected


@pytest.mark.parametrize("table_kind", ["translation", "rotation"])
@pytest.mark.parametrize("column", range(9))
@pytest.mark.parametrize("token", ["NaN", "Infinity", "1.00000-345", "1.00000+999", "1.00000+10", "", "************"])
def test_bad_rotation_fields_are_rejected_even_for_default_translation(tmp_path, table_kind, column, token):
    damaged = ORIGINAL[:10+12*column] + f"{token:>12}" + ORIGINAL[22+12*column:]
    source = source_with_first_rotation_row(tmp_path, damaged)
    with pytest.raises((AssertionError, ValueError)):
        literal_reference(source, table_kind)


@pytest.mark.parametrize("replacement", [ORIGINAL.rstrip() + " 3.0\n", ORIGINAL.rstrip() + " bad\n",
                                          ORIGINAL[:-13] + "\n", ORIGINAL.replace(" 1.25000E+00", "1.25000E+00")])
def test_numeric_row_must_be_complete_without_extra_or_missing_characters(tmp_path, replacement):
    source = source_with_first_rotation_row(tmp_path, replacement)
    with pytest.raises((AssertionError, ValueError)):
        literal_reference(source, "rotation")
