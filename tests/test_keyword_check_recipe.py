"""P09 bundled keyword report, including one opt-in MCP test with two independent jobs."""

import asyncio
import hashlib
import json
from datetime import datetime
from pathlib import Path

import pytest

from examples.workflows.engineering_request import call, connect
from examples.workflows.fixture_roundtrip import fixture
from ls_prepost_mcp.automation import keyword_check as k
from ls_prepost_mcp.automation.recipes import ROOT, load_recipe
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import Artifact, JobResult
from ls_prepost_mcp.jobs import atomic_json, fingerprint
from ls_prepost_mcp.service import Service
from tests.test_solid_keyword_audit import report, report414

RECIPE = ROOT / "keyword_check" / "recipe.yaml"


def test_keyword_check_contract_and_invalid_inputs(tmp_path, monkeypatch):
    service = Service(Settings(tmp_path))
    spec, source, _, _ = load_recipe(RECIPE)
    assert source.splitlines() == k.COMMANDS and spec.id == "keyword_check" and spec.channel == "cfile"
    assert spec.input_kind == "keyword" and spec.requires_model and spec.contexts == ["batch"]
    assert spec.l2_case == "tests/test_keyword_check_recipe.py::test_keyword_check_native"
    row, = service.find_recipe("keyword_check", task_id="P09", include_candidates=True, limit=1)
    assert row["reference"] == "keyword_check"
    assert service.find_recipe("keyword_check", task_id="P09", limit=1) == [row] and row["tier"] == "T2"
    assert {r["reference"] for r in service.find_recipe(task_id="P09")} == {"keyword_check", "model_audit"}
    monkeypatch.setattr(service, "run_script", lambda *a, **kw: pytest.fail("Refuse before native execution"))
    for args in ({}, dict(model="x.k", parameters=dict(repair=True)), dict(session_id="no-session"),
                 dict(model="x.k", file_type="d3plot")):
        with pytest.raises(ValueError):
            service.run_recipe("keyword_check", **args)


def test_archived_keyword_recipe_results_are_exact_build_and_mode_specific():
    folder = Path(__file__).resolve().parents[1] / "docs/decisions/evidence/p09-solid-audit"
    raw = (folder / "recipes.json").read_text(encoding="utf8")
    assert hashlib.sha256(raw.encode()).hexdigest() == "566817277cb226f66960b2ebfce5ab531a6d4a66075510d929fdc46764983b81"
    capture = json.loads(raw)
    source = capture["measured_source"]
    assert source["working_tree_dirty"] and source["git_tree"] == "6e57e05ae89f1e36806237deee5f1a5fbffc07ab"
    assert capture["read_only"] and not capture["solver_run"]
    template = source["source_files"]["src/ls_prepost_mcp/native/recipes/keyword_check/template.cfile"]
    spec, code, *_ = load_recipe(RECIPE)
    assert template["sha256_lf"] == hashlib.sha256(code.replace("\r\n", "\n").encode()).hexdigest()
    versions = {f"4.{v}.0.1" for v in range(10, 15)}
    assert set(spec.versions_verified) == versions
    modes = spec.execution_modes
    assert modes["c_nographics"]["status"] == "verified"
    assert modes["c_nographics"]["by_version"] == dict.fromkeys(versions, "verified")
    assert modes["runc"]["status"] == "unverified" and not modes["runc"].get("by_version")
    runs = capture["runs"]
    assert len(runs) == 10 and {(r["file_version"], r["profile"]) for r in runs} == {
        (v, profile) for v in versions for profile in ("full", "compact")}
    refs = {v["version"]: v for v in json.loads((folder / "observations.json").read_bytes())["runs"]}
    ids = set()
    last = None
    for row in sorted(runs, key=lambda r: r["started_at"]):
        for key in ("prepared", "job_id"):
            assert row[key] not in ids
            ids.add(row[key])
        start = datetime.fromisoformat(row["started_at"])
        assert last is None or last <= start
        last = datetime.fromisoformat(row["finished_at"])
        assert last > start
        assert row["program_sha256"] == template["sha256"]
        assert row["executable_sha256"] == refs[row["file_version"]]["executable_sha256"]
        assert row["isolation"] == "windows_job" and row["engine_status"] == "unverified"
        assert row["launch_mode"] == "c" and row["returncode"] == 0 and row["process_id"] > 0
        assert row["source_modified"] is row["graphics"] is row["timed_out"] is False
        assert row["counts"] == dict(nodes=77, elements=24, states=1)
        unused = row["profile"] == "compact"
        content = fixture()
        if unused:
            content = content.replace(b"*END", b"*MAT_ELASTIC\n       901  7.85e-09  200000.0      0.29\n*END")
        assert row["model_sha256"] == hashlib.sha256(content).hexdigest()
        assert row["keyword_categories"] == dict(CONTROL=1, DATABASE=1, ELEMENT=24, KEYWORD=1, MAT=2 + int(unused),
                                                NODE=77, PART=2, SECTION=1, TITLE=1)
        assert row["keyword_totals"] == dict(warning=0, error=0, unref=int(unused), undefine=0)
        assert row["native_warning_lines"] == 0 and row["entity_ids"] == ([901] if unused else [])
        assert row["check_status"] == ("failed" if unused else "passed")


