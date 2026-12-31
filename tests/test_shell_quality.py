"""A08 shell quality checks with hand-computable topological and geometric defects."""

import csv
import hashlib
import math
import re
from pathlib import Path

import pytest

from examples.workflows.shell_quality_reference import (
    CORNER,
    DUP,
    EDGE,
    HEADERS,
    WARP,
    geometry_rows,
    reference,
    summarize,
    topology,
    validate,
)
from ls_prepost_mcp.automation.recipes import load_recipe, validate_parameters
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.service import Service

ROOT = Path(__file__).resolve().parents[1]
MODEL = ROOT / "examples/native/quality/shells.k"
PARAMS = {"part_id": 11}
QUERIES = {
    DUP: "重复壳面检测",
    EDGE: "自由边与非流形边",
    CORNER: "壳角点质量",
    WARP: "四边形翘曲",
}


@pytest.mark.parametrize("recipe", HEADERS)
def test_shell_quality_contract(recipe, tmp_path):
    path = ROOT / "src/ls_prepost_mcp/native/recipes" / recipe
    spec, code, *_ = load_recipe(path / "recipe.yaml")
    assert spec.id == recipe and spec.input_kind == "keyword" and spec.contexts == ["batch"]
    assert spec.channel == "scl" and spec.task_id == "A08" and spec.requires_model
    assert spec.l2_case == f"tests/test_shell_quality.py::test_shell_quality_native[{recipe}]"
    assert [(o.name, o.kind) for o in spec.outputs] == [(recipe + ".csv", "csv")]
    assert validate_parameters(spec.parameters, PARAMS) == PARAMS
    assert "{{part_id}}" in code and HEADERS[recipe] in code
    declared = sorted(re.findall(r"\*(\w+)=NULL", code))
    allocated = sorted(re.findall(r"(\w+)=malloc\(", code))
    released = sorted(set(re.findall(r"free\((\w+)\)", code)))
    assert declared == allocated == released
    assert (
        code.index('"validpart_ids"')
        < code.index("if(!found)return;")
        < code.index("SCLInquiryPartTypeU(pid)")
    )
    for invalid in (0, -1, True, 1.5, 2_000_000_001, "11", None):
        with pytest.raises(ValueError):
            validate_parameters(spec.parameters, {"part_id": invalid})
    for bad in ({}, {**PARAMS, "unexpected": 1}):
        with pytest.raises(ValueError):
            validate_parameters(spec.parameters, bad)
    assert set(spec.versions_verified) == {f"4.{n}.0.1" for n in range(10, 14)}
    item = Service(Settings(tmp_path)).find_recipe(QUERIES[recipe], task_id="A08", channel="scl")[0]
    assert item["id"] == item["reference"] == recipe and item["tier"] == "T2"


def rows(recipe):
    return reference(MODEL, recipe, PARAMS)[recipe + ".csv"]


def test_shell_topology_defects():
    pytest.importorskip("ansys.dyna.core")
    duplicates = rows(DUP)
    assert duplicates[:3] == [(101, 11, 4, 101, 3, 1), (205, 11, 4, 101, 3, -1), (307, 11, 4, 101, 3, 1)]
    assert summarize(DUP, duplicates) == {"duplicate_groups": 1, "surplus_faces": 2, "reversed_faces": 1}
    edges = rows(EDGE)
    assert len(edges) == 20
    assert sum(row[3] for row in edges) == 5 * 4 + 4 * 3
    assert (11, 1, 2, 4, 2, 2, 0, 1, 0) in edges and (11, 10, 11, 2, 0, 2, 0, 0, 1) in edges
    assert summarize(EDGE, edges) == {"free_edges": 14, "nonmanifold_edges": 4, "winding_conflicts": 1}


def test_face_cycles_require_matching_edges_and_choose_smallest_eid():
    shells = {
        8: (101, 103, 107, 109),
        7: (109, 107, 103, 101),
        1: (101, 107, 103, 109),
        2: (103, 107, 101),
        4: (101, 103, 107),
    }
    found = {row[0]: row[3:] for row in topology(DUP, 1, shells)}
    assert found == {8: (7, 2, -1), 7: (7, 2, 1), 1: (1, 1, 1), 2: (2, 2, 1), 4: (2, 2, 1)}


def test_shell_corner_and_warpage_defects():
    pytest.importorskip("ansys.dyna.core")
    corners = {r[0]: r[3:] for r in rows(CORNER)}
    assert corners[101] == pytest.approx([90, 90, 1])
    assert corners[409] == pytest.approx([45, 90, math.sqrt(0.5)])
    assert corners[607] == pytest.approx([60, 90, math.sqrt(2 / 3)])
    assert corners[811][2] == pytest.approx(-0.8)
    warp = {r[0]: r[3:] for r in rows(WARP)}
    assert warp[409] == warp[101] == (0, 0, 0)
    assert warp[607] == pytest.approx([60, math.degrees(math.acos(1 / math.sqrt(3))), 60])
    # A concave flat face reverses one split triangle. Its opposite normals give 180 degrees.
    assert warp[811] == pytest.approx([0, 180, 180])


