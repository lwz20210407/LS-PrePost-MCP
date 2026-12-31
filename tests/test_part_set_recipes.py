"""Public discovery and opt-in L2 for part and set recipes.

One ID denotes a node set, a shell set and a part set in this fixture.
"""
import csv
import hashlib
import json
import os
from pathlib import Path

import pytest

from ls_prepost_mcp.automation.recipes import ROOT, load_recipe, validate_parameters
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.service import Service

MODEL = Path(__file__).resolve().parents[1] / "examples/native/part_sets/panels.k"
CASES = {
    "part_bounds": ("部件包围盒", {"part_id": 7}, {
        "part_bounds.csv": ("part_id,node_count,x_min,y_min,z_min,x_max,y_max,z_max,span_x,span_y,span_z",
                            [(7, 4, -1, 0, 2, 0, 1, 2, 1, 1, 0)])}),
    "node_set_stats": ("节点集统计", {"set_id": 31}, {
        "node_set.csv": ("set_id,node_count,mean_x,mean_y,mean_z", [(31, 4, -0.5, 0.5, 2)]),
        "nodes.csv": ("node_id,x,y,z", [(11, -1, 0, 2), (23, 0, 0, 2), (37, 0, 1, 2), (41, -1, 1, 2)])}),
    "shell_set_members": ("壳单元集", {"set_id": 31}, {
        "shell_set.csv": ("element_id,part_id", [(105, 7), (207, 9)])}),
    "part_set_summary": ("部件集清单", {"set_id": 31}, {
        "part_set.csv": ("part_id,type,element_count", [(7, 2, 1), (9, 2, 1)])}),
    "part_connectivity": ("部件连接关系", {"part_id": 9}, {
        "connectivity.csv": ("part_id,type,element_id,node_count,n1,n2,n3,n4,n5,n6,n7,n8",
                             [(9, 2, 207, 4, 23, 53, 67, 37, 0, 0, 0, 0)])}),
    "node_set_overlap": ("节点集交集", {"first_id": 31, "second_id": 35}, {
        "overlap.csv": ("first_id,second_id,first_count,second_count,common_count,union_count,first_only,second_only",
                        [(31, 35, 4, 4, 2, 6, 2, 2)])}),
}

INTERFACES = {
    "part_joint_nodes": ("部件共节点", {"first_id": 7, "second_id": 9}, {
        "part_joint_nodes.csv": ("node_id,in_first,in_second,shared",
                                 [(11, 1, 0, 0), (23, 1, 1, 1), (37, 1, 1, 1),
                                  (41, 1, 0, 0), (53, 0, 1, 0), (67, 0, 1, 0)])}),
    "node_part_nearest": ("最近部件节点", {"node_id": 11, "part_id": 9}, {
        "node_part_nearest.csv": ("node_id,part_id,nearest_id,dx,dy,dz,distance", [(11, 9, 23, 1, 0, 0, 1)])}),
    "shell_edge_metrics": ("壳网格边长", {"part_id": 7}, {
        "shell_edge_metrics.csv": ("element_id,part_id,edges,min_edge,max_edge,perimeter", [(105, 7, 4, 1, 1, 4)])}),
    "part_node_valence": ("节点关联单元数", {"part_id": 9}, {
        "part_node_valence.csv": ("node_id,part_id,incident_elements",
                                  [(23, 9, 1), (37, 9, 1), (53, 9, 1), (67, 9, 1)])}),
}
ALL = CASES | INTERFACES


@pytest.mark.parametrize("recipe", ALL)
def test_part_set_contracts(tmp_path, recipe):
    query, params, files = ALL[recipe]
    service = Service(Settings(tmp_path))
    item = service.find_recipe(query, task_id="A08", channel="scl")[0]
    assert item["id"] == item["reference"] == recipe
    assert item["tier"] == "T2" and item["contexts"] == ["batch"] and item["input_kind"] == "keyword"
    spec, code, _, _ = load_recipe(ROOT / recipe / "recipe.yaml")
    assert {o.name for o in spec.outputs} == files.keys() and all(o.kind == "csv" for o in spec.outputs)
    if recipe in {"part_connectivity", "part_node_valence", "shell_edge_metrics"}:
        assert code.index('"validpart_ids"') < code.index("if(!found)return;") < code.index("SCLInquiryPartTypeU(pid)")
    case = "test_interface_native" if recipe in INTERFACES else "test_part_set_native"
    assert spec.l2_case == f"tests/test_part_set_recipes.py::{case}[{recipe}]"
    for key in params:
        assert "{{" + key + "}}" in code
        for bad in (False, True, -1, 0, 2.5, 2_000_000_001, "31", "7\nexit", None):
            with pytest.raises(ValueError):
                validate_parameters(spec.parameters, {**params, key: bad})
        with pytest.raises(ValueError):
            validate_parameters(spec.parameters, {name: v for name, v in params.items() if name != key})
    with pytest.raises(ValueError):
        validate_parameters(spec.parameters, dict(params, unknown=1))
    assert not list(tmp_path.iterdir())


@pytest.mark.native
@pytest.mark.parametrize("recipe", CASES)
def test_part_set_native(tmp_path, pytestconfig, recipe):
    check_native(tmp_path, pytestconfig, recipe)


