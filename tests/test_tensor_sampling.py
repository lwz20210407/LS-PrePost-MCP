"""Offline tests for measurement-only Q03 tensor sampling."""
import csv

import numpy as np
import pytest

from examples.workflows import tensor_sampling as workflow


@pytest.fixture
def arrays():
    return {
        "timesteps": np.array([0.0, 0.25]),
        "part_ids": np.array([500, 40]),
        "element_shell_ids": np.array([83, 11, 97, 22]),
        "element_shell_part_indexes": np.array([1, 0, 1, 1]),
        "element_shell_is_alive": np.array([[2, 1, 2, 2], [2, 1, 0, 2]]),
        "element_shell_stress": np.arange(2*4*5*6, dtype=float).reshape(2, 4, 5, 6),
    }


def test_reference_uses_stored_user_parts_and_deletion_codes(arrays):
    time, total, ids, tensor = workflow.reference(arrays, "shell", 2, 40)
    assert (time, total, ids.tolist()) == (0.25, 3, [83, 22])
    np.testing.assert_array_equal(tensor, arrays["element_shell_stress"][1, [0, 3]])
    assert workflow.lookup(ids, [22, 83]) == [1, 0]
    for invalid in ([97], [22, 22], [True], [83, 11], []):
        with pytest.raises(ValueError):
            workflow.lookup(ids, invalid)
    arrays.pop("part_ids")
    with pytest.raises(ValueError, match="Part ID"):
        workflow.reference(arrays, "shell", 2, 40)
    assert workflow.reference(arrays, "shell", 2, None)[2].tolist() == [83, 11, 22]


@pytest.mark.parametrize("problem", ["duplicate", "flags", "points", "components", "time", "missing", "owners"])
def test_bad_source_is_not_a_layer_match(arrays, problem):
    if problem == "duplicate":
        arrays["element_shell_ids"][0] = 11
    elif problem == "flags":
        arrays["element_shell_is_alive"][1, 0] = 1
    elif problem == "points":
        arrays["element_shell_stress"] = arrays["element_shell_stress"][:, :, 0, :]
    elif problem == "components":
        arrays["element_shell_stress"] = arrays["element_shell_stress"][:, :, :, :5]
    elif problem == "time":
        arrays["timesteps"][1] = np.nan
    elif problem == "missing":
        arrays["element_shell_stress"][1, 3, 4, 2] = np.nan
    elif problem == "owners":
        arrays["element_shell_part_indexes"][0] = 9
    with pytest.raises(ValueError):
        workflow.reference(arrays, "shell", 2, 40)


def test_signed_tensor_all_ids_all_components(arrays):
    tensor = workflow.reference(arrays, "shell", 2, 40)[-1]
    tensor[:, :, 0] = 10
    tensor[:, :, 5] *= -1
    actual = tensor[:, 3, :].copy()
    result = workflow.candidates(tensor, actual)
    assert result["matches"] == [4]
    assert result["mismatched_entities"] == [2, 2, 2, 0, 2]
    # Opposite shear signs can have the same equivalent stress.
    actual[1, 5] *= -1
    assert not workflow.candidates(tensor, actual)["matches"]
    assert not workflow.candidates(tensor, tensor[::-1, 3, :])["matches"]
    actual[1, 0] = np.inf
    with pytest.raises(ValueError, match="nonfinite"):
        workflow.candidates(tensor, actual)


def test_no_universal_order_and_zero_is_not_decisive():
    zeros = np.zeros((3, 5, 6))
    result = workflow.candidates(zeros, zeros[:, 0])
    assert result["matches"] == [1, 2, 3, 4, 5]
    assert result["atol"] == [0.0] * 6
    one = {"selector": "outer", "matches": [2]}
    other = {"selector": "inner", "matches": [5]}
    assert workflow.resolve([one, other]) == {"outer": 2, "inner": 5}
    for items in ([], [one, one], [one, {**other, "matches": [2]}],
                  [{"selector": "mid", **result}], [{"selector": "mid", "matches": []}]):
        with pytest.raises(ValueError):
            workflow.resolve(items)


@pytest.mark.parametrize("failure", [None, "column", "state", "time", "id", "duplicate", "missing", "nonfinite"])
def test_native_csv_alignment_and_rejections(tmp_path, failure):
    path = tmp_path / "native.csv"
    fields = ["state", "time", "entity_id", *workflow.STRESS_KEYS]
    rows = [[2, 0.0, 83, *range(6)], [2, 0.0, 22, *range(10,16)]]
    if failure == "column":
        fields[-1] = "von_mises"
    elif failure == "state":
        rows[0][0] = 1
    elif failure == "time":
        rows[1][1] = 1e-15
    elif failure == "id":
        rows[1][2] = 0
    elif failure == "duplicate":
        rows[1][2] = 83
    elif failure == "missing":
        rows.pop()
    elif failure == "nonfinite":
        rows[1][-1] = float("nan")
    with path.open("w", newline="", encoding="utf8") as f:
        csv.writer(f).writerows([fields, *rows])
    if failure:
        with pytest.raises(ValueError):
            workflow.compare_csv(path, [22, 83], 2, 0.0)
    else:
        assert workflow.compare_csv(path, [22, 83], 2, 0.0).tolist() == [rows[1][3:], rows[0][3:]]


@pytest.mark.parametrize("selectors", [["2"], ["8"], ["inner"], ["outer"], ["1", "1"]])
def test_unverified_native_solid_points_are_blocked_before_io(tmp_path, selectors):
    with pytest.raises(ValueError):
        workflow.run(tmp_path/"missing", tmp_path/"output", state=1, family="solid", selectors=selectors)
    assert not (tmp_path/"output").exists()
