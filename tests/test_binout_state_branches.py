"""A database branch may contain dNNNNNN states directly, with no metadata directory."""
from pathlib import Path

import pytest

pytest.importorskip("lasso.dyna")
from lasso.dyna.lsda_py3 import Lsda  # noqa: E402

from ls_prepost_mcp.domain.results import mpp_shards  # noqa: E402
from ls_prepost_mcp.domain.results.lasso_backend import (  # noqa: E402
    MissingComponentError,
    ResultsError,
    binout_curves,
)


def write_states(path: Path, location: str, times, *, fields=None, metadata=False):
    output = Lsda(str(path), "w")
    try:
        if metadata:
            output.cd(f"/{location}/metadata", 1)
            output.write("ids", Lsda.I4, [17])
        for index, time in enumerate(times):
            output.cd(f"/{location}/d{index + 1:06d}", 1)
            output.write("cycle", Lsda.I4, [100 + index])
            if time is not None:
                output.write("time", Lsda.R8, [time])
            for name, values in (fields or {}).items():
                if values[index] is not None:
                    row = values[index]
                    output.write(name, Lsda.I4 if name == "ids" else Lsda.R8, row)
    finally:
        output.close()


def test_clock_only_branch_has_one_catalogue_entry_and_no_invented_force(tmp_path):
    source = tmp_path / "binout0000"
    write_states(source, "rwforc/transducer", [0.1, 0.0, 0.2])
    assert mpp_shards.catalog(source)["entries"] == {"rwforc/transducer": [source.name]}
    curve = binout_curves(source, "rwforc", "cycle", branch="transducer")
    assert curve["ids"] is None and curve["time"] == [0.0, 0.1, 0.2]
    assert curve["values"] == [101, 100, 102]
    with pytest.raises(MissingComponentError, match=r"transducer has no 'x_force'") as exc:
        binout_curves(source, "rwforc", "x_force", branch="transducer")
    assert "d00000" not in str(exc.value)


def test_real_state_variables_and_nested_time_columns_are_kept_without_metadata(tmp_path):
    first, second = tmp_path / "binout0000", tmp_path / "binout0004"
    write_states(first, "rwforc/transducer", [0.0, 0.1], fields={"x_force": [[3], [5]]})
    write_states(second, "rwforc/transducer", [0.1, 0.2], fields={"x_force": [[5], [2]]})
    assert mpp_shards.catalog(first)["split"] == {"rwforc/transducer": [first.name, second.name]}
    curve = binout_curves(first, "rwforc", "x_force", branch="transducer")
    assert curve["time"] == [0.0, 0.1, 0.2] and curve["values"] == [3, 5, 2]
    assert curve["repeated_times_dropped"] == 1 and curve["ids"] is None
    write_states(second, "rwforc/transducer", [0.1, 0.2], fields={"x_force": [[6], [2]]})
    with pytest.raises(ResultsError, match="different values"):
        binout_curves(first, "rwforc", "x_force", branch="transducer")


def test_directory_with_a_state_like_name_can_itself_be_a_real_database_branch(tmp_path):
    source = tmp_path / "binout"
    write_states(source, "custom/d000025", [0, 1], fields={"load": [[2], [7]]}, metadata=True)
    assert mpp_shards.catalog(source)["entries"] == {"custom/d000025": ["binout"]}
    record = binout_curves(source, "custom", "load", branch="d000025")
    assert record["ids"] == [17] and record["values"] == [2, 7]


def test_repeated_rigid_body_ids_keep_original_columns_even_without_metadata(tmp_path):
    source = tmp_path / "binout"
    fields = {"ids": [[19, 2], [19, 2]], "global_dy": [[3, 8], [4, 6]]}
    write_states(source, "rbdout", [2, 1], fields=fields)
    curve = binout_curves(source, "rbdout", "global_dy")
    assert curve["ids"] == [19, 2] and curve["values"] == [[4, 6], [3, 8]]
    fields["ids"][1] = [2, 19]
    write_states(source, "rbdout", [2, 1], fields=fields)
    with pytest.raises(ResultsError, match="same order"):
        binout_curves(source, "rbdout", "global_dy")


@pytest.mark.parametrize("times,loads", [
    ([0, 1], [None, [8]]), ([0, 1], [[4], None]), ([0, None], [[4], [5]]),
    ([None, 1], [[4], [5]]), ([None, 1], [[4], None]),
])
def test_partial_time_or_component_columns_do_not_become_a_shorter_curve(tmp_path, times, loads):
    source = tmp_path / "binout"
    write_states(source, "glstat", times, fields={"load": loads})
    with pytest.raises(ResultsError, match="every state"):
        binout_curves(source, "glstat", "load")


def test_unknown_state_identity_layout_cannot_flatten_per_state_ids_to_columns(tmp_path):
    source = tmp_path / "binout"
    fields = {"ids": [[9, 2], [2, 9]], "load": [[10, 2], [4, 7]]}
    write_states(source, "custom", [0, 1], fields=fields)
    with pytest.raises(ResultsError, match="state-specific entity metadata"):
        binout_curves(source, "custom", "load")


def test_mixed_state_and_nested_branch_cannot_silently_drop_a_real_field(tmp_path):
    source = tmp_path / "binout"
    output = Lsda(str(source), "w")
    try:
        output.cd("/custom/d000001", 1)
        output.write("time", Lsda.R8, [0.0])
        output.write("load", Lsda.R8, [10])
        output.cd("/custom/d000002/d000001", 1)
        output.write("time", Lsda.R8, [0.0])
        output.write("load", Lsda.R8, [20])
    finally:
        output.close()
    with pytest.raises(ResultsError, match="mixes state variables with child directories"):
        mpp_shards.catalog(source)
