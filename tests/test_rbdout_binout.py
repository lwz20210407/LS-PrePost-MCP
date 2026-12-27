"""Rigid bodies can carry the same ID row in each LSDA state instead of metadata."""

import pytest

pytest.importorskip("lasso.dyna")
from lasso.dyna.lsda_py3 import Lsda  # noqa: E402

from ls_prepost_mcp.domain.results.lasso_backend import ResultsError, binout_curves  # noqa: E402


def write_piece(path, rows, times, *, metadata=None, column_count=2, kind=Lsda.I4):
    file = Lsda(str(path), "w")
    try:
        file.cd("/rbdout/metadata", 1)
        file.write("build_id", Lsda.I4, [1])
        if metadata is not None:
            file.write("ids", kind, metadata)
        for index, (ids, time) in enumerate(zip(rows, times, strict=True), 1):
            file.cd(f"/rbdout/d{index:06d}", 1)
            file.write("time", Lsda.R8, [time])
            if ids is not None:
                file.write("ids", kind, ids)
            file.write("global_dy", Lsda.R8, [time * 10 + i for i in range(column_count)])
    finally:
        file.close()


def read(path):
    return binout_curves(path, "rbdout", "global_dy")


def test_two_pieces_keep_column_order_across_different_state_counts(tmp_path):
    file = tmp_path / "binout0000"
    write_piece(file, [[9, 3]] * 3, [0.0, 1.0, 2.0])
    write_piece(tmp_path / "binout0001", [[9, 3]] * 2, [2.0, 3.0])
    result = read(file)
    assert result["ids"] == [9, 3]
    assert result["time"] == [0.0, 1.0, 2.0, 3.0]
    assert result["values"] == [[0, 1], [10, 11], [20, 21], [30, 31]]
    assert result["repeated_times_dropped"] == 1


def test_one_body_stays_one_column(tmp_path):
    file = tmp_path / "binout"
    write_piece(file, [[7], [7]], [0.0, 1.0], column_count=1)
    assert read(file)["ids"] == [7]


def test_fixed_metadata_is_not_a_history_when_its_length_equals_state_count(tmp_path):
    file = tmp_path / "binout"
    write_piece(file, [None, None], [0.0, 1.0], metadata=[9, 3])
    assert read(file)["ids"] == [9, 3]


@pytest.mark.parametrize(("rows", "kwargs"), [
    ([[9, 3], [3, 9]], {}),
    ([[9], [3]], {"column_count": 1}),
    ([[9, 3], [9, 4]], {}),
    ([[9, 3], None], {}),
    ([[9, 3], [9, 3]], {"column_count": 1}),
    ([[9, 3], [9, 3]], {"metadata": [9, 3]}),
    ([[9, 3], [9, 3]], {"kind": Lsda.R8}),
    ([[9, 9], [9, 9]], {}),
])
def test_incomplete_moving_ambiguous_or_invalid_ids_fail(tmp_path, rows, kwargs):
    file = tmp_path / "binout"
    write_piece(file, rows, [0.0, 1.0], **kwargs)
    with pytest.raises(ResultsError, match="rbdout"):
        read(file)
