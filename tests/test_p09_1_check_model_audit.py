"""P09.1 offline verification: default coincident nodes, unexecuted checks, and opt-in native Keyword Check."""
from __future__ import annotations

import asyncio
import hashlib
from pathlib import Path

import numpy as np
import pytest

from ls_prepost_mcp.automation import keyword_check as kc
from ls_prepost_mcp.automation import model_audit as audit
from ls_prepost_mcp.compact_server import CompactTools
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import Artifact, JobResult
from ls_prepost_mcp.domain.model import KeywordDeck, geometry, quality
from ls_prepost_mcp.domain.model.quality import validate_coincident_tolerance
from ls_prepost_mcp.jobs import atomic_json, fingerprint
from ls_prepost_mcp.server import build_server
from ls_prepost_mcp.service import Service
from tests.test_model_audit_recipe import LIMITS, mixed
from tests.test_solid_keyword_audit import report as synthetic_native_report

CORNERS = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0), (0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1)]


def _write_cube(path: Path, extra_nodes: list[tuple[int, float, float, float]] | None = None) -> bytes:
    lines = ["*KEYWORD", "*NODE"]
    lines += [f"{i + 1:>8}{float(x):>16}{float(y):>16}{float(z):>16}" for i, (x, y, z) in enumerate(CORNERS)]
    for nid, x, y, z in extra_nodes or ():
        lines.append(f"{nid:>8}{float(x):>16}{float(y):>16}{float(z):>16}")
    lines += [
        "*ELEMENT_SOLID",
        f"{1:>8}{1:>8}" + "".join(f"{n:>8}" for n in range(1, 9)),
        "*PART",
        "cube",
        f"{1:>10}{1:>10}{1:>10}",
        "*SECTION_SOLID",
        f"{1:>10}{1:>10}",
        "*MAT_ELASTIC",
        f"{1:>10}{7.8e-9:>10}{210000.0:>10}{0.3:>10}",
        "*END",
    ]
    raw = ("\n".join(lines) + "\n").encode("ascii")
    path.write_bytes(raw)
    return raw


def _fake_keyword_script(
    service: Service,
    model: Path,
    *,
    report_kind: str = "clean",
    counts: dict[str, int] | None = None,
    log_text: str = "Finished reading model\n",
    fault: str | None = None,
) -> dict:
    directory, job = service.jobs.create("execute_native_program", {})
    raw = synthetic_native_report(report_kind).encode("ascii")
    report_path = directory / kc.REPORT
    report_path.write_bytes(raw)
    artifact = Artifact(
        path=str(report_path),
        sha256=hashlib.sha256(raw).hexdigest(),
        size_bytes=len(raw),
        kind="text",
        verification="verified",
    )
    (directory / "input_data").write_bytes(model.read_bytes())
    program = ("\n".join(kc.COMMANDS) + "\n").encode("ascii")
    (directory / "program.cfile").write_bytes(program)
    commands = [
        "new",
        'open keyword "input_data"',
        kc.COMMANDS[0],
        "selectentity getalllabel",
        "selectentity getalllabel",
        kc.COMMANDS[1],
        'runscript "complete.scl"',
        "exit",
    ]
    (directory / "lspost.cfile").write_text("\n".join(commands), encoding="ascii")
    (directory / "lspost.msg").write_text(log_text, encoding="ascii")
    data = dict(bundle_sha256=hashlib.sha256(program).hexdigest(), declared_contract_verified=True)
    process = dict(
        returncode=0,
        timed_out=fault == "timeout",
        graphics=False,
        configuration=dict(source_modified=False),
        diagnostics=[],
        engine_error=None,
        capabilities=dict(file_version="4.13.0.1"),
    )
    job.update(
        job_directory=str(directory),
        backend="lsprepost",
        status="succeeded",
        native_channel="cfile",
        process=process,
        inputs=[fingerprint(model)],
        data=data,
    )
    if fault == "tampered_artifact":
        report_path.write_bytes(raw + b"\n$ tampered\n")
    if fault == "change":
        model.write_bytes(model.read_bytes() + b"$ modified during native run\n")
    atomic_json(directory / "job.json", job)
    result_data = dict(data, native_echo=dict(decoding_lossy=False))
    if fault != "missing_counts":
        result_data["counts"] = counts if counts is not None else dict(nodes=85, elements=26, states=1)
    return JobResult(
        operation="run_script",
        status="succeeded",
        backend="lsprepost",
        job_id=directory.name,
        data=result_data,
        artifacts=(artifact,),
    ).model_dump(mode="json")


