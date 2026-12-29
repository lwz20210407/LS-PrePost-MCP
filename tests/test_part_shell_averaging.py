"""A shell part must drive both native selection and the independent pixel prediction."""

import numpy as np
import pytest

from ls_prepost_mcp import fringe_shell as shell
from ls_prepost_mcp.fringe_validation import stored_layout


def fixture():
    return {
        "part_ids": np.array([20, 99]),
        "element_shell_ids": np.array([12, 15, 3]),
        "element_shell_part_indexes": np.array([0, 1, 0]),
        "element_shell_is_alive": np.array([[1., 2., 1.]]),
        "element_shell_stress": np.zeros((1, 3, 1, 6)),
        "timesteps": np.array([.5]),
        "node_ids": np.arange(100, 108),
        "element_shell_node_indexes": np.array([[0, 1, 2, 3], [4, 6, 7, 5], [1, 4, 5, 2]]),
        "node_displacement": np.arange(24.).reshape(1, 8, 3),
    }


def test_project_only_the_verified_part_in_stored_element_order():
    arrays = fixture()
    live = {3: 5., 12: -1.}
    stored_layout(arrays, "shell", "stress_y", 1, .5, 20, 1, live)
    ids, quads, nodes = shell.geometry(arrays, 1, selected_ids=live)
    np.testing.assert_array_equal(ids, [12, 3])
    np.testing.assert_array_equal(quads, arrays["node_displacement"][0][nodes - 100])
    np.testing.assert_array_equal(nodes, [[100, 101, 102, 103], [101, 104, 105, 102]])
    values = shell.vertex_values(nodes, shell.align(ids, live, live))
    # The hidden shell sharing node 104 must not enter either average.
    np.testing.assert_array_equal(values[1, 1], [5., 5., 5.])
    np.testing.assert_array_equal(values[1, 0], [5., 2., 2.])
    assert shell.geometry(arrays, 1)[0].tolist() == [12, 15, 3]
    for wrong in ({3: 5.}, {15: 4., 12: -1.}, {3: None, 12: -1.}):
        with pytest.raises(ValueError, match="population differs"):
            stored_layout(arrays, "shell", "stress_y", 1, .5, 20, 1, wrong)
    with pytest.raises(ValueError, match="selection"):
        shell.geometry(arrays, 1, selected_ids={18: -1.})


@pytest.mark.parametrize("mode, token", [("minmax", "minmax"), ("nodal", "node")])
def test_selected_part_controls_camera_and_values_before_averaging(mode, token):
    script, commands = shell.averaging_program(102, .5, [-1., 5.], "stress_y", "mid", 1, mode,
                                               part_id=20, zoom=1.2)
    assert "if((pid==20) && SCLCheckIfElementisActiveI(j,SHELL))mask[j]=1;" in script
    assert script.index("fclose(fp);") < script.index("SCLFringeDCToModel(")
    assert commands.splitlines()[:7] == [
        "state 102", "m 20", "isometric x", "ac", "zoom 1.2", 'runscript "field.scl"', "range avgfrng " + token,
    ]
    assert "range userdef -1 5;" in commands
    with pytest.raises(ValueError, match="zoom"):
        shell.averaging_program(102, .5, [-1., 5.], "stress_y", "mid", 1, mode, zoom=1.2)
