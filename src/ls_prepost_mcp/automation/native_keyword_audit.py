"""P09 opt-in native Keyword Check for check_model, bound to the checked flat keyword bytes."""
from __future__ import annotations

from pathlib import Path

from ..core.contracts import CheckResult, JobResult
from ..domain.model import contact_report
from ..domain.model.quality import validate_coincident_tolerance, validate_thresholds
from ..jobs import fingerprint
from . import model_audit
from .recipes import ROOT

RECIPE = "keyword_check"


def _request(tools, source: Path, identity: dict) -> None:
    if not identity["sha256"]:
        raise ValueError("Native Keyword Check requires a flat keyword deck of at most 64 MiB")
    tools.settings.check_keyword_includes(source, max_references=0)
    definition = ROOT / RECIPE / "recipe.yaml"
    if not definition.is_file() or definition.resolve(strict=True) != definition:
        raise ValueError("Bundled Keyword Check recipe unavailable")


def _failure(error: dict, host: JobResult | None, native: JobResult | None) -> dict:
    data = dict(host.data) if host else {}
    data.update(complete=False, ok=False)
    return JobResult(
        operation="check_model",
        backend="keyword-engine+lsprepost",
        status="failed",
        job_id=native.job_id if native else None,
        data=data,
        error=error,
        warnings=host.warnings if host else (),
        evidence=native.evidence if native else (),
        artifacts=tuple(a.model_copy(update={"verification": "unverified"}) for a in native.artifacts)
        if native
        else (),
        checks=(*(host.checks if host else ()), CheckResult(name="native_keyword_report", status="failed")),
    ).model_dump(mode="json")


def run(
    tools,
    source: Path,
    enabled: object,
    thresholds: dict | None,
    coincident_tolerance: float | None,
    include_mesh: bool,
    contact_geometry: dict | None,
) -> dict:
    """Run host check_model and bundled native keyword_check against the same unchanged flat deck."""
    host = native = None
    try:
        if enabled is not True or include_mesh is not True:
            raise ValueError("Native Keyword Check requires native_keyword_check=true and include_mesh=true")
        limits = validate_thresholds(thresholds)
        tolerance = validate_coincident_tolerance(coincident_tolerance)
        contact_report.options(contact_geometry, include_mesh=True)
        identity = fingerprint(source)
        _request(tools, source, identity)
        host = JobResult.model_validate(
            tools.check_model(
                str(source),
                thresholds=limits or None,
                coincident_tolerance=tolerance,
                include_mesh=True,
                contact_geometry=contact_geometry,
                native_contact=False,
                native_keyword_check=False,
            )
        )
        if not host.execution_accepted:
            return _failure(host.error or {"message": "Host model check failed"}, host, None)
        if not host.data.get("read_only") or not host.data.get("mesh_checked") or fingerprint(source) != identity:
            raise ValueError("Keyword Check model changed or host check was incomplete")
        native = JobResult.model_validate(tools.run_recipe(RECIPE, {}, model=str(source), launch_mode="c"))
        if not native.execution_accepted:
            return _failure(native.error or {"message": "Native Keyword Check failed"}, host, native)
        report = native.data["keyword_check"]
        record = native.data["recipe"]
        counts = native.data["counts"]
        if (
            not isinstance(counts, dict)
            or fingerprint(source) != identity
            or report["model_sha256"] != identity["sha256"]
            or record["id"] != RECIPE
            or record["origin"] != "bundled"
            or record["parameters"] != {}
            or not report["read_only"]
            or report["solver_validated"]
            or not native.artifacts
            or not all(artifact.verification == "verified" for artifact in native.artifacts)
            or not any(c.name == "keyword_report" and c.required and c.status == "passed" for c in native.checks)
        ):
            raise ValueError("Mismatched Keyword Check model, recipe or evidence")
        if native.data.keys() & host.data.keys():
            raise ValueError("Overlapping native and keyword diagnostic fields")
        plan = dict(
            path=source,
            identity=identity,
            thresholds=limits,
            host=host,
            coincident_nodes=host.data["quality"]["coincident_nodes"],
        )
        audit = model_audit.summarize(plan, report, counts)
    except (ValueError, LookupError, TypeError, OSError, RecursionError, OverflowError) as exc:
        return _failure({"type": type(exc).__name__, "message": str(exc)}, host, native)
    not_executed = [
        item
        for item in host.data.get("not_executed", [])
        if not (isinstance(item, dict) and item.get("check") == "native_keyword_check")
    ]
    complete = bool(host.data["complete"] and audit["complete"])
    ok = bool(host.data["ok"] and not report["has_findings"] and report["log_warning_or_error_count"] == 0)
    data = {
        **host.data,
        **native.data,
        "model_audit": audit,
        "ok_scope": "Objective host defects and native keyword diagnostics. Review checks and complete for coverage, limits and findings.",
        "not_executed": not_executed,
        "complete": complete,
        "ok": ok,
    }
    extra_checks = (
        CheckResult(
            name="audit_coverage",
            status="passed" if complete else "missing",
            required=False,
            source_path=("data", "model_audit", "complete"),
        ),
    )
    # The host already reports caller limits and unused definitions, including unread blocks.
    checks = (*host.checks, *native.checks, *extra_checks)
    return JobResult(
        operation="check_model",
        backend="keyword-engine+lsprepost",
        status="succeeded",
        scope=audit["scope"],
        job_id=native.job_id,
        data=data,
        evidence=native.evidence,
        artifacts=native.artifacts,
        checks=checks,
        warnings=(*host.warnings, *native.warnings),
    ).model_dump(mode="json")
