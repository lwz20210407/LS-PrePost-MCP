"""A08 ordered measurements. Native cases are opt-in and use fresh job directories."""

import csv
import hashlib
import math
from pathlib import Path

import pytest

from examples.workflows.geometry_reference import INPUTS, VALUES, measure, reference, validate
from ls_prepost_mcp.automation.recipes import ROOT, load_recipe, validate_parameters
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.service import Service

MODEL = Path(__file__).resolve().parents[1] / "examples/native/geometry/points.k"
CASES = {
    "node_angle": ("三节点夹角", (5, math.sqrt(50), 45), {"b_id": 79}),
    "triangle_normal": ("三角面单位法向", (0.8, -0.6, 0, 12.5), {"c_id": 67}),
    "point_plane_distance": ("点到平面", (5, 10, -2, 5), {"c_id": 67}),
    "tetra_signed_volume": ("四面体有向体积", (125/6,), {"d_id": 67}),
}


def parameters(recipe):
    keys = INPUTS[recipe]
    return dict(zip(keys, (11, 23, 37, 41)[:len(keys)], strict=True))


@pytest.mark.parametrize("recipe", CASES)
def test_geometry_contract(recipe, tmp_path):
    query, _, _ = CASES[recipe]
    spec, code, *_ = load_recipe(ROOT / recipe / "recipe.yaml")
    assert spec.id == recipe and spec.input_kind == "keyword" and spec.contexts == ["batch"]
    assert spec.channel == "scl" and spec.task_id == "A08" and spec.requires_model
    assert spec.l2_case == f"tests/test_geometry_recipes.py::test_geometry_native[{recipe}]"
    assert [(o.name, o.kind) for o in spec.outputs] == [(recipe + ".csv", "csv")]
    params = parameters(recipe)
    assert validate_parameters(spec.parameters, params) == params
    for name in params:
        assert "{{" + name + "}}" in code
        for invalid in (0, False, 1.25, 2_000_000_001, "37", None):
            with pytest.raises(ValueError):
                validate_parameters(spec.parameters, {**params, name: invalid})
        with pytest.raises(ValueError):
            validate_parameters(spec.parameters, {k: v for k, v in params.items() if k != name})
    with pytest.raises(ValueError):
        validate_parameters(spec.parameters, dict(params, unknown=0))
    if spec.versions_verified:
        item = Service(Settings(tmp_path)).find_recipe(query, task_id="A08", channel="scl")[0]
        assert item["id"] == item["reference"] == recipe and item["tier"] == "T2"


@pytest.mark.parametrize("recipe", CASES)
def test_geometry_reference_and_csv(recipe, tmp_path):
    params = parameters(recipe)
    _, expected, degenerate = CASES[recipe]
    assert list(reference(MODEL, recipe, params)["expected"].values()) == pytest.approx(expected)
    for edit in (degenerate, {"a_id": 999999}, {"a_id": 23}):
        with pytest.raises(ValueError):
            reference(MODEL, recipe, {**params, **edit})
    path = tmp_path / (recipe + ".csv")
    for change in ("baseline", "order", "nonfinite", "value", "extra"):
        row = [*params.values(), *expected]
        if change == "order":
            row[0], row[1] = row[1], row[0]
        if change == "nonfinite":
            row[-1] = math.inf
        if change == "value":
            row[-1] *= 2
        with path.open("w", newline="", encoding="ascii") as stream:
            writer = csv.writer(stream)
            writer.writerow(INPUTS[recipe] + VALUES[recipe])
            writer.writerow(row)
            if change == "extra":
                writer.writerow(row)
        if change == "baseline":
            assert validate(MODEL, recipe, params, {path.name: path})[path.name]["row_count"] == 1
        else:
            with pytest.raises(ValueError):
                validate(MODEL, recipe, params, {path.name: path})


def test_reversal_and_coplanar_distances():
    a, b, c, d = (10, -2, 3), (13, 2, 3), (10, -2, 8), (14, -5, 5)
    assert measure("triangle_normal", (a, c, b)) == pytest.approx((-0.8, 0.6, 0, 12.5))
    assert measure("point_plane_distance", (a, c, b, d)) == pytest.approx((-5, 10, -2, 5))
    assert measure("point_plane_distance", (a, b, c, (16, 6, 3))) == pytest.approx((0, 16, 6, 3))
    assert measure("tetra_signed_volume", (a, c, b, d)) == pytest.approx((-125/6,))
    assert measure("node_angle", (a, b, (16, 6, 3)))[-1] == 180
    assert measure("node_angle", (b, a, (16, 6, 3)))[-1] == 0
    assert measure("node_angle", (b, a, c))[-1] == 90


