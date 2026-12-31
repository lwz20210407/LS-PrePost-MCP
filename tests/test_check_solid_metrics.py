"""Exercise the single-point and removal-specific parts of the client without an LS-PrePost installation."""
import pytest

pytest.importorskip("numpy")

import numpy as np

from examples.workflows.check_solid_metrics import population, stress_errors


def arrays():
    return dict(timesteps=np.array([.5]), element_solid_ids=np.array([43, 9, 80, 1]),
                element_solid_part_indexes=np.array([1, 0, 0, 1]),
                element_solid_is_alive=np.array([[0, 1, 0, 2]]),
                element_solid_stress=np.arange(24.).reshape(1, 4, 1, 6))


def test_only_active_ids_and_tensor_rows_are_sent_to_the_native_reader():
    data = arrays()
    data["element_solid_stress"][0, 0, :, :] = np.nan
    time, ids, deleted, live = population(data, 1)
    assert time == .5 and ids.tolist() == [9, 1] and deleted == {43, 80}
    assert np.array_equal(live, data["element_solid_stress"][0, [1, 3], :, :])


@pytest.mark.parametrize("state", [True, False, 0, 2, -1])
def test_reject_invalid_state(state):
    with pytest.raises(ValueError):
        population(arrays(), state)


@pytest.mark.parametrize("change", ["duplicate", "wrong_code", "negative", "multi", "nan", "empty"])
def test_reject_ambiguous_single_point_population(change):
    data = arrays()
    if change == "duplicate":
        data["element_solid_ids"][2] = 43
    elif change == "wrong_code":
        data["element_solid_is_alive"][0, 1] = 2
    elif change == "negative":
        data["element_solid_ids"][2] = -1
    elif change == "multi":
        data["element_solid_stress"] = np.zeros((1, 4, 2, 6))
    elif change == "nan":
        data["element_solid_stress"][0, 1, 0, 3] = np.nan
    else:
        data["element_solid_is_alive"][:] = 0
    with pytest.raises(ValueError):
        population(data, 1)


def test_tiny_stress_and_exact_zero_are_not_hidden_by_larger_components():
    tensor = np.array([[0., 1e-10, 1e7, -.2, .7, -3.]])
    assert stress_errors(tensor, tensor.astype(np.float32).astype(float))[0] == 0
    for pos, value in [(0, 1e-22), (1, 0.), (1, -1e-10), (4, .701), (4, np.nan)]:
        changed = tensor.copy()
        changed[0, pos] = value
        with pytest.raises(ValueError):
            stress_errors(tensor, changed)


def test_shapes_must_be_identical():
    with pytest.raises(ValueError):
        stress_errors(np.zeros((1, 6)), np.zeros((2, 6)))
