"""P09. One recipe call retains independent host findings and native Keyword Check evidence."""

import asyncio
import hashlib
import json
import os
from pathlib import Path

import pytest

from examples.workflows import solid_keyword_audit as public
from examples.workflows.engineering_request import call, connect
from examples.workflows.fixture_roundtrip import fixture
from ls_prepost_mcp.automation import model_audit as audit
from ls_prepost_mcp.automation.recipes import ROOT, load_recipe
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.jobs import atomic_json
from ls_prepost_mcp.service import Service
from tests.test_keyword_check_recipe import fake_script

RECIPE = ROOT / "model_audit" / "recipe.yaml"
LIMITS = dict(area=1.5, volume=.5)


def mixed(extra=None):
    """Append a unit square (501) and a right unit tetrahedron (601) to the impact solids."""
    rows = ["*PART", "square", "         3         2         1",
            "*SECTION_SHELL", "         2         2", "       0.5       0.5       0.5       0.5",
            "*PART", "tetrahedron", "         4         3         1", "*SECTION_SOLID", "         3        10",
            "*NODE"]
    points = {301: (30, 0, 0), 302: (31, 0, 0), 303: (31, 1, 0), 304: (30, 1, 0),
              401: (40, 0, 0), 402: (41, 0, 0), 403: (40, 1, 0), 404: (40, 0, 1)}
    if extra is not None:
        points[701] = (30, 0, extra)
    rows += [f"{uid:8d}" + "".join(f"{x:16.8f}" for x in pt) for uid, pt in points.items()]
    rows += ["*ELEMENT_SHELL", "".join(f"{n:8d}" for n in (501, 3, 301, 302, 303, 304)),
             "*ELEMENT_SOLID", "".join(f"{n:8d}" for n in (601, 4, 401, 402, 403, 404, 404, 404, 404, 404))]
    if extra is not None:
        rows += ["*MAT_ELASTIC", "       901  7.85e-09  200000.0      0.29"]
    return fixture().replace(b"*END", ("\n".join(rows) + "\n*END").encode("ascii"))


def check_mixed(data, *, dirty):
    quality = data["check_model"]["quality"]
    report = data["model_audit"]
    assert quality["nodes"] == (86 if dirty else 85)
    assert quality["solids"]["hexahedra"]["count"] == 24
    assert quality["solids"]["tetrahedra"]["count"] == quality["shells"]["count"] == 1
    assert quality["solids"]["tetrahedra"]["volume"]["min"] == pytest.approx(1 / 6)
    assert quality["shells"]["area"]["min"] == 1.
    assert data["check_model"]["read_only"] and report["read_only"] and not report["solver_validated"]
    assert data["keyword_check"]["model_sha256"] == report["model_sha256"]
    assert report["complete"], report["coverage_gaps"]
    if not dirty:
        assert report["coincident_nodes"]["mode"] == "exact" and report["coincident_nodes"]["count"] == 0
        assert not report["caller_thresholds"] and "threshold" not in quality["shells"]["area"]
        assert report["threshold_violations"] == 0 and not report["issues"]
        return
    assert report["coincident_nodes"]["pairs"] == [dict(a=301, b=701, distance=0.)]
    assert report["caller_thresholds"] == LIMITS and report["threshold_violations"] == 2
    assert quality["shells"]["area"]["failing_ids"] == [501]
    assert quality["solids"]["tetrahedra"]["volume"]["failing_ids"] == [601]
    assert data["check_model"]["references"]["unused"]["material"] == [901]
    assert {(i["kind"], i["entity_id"]) for i in report["issues"] if i["source"] == "check_model"} == {
        ("threshold_exceeded", 501), ("threshold_exceeded", 601), ("unused_definition", 901),
        ("coincident_nodes", 301)}
    assert any(i["source"] == "keyword_check" and i["entity_id"] == 901 for i in report["issues"])


@pytest.mark.parametrize("values", [
    dict(thresholds=dict(area=True)), dict(thresholds=dict(volume="1")), dict(thresholds=dict(jacobian=.1)),
    dict(thresholds=dict(min_angle_deg=135, max_angle_deg=90)), dict(thresholds=dict(aspect_ratio=.5)),
    dict(coincident_tolerance=0), dict(coincident_tolerance=False), dict(coincident_tolerance=-1.),
    dict(coincident_tolerance=float("nan")), dict(coincident_tolerance=float("inf")), dict(repair=True),
])
def test_model_audit_rejects_ambiguous_parameters_before_program_or_native_launch(tmp_path, values, monkeypatch):
    service = Service(Settings(tmp_path))
    monkeypatch.setattr(service, "run_script", lambda *a, **kw: pytest.fail("Invalid preflight launched a job"))
    with pytest.raises(ValueError):
        service.run_recipe("model_audit", values, model=str(tmp_path / "missing.k"))
    assert not service.jobs.root.exists()