def test_validate_coincident_tolerance_accepts_none_and_positive_real() -> None:
    assert validate_coincident_tolerance(None) is None
    assert validate_coincident_tolerance(1) == 1.0
    assert validate_coincident_tolerance(1e-6) == 1e-6
    assert validate_coincident_tolerance(np.float64(0.25)) == 0.25


@pytest.mark.parametrize(
    "bad",
    [0, 0.0, -0.0, -1e-6, False, True, float("nan"), float("inf"), -float("inf"), 10**1000, "1e-6", [], {}],
)
def test_validate_coincident_tolerance_rejects_zero_negative_bool_and_nonfinite(bad) -> None:
    with pytest.raises(ValueError, match="coincident_tolerance"):
        validate_coincident_tolerance(bad)


@pytest.mark.parametrize("bad", [0, 0.0, -1.0, False, True, float("nan"), float("inf")])
def test_check_model_rejects_invalid_coincident_tolerance_before_deck_io(tmp_path: Path, monkeypatch, bad) -> None:
    path = tmp_path / "empty.k"
    path.write_bytes(b"*KEYWORD\n*END\n")
    service = Service(Settings(tmp_path))
    monkeypatch.setattr(KeywordDeck, "load", lambda *a, **kw: pytest.fail("Invalid tolerance must precede deck IO"))
    result = service.check_model(str(path), coincident_tolerance=bad)
    assert result["status"] == "failed" and "coincident_tolerance" in result["error"]["message"]


@pytest.mark.parametrize("enabled", [None, 0, 1, "false", "true", {}, []])
def test_native_keyword_check_never_coerces_non_boolean_opt_in(tmp_path: Path, monkeypatch, enabled) -> None:
    path = tmp_path / "empty.k"
    path.write_bytes(b"*KEYWORD\n*END\n")
    service = Service(Settings(tmp_path))
    monkeypatch.setattr(service, "run_recipe", lambda *a, **kw: pytest.fail("Unrequested native launch"))
    result = service.check_model(str(path), native_keyword_check=enabled)
    assert result["status"] == "failed" and "native_keyword_check" in result["error"]["message"]


def test_native_contact_and_native_keyword_check_conflict_rejected_before_launch(tmp_path: Path, monkeypatch) -> None:
    path = tmp_path / "empty.k"
    path.write_bytes(b"*KEYWORD\n*END\n")
    service = Service(Settings(tmp_path))
    monkeypatch.setattr(service, "run_recipe", lambda *a, **kw: pytest.fail("Conflicting flags must not launch"))
    result = service.check_model(str(path), native_contact=True, native_keyword_check=True)
    assert result["status"] == "failed" and result["error"]["message"]


@pytest.mark.parametrize(
    "kwargs",
    [
        dict(include_mesh=False),
        dict(thresholds=dict(jacobian=0.1)),
        dict(thresholds=dict(area=True)),
        dict(thresholds=dict(min_angle_deg=120.0, max_angle_deg=60.0)),
        dict(coincident_tolerance=0.0),
        dict(contact_geometry=dict(unknown=1)),
    ],
)
def test_native_keyword_check_rejects_invalid_options_before_launch(tmp_path: Path, monkeypatch, kwargs) -> None:
    path = tmp_path / "empty.k"
    path.write_bytes(b"*KEYWORD\n*END\n")
    service = Service(Settings(tmp_path))
    monkeypatch.setattr(service, "run_recipe", lambda *a, **kw: pytest.fail("Invalid options must not launch"))
    result = service.check_model(str(path), native_keyword_check=True, **kwargs)
    assert result["status"] == "failed" and result["data"]["ok"] is False and result["data"]["complete"] is False


