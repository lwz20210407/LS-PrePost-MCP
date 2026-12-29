"""P09 host audit boundaries and both MCP profiles. No executable or native opt-in."""

import asyncio

import pytest

from examples.workflows.engineering_request import call, connect
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.service import Service
from tests.test_model_audit_recipe import mixed

try:
    import ansys.dyna.core  # noqa: F401
except ModuleNotFoundError:
    HAS_SDK = False
else:
    HAS_SDK = True


def _model(folder, text=b""):
    path = folder / "part.k"
    path.write_bytes(mixed().replace(b"*END", text + b"*END"))
    return path


def _check(service, path, **kwargs):
    return JobResult.model_validate(service.check_model(str(path), **kwargs))


def _states(job):
    states = {c.name: c.status for c in job.checks}
    assert len(states) == len(job.checks)
    return states


@pytest.mark.parametrize("thresholds", [
    {"jacobian": 0.1}, {"area": True}, {"length": "1"}, {"length": float("nan")},
    {"area": float("inf")}, {"length": 10**400}, {"aspect_ratio": .99}, {"area": -1.0},
    {"warpage_deg": 181}, {"min_scaled_jacobian": -1.1}, {"min_angle_deg": 120, "max_angle_deg": 60},
])
def test_invalid_limits_rejected_before_contact_or_keyword_dispatch(tmp_path, monkeypatch, thresholds):
    service = Service(Settings(tmp_path))
    source = _model(tmp_path)
    raw = source.read_bytes()
    monkeypatch.setattr(service, "run_recipe", lambda *a, **kw: pytest.fail("invalid threshold reached dispatch"))
    for flags in ({}, {"native_contact": True}, {"native_keyword_check": True}):
        result = _check(service, source, thresholds=thresholds, **flags)
        assert result.status == "failed" and not result.execution_accepted
        assert "threshold" in result.error["message"].lower()
        assert not result.artifacts and source.read_bytes() == raw


@pytest.mark.parametrize(("kw", "state"), [
    ({"area": 1.0}, "passed"), ({"area": 1.1}, "failed"), ({"length": 1.0}, "missing"),
    ({"area": 1.1, "length": 1.0}, "failed"),
])
def test_applied_missing_and_exceeded_thresholds_remain_distinct(tmp_path, kw, state):
    job = _check(Service(Settings(tmp_path)), _model(tmp_path), thresholds=kw)
    if not HAS_SDK:
        assert job.status == "succeeded" and job.check_status == "missing"
        assert job.data["thresholds_not_applied"] == sorted(kw)
        assert not job.data["complete"] and _states(job)["caller_quality_limits"] == "missing"
        return
    assert job.status == "succeeded" and job.check_status == state
    assert _states(job)["caller_quality_limits"] == state
    assert job.data["thresholds_not_applied"] == (["length"] if "length" in kw else [])
    assert job.data["complete"] == ("length" not in kw)
    assert job.data["threshold_violations"] == int(kw.get("area", 0) > 1)
    if state == "failed":
        assert job.data["quality"]["shells"]["area"]["failing_ids"] == [501]
    assert not job.data["errors"] and _states(job)["objective_defects"] == "passed"


def test_mesh_skip_rejects_requested_quality_limits(tmp_path):
    service = Service(Settings(tmp_path))
    source = _model(tmp_path)
    assert _check(service, source, include_mesh=False, thresholds={"area": 1}).status == "failed"
    clean = _check(service, source, include_mesh=False, coincident_tolerance=0)
    assert clean.status == "succeeded" and _states(clean)["quality_coverage"] == "not_applicable"


def test_unused_material_does_not_pass_or_invent_objective_defects(tmp_path):
    job = _check(Service(Settings(tmp_path)), _model(tmp_path, b"*MAT_ELASTIC\n901,1,1000,.3\n"))
    if not HAS_SDK:
        assert "material" in job.data["references"]["unverified_kinds"]
        assert _states(job)["unused_definitions"] == job.check_status == "missing"
        return
    assert job.data["references"]["unused"]["material"] == [901]
    assert job.status == "succeeded" and job.check_status == "failed"
    assert _states(job)["unused_definitions"] == "failed" and not job.data["errors"]


