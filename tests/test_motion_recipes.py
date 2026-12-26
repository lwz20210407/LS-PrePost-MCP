"""A08 d3plot measurements. Set --native-fixture to the public d3plot_solid_int directory."""

import csv
import hashlib
import math
from pathlib import Path

import numpy as np
import pytest

from examples.workflows import motion_reference as motion
from ls_prepost_mcp.automation.recipes import ROOT, load_recipe, validate_parameters
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.service import Service

SOLID_INT = "96246de14d674002e26cc95c6be90d0cdf987c59d15a4efc4227bdfc07637fdf"
CASES = {
    "node_motion": ("跨状态节点位移", (8,), (31,), (3, 3, 0, math.sqrt(18))),
    "gauge_strain": ("标距工程应变", (1, 5), (12, 31), (1, 5, 4, 4)),
    "joint_angle_change": ("三节点关节角变化", (1, 9, 5), (19, 12, 31),
                           (90, 53.13010235415598, -36.86989764584402)),
    "node_travel": ("节点累计路程", (8,), (31,), (6, 2, 1.0, 3)),
    "node_speed_peak": ("节点速度峰值", (5,), (31,), (1, 0.0, -3, 4, 0, 5)),
}


def parameters(recipe, *, native=False):
    row = CASES[recipe]
    values = row[1] + (3, 22) if native else row[2] + (1, 3)
    return dict(zip(motion.INPUTS[recipe], values, strict=True))


@pytest.fixture
def arrays():
    # Deliberately permuted IDs. Two identical maxima and two identical times retain stored order.
    return dict(node_ids=np.array([31, 19, 12]), timesteps=np.array([0., 1., 1.]),
                node_displacement=np.array([[point, [1, 0, 0], [0, 0, 0]]
                                            for point in ([0, 1, 0], [3, 1, 0], [3, 4, 0])], dtype=float),
                node_velocity=np.array([[v, [0, 0, 0], [0, 0, 0]]
                                        for v in ([-3, 4, 0], [0, 0, 5], [0, 0, 2])], dtype=float))


@pytest.mark.parametrize("recipe", CASES)
def test_motion_contract(recipe, tmp_path):
    spec, code, *_ = load_recipe(ROOT / recipe / "recipe.yaml")
    assert spec.id == recipe and spec.input_kind == "d3plot" and spec.contexts == ["batch"]
    assert spec.channel == "scl" and spec.task_id == "A08" and spec.requires_model
    assert spec.l2_case == f"tests/test_motion_recipes.py::test_motion_native[{recipe}]"
    assert [(o.name, o.kind) for o in spec.outputs] == [(recipe + ".csv", "csv")]
    params = parameters(recipe)
    assert validate_parameters(spec.parameters, params) == params
    for name in params:
        assert "{{" + name + "}}" in code
        for invalid in (0, False, 1.25, 2_000_000_001, "31", None):
            with pytest.raises(ValueError):
                validate_parameters(spec.parameters, {**params, name: invalid})
        with pytest.raises(ValueError):
            validate_parameters(spec.parameters, {k: v for k, v in params.items() if k != name})
    with pytest.raises(ValueError):
        validate_parameters(spec.parameters, dict(params, unknown=0))
    if spec.versions_verified:
        hit = Service(Settings(tmp_path)).find_recipe(CASES[recipe][0], task_id="A08", channel="scl")[0]
        assert hit["id"] == hit["reference"] == recipe and hit["tier"] == "T2"


@pytest.mark.parametrize("recipe", CASES)
def test_original_samples_and_wrong_inputs(arrays, recipe):
    params = parameters(recipe)
    row = motion.measure(arrays, recipe, params)
    assert [row[key] for key in motion.VALUES[recipe]] == pytest.approx(CASES[recipe][3])
    assert row["start_time"] == 0 and row["end_time"] == 1
    for edit in ({"start_state": 0}, {"start_state": 3}, {"end_state": 4}, {"start_state": True},
                 {next(iter(params)): 999}):
        with pytest.raises(ValueError):
            motion.measure(arrays, recipe, {**params, **edit})
    bad = dict(arrays, timesteps=np.array([0., 1., 0.5]))
    with pytest.raises(ValueError, match="time"):
        motion.measure(bad, recipe, params)
    key = "node_velocity" if recipe == "node_speed_peak" else "node_displacement"
    arrays.pop(key)
    with pytest.raises(ValueError, match="Missing stored"):
        motion.measure(arrays, recipe, params)