def test_check_model_mcp_schema_exposes_native_keyword_check_in_full_and_compact(tmp_path: Path) -> None:
    settings = Settings(tmp_path)
    full_tools = {tool.name: tool for tool in asyncio.run(build_server(settings, "full").list_tools())}
    full_schema = full_tools["check_model"].inputSchema
    compact_desc = CompactTools(Service(settings)).lspp_describe_operation("check_model")
    compact_schema = compact_desc["input_schema"]
    for schema in (full_schema, compact_schema):
        prop = schema["properties"]["native_keyword_check"]
        assert prop["type"] == "boolean" and prop["default"] is False
        assert "native_keyword_check" not in schema.get("required", [])
        assert schema["properties"]["native_contact"]["default"] is False


def test_check_model_default_exact_coincident_nodes_detects_duplicates_without_false_pass(tmp_path: Path) -> None:
    pytest.importorskip("ansys.dyna.core")
    service = Service(Settings(tmp_path))

    clean = tmp_path / "clean.k"
    clean_bytes = _write_cube(clean)
    clean_job = JobResult.model_validate(service.check_model(str(clean)))
    assert clean_job.status == "succeeded" and clean_job.check_status == "passed"
    assert clean_job.data["complete"] is True and clean_job.data["ok"] is True
    assert clean_job.data["quality"]["coincident_nodes"] == {
        "mode": "exact",
        "tolerance": None,
        "count": 0,
        "pairs": [],
        "truncated": False,
    }
    clean_checks = {c.name: c for c in clean_job.checks}
    assert clean_checks["coincident_nodes"].status == "passed"
    assert clean_checks["coincident_nodes"].source_path == ("data", "quality", "coincident_nodes")
    assert clean.read_bytes() == clean_bytes

    # Node 99 duplicates node 1 at exact origin (using -0.0 to confirm signed-zero normalization).
    dup = tmp_path / "dup.k"
    dup_bytes = _write_cube(dup, extra_nodes=[(99, -0.0, 0.0, 0.0)])
    dup_job = JobResult.model_validate(service.check_model(str(dup)))
    assert dup_job.status == "succeeded" and dup_job.check_status == "failed"
    assert dup_job.data["errors"] == [] and dup_job.data["ok"] is True and dup_job.data["complete"] is True
    assert dup_job.data["quality"]["coincident_nodes"] == {
        "mode": "exact",
        "tolerance": None,
        "count": 1,
        "pairs": [{"a": 1, "b": 99, "distance": 0.0}],
        "truncated": False,
    }
    dup_checks = {c.name: c for c in dup_job.checks}
    assert dup_checks["coincident_nodes"].status == "failed"
    assert dup.read_bytes() == dup_bytes


def test_check_model_exact_vs_within_tolerance_and_not_executed_clarification(tmp_path: Path, monkeypatch) -> None:
    pytest.importorskip("ansys.dyna.core")
    monkeypatch.setattr(Settings, "native_executable", lambda self: pytest.fail("Default check_model must stay host-only"))
    service = Service(Settings(tmp_path))
    path = tmp_path / "near.k"
    _write_cube(path, extra_nodes=[(99, 0.0, 0.0, 1e-5)])

    default_dict = service.check_model(str(path))
    assert default_dict == service.check_model(str(path), native_keyword_check=False)
    assert default_dict == service.check_model(str(path), native_contact=False, native_keyword_check=False)
    default_job = JobResult.model_validate(default_dict)
    assert default_job.data["quality"]["coincident_nodes"]["mode"] == "exact"
    assert default_job.data["quality"]["coincident_nodes"]["count"] == 0
    assert default_job.check_status == "passed"
    not_run = {item["check"]: item["reason"] for item in default_job.data["not_executed"]}
    assert {
        "native_keyword_check",
        "native_contact_check",
        "solver_validation",
        "contact_geometry",
        "proximity_coincident_nodes",
    } <= set(not_run)
    assert all(isinstance(reason, str) and reason.strip() for reason in not_run.values())

    near_job = JobResult.model_validate(service.check_model(str(path), coincident_tolerance=1e-4))
    assert near_job.check_status == "failed"
    assert near_job.data["quality"]["coincident_nodes"] == {
        "mode": "within_tolerance",
        "tolerance": 1e-4,
        "count": 1,
        "pairs": [{"a": 1, "b": 99, "distance": pytest.approx(1e-5)}],
        "truncated": False,
    }
    assert "proximity_coincident_nodes" not in {item["check"] for item in near_job.data["not_executed"]}

    tight_job = JobResult.model_validate(service.check_model(str(path), coincident_tolerance=1e-6))
    assert tight_job.check_status == "passed"
    assert tight_job.data["quality"]["coincident_nodes"]["count"] == 0

    no_mesh_job = JobResult.model_validate(service.check_model(str(path), include_mesh=False))
    no_mesh_checks = {c.name: c for c in no_mesh_job.checks}
    assert no_mesh_checks["coincident_nodes"].status == "not_applicable"
    no_mesh_not_run = {item["check"] for item in no_mesh_job.data["not_executed"]}
    assert {"mesh_quality", "coincident_nodes", "native_keyword_check", "solver_validation"} <= no_mesh_not_run