@pytest.mark.parametrize("recipe", ["triangle_normal", "point_plane_distance", "tetra_signed_volume"])
def test_dimensionless_degeneracy_limit(recipe):
    points = [(0, 0, 0), (1, 0, 0), (2, 1e-8, 0), (0, 0, 1)]
    with pytest.raises(ValueError, match="Degenerate"):
        measure(recipe, points[:len(INPUTS[recipe])])


@pytest.mark.native
@pytest.mark.parametrize("recipe", CASES)
def test_geometry_native(recipe, tmp_path, pytestconfig):
    if not pytestconfig.getoption("--run-native", default=False):
        pytest.skip("Ordered geometry requires --run-native")
    exe = pytestconfig.getoption("--native-executable")
    if not exe:
        if pytestconfig.getoption("--native-strict"):
            pytest.fail("Select an LS-PrePost executable")
        pytest.skip("Select an LS-PrePost executable")
    params = parameters(recipe)
    _, expected, degenerate = CASES[recipe]
    before = MODEL.read_bytes()
    service = Service(Settings(tmp_path, Path(exe), allowed_roots=(MODEL.parent,)))
    for mode in ("c", "runc"):
        job = service.run_recipe(recipe, params, str(MODEL), launch_mode=mode)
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
        checked = validate(MODEL, recipe, params, {path.name: path})[path.name]
        assert list(checked["measured"].values()) == pytest.approx(expected, rel=2e-6, abs=1e-6)
        rejected = service.run_recipe(recipe, {**params, **degenerate}, str(MODEL), launch_mode=mode)
        assert rejected["status"] == "failed"
        negative = service.jobs.get(rejected["job_id"])["process"]
        assert negative["launch_mode"] == mode and not negative["graphics"]
        assert negative["returncode"] == 0 and not negative["timed_out"] and not negative["diagnostics"]
        assert rejected["error"]["message"] == "Missing or empty artifact: " + recipe + ".csv"
        assert not any(a["verification"] == "verified" for a in rejected["artifacts"])
        assert not (tmp_path / "jobs" / rejected["job_id"] / (recipe + ".csv")).exists()
        assert MODEL.read_bytes() == before


def test_native_geometry_matrix():
    import json
    from itertools import product

    data = MODEL.parents[3] / "docs/decisions/evidence/a08-geometry"
    with (data / "observations.csv").open(encoding="utf8", newline="") as source:
        rows = list(csv.DictReader(source))
    clients = json.loads((data / "clients.json").read_bytes())
    sources = json.loads((data / "sources.json").read_bytes())
    assert {r["case"] for r in rows} == {"points"} | {
        r["case"] for r in sources["previous"] + sources["additional"]}
    assert len(sources["previous"]) == 19 and len(sources["additional"]) == 3
    assert len(rows) == 200 and len({r["job_id"] for r in rows + clients}) == 204
    keys = ("recipe", "version", "mode", "status")
    observed = {tuple(r[k] for k in keys) for r in rows if r["case"] == "points"}
    versions = [f"4.{n}.0.1" for n in range(10, 14)]
    assert observed == set(product(CASES, versions, ("c", "runc"), ("passed", "rejected")))
    hashes = {}
    for r in rows:
        recipe = r["recipe"]
        params = json.loads(r["params"])
        assert set(params) == set(INPUTS[recipe])
        if r["status"] == "rejected":
            assert not r["csv_sha256"] and r["reason"] and not r["values"]
            if r["case"] != "points":
                assert r["case"] in ("example-01", "shell-2-d44") and recipe == "tetra_signed_volume"
            continue
        assert r["status"] == "passed" and not r["reason"]
        key = r["case"], recipe, tuple(params[k] for k in INPUTS[recipe])
        assert len(r["csv_sha256"]) == 64 and hashes.setdefault(key, r["csv_sha256"]) == r["csv_sha256"]
        values = json.loads(r["values"])
        assert len(values) == len(VALUES[recipe]) and all(map(math.isfinite, values))
        if r["case"] == "points":
            assert values == pytest.approx(CASES[recipe][1])
        if r["case"] in ("example-01", "shell-2-d44") and recipe == "point_plane_distance":
            assert values[0] == 0.0
    assert sum(r["status"] == "rejected" for r in rows) == 34
    assert {r["recipe"] for r in clients} == set(CASES)
    assert {r["profile"] for r in clients} == {"compact", "full"}
    for r in clients:
        name = r["recipe"]
        key = "points", name, tuple(r["parameters"][k] for k in INPUTS[name])
        assert r["status"] == "succeeded" and r["sha256"][name + ".csv"] == hashes[key]
