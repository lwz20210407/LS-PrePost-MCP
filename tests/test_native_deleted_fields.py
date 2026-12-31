"""Only a verified, deleted state/ID pair may carry a native NaN sentinel."""
from io import StringIO

import pytest

from ls_prepost_mcp.native_field_table import read_native_fields


def parse(row, deleted):
    table = StringIO("state,time,entity_id,stress_x,stress_y\n" + row + "\n")
    return read_native_fields(table, ["stress_x", "stress_y"], deleted=deleted)


@pytest.mark.parametrize("token", ["nan", "NaN", "-nan", "+NAN"])
def test_missing_measurements_stay_on_the_deleted_row_for_matrix_checks(token):
    rows = parse(f"2,1,101,{token},0\n2,1,7,1.2,0", {(2, 101)})
    assert [r["entity_id"] for r in rows] == ["101", "7"]
    assert rows[0]["stress_x"] == token and rows[1]["stress_x"] == "1.2"


@pytest.mark.parametrize("deleted", [set(), {(1, 101)}, {(2, 100)}])
def test_nan_requires_the_same_state_and_entity(deleted):
    with pytest.raises(ValueError, match="Nonfinite"):
        parse("2,1,101,nan,0", deleted)


@pytest.mark.parametrize("row", [
    "2,nan,101,nan,0", "2,1,101,inf,0", "2,1,101,nan,1e-999", "2,1,101,1_0,nan",
    "2,1,101,nan,NANx", "02,1,101,nan,0", "2,1,101,nan", "2,1,101,nan,0,0",
])
def test_deletion_does_not_mask_bad_times_ids_numbers_or_columns(row):
    with pytest.raises(ValueError):
        parse(row, {(2, 101)})
