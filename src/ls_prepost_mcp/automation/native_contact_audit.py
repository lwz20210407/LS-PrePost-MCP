"""P06 opt-in native contact report for check_model, bound to the checked keyword bytes."""
from __future__ import annotations

import hashlib

from ..core.contracts import CheckResult, JobResult
from ..domain.model import KeywordDeck, SourceFile
from ..jobs import fingerprint
from . import contact_check
from .recipes import ROOT


def _request(service, source, identity):
    if not identity["sha256"] or identity["size"] > contact_check.MAX_MODEL:
        raise ValueError("Native Contact Check expects a single model up to 64 MiB")
    service.settings.check_keyword_includes(source, max_references=0)
    with service._guard():
        deck = KeywordDeck(SourceFile.read(source), [], max_files=1, network=False, max_references=0)
        if deck.includes or deck.warnings or hashlib.sha256(deck.main.original).hexdigest() != identity["sha256"]:
            raise ValueError("Native Contact Check needs an unchanged, flat keyword file without reader warnings")
        blocks = deck.blocks("*CONTACT_*")
        if len(blocks) != 1:
            raise ValueError("Native Contact Check requires exactly one supported contact")
        block = blocks[0]
        fields = {f.name: f for f in deck.fields(block)}
        if any(name not in fields or fields[name].parameter for name in ("surfa", "surfb", "surfatyp", "surfbtyp")):
            raise ValueError("Expected explicit contact IDs and side types")
        recipe, a, b = contact_check.recipe_for(block.name, fields["surfatyp"].value, fields["surfbtyp"].value)
        params = {a: fields["surfa"].value, b: fields["surfb"].value}
    definition = ROOT / recipe / "recipe.yaml"
    if not definition.is_file() or definition.resolve(strict=True) != definition:
        raise ValueError("Bundled Contact Check recipe unavailable")
    return recipe, params


def _failure(error, host, native):
    data = dict(host.data) if host else {}
    data.update(complete=False, ok=False)
    if native and "contact_attempts" in native.data:
        data["contact_attempts"] = native.data["contact_attempts"]
    return JobResult(
        operation="check_model", backend="keyword-engine+lsprepost", status="failed",
        job_id=native.job_id if native else None, data=data, error=error,
        warnings=host.warnings if host else (), evidence=native.evidence if native else (),
        artifacts=tuple(a.model_copy(update={"verification": "unverified"}) for a in native.artifacts) if native else (),
        checks=(*(host.checks if host else ()), CheckResult(name="native_contact_report", status="failed")),
    ).model_dump(mode="json")


def run(service, source, enabled, thresholds, tolerance, include_mesh, geometry):
    """Derive IDs from the single contact. Keep native observations distinct from host estimates."""
    host = native = None
    try:
        if enabled is not True or include_mesh is not True:
            raise ValueError("Native Contact Check requires native_contact=true and include_mesh=true")
        identity = fingerprint(source)
        recipe, params = _request(service, source, identity)
        host = JobResult.model_validate(service.check_model(
            str(source), thresholds=thresholds, coincident_tolerance=tolerance, include_mesh=True,
            contact_geometry=geometry,
        ))
        if not host.execution_accepted:
            return _failure(host.error or {"message": "Keyword checks failed"}, host, None)
        if not host.data.get("read_only") or not host.data.get("mesh_checked"):
            raise ValueError("Native Contact Check requires a readable mesh. Host mesh checks were incomplete.")
        if fingerprint(source) != identity:
            raise ValueError("Contact Check model changed during keyword checks")
        native = JobResult.model_validate(service.run_recipe(recipe, params, model=str(source), launch_mode="c"))
        if not native.execution_accepted:
            return _failure(native.error or {"message": "Native Contact Check failed"}, host, native)
        report = native.data["contact_check"]
        record = native.data["recipe"]
        if (fingerprint(source) != identity or report["model_sha256"] != identity["sha256"]
                or record["id"] != recipe or record["origin"] != "bundled" or record["parameters"] != params
                or not report["read_only"] or report["repair_performed"] or not native.evidence
                or not any(c.name == "native_contact_report" and c.required and c.status == "passed" for c in native.checks)):
            raise ValueError("Mismatched Contact Check model, recipe or evidence")
        if native.data.keys() & host.data.keys():
            raise ValueError("Overlapping native and keyword diagnostic fields")
    except (ValueError, LookupError, TypeError, OSError, RecursionError, OverflowError) as exc:
        return _failure({"type": type(exc).__name__, "message": str(exc)}, host, native)
    pending = [
        item for item in host.data.get("not_executed", [])
        if not (isinstance(item, dict) and item.get("check") == "native_contact_check")
    ]
    data = {**host.data, **native.data, "not_executed": pending,
            "ok": host.data["ok"] and report["native_count"] == 0,
            "ok_scope": "Objective host defects and native penetration count. Review checks and complete for coverage, limits and findings."}
    return JobResult(
        operation="check_model", backend="keyword-engine+lsprepost", status="succeeded",
        scope="Keyword checks and native initial contact on the same input. No repairs or solver run.",
        job_id=native.job_id, data=data, evidence=native.evidence, artifacts=native.artifacts,
        checks=(*host.checks, *native.checks), warnings=(*host.warnings, *native.warnings),
    ).model_dump(mode="json")