def test_check_model_coincident_coverage_gaps_and_truncation_never_false_pass(tmp_path: Path, monkeypatch) -> None:
    pytest.importorskip("ansys.dyna.core")
    service = Service(Settings(tmp_path))

    # 1. Grid range overflow (1e-100) -> unchecked/missing/incomplete.
    cube = tmp_path / "cube.k"
    _write_cube(cube)
    overflow = JobResult.model_validate(service.check_model(str(cube), coincident_tolerance=1e-100))
    cn = overflow.data["quality"]["coincident_nodes"]
    assert cn["mode"] == "unchecked" and cn["count"] is None and "grid range" in cn["reason"]
    assert overflow.data["complete"] is False and overflow.check_status == "missing"
    assert {c.name: c.status for c in overflow.checks}["coincident_nodes"] == "missing"

    # 2. Unreadable *NODE block -> unchecked/missing/incomplete (never false zero).
    unread = tmp_path / "unread.k"
    unread.write_text(cube.read_text(encoding="ascii").replace("*END", "*NODE\n  x? bad\n*END"), encoding="ascii")
    unread_job = JobResult.model_validate(service.check_model(str(unread)))
    assert unread_job.data["quality"]["coincident_nodes"]["mode"] == "unchecked"
    assert unread_job.data["quality"]["coincident_nodes"]["count"] is None
    assert unread_job.data["complete"] is False
    assert {c.name: c.status for c in unread_job.checks}["coincident_nodes"] == "missing"

    # 3. Non-finite coordinates -> unchecked/missing/incomplete.
    nonfinite = tmp_path / "nonfinite.k"
    nonfinite.write_bytes(b"*KEYWORD\n*NODE\n1,0,0,0\n2,nan,0,0\n*END\n")
    nf_job = JobResult.model_validate(service.check_model(str(nonfinite)))
    assert nf_job.data["quality"]["coincident_nodes"]["mode"] == "unchecked"
    assert nf_job.data["quality"]["coincident_nodes"]["count"] is None
    assert nf_job.data["complete"] is False and nf_job.check_status == "missing"

    # 4. Dense exact group (>200 pairs) -> truncated=True, complete=False; dense proximity -> unchecked budget.
    empty = tmp_path / "dense.k"
    empty.write_bytes(b"*KEYWORD\n*END\n")
    ids = np.arange(1, 2001, dtype=np.int64)
    monkeypatch.setattr(geometry, "nodes", lambda *args: (ids, np.zeros((2000, 3))))
    monkeypatch.setattr(quality, "nodes", lambda *args: (ids, np.zeros((2000, 3))))
    dense_exact = JobResult.model_validate(service.check_model(str(empty)))
    cn_exact = dense_exact.data["quality"]["coincident_nodes"]
    assert cn_exact["mode"] == "exact" and cn_exact["count"] == 1_999_000 and len(cn_exact["pairs"]) == 200
    assert cn_exact["truncated"] is True and dense_exact.data["complete"] is False
    assert dense_exact.check_status == "failed"

    dense_tol = JobResult.model_validate(service.check_model(str(empty), coincident_tolerance=1e-6))
    cn_tol = dense_tol.data["quality"]["coincident_nodes"]
    assert cn_tol["mode"] == "unchecked" and cn_tol["count"] is None and "budget" in cn_tol["reason"]
    assert dense_tol.data["complete"] is False and dense_tol.check_status == "missing"


