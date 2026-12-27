"""A08 measurement recipe schema, discovery and real batch acceptance on a plate."""

import csv
import hashlib
import json
import math
import os
from pathlib import Path

import pytest

from ls_prepost_mcp.automation.recipes import ROOT, load_recipe, validate_parameters
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.service import Service

SOURCE = Path(__file__).resolve().parents[1] / "examples/native/macro_pick/plate.k"


def test_public_measurements_match_both_templates_and_input_coordinates():
    evidence = SOURCE.parents[3] / "docs/decisions/evidence/a08-measurements"
    cases = {c["case"]: c for c in json.loads((evidence / "models.json").read_bytes())["cases"]}
    report = json.loads((evidence / "observations.json").read_bytes())
    versions = {f"4.{v}.0.1" for v in range(10, 14)}
    recipes = {"mesh_bounds", "node_distance"}
    assert len(cases) == 6 and set(report["templates_lf"]) == recipes
    for name in recipes:
        spec, *_ = load_recipe(ROOT / name / "recipe.yaml")
        assert set(spec.versions_verified) == versions | {"4.14.0.1"}
        template = (ROOT / name / "template.scl").read_text(encoding="utf8")
        assert hashlib.sha256(template.encode()).hexdigest() == report["templates_lf"][name]
    assert {batch["version"] for batch in report["c_nographics"]} == versions
    jobs = set()
    for batch in report["c_nographics"]:
        assert {r["end_id"] for r in batch["rejected"]} == {5, 19999999}
        pairs = {(key, name) for key in cases for name in recipes}
        for r in batch["observations"]:
            pairs.remove((r["case"], r["recipe"]))
            case = cases[r["case"]]
            if r["recipe"] == "node_distance":
                a, b = (case[k]["xyz"] for k in ("node", "node2"))
                expected = [y - x for x, y in zip(a, b, strict=True)] + [math.dist(a, b)]
            else:
                expected = case["bounds"]["min"] + case["bounds"]["max"]
            assert r["values"] == pytest.approx(expected, rel=2e-6, abs=1e-7)
        assert not pairs
        for r in batch["observations"] + batch["rejected"]:
            assert r["job_id"] not in jobs
            jobs.add(r["job_id"])
    assert len(jobs) == 56


@pytest.mark.parametrize("query,expected", [
    ("节点距离", "node_distance"), ("node distance", "node_distance"), ("测距", "node_distance"),
    ("mesh bounds", "mesh_bounds"), ("包围盒", "mesh_bounds"), ("bounding box", "mesh_bounds"),
])
def test_measurement_discovery_without_installation(tmp_path, query, expected):
    hit = Service(Settings(tmp_path)).find_recipe(query, task_id="A08", channel="scl")[0]
    assert hit["id"] == hit["reference"] == expected and hit["tier"] == "T2"
    assert hit["contexts"] == ["batch"] and hit["requires_model"] and hit["input_kind"] == "keyword"
    assert hit["execution_modes"]["runc"]["status"] == "unverified"
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("bad", [True, 0, -7, 2000000001, 3.25, "79", None])
def test_distance_requires_two_user_ids(bad):
    spec, *_ = load_recipe(ROOT / "node_distance/recipe.yaml")
    with pytest.raises(ValueError):
        validate_parameters(spec.parameters, {"start_id": bad, "end_id": 137})
    with pytest.raises(ValueError):
        validate_parameters(spec.parameters, {"start_id": 79})
    with pytest.raises(ValueError):
        validate_parameters(spec.parameters, {"start_id": 79, "end_id": 137, "convert": "mm"})


@pytest.mark.native
@pytest.mark.parametrize("recipe", ["mesh_bounds", "node_distance"])
def test_measurement_recipe(tmp_path, pytestconfig, recipe):
    if not pytestconfig.getoption("--run-native"):
        pytest.skip("Measurement recipes require explicit --run-native")
    executable = pytestconfig.getoption("--native-executable") or os.environ.get("LSPP_ENGINE_EXECUTABLE")
    if not executable:
        if pytestconfig.getoption("--native-strict"):
            pytest.fail("Explicit LS-PrePost executable required")
        pytest.skip("Select an LS-PrePost executable")
    service = Service(Settings(tmp_path, Path(executable), allowed_roots=(SOURCE.parent,)))
    params = {} if recipe == "mesh_bounds" else {"start_id": 137, "end_id": 11}
    before = SOURCE.read_bytes()
    r = service.run_recipe(recipe, params, str(SOURCE))
    assert r["status"] == "succeeded" and r["operation"] == "run_recipe", r["error"]
    assert r["data"]["recipe"]["parameters"] == params and r["data"]["recipe"]["id"] == recipe
    artifact, = r["artifacts"]
    path = Path(artifact["path"]).resolve(strict=True)
    assert path.is_relative_to(tmp_path) and artifact["verification"] == "verified"
    assert hashlib.sha256(path.read_bytes()).hexdigest() == artifact["sha256"]
    with path.open(encoding="utf8", newline="") as stream:
        row, = csv.DictReader(stream)
    if recipe == "mesh_bounds":
        assert int(row.pop("node_count")) == 4
        assert {k: float(v) for k, v in row.items()} == dict(
            x_min=0, y_min=2, z_min=3, x_max=1, y_max=3, z_max=3)
    else:
        assert int(row.pop("start_id")) == 137 and int(row.pop("end_id")) == 11
        assert {k: float(v) for k, v in row.items()} == pytest.approx(
            dict(dx=-1, dy=-1, dz=0, distance=math.sqrt(2)))
        for other in (137, 1234567):
            rejected = service.run_recipe(recipe, dict(params, end_id=other), str(SOURCE))
            assert rejected["status"] == "failed"
            negative = service.jobs.get(rejected["job_id"])["process"]
            assert negative["launch_mode"] == "c" and not negative["graphics"]
            assert negative["returncode"] == 0 and not negative["timed_out"] and not negative["diagnostics"]
            assert rejected["error"]["message"] == "Missing or empty artifact: distance.csv"
            assert not (tmp_path / "jobs" / rejected["job_id"] / "distance.csv").exists()
            assert not any(a["verification"] == "verified" for a in rejected["artifacts"])
    assert SOURCE.read_bytes() == before