@pytest.mark.parametrize("same_block", [False, True])
def test_duplicate_node_definition_preserves_diagnostics_and_skips_ambiguous_mesh(tmp_path, same_block):
    extra = b"*NODE\n301,10,20,30\n" if not same_block else b"*NODE\n701,0,0,0\n701,1,0,0\n"
    path = _model(tmp_path, extra + b"*MAT_ELASTIC\n901,1,1000,.3\n")
    job = _check(Service(Settings(tmp_path)), path, thresholds={"area": 1.5})
    assert job.status == "succeeded" and job.check_status == "failed"
    assert not job.data["ok"] and not job.data["complete"]
    assert job.data["references"]["unused"]["material"] == ([901] if HAS_SDK else [])
    assert _states(job)["unused_definitions"] == ("failed" if HAS_SDK else "missing")
    assert job.data["references"]["duplicates"] == 1
    dup, = [entry for entry in job.data["errors"] if entry["kind"] == "duplicate_ids"]
    record, = dup["sample"]
    assert record["kind"] == "node" and record["id"] == (701 if same_block else 301)
    assert len(record["sites"]) == 2
    for site in record["sites"]:
        assert site["file"] == str(path) and site["line"] > 0
        assert path.read_text().splitlines()[site["line"] - 1].strip().startswith(str(record["id"]))
    assert _states(job)["defect:duplicate_ids"] == "failed"
    assert _states(job)["quality_coverage"] == _states(job)["coincident_nodes"] == "missing"
    assert _states(job)["caller_quality_limits"] == "missing"
    assert job.data["quality"]["coincident_nodes"]["count"] is None
    assert "shells" not in job.data["quality"]
    assert any(n["check"] == "mesh_quality" and "duplicate" in n["reason"].lower() for n in job.data["not_executed"])


def test_multiple_duplicate_ids_keep_all_physical_sites_including_valid_blocks(tmp_path):
    path = _model(tmp_path, b"*NODE\n301,0,0,0\n701,1,0,0\n301,1,1,0\n701,0,1,0\n701,0,0,1\n")
    job = _check(Service(Settings(tmp_path)), path)
    duplicate, = [e for e in job.data["errors"] if e["kind"] == "duplicate_ids"]
    assert duplicate["count"] == 2
    assert {s["id"]: len(s["sites"]) for s in duplicate["sample"]} == {301: 3, 701: 3}
    assert not job.data["mesh_checked"] and not job.data["complete"]


def test_readable_ungraded_beam_is_a_coverage_gap(tmp_path):
    from tests.test_beam_quality_contract import beam_deck

    path, _ = beam_deck(tmp_path, elform="6")
    job = _check(Service(Settings(tmp_path)), path)
    assert not job.data["complete"] and job.check_status == "missing"
    assert job.data["quality"]["unsupported_quality"]
    assert _states(job)["quality_coverage"] == "missing"
    assert _states(job)["all_blocks_read"] == "passed"


@pytest.mark.parametrize("profile", ["full", "compact"])
def test_host_only_stdio_reports_invalid_missing_exceeded_and_duplicate_ids(tmp_path, profile):
    pytest.importorskip("mcp")

    async def exercise():
        work = tmp_path / "stdio"
        work.mkdir()
        path = _model(work)
        async with connect(work, profile) as client:
            for limits in ({"jacobian": .2}, {"area": True}, {"min_angle_deg": 140, "max_angle_deg": 20}):
                job = JobResult.model_validate(await call(client, profile, "check_model", model=str(path), thresholds=limits))
                assert job.status == "failed" and "threshold" in job.error["message"].lower()
            for limits, status in [({"area": 1.5}, "failed"), ({"length": 1}, "missing"), ({"area": 1}, "passed")]:
                job = JobResult.model_validate(await call(client, profile, "check_model", model=str(path), thresholds=limits))
                assert job.status == "succeeded" and job.check_status == (status if HAS_SDK else "missing")
                if not HAS_SDK:
                    assert _states(job)["unused_definitions"] == _states(job)["caller_quality_limits"] == "missing"
            _model(work, b"*NODE\n301,10,20,30\n")
            job = JobResult.model_validate(await call(client, profile, "check_model", model=str(path)))
            assert _states(job)["defect:duplicate_ids"] == "failed" and not job.data["complete"]
        assert not list(work.rglob("engine-result.json"))

    asyncio.run(exercise())