@pytest.mark.parametrize("name,version,size", [
    ("missing_material", "4.13.0.1", 27), ("missing_material", "4.14.0.1", 26),
    ("missing_node", "4.11.0.1", 2), ("missing_node", "4.14.0.1", 2),
    ("inverted", "4.13.0.1", 1), ("inverted", "4.14.0.1", 0),
])
def test_keyword_check_keeps_exact_ids_and_does_not_guess_ambiguous_severity(name, version, size):
    result = k.summarize((report414 if version == "4.14.0.1" else report)(name), version=version)
    assert result["issue_count"] == len(result["issues"]) == size
    assert result["read_only"] and not result["solver_validated"] and not result["contacts_checked"]
    if name == "missing_material":
        row = result["issues"][-1]
        assert row["entity_id"] == 902 and row["entity"] == "MAT" and row["category"] == "PART"
        assert row["kind"] == ("undefine" if version == "4.14.0.1" else None)
    if name == "missing_node":
        assert [r["entity_id"] for r in result["issues"]] == [90, 19]


@pytest.mark.parametrize("before,after", [
    ("*Undefined\n", ""), ("*Unreferenced\n", "*Error\n"), ("*PART\n", ""),
    ("*NODE\n", "*PART\n"), ("*NODE\n", "*NODE\n*NODE\n"), ("MAT(ID: 902) is not defined\n", ""),
    ("Total warning 24", "Total warning 25"), ("*Warning\n", "*Warning\n*Warning\n"),
])
def test_keyword_check_rejects_malformed_414_details(before, after):
    source = report414("missing_material")
    assert before in source
    with pytest.raises(ValueError):
        k.summarize(source.replace(before, after), version="4.14.0.1")


def fake_script(service, model, change=None):
    directory, job = service.jobs.create("execute_native_program", {})
    raw = report("unused").encode("ascii")
    text = directory / k.REPORT
    text.write_bytes(raw)
    artifact = Artifact(path=str(text), sha256=hashlib.sha256(raw).hexdigest(), size_bytes=len(raw),
                        kind="text", verification="verified")
    (directory / "input_data").write_bytes(model.read_bytes())
    program = ("\n".join(k.COMMANDS) + "\n").encode("ascii")
    (directory / "program.cfile").write_bytes(program)
    commands = ["new", 'open keyword "input_data"', k.COMMANDS[0], "selectentity getalllabel",
                "selectentity getalllabel", k.COMMANDS[1], 'runscript "complete.scl"', "exit"]
    (directory / "lspost.cfile").write_text("\n".join(commands), encoding="ascii")
    (directory / "lspost.msg").write_text("Warning -Duplicate material\n", encoding="ascii")
    data = dict(bundle_sha256=hashlib.sha256(program).hexdigest(), declared_contract_verified=True)
    process = dict(returncode=0, timed_out=False, graphics=False, configuration=dict(source_modified=False),
                   diagnostics=[], engine_error=None, capabilities=dict(file_version="4.13.0.1"))
    job.update(job_directory=str(directory), backend="lsprepost", status="succeeded", native_channel="cfile",
               process=process, inputs=[fingerprint(model)], data=data)
    if change == "timeout":
        process["timed_out"] = True
    elif change == "id":
        job["job_id"] = "wrong"
    elif change == "config":
        process["configuration"]["source_modified"] = True
    elif change == "input":
        model.write_bytes(b"changed after staging")
    elif change:
        (directory / change).write_bytes(b"changed")
    atomic_json(directory / "job.json", job)
    return JobResult(operation="run_script", status="succeeded", backend="lsprepost", job_id=directory.name,
                     data=dict(data, native_echo=dict(decoding_lossy=False)), artifacts=(artifact,)).model_dump(mode="json")