@pytest.mark.native
@pytest.mark.parametrize("recipe", INTERFACES)
def test_interface_native(tmp_path, pytestconfig, recipe):
    check_native(tmp_path, pytestconfig, recipe)


def check_native(tmp_path, pytestconfig, recipe):
    if not pytestconfig.getoption("--run-native"):
        pytest.skip("Part and set recipes require --run-native")
    exe = pytestconfig.getoption("--native-executable") or os.environ.get("LSPP_ENGINE_EXECUTABLE")
    if not exe:
        if pytestconfig.getoption("--native-strict"):
            pytest.fail("LS-PrePost executable required")
        pytest.skip("Select an LS-PrePost executable")
    _, params, files = ALL[recipe]
    before = MODEL.read_bytes()
    service = Service(Settings(tmp_path, Path(exe), allowed_roots=(MODEL.parent,)))
    for mode in ("c", "runc"):
        job = service.run_recipe(recipe, params, str(MODEL), launch_mode=mode)
        assert job["status"] == "succeeded", job["error"]
        assert job["data"]["recipe"]["parameters"] == params
        process = service.jobs.get(job["job_id"])["process"]
        assert process["launch_mode"] == mode and not process["graphics"]
        assert process["returncode"] == 0 and not process["timed_out"] and not process["diagnostics"]
        assert len(job["artifacts"]) == len(files)
        remaining = set(files)
        for artifact in job["artifacts"]:
            path = Path(artifact["path"]).resolve(strict=True)
            assert path.parent == tmp_path / "jobs" / job["job_id"]
            assert artifact["kind"] == "csv" and artifact["verification"] == "verified"
            assert hashlib.sha256(path.read_bytes()).hexdigest() == artifact["sha256"]
            remaining.remove(path.name)
            header, expected = files[path.name]
            with path.open(encoding="utf8", newline="") as stream:
                reader = csv.reader(stream)
                assert next(reader) == header.split(",")
                assert sorted(tuple(map(float, row)) for row in reader) == expected
        assert not remaining
        missing = {**params, list(params)[-1]: 999999}
        rejected = service.run_recipe(recipe, missing, str(MODEL), launch_mode=mode)
        assert rejected["status"] == "failed"
        negative = service.jobs.get(rejected["job_id"])["process"]
        assert negative["launch_mode"] == mode and not negative["graphics"]
        assert negative["returncode"] == 0 and not negative["timed_out"] and not negative["diagnostics"]
        assert rejected["error"]["message"] in {"Missing or empty artifact: " + f for f in set(files)}
        assert all(not (tmp_path / "jobs" / rejected["job_id"] / f).exists() for f in set(files))
        assert not any(a["verification"] == "verified" for a in rejected["artifacts"])
        assert MODEL.read_bytes() == before


def test_public_matrix_and_control_runs():
    evidence = MODEL.parents[3] / "docs/decisions/evidence/a08-part-sets"

    def data(name):
        return json.loads((evidence / name).read_text(encoding="utf8"))

    def lf_hash(path):
        return hashlib.sha256(path.read_text(encoding="utf8").encode()).hexdigest()

    cases = data("models.json")["cases"]
    assert len({row["sha256"] for row in cases}) == len(cases) == 23
    versions = {f"4.{i}.0.1" for i in range(10, 14)}
    native = data("native.json")
    assert native["fixture_lf"] == lf_hash(MODEL)
    guards = data("../a08-part-guards/native.json")
    historical = native["templates_lf"]
    assert historical["part_connectivity"] == guards["previous_templates_lf"]["part_connectivity"]
    current = dict(historical, part_connectivity=guards["templates_lf"]["part_connectivity"])
    assert current == {r: lf_hash(ROOT / r / "template.scl") for r in CASES}
    assert native["jobs"].keys() == versions
    jobs = set()
    for recipes in native["jobs"].values():
        assert recipes.keys() == CASES.keys()
        for modes in recipes.values():
            assert modes.keys() == {"c_succeeded", "runc_succeeded", "c_failed", "runc_failed"}
            jobs.update(modes.values())
    assert len(jobs) == 96
    with (evidence / "runs.csv").open(encoding="utf8", newline="") as stream:
        runs = list(csv.DictReader(stream))
    assert len(runs) == len({row["job"] for row in runs}) == 171
    assert {row["case"] for row in runs} == {row["case"] for row in cases}
    assert {row["recipe"] for row in runs} == CASES.keys()
    failures = [row for row in runs if row["status"] != "succeeded"]
    assert len(failures) == 8
    assert {(r["version"], r["mode"], r["case"], r["recipe"], r["status"]) for r in failures} == {
        (v, m, "impact-a", "part_set_summary", "failed") for v in versions for m in ("c", "runc")
    }
    controls = data("ordering.json")
    assert len(controls) == len({r["job"] for r in controls}) == 16
    assert {(r["version"], r["case"]) for r in controls} == {
        (v, c) for v in versions for c in ("swap", "spacer", "fixed", "one-more")
    }
    for row in controls:
        failed = row["case"] == "fixed"
        assert row["status"] == ("failed" if failed else "succeeded")
        assert row["csv"] == ("" if failed else "part_id,type,element_count\n1,3,210\n2,3,480\n")