def test_reversed_winding_and_canceled_area():
    points = {1: (3, 0, 0), 2: (4, 0, 0), 3: (4, 1, 1), 4: (3, 1, 0)}
    rings = {1: (1, 2, 3, 4), 2: (1, 4, 3, 2), 3: (2, 3, 4, 1)}
    a, b, c = geometry_rows(WARP, 1, rings, points)
    assert a[3:] == pytest.approx(b[3:])
    assert a[3:] == pytest.approx((c[4], c[3], c[5]))
    a, b, c = geometry_rows(CORNER, 1, rings, points)
    assert a[3:] == pytest.approx(b[3:])
    assert a[3:] == pytest.approx(c[3:])
    points[3] = (4, 1, 0)
    with pytest.raises(ValueError, match="center normal"):
        geometry_rows(CORNER, 1, {1: (1, 3, 2, 4)}, points)


@pytest.mark.parametrize("recipe", HEADERS)
def test_shell_quality_csv(recipe, tmp_path):
    pytest.importorskip("ansys.dyna.core")
    expected = rows(recipe)
    path = tmp_path / (recipe + ".csv")
    with pytest.raises(ValueError):
        reference(MODEL, recipe, {"part_id": 999999})
    if recipe in (CORNER, WARP):
        with pytest.raises(ValueError, match="edge length"):
            reference(MODEL, recipe, {"part_id": 22})
    for edit in (
        "pass",
        "duplicate",
        "missing",
        "wrong_id",
        "wrong_metric",
        "nonfinite",
        "extra_column",
        "header",
    ):
        samples = [list(row) for row in reversed(expected)]
        header = HEADERS[recipe].split(",")
        if edit == "duplicate":
            samples.append(samples[0])
        elif edit == "missing":
            samples.pop()
        elif edit == "wrong_id":
            samples[0][0] = 123456
        elif edit == "wrong_metric":
            samples[0][-1] += 1
        elif edit == "nonfinite":
            samples[0][-1] = float("nan")
        elif edit == "extra_column":
            samples[0].append(1)
        elif edit == "header":
            header[0] = "wrong"
        with path.open("w", newline="", encoding="ascii") as stream:
            writer = csv.writer(stream)
            writer.writerow(header)
            writer.writerows(samples)
        if edit == "pass":
            saved = validate(MODEL, recipe, PARAMS, {path.name: path})[path.name]
            assert saved["row_count"] == len(expected)
            assert saved["sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
        else:
            with pytest.raises(ValueError):
                validate(MODEL, recipe, PARAMS, {path.name: path})


@pytest.mark.native
@pytest.mark.parametrize("recipe", HEADERS)
def test_shell_quality_native(recipe, tmp_path, pytestconfig):
    if not pytestconfig.getoption("--run-native", default=False):
        pytest.skip("Shell quality requires --run-native")
    exe = pytestconfig.getoption("--native-executable")
    if not exe:
        if pytestconfig.getoption("--native-strict"):
            pytest.fail("Select an LS-PrePost executable")
        pytest.skip("Select an LS-PrePost executable")
    before = MODEL.read_bytes()
    service = Service(Settings(tmp_path, Path(exe), allowed_roots=(MODEL.parent,)))
    bad = {"part_id": 22 if recipe in (CORNER, WARP) else 999999}
    for mode in ("c", "runc"):
        job = service.run_recipe(recipe, PARAMS, str(MODEL), launch_mode=mode)
        assert job["status"] == "succeeded", job["error"]
        assert job["data"]["recipe"]["parameters"] == PARAMS
        process = service.jobs.get(job["job_id"])["process"]
        assert process["launch_mode"] == mode and not process["graphics"]
        assert process["returncode"] == 0 and not process["timed_out"] and not process["diagnostics"]
        (artifact,) = job["artifacts"]
        path = Path(artifact["path"]).resolve(strict=True)
        assert path.parent == tmp_path / "jobs" / job["job_id"]
        assert artifact["kind"] == "csv" and artifact["verification"] == "verified"
        checked = validate(MODEL, recipe, PARAMS, {path.name: path})[path.name]
        assert checked["sha256"] == artifact["sha256"] and checked["row_count"] == len(rows(recipe))
        rejected = service.run_recipe(recipe, bad, str(MODEL), launch_mode=mode)
        assert rejected["status"] == "failed"
        negative = service.jobs.get(rejected["job_id"])["process"]
        assert negative["launch_mode"] == mode and not negative["graphics"]
        assert negative["returncode"] == 0 and not negative["timed_out"] and not negative["diagnostics"]
        assert rejected["error"]["message"] == "Missing or empty artifact: " + recipe + ".csv"
        assert not any(a["verification"] == "verified" for a in rejected["artifacts"])
        assert not (tmp_path / "jobs" / rejected["job_id"] / (recipe + ".csv")).exists()
        assert MODEL.read_bytes() == before


def test_require_linear_shells_and_normalize_triangle_padding(tmp_path):
    pytest.importorskip("ansys.dyna.core")
    text = MODEL.read_text(encoding="ascii")
    model = tmp_path / "edited.k"
    tri = "".join(f"{x:8d}" for x in (409, 11, 2, 1, 5, 5))
    assert tri in text
    model.write_text(text.replace(tri, tri[:-8] + f"{0:8d}"), encoding="ascii")
    assert reference(model, EDGE, PARAMS)[EDGE + ".csv"] == rows(EDGE)
    for replacement, diagnostic in (
        (tri + f"{9:8d}", "linear shells"),
        (tri[:-8] + f"{1:8d}", "Invalid shell"),
        (tri[:-8] + f"{9999:8d}", "Invalid shell"),
    ):
        model.write_text(text.replace(tri, replacement), encoding="ascii")
        with pytest.raises(ValueError, match=diagnostic):
            reference(model, DUP, PARAMS)