@pytest.mark.parametrize("change", [None, "timeout", "id", "config", "input", "input_data", "program.cfile",
                                    "lspost.cfile", "findings.txt"])
def test_keyword_check_gates_verified_publication(tmp_path, change, monkeypatch):
    service = Service(Settings(tmp_path))
    model = tmp_path / "model.k"
    model.write_bytes(b"*KEYWORD\n*END\n")
    monkeypatch.setattr(service, "run_script", lambda *a, **kw: fake_script(service, model, change))
    result = JobResult.model_validate(service.run_recipe("keyword_check", model=str(model)))
    if change:
        assert result.status == "failed" and result.artifacts[0].verification == "unverified"
        assert "keyword_check" not in result.data
    else:
        assert result.execution_accepted and result.check_status == "failed"
        data = result.data["keyword_check"]
        assert data["issues"][0]["entity_id"] == 901 and data["log_warning_or_error_count"] == 1


def test_user_yaml_never_invokes_trusted_postprocessor(tmp_path, monkeypatch):
    service = Service(Settings(tmp_path))
    for file in (RECIPE, RECIPE.parent / "template.cfile"):
        (tmp_path / file.name).write_bytes(file.read_bytes())
    model = tmp_path / "model.k"
    model.write_bytes(b"*KEYWORD\n*END\n")
    monkeypatch.setattr(service, "run_script", lambda *a, **kw: fake_script(service, model))
    result = service.run_recipe(str(tmp_path / "recipe.yaml"), model=str(model))
    assert result["data"]["recipe"]["origin"] == "user_definition_unverified"
    assert "keyword_check" not in result["data"]


async def exercise(root, executable):
    work = root / "work"
    work.mkdir()
    raw = fixture()
    unused = b"*MAT_ELASTIC\n       901  7.85e-09  200000.0      0.29\n"
    assert raw.count(b"*END") == 1
    for profile, content in (("full", raw), ("compact", raw.replace(b"*END", unused + b"*END"))):
        model = work / (profile + ".k")
        model.write_bytes(content)
        async with connect(work, profile, executable) as session:
            recipe, = await call(session, profile, "find_recipe", query="keyword_check", task_id="P09",
                                 include_candidates=True, limit=1)
            assert recipe["reference"] == "keyword_check"
            result = await call(session, profile, "run_recipe", recipe=recipe["reference"], model=str(model))
        atomic_json(root / (profile + ".json"), result)
        job = JobResult.model_validate(result)
        assert job.execution_accepted, job.error
        data = job.data["keyword_check"]
        assert data["issue_count"] == (0 if profile == "full" else 1)
        assert data["has_findings"] is (profile == "compact")
        if profile == "compact":
            assert data["issues"][0]["entity_id"] == 901 and data["issues"][0]["kind"] == "unref"
        assert data["model_sha256"] == hashlib.sha256(content).hexdigest() and model.read_bytes() == content
        assert data["report_sha256"] == hashlib.sha256(Path(job.artifacts[0].path).read_bytes()).hexdigest()
        assert job.data["counts"] == dict(nodes=77, elements=24, states=1)
        assert json.loads((work / "jobs" / job.job_id / "recipe-result.json").read_bytes()) == result


@pytest.mark.native
def test_keyword_check_native(pytestconfig):
    if not pytestconfig.getoption("--run-native"):
        pytest.skip("P09 requires explicit --run-native")
    executable = pytestconfig.getoption("--native-executable")
    if not executable:
        unavailable = pytest.fail if pytestconfig.getoption("--native-strict") else pytest.skip
        unavailable("Use --native-executable")
    root = pytestconfig._native_root / "keyword-check"
    root.mkdir()
    asyncio.run(exercise(root, Path(executable)))