def test_native_keyword_check_refuses_deck_with_includes_before_launch(tmp_path: Path, monkeypatch) -> None:
    pytest.importorskip("ansys.dyna.core")
    (tmp_path / "child.k").write_bytes(b"*KEYWORD\n*END\n")
    main = tmp_path / "main.k"
    main.write_bytes(b"*KEYWORD\n*INCLUDE\nchild.k\n*END\n")
    service = Service(Settings(tmp_path))
    monkeypatch.setattr(service, "run_recipe", lambda *a, **kw: pytest.fail("Includes must reject before launch"))
    result = service.check_model(str(main), native_keyword_check=True)
    assert result["status"] == "failed" and result["data"]["ok"] is False and result["data"]["complete"] is False


def test_native_keyword_check_clean_and_dirty_models_via_check_model(tmp_path: Path, monkeypatch) -> None:
    pytest.importorskip("ansys.dyna.core")
    service = Service(Settings(tmp_path))

    # Clean mixed deck: 85 nodes, 26 elements, 0 coincident nodes, clean native report.
    clean_model = tmp_path / "clean.k"
    clean_bytes = mixed(None)
    clean_model.write_bytes(clean_bytes)
    calls = []

    def run_clean(language, code, **kwargs):
        calls.append(code)
        assert language == "cfile" and code.splitlines() == audit.COMMANDS and kwargs["model"] == str(clean_model)
        return _fake_keyword_script(service, clean_model, report_kind="clean", counts=dict(nodes=85, elements=26, states=1))

    monkeypatch.setattr(service, "run_script", run_clean)
    clean_job = JobResult.model_validate(service.check_model(str(clean_model), native_keyword_check=True))
    assert len(calls) == 1
    assert clean_job.operation == "check_model" and clean_job.backend == "keyword-engine+lsprepost"
    assert clean_job.status == "succeeded" and clean_job.check_status == "passed"
    assert clean_job.data["ok"] is True and clean_job.data["complete"] is True
    assert clean_job.data["keyword_check"]["model_sha256"] == hashlib.sha256(clean_bytes).hexdigest()
    assert clean_job.data["model_audit"]["complete"] is True and clean_job.data["model_audit"]["read_only"] is True
    assert clean_job.data["model_audit"]["solver_validated"] is False
    not_run = {item["check"] for item in clean_job.data["not_executed"]}
    assert "native_keyword_check" not in not_run
    assert {"solver_validation", "native_contact_check"} <= not_run
    assert clean_model.read_bytes() == clean_bytes

    # Dirty mixed deck: exact coincident node 301/701 (detected with default tolerance=None!),
    # unused material 901, and threshold violations.
    dirty_model = tmp_path / "dirty.k"
    dirty_bytes = mixed(0.0)
    dirty_model.write_bytes(dirty_bytes)

    def run_dirty(language, code, **kwargs):
        assert language == "cfile" and code.splitlines() == audit.COMMANDS and kwargs["model"] == str(dirty_model)
        return _fake_keyword_script(service, dirty_model, report_kind="unused", counts=dict(nodes=86, elements=26, states=1))

    monkeypatch.setattr(service, "run_script", run_dirty)
    dirty_job = JobResult.model_validate(
        service.check_model(str(dirty_model), thresholds=LIMITS, native_keyword_check=True)
    )
    assert dirty_job.status == "succeeded" and dirty_job.check_status == "failed"
    assert dirty_job.data["ok"] is False and dirty_job.data["complete"] is True
    assert dirty_job.data["quality"]["coincident_nodes"]["mode"] == "exact"
    assert dirty_job.data["quality"]["coincident_nodes"]["pairs"] == [{"a": 301, "b": 701, "distance": 0.0}]
    checks = {c.name: c.status for c in dirty_job.checks}
    assert checks["coincident_nodes"] == "failed"
    assert checks["keyword_findings"] == "failed"
    assert checks["unused_definitions"] == "failed"
    assert checks["caller_quality_limits"] == "failed"
    assert checks["keyword_report"] == "passed"
    assert any(i["source"] == "keyword_check" and i["entity_id"] == 901 for i in dirty_job.data["model_audit"]["issues"])
    assert any(i["kind"] == "coincident_nodes" and i["entity_id"] == 301 for i in dirty_job.data["model_audit"]["issues"])
    assert dirty_model.read_bytes() == dirty_bytes