def test_model_audit_preserves_signed_limits_and_no_defaults(tmp_path):
    spec, code, *_ = load_recipe(RECIPE)
    assert code.splitlines() == audit.COMMANDS and spec.task_id == "P09" and spec.contexts == ["batch"]
    assert spec.l2_case == "tests/test_model_audit_recipe.py::test_model_audit_native"
    service = Service(Settings(tmp_path))
    row, = service.find_recipe("model_audit", task_id="P09", include_candidates=True, limit=1)
    assert row["reference"] == "model_audit" and not row["parameters"].get("required")


@pytest.mark.parametrize("distance,tolerance,expected", [
    (0., None, 1), (1e-5, None, 0), (1e-5, 1e-4, 1), (1e-5, 1e-6, 0), (1e-5, 1e-100, None),
])
def test_model_audit_exact_and_requested_tolerance_are_distinct(tmp_path, distance, tolerance, expected):
    pytest.importorskip("ansys.dyna.core")
    path = tmp_path / "mixed.k"
    path.write_bytes(mixed(distance))
    params = {} if tolerance is None else dict(coincident_tolerance=tolerance)
    plan = audit.prepare(Service(Settings(tmp_path)), str(path), params, load_recipe(RECIPE)[1])
    pairs = plan["coincident_nodes"]
    assert pairs["count"] == expected and pairs["tolerance"] == tolerance
    if expected:
        assert [(p["a"], p["b"]) for p in pairs["pairs"]] == [(301, 701)]
    if expected is None:
        assert pairs["mode"] == "unchecked" and "grid range" in pairs["reason"]


def test_model_audit_dense_exact_groups_limit_memory_and_report_truncation(tmp_path):
    path = tmp_path / "dense.k"
    rows = [f"{i:8d}{0.0:16.8f}{-0.0:16.8f}{0.0:16.8f}" for i in range(1, 2001)]
    raw = ("*KEYWORD\n*NODE\n" + "\n".join(rows) + "\n*END\n").encode("ascii")
    path.write_bytes(raw)
    service = Service(Settings(tmp_path))
    program = load_recipe(RECIPE)[1]
    exact = audit.prepare(service, str(path), {}, program)
    pairs = exact["coincident_nodes"]
    assert pairs == exact["host"].data["quality"]["coincident_nodes"]
    assert pairs["mode"] == "exact" and pairs["count"] == 1_999_000
    assert pairs["truncated"] is True and len(pairs["pairs"]) == 200
    assert pairs["pairs"][0] == dict(a=1, b=2, distance=0)
    close = audit.prepare(service, str(path), {"coincident_tolerance": 1.e-6}, program)
    problem = close["coincident_nodes"]
    assert problem == close["host"].data["quality"]["coincident_nodes"]
    assert problem["mode"] == "unchecked" and problem["tolerance"] == 1.e-6
    assert problem["count"] is None and not problem["pairs"] and problem["truncated"] is False
    assert "budget" in problem["reason"] and not close["host"].data["complete"]
    assert path.read_bytes() == raw


