"""Read-only numeric checks for shell-connected nodal fields. No graphical session or solver."""

import numpy as np
import pytest

from examples.workflows import node_fringe as client


@pytest.fixture
def arrays():
    initial = np.arange(24.).reshape(8, 3)
    return dict(
        timesteps=np.array([0., .1]),
        part_ids=np.array([4, 120]),
        element_shell_part_indexes=np.array([1, 1, 1, 0]),
        element_shell_is_alive=np.array([[2., 2., 2., 1.], [2., 2., 0., 1.]]),
        element_shell_node_indexes=np.array([[0, 1, 2, 3], [0, 3, 4, 5], [5, 6, 2, 0], [7, 0, 2, 3]]),
        node_ids=np.array([19, 80, 81, 5, 41, 37, 999, 27]),
        node_coordinates=initial,
        node_displacement=np.stack([initial, initial + [3., 4., -12.]]),
        node_velocity=np.stack([initial, initial + [1., -1., 2.]]),
    )


def test_live_shell_connectivity_deduplicates_user_nodes_and_uses_initial_reference(arrays):
    d = client.connected(arrays, 2, 120, "disp_magnitude")
    assert set(d) == {19, 80, 81, 5, 41, 37}
    assert d[41] == (3., 4., -12.)
    assert client.connected(arrays, 2, 120, "velo_z")[41] == (13., 12., 16.)
    assert 999 in client.connected(arrays, 1, 120, "disp_z")
    assert 27 not in d


@pytest.mark.parametrize("problem", ["foreign", "duplicate", "invalid", "mixed", "empty"])
def test_disallow_unresolved_ownership_and_nonphysical_membership(arrays, problem):
    if problem == "duplicate":
        arrays["node_ids"][1] = 19
    elif problem == "invalid":
        arrays["element_shell_node_indexes"][0, 1] = -1
    elif problem == "mixed":
        arrays["element_beam_part_indexes"] = np.array([1])
    elif problem == "empty":
        arrays["element_shell_is_alive"][1, :3] = 0
    with pytest.raises(ValueError):
        client.connected(arrays, 2, 3 if problem == "foreign" else 120, "velo_z")


def test_vector_export_requires_all_components_not_only_its_magnitude(tmp_path):
    path = tmp_path / "vectors.csv"
    header = "state,time,node_id,x,y,z,magnitude\n"
    vector = "2,0.1,41,3,4,-12,13\n"
    reference = {41: (3., 4., -12.)}
    path.write_text(header + vector, encoding="utf-8")
    assert client.read_vectors(path, reference, 2, .1) == {41: (3., 4., -12., 13.)}
    for bad in ("", vector * 2, vector.replace("-12", "12"), vector.replace("13", "12"),
                vector.replace("41", "42"), vector.replace("0.1", "0.2")):
        path.write_text(header + bad, encoding="utf-8")
        with pytest.raises(ValueError):
            client.read_vectors(path, reference, 2, .1)


def test_program_constrains_part_and_computes_the_norm_before_coloring():
    scl, commands = client.program(22, .1, 3000, "disp_magnitude", 0., 15., 1.2)
    assert "m 3000\nisometric x\nac\nzoom 1.2" in commands
    assert "SCLFringeDCToModel(NODE,0,n,v,22" in scl
    assert "element_connectivity" in scl and "sqrt(" in scl and "pid=3000" in scl
    assert '"native.txt"' in scl and client.OUTPUTS["native.txt"] == "text"
    for invalid in (0, True, float("nan"), "1.2\nexit"):
        with pytest.raises(ValueError):
            client.program(22, .1, 3000, "velo_z", -.2, .1, invalid)


def test_native_node_pid_is_empty_and_every_selected_node_is_checked(tmp_path, monkeypatch):
    files = {name: tmp_path / name for name in client.OUTPUTS}
    files["field-ready.txt"].write_text("106 3\n", encoding="utf8")
    image = dict(quantity="velo_z", time_digits=6, time="0.1", min="-1", max="1", min_id=82, max_id=84,
                 ticks=[f"{k / 5:.3e}" for k in range(5, -6, -1)])
    monkeypatch.setattr("ls_prepost_mcp.fringe_nodes.read_fringe", lambda path, quantity: image)
    live = {82: -1., 83: -0.02, 84: 1.}
    text = "state,time,entity_id,part_id,velo_z\n22,0.1,84,,1\n22,0.1,83,,-0.02\n22,0.1,82,,-1\n"
    args = files, 106, 22, .1, "velo_z", live
    files["native.txt"].write_text(text, encoding="utf8")
    assert client.validate_capture(*args) == (live, image)
    for wrong in (text.replace("83,,", "83,3000,"), text.replace("84,,", "85,,"),
                  text.replace("83,,", "84,,"), text.replace("-0.02", "0.02"), text.replace("22,", "21,")):
        files["native.txt"].write_text(wrong, encoding="utf8")
        with pytest.raises(ValueError):
            client.validate_capture(*args)
    files["native.txt"].write_text(text, encoding="utf8")
    image["ticks"][5] = "-2.220e-15"
    with pytest.raises(ValueError, match=r"tick\[5\]"):
        client.validate_capture(*args)


@pytest.fixture
def solids(arrays):
    # Two solids share nodes 0..3. The second solid is deleted at state 2.
    arrays["element_shell_part_indexes"][:] = 0
    arrays.update(
        element_solid_node_indexes=np.array([[0, 1, 2, 3, 4, 4, 4, 4], [0, 1, 2, 3, 4, 5, 6, 7]]),
        element_solid_part_indexes=np.array([1, 1]), element_solid_is_alive=np.array([[2., 2.], [2., 0.]]),
    )
    return arrays


def test_solid_connectivity_counts_each_user_node_once_and_tracks_deletion(solids):
    from ls_prepost_mcp.fringe_nodes import node_population

    assert len(client.connected(solids, 1, 120, "disp_z")) == 8
    values, elements = node_population(solids, 2, 120, "disp_magnitude")
    assert set(values) == {19, 80, 81, 5, 41}
    assert set(values.values()) == {(3., 4., -12.)}
    assert elements == {"family": "solid", "total": 2, "alive": 1}
    assert client.connected(solids, 2, 120, "velo_z")[41] == (13., 12., 16.)


@pytest.mark.parametrize("problem", ["mixed", "unassigned", "wrong_count", "unknown", "deleted", "bad_code"])
def test_solid_nodes_require_unambiguous_valid_connectivity(solids, problem):
    if problem == "mixed":
        solids["element_shell_part_indexes"][0] = 1
    elif problem == "unassigned":
        del solids["element_solid_part_indexes"]
    elif problem == "wrong_count":
        solids["element_solid_node_indexes"] = solids["element_solid_node_indexes"][:, :4]
    elif problem == "unknown":
        del solids["element_solid_is_alive"]
    elif problem == "deleted":
        solids["element_solid_is_alive"][1, :] = 0
    else:
        solids["element_solid_is_alive"][1, 0] = .5
    with pytest.raises(ValueError):
        client.connected(solids, 2, 120, "velo_z")
