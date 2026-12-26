"""Offline controls for batch command identity, actual array shapes and interior values."""

import json

import numpy as np
import pytest

from examples.workflows import node_fringe, shell_thickness, solid_fringe


@pytest.mark.parametrize("scalar", [False, True])
def test_single_point_declaration_cannot_hide_extra_points_or_wrong_component_count(scalar):
    q = "effective_plastic_strain" if scalar else "stress_x"
    key = "element_solid_" + ("effective_plastic_strain" if scalar else "stress")
    arrays = dict(timesteps=np.array([0., .25]), element_solid_ids=np.array([19, 31, 8]),
                  element_solid_is_alive=np.array([[1, 1, 1], [1, 0, 1]]))
    population = {19: 3., 31: None, 8: 1.}
    args = arrays, "solid", q, 2, .25, None
    for points in ((), (1,)):
        arrays[key] = np.ones((2, 3) + points + (() if scalar else (6,)))
        solid_fringe.stored_layout(*args, 1, population)
    for shape in ((2, 3, 8), (2, 3, 8, 6), (2, 3, 1, 5), (2, 4, 1), (2, 4, 1, 6)):
        arrays[key] = np.ones(shape)
        with pytest.raises(ValueError, match="sampling"):
            solid_fringe.stored_layout(*args, 1, population)
    arrays[key] = np.ones((2, 3, 8) + (() if scalar else (6,)))
    with pytest.raises(ValueError, match="sampling"):
        solid_fringe.stored_layout(*args, 8, population)


def test_shell_layout_checks_part_and_stored_deletion_codes_separately_from_sampling():
    arrays = dict(timesteps=np.array([0., .25]), element_shell_ids=np.array([19, 31, 8]),
                  element_shell_is_alive=np.array([[1, 1, 2], [1, 0, 2]]),
                  element_shell_stress=np.ones((2, 3, 5, 6)),
                  part_ids=np.array([4, 51]), element_shell_part_indexes=np.array([0, 0, 1]))
    args = arrays, "shell", "stress_x", 2, .25, 4
    solid_fringe.stored_layout(*args, 5, {19: 3., 31: None})
    with pytest.raises(ValueError, match="sampling"):
        solid_fringe.stored_layout(*args, 3, {19: 3., 31: None})
    for wrong in ({19: 3., 31: 0.}, {19: 3., 8: None}, {19: 3.}):
        with pytest.raises(ValueError, match="population"):
            solid_fringe.stored_layout(*args, 5, wrong)


@pytest.mark.parametrize("issue", ["negative", "fraction", "mask", "owner", "coordinates", "vectors"])
def test_node_mask_and_vector_dimensions_must_not_broadcast(issue):
    arrays = dict(timesteps=np.array([0., .25]), node_ids=np.arange(1, 7), part_ids=np.array([10]),
                  element_shell_part_indexes=np.array([0, 0]),
                  element_shell_node_indexes=np.array([[0, 1, 2, 3], [2, 3, 4, 5]]),
                  element_shell_is_alive=np.ones((2, 2)), node_coordinates=np.zeros((6, 3)),
                  node_displacement=np.ones((2, 6, 3)))
    assert len(node_fringe.connected(arrays, 2, 10, "disp_z")) == 6
    if issue in ("negative", "fraction"):
        arrays["element_shell_is_alive"][1, 0] = -1 if issue == "negative" else 0.5
    elif issue == "mask":
        arrays["element_shell_is_alive"] = np.ones((2, 1))
    elif issue == "owner":
        arrays["element_shell_part_indexes"] = np.array([0])
    elif issue == "coordinates":
        arrays["node_coordinates"] = np.zeros((6, 1))
    elif issue == "vectors":
        arrays["node_displacement"] = np.ones((3, 6, 3))
    with pytest.raises(ValueError):
        node_fringe.connected(arrays, 2, 10, "disp_z")