@pytest.mark.parametrize("fault", [None, "change", "timeout", "count", "warning", "ungraded", "unknown_limit"])
def test_model_audit_one_call_separate_host_and_native_checks(tmp_path, monkeypatch, fault):
    pytest.importorskip("ansys.dyna.core")
    service = Service(Settings(tmp_path))
    model = tmp_path / "input.k"
    model.write_bytes(mixed(0.))
    calls = []

    def execute(language, code, **kwargs):
        calls.append(code)
        assert language == "cfile" and code.splitlines() == audit.COMMANDS and kwargs["model"] == str(model)
        result = fake_script(service, model, "timeout" if fault == "timeout" else None)
        if fault != "warning":
            (service.jobs.root / result["job_id"] / "lspost.msg").write_bytes(b"Finished reading model\n")
        result["data"]["counts"] = dict(nodes=86, elements=25 if fault == "count" else 26, states=1)
        if fault == "change":
            model.write_bytes(model.read_bytes() + b"$ changed during execution\n")
        return result

    monkeypatch.setattr(service, "run_script", execute)
    if fault == "ungraded":
        original = service.check_model

        def ungraded(*args, **kwargs):
            result = original(*args, **kwargs)
            result["data"]["quality"]["not_graded"] = [dict(kind="unknown_shape")]
            return result

        monkeypatch.setattr(service, "check_model", ungraded)
    limits = dict(LIMITS, length=2) if fault == "unknown_limit" else LIMITS
    result = service.run_recipe("model_audit", dict(thresholds=limits, coincident_tolerance=1e-6), model=str(model))
    job = JobResult.model_validate(result)
    assert len(calls) == 1 and "check_model" in job.data
    if fault in ("timeout", "change"):
        assert job.status == "failed" and "model_audit" not in job.data and "keyword_check" not in job.data
        assert job.artifacts[0].verification == "unverified"
    elif fault:
        assert not job.data["model_audit"]["complete"] and job.data["model_audit"]["coverage_gaps"]
    else:
        assert job.execution_accepted and job.check_status == "failed"
        check_mixed(job.data, dirty=True)
        assert model.read_bytes() == mixed(0.)


async def exercise(root, executable, source=None):
    work = root / "work"
    work.mkdir()
    for profile in ("full", "compact"):
        dirty = profile == "compact"
        model = work / (profile + ".k")
        content = mixed(0. if dirty else None)
        model.write_bytes(content)
        async with connect(work, profile, executable) as session:
            recipe, = await call(session, profile, "find_recipe", query="model_audit", task_id="P09",
                                 include_candidates=True, limit=1)
            assert recipe["reference"] == "model_audit"
            params = dict(thresholds=LIMITS, coincident_tolerance=1e-6) if dirty else {}
            reply = await call(session, profile, "run_recipe", recipe="model_audit", model=str(model), parameters=params)
            atomic_json(root / (profile + ".json"), reply)
            job = JobResult.model_validate(reply)
            assert job.execution_accepted, job.error
            assert job.check_status == ("failed" if dirty else "passed")
            check_mixed(job.data, dirty=dirty)
            assert job.data["model_audit"]["model_sha256"] == hashlib.sha256(content).hexdigest()
            assert model.read_bytes() == content
            assert json.loads((work / "jobs" / job.job_id / "recipe-result.json").read_bytes()) == reply
    if source is None:
        return
    variants = public.variants(source.read_bytes())
    async with connect(work, "compact", executable) as session:
        for name, raw in variants.items():
            model = work / (name + ".k")
            model.write_bytes(raw)
            reply = await call(session, "compact", "run_recipe", recipe="model_audit", model=str(model),
                               parameters=dict(thresholds=dict(aspect_ratio=1.5), coincident_tolerance=1e-6))
            atomic_json(root / (name + ".json"), reply)
            job = JobResult.model_validate(reply)
            assert job.execution_accepted, job.error
            report = job.data["model_audit"]
            assert report["model_sha256"] == public.PINS[name] and model.read_bytes() == raw
            public.host_findings(name, model, dict(operation="check_model", status="succeeded", data=job.data["check_model"]))
            version = job.data["keyword_check"]["file_version"]
            observed = public.inspect_job(name, work / "jobs" / job.job_id, version)
            assert observed["report_sha256"] == job.data["keyword_check"]["report_sha256"]
            assert job.check_status == ("passed" if name == "clean" else "failed")
            assert bool(report["issues"]) == (name != "clean")
    assert hashlib.sha256(source.read_bytes()).hexdigest() == public.PINS["clean"]


@pytest.mark.native
def test_model_audit_native(pytestconfig):
    """Set LSPP_P09_PUBLIC_SOLID to the reviewed PyDYNA source for eight additional real-model checks."""
    if not pytestconfig.getoption("--run-native"):
        pytest.skip("P09 requires explicit --run-native")
    executable = pytestconfig.getoption("--native-executable")
    if not executable:
        unavailable = pytest.fail if pytestconfig.getoption("--native-strict") else pytest.skip
        unavailable("Use --native-executable")
    root = pytestconfig._native_root / "model-audit"
    root.mkdir()
    public_source = os.environ.get("LSPP_P09_PUBLIC_SOLID")
    asyncio.run(exercise(root, Path(executable), Path(public_source) if public_source else None))