@pytest.mark.parametrize(
    "fault",
    ["timeout", "change", "tampered_artifact", "missing_counts", "executable_error", "count_mismatch", "log_warning"],
)
def test_native_keyword_check_fails_closed_and_never_gives_false_pass(tmp_path: Path, monkeypatch, fault: str) -> None:
    pytest.importorskip("ansys.dyna.core")
    service = Service(Settings(tmp_path))
    model = tmp_path / "model.k"
    model.write_bytes(mixed(None))

    if fault == "executable_error":
        monkeypatch.setattr(service, "run_recipe", lambda *a, **kw: (_ for _ in ()).throw(ValueError("executable unavailable")))
    else:
        def execute(language, code, **kwargs):
            counts = dict(nodes=85, elements=25 if fault == "count_mismatch" else 26, states=1)
            log = "Warning -Duplicate material\n" if fault == "log_warning" else "Finished reading model\n"
            return _fake_keyword_script(service, model, report_kind="clean", counts=counts, log_text=log, fault=fault)

        monkeypatch.setattr(service, "run_script", execute)

    job = JobResult.model_validate(service.check_model(str(model), native_keyword_check=True))
    if fault in ("timeout", "change", "tampered_artifact", "missing_counts", "executable_error"):
        assert job.status == "failed" and job.error is not None
        assert job.data["ok"] is False and job.data["complete"] is False
        assert "keyword_check" not in job.data and "model_audit" not in job.data
        assert all(artifact.verification == "unverified" for artifact in job.artifacts)
        assert {c.name: c.status for c in job.checks}["native_keyword_report"] == "failed"
    elif fault == "count_mismatch":
        assert job.status == "succeeded" and job.data["complete"] is False
        assert job.check_status == "missing"
        assert {c.name: c.status for c in job.checks}["audit_coverage"] == "missing"
    else:
        assert job.status == "succeeded" and job.data["ok"] is False and job.data["complete"] is False
        assert job.check_status == "failed"
        checks = {c.name: c.status for c in job.checks}
        assert checks["input_diagnostics"] == "failed" and checks["audit_coverage"] == "missing"


@pytest.mark.parametrize("params,expected_mode,expected_check", [
    ({}, "exact", "failed"),
    (dict(coincident_tolerance=1e-6), "within_tolerance", "failed"),
    (dict(coincident_tolerance=1e-100), "unchecked", "missing"),
])
def test_model_audit_recipe_compatible_with_default_coincident_nodes(
    tmp_path: Path, monkeypatch, params: dict, expected_mode: str, expected_check: str
) -> None:
    pytest.importorskip("ansys.dyna.core")
    service = Service(Settings(tmp_path))
    model = tmp_path / "dirty.k"
    model.write_bytes(mixed(0.0))

    monkeypatch.setattr(
        service,
        "run_script",
        lambda language, code, **kw: _fake_keyword_script(
            service, model, report_kind="unused", counts=dict(nodes=86, elements=26, states=1)
        ),
    )
    job = JobResult.model_validate(service.run_recipe("model_audit", params, model=str(model)))
    assert job.execution_accepted, job.error
    report = job.data["model_audit"]
    assert report["coincident_nodes"]["mode"] == expected_mode
    checks = {c.name: c.status for c in job.checks}
    assert checks["coincident_nodes"] == expected_check
    if expected_mode == "unchecked":
        assert report["complete"] is False and checks["audit_coverage"] == "missing"
    else:
        assert report["coincident_nodes"]["pairs"] == [{"a": 301, "b": 701, "distance": 0.0}]