def test_thickness_rejects_two_native_outputs_with_the_same_wrong_interior_value(tmp_path):
    files = {name: tmp_path / name for name in solid_fringe.OUTPUTS}
    files["field-ready.txt"].write_text("3 3\n", encoding="utf8")
    files["native.csv"].write_text(
        "state,time,entity_id,part_id,thickness\n2,0.5,7,20,1\n2,0.5,8,20,1.5\n2,0.5,9,20,2\n",
        encoding="utf8")
    with pytest.raises(ValueError, match="stored thickness"):
        shell_thickness.check_image(files, 3, 2, .5, 20, {7: 1., 8: 1.4, 9: 2.}, {7: 1., 8: 1.5, 9: 2.})


@pytest.mark.parametrize("version", ["4.10.0.1", "4.11.0.1", "4.12.0.1", "4.13.0.1", "4.14.0.1"])
@pytest.mark.parametrize("mode", ["solid", "node", "thickness"])
def test_batch_verifies_launched_cfile_and_echo_even_with_an_unchanged_program(tmp_path, mode, version):
    folder = tmp_path.resolve()
    cmdfile = folder / "commands.cfile"
    if mode == "thickness":
        script = "extract.scl"
        scl, commands = "main();\n", None
        body = ['runscript "extract.scl"']
    else:
        script = "field.scl"
        if mode == "solid":
            scl, commands = solid_fringe.make_program(2, .5, 20, 1., 2., "right")
        else:
            scl, commands = node_fringe.program(2, .5, 20, "velo_z", 1., 2., 1.2)
        (folder / "program.cfile").write_text(commands, encoding="utf8")
        body = [*commands.splitlines(), 'runscript "complete.scl"']
    (folder / script).write_text(scl, encoding="utf8")
    lines = ["new", 'openc d3plot "d3plot"', *body, "exit"]
    cmdfile.write_text("\n".join(lines), encoding="utf8")
    launched = f"c={cmdfile}"
    proc = dict(graphics=False, launch_mode="c", timed_out=False, diagnostics=[], returncode=0,
                cwd=str(folder), argv=["test.exe", launched, "-nographics"],
                capabilities=dict(file_version=version))
    record = dict(job_id=folder.name, status="succeeded", process=proc)
    manifest = folder / "job.json"
    manifest.write_text(json.dumps(record), encoding="utf8")
    if version != "4.14.0.1":
        lines.insert(2, "ac")
    if commands:
        index = lines.index('runscript "field.scl"') + 1
        identifier = 5101 if mode == "node" else 5100
        lines[index:index] = [f"state 2;fringe {identifier};pfringe;", "range avgfrng none"]
    log = folder / "lspost.msg"
    log.write_text("\n".join([f'openc command "{cmdfile}" nodialog', *lines]), encoding="utf8")
    assert solid_fringe.verify_batch(folder, scl, commands) == version
    original_log = log.read_text(encoding="utf8")
    wrong = lines.copy()
    if version == "4.14.0.1":
        wrong.insert(2, "ac")
    else:
        wrong.pop(2)
    log.write_text("\n".join([f'openc command "{cmdfile}" nodialog', *wrong]), encoding="utf8")
    with pytest.raises(ValueError, match="command echo"):
        solid_fringe.verify_batch(folder, scl, commands)
    log.write_text(original_log, encoding="utf8")
    for path, old, new in ((cmdfile, "openc d3plot", "state 3\nopenc d3plot"),
                           (log, "runscript", "m 10\nrunscript"), (folder / script, "main", "altered")):
        original = path.read_text(encoding="utf8")
        path.write_text(original.replace(old, new), encoding="utf8")
        with pytest.raises(ValueError):
            solid_fringe.verify_batch(folder, scl, commands)
        path.write_text(original, encoding="utf8")
    proc["argv"][1] = launched + ".other"
    manifest.write_text(json.dumps(record), encoding="utf8")
    with pytest.raises(ValueError, match="process"):
        solid_fringe.verify_batch(folder, scl, commands)