@pytest.mark.parametrize("recipe", ["gauge_strain", "joint_angle_change"])
def test_degenerate_start(arrays, recipe):
    arrays["node_displacement"][0, 0] = 0
    with pytest.raises(ValueError):
        motion.measure(arrays, recipe, parameters(recipe))


@pytest.mark.parametrize("recipe", CASES)
def test_motion_csv_order_state_and_time(arrays, recipe, tmp_path, monkeypatch):
    params = parameters(recipe)
    row = motion.measure(arrays, recipe, params)
    monkeypatch.setattr(motion, "reference", lambda *args: {"expected": row})
    path = tmp_path / (recipe + ".csv")
    for column in [None, *row]:
        with path.open("w", encoding="ascii", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(row)
            writer.writerow(v if k != column else v+1 for k, v in row.items())
        if column is None:
            record = motion.validate(tmp_path, recipe, params, {path.name: path})
            assert record[path.name]["measured"] == row
        else:
            with pytest.raises(ValueError):
                motion.validate(tmp_path, recipe, params, {path.name: path})


@pytest.mark.native
@pytest.mark.parametrize("recipe", CASES)
def test_motion_native(recipe, tmp_path, pytestconfig):
    if not pytestconfig.getoption("--run-native", default=False):
        pytest.skip("Use --run-native for the motion recipes")
    exe = pytestconfig.getoption("--native-executable")
    folder = pytestconfig.getoption("--native-fixture")
    if not exe or not folder:
        reason = "Provide --native-executable and --native-fixture <d3plot_solid_int>"
        if pytestconfig.getoption("--native-strict"):
            pytest.fail(reason)
        pytest.skip(reason)
    model = Path(folder).resolve(strict=True) / "d3plot"
    service = Service(Settings(tmp_path, Path(exe), allowed_roots=(model.parent,)))
    params = parameters(recipe, native=True)
    before = motion.reference(model, recipe, params)
    assert before["family_sha256"] == SOLID_INT and before["family_files"] == 23
    for mode in ("c", "runc"):
        job = service.run_recipe(recipe, params, str(model), file_type="d3plot", launch_mode=mode)
        assert job["status"] == "succeeded", job["error"]
        assert job["data"]["recipe"]["parameters"] == params
        process = service.jobs.get(job["job_id"])["process"]
        assert process["launch_mode"] == mode and not process["graphics"]
        assert process["returncode"] == 0 and not process["timed_out"] and not process["diagnostics"]
        artifact, = job["artifacts"]
        path = Path(artifact["path"]).resolve(strict=True)
        assert path.parent == tmp_path / "jobs" / job["job_id"]
        assert artifact["kind"] == "csv" and artifact["verification"] == "verified"
        assert hashlib.sha256(path.read_bytes()).hexdigest() == artifact["sha256"]
        verified = motion.validate(model, recipe, params, {path.name: path})[path.name]
        assert verified["family_sha256"] == SOLID_INT and verified["expected"] == before["expected"]
        rejected = service.run_recipe(recipe, {**params, "end_state": 23}, str(model),
                                      file_type="d3plot", launch_mode=mode)
        assert rejected["status"] == "failed"
        negative = service.jobs.get(rejected["job_id"])["process"]
        assert negative["launch_mode"] == mode and not negative["graphics"]
        assert negative["returncode"] == 0 and not negative["timed_out"] and not negative["diagnostics"]
        assert rejected["error"]["message"] == "Missing or empty artifact: " + recipe + ".csv"
        assert not any(a["verification"] == "verified" for a in rejected["artifacts"])
        assert not (tmp_path / "jobs" / rejected["job_id"] / (recipe + ".csv")).exists()
        assert motion.reference(model, recipe, params) == before


def test_stationary_node_needs_velocity_channel_evidence(arrays):
    args = parameters("node_speed_peak")
    arrays["node_velocity"][:] = 0
    with pytest.raises(ValueError, match="All-zero"):
        motion.measure(arrays, "node_speed_peak", args)
    arrays["node_velocity"][2, 1, 0] = 1.0
    result = motion.measure(arrays, "node_speed_peak", args)
    assert result["speed"] == 0 and result["peak_state"] == 1
    del arrays["node_velocity"]
    with pytest.raises(ValueError, match="Missing stored"):
        motion.measure(arrays, "node_speed_peak", args)
