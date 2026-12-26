"""A08 distinguish topology from proximity, and bind hardware reports to templates."""
import hashlib
import json
from pathlib import Path

import pytest

from examples.workflows.mesh_reference import interface_rows
from ls_prepost_mcp.automation.recipes import ROOT
from tests.test_part_set_recipes import INTERFACES, MODEL


def test_coincident_nodes_do_not_join_parts_and_ties_use_lower_user_id():
    xyz = {11: [0, 0, 0], 19: [1, 0, 0], 29: [1, 1, 0], 31: [0, 1, 0],
           45: [0, 0, 0], 53: [-1, 0, 0], 67: [-1, 1, 0], 73: [0, 1, 0]}
    mesh = {1: {(2, 101): (11, 19, 29, 31)}, 2: {(2, 105): (45, 53, 67, 73)}}
    rows = interface_rows(mesh, xyz, "part_joint_nodes", dict(first_id=1, second_id=2))
    assert len(rows) == 8 and not any(r[-1] for r in rows)
    assert interface_rows(mesh, xyz, "node_part_nearest", dict(node_id=11, part_id=2)) == [
        (11, 2, 45, 0, 0, 0, 0)]
    xyz[45] = [0, .5, 0]
    assert interface_rows(mesh, xyz, "node_part_nearest", dict(node_id=45, part_id=1)) == [
        (45, 1, 11, 0, -.5, 0, .5)]
    with pytest.raises(ValueError, match="different"):
        interface_rows(mesh, xyz, "part_joint_nodes", dict(first_id=2, second_id=2))


def test_triangles_do_not_acquire_extra_edges_or_incidence_from_repeated_corners():
    mesh = {1: {(2, 17): (10, 20, 30, 30), (2, 18): (20, 40, 30, 30)}}
    xyz = {10: [0, 0, 0], 20: [3, 0, 0], 30: [0, 4, 0], 40: [3, 4, 0]}
    assert interface_rows(mesh, xyz, "part_node_valence", dict(part_id=1)) == [
        (10, 1, 1), (20, 1, 2), (30, 1, 2), (40, 1, 1)]
    assert interface_rows(mesh, xyz, "shell_edge_metrics", dict(part_id=1)) == [
        (17, 1, 3, 3., 5., 12.), (18, 1, 3, 3., 5., 12.)]


def test_exact_template_matrix_and_model_hashes():
    folder = Path(__file__).resolve().parents[1] / "docs/decisions/evidence/a08-interfaces"

    def read(name):
        return json.loads((folder / name).read_bytes())

    def lf(path):
        return hashlib.sha256(path.read_text(encoding="utf8").encode()).hexdigest()

    evidence = read("native.json")
    assert lf(MODEL) == evidence["fixture_lf"]
    guards = read("../a08-part-guards/native.json")
    current = evidence["templates_lf"].copy()
    for name in ("shell_edge_metrics", "part_node_valence"):
        assert current[name] == guards["previous_templates_lf"][name]
        current[name] = guards["templates_lf"][name]
    assert current == {k: lf(ROOT / k / "template.scl") for k in INTERFACES}
    matrix = {(f"4.{v}.0.1", k, m, s) for v in range(10, 14) for k in INTERFACES
              for m in ("c", "runc") for s in ("failed", "succeeded")}
    assert len({j["job_id"] for j in evidence["jobs"]}) == len(evidence["jobs"]) == len(matrix)
    for job in evidence["jobs"]:
        matrix.remove((job["version"], job["recipe"], job["mode"], job["status"]))
        assert (999999 in job["parameters"].values()) == (job["status"] == "failed")
    sources = {m["case"]: m["sha256"] for m in read("../a08-part-sets/models.json")["cases"]}
    runs = read("models.json")
    assert len(runs) == len({r["job"] for r in runs}) == 93
    assert len({r["case"] for r in runs}) == 13 and sum(r["rows"] for r in runs) == 409516
    assert all(r["verified"] and r["status"] == "succeeded" and r["source_sha256"] == sources[r["case"]]
               for r in runs)
    assert {(r["file_version"], r["recipe"]) for r in runs} == {
        (f"4.{v}.0.1", k) for v in range(10, 14) for k in INTERFACES}
