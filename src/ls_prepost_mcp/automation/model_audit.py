"""P09. Combine one host check and one native Keyword Check against an identical flat deck."""

from __future__ import annotations

import math
from itertools import combinations, islice

import numpy as np

from ..core.contracts import CheckResult, JobResult
from ..jobs import fingerprint
from .keyword_check import COMMANDS

PAIR_SAMPLE = 200  # Same bound as check_model for a caller-specified proximity search.
ISSUE_SAMPLE = 250


def _coordinates(service, path, tolerance):
    """Check exact coordinate equality by default, keeping pair sampling linear in dense groups."""
    from ..domain.model import KeywordDeck, geometry

    with service._guard():
        deck = KeywordDeck.load(path, max_files=1, max_references=0)
        skipped = []
        ids, xyz = geometry.nodes(deck, skipped)
    if skipped or not np.isfinite(xyz).all() or len(np.unique(ids)) != len(ids):
        return None, "Node coordinates or node IDs are incomplete, ambiguous or non-finite"
    if tolerance is not None:
        # The existing proximity kernel groups nodes by floor(xyz/tol) into int64 cells.
        # Guard index conversion and its pair expansion before entering that kernel.
        with np.errstate(over="ignore", invalid="ignore"):
            grid = np.floor(xyz / tolerance)
        if not np.isfinite(grid).all() or (np.abs(grid) >= 2.**63).any():
            return None, "Coordinates exceed the proximity grid range for this tolerance"
        _, populations = np.unique(grid, axis=0, return_counts=True)
        if sum(int(n)**2 for n in populations) > 2_000_000:
            return None, "Dense proximity grid exceeds the candidate budget"
        return None, None
    _, inverse, sizes = np.unique(xyz, axis=0, return_inverse=True, return_counts=True)
    order = np.argsort(inverse.ravel(), kind="stable")
    starts = np.cumsum(sizes) - sizes
    pairs = []
    for i in np.flatnonzero(sizes > 1):
        group = sorted(ids[order[starts[i]:starts[i] + sizes[i]]].tolist())
        for a, b in islice(combinations(group, 2), PAIR_SAMPLE - len(pairs)):
            pairs.append(dict(a=a, b=b, distance=0.))
        if len(pairs) == PAIR_SAMPLE:
            break
    count = sum(int(n) * (int(n) - 1) // 2 for n in sizes if n > 1)
    return dict(mode="exact", tolerance=None, count=count, pairs=pairs), None


def prepare(service, model, values, code):
    """Validate the host request before the native process and preserve its separate coverage."""
    limits = values.get("thresholds", {})
    tolerance = values.get("coincident_tolerance")
    try:
        finite = all(math.isfinite(n) for n in limits.values()) and (tolerance is None or math.isfinite(tolerance))
    except OverflowError:
        finite = False
    if not finite or limits.get("min_angle_deg", 0) > limits.get("max_angle_deg", 180):
        raise ValueError("Model audit requires finite values and ordered angle limits")
    if tolerance is not None:
        tolerance = float(tolerance)
    if code.splitlines() != COMMANDS:
        raise ValueError("Unexpected model audit program")
    path = service._input(model)
    identity = fingerprint(path)
    if not identity["sha256"]:
        raise ValueError("Model audit requires a flat deck of at most 64 MiB")
    service.settings.check_keyword_includes(path, max_references=0)
    exact, problem = _coordinates(service, path, tolerance)
    result = JobResult.model_validate(service.check_model(str(path), thresholds=limits or None,
                                                         coincident_tolerance=None if problem else tolerance))
    if not result.execution_accepted:
        raise ValueError((result.error or {}).get("message", "Host model check failed"))
    if (not result.data["read_only"] or not result.data["mesh_checked"] or fingerprint(path) != identity):
        raise ValueError("Modified input or incomplete host operation")
    if exact is not None:
        pairs = exact
    elif problem:
        pairs = dict(mode="unchecked", tolerance=tolerance, count=None, pairs=[], reason=problem)
    else:
        host_pairs = result.data["quality"]["coincident_nodes"]
        if host_pairs.get("count") is None:
            pairs = {**host_pairs, "mode": "unchecked", "tolerance": tolerance}
        else:
            pairs = {**host_pairs, "mode": "within_tolerance"}
    return dict(path=path, identity=identity, thresholds=limits, host=result, coincident_nodes=pairs)


def _metrics(quality):
    groups = dict(quality.get("solids", {}))
    groups.update({k: quality[k] for k in ("shells", "beams") if k in quality})
    for shape, group in groups.items():
        for metric, values in group.items():
            if isinstance(values, dict) and "non_finite" in values:
                yield shape, metric, values


def summarize(plan, native, counts):
    """Keep source-specific diagnostics, counts, missing IDs and non-graded elements explicit."""
    host = plan["host"].data
    quality = host["quality"]
    refs = host["references"]
    pairs = plan["coincident_nodes"]
    issues, omissions = [], []
    if not host["complete"] or host["unchecked"] or refs["unverified_kinds"]:
        omissions.append("Incomplete keyword or mesh coverage")
    if quality["not_graded"] or "other_degenerate_solids" in quality.get("solids", {}):
        omissions.append("Ungraded mesh entities")
    if any(item["kind"].endswith("_with_undefined_nodes") for item in host["errors"]):
        omissions.append("Cells with missing nodes cannot be graded")
    if pairs["count"] is None:
        omissions.append(pairs["reason"])
    elif pairs["count"] > len(pairs["pairs"]):
        omissions.append("Coincident node pairs truncated")
    defined = refs["defined"]
    if counts.get("nodes") != quality["nodes"] or counts.get("states") != 1:
        omissions.append("Host and native node counts or reference-state count differ")
    elements = sum(defined.get(k, 0) for k in ("solid", "shell", "beam", "tshell"))
    if counts.get("elements") != elements:
        omissions.append("Host and native element counts differ")
    if native["issues_truncated"] or native["log_truncated"]:
        omissions.append("Native inline diagnostics truncated")
    if native["log_warning_or_error_count"]:
        omissions.append("Review separate native import diagnostics")
    for item in native["issues"]:
        if item["entity_id"] is None:
            omissions.append("Native diagnostic lacks an unambiguous entity ID")
        else:
            issues.append(dict(source="keyword_check", kind=item["kind"], entity=item["entity"],
                               entity_id=item["entity_id"], text=item["text"]))
    for item in host["errors"]:
        records = item.get("sample", []) or [dict(id=n) for n in item.get("ids", [])]
        if len(records) < item.get("count", 1):
            omissions.append("Missing or truncated host identifiers for " + item["kind"])
        for record in records:
            if not isinstance(record, dict) or type(record.get("id")) is not int:
                omissions.append("No unique entity ID for " + item["kind"])
                continue
            issues.append(dict(source="check_model", kind=item["kind"], entity=record.get("kind", "element"),
                               entity_id=record["id"]))
    for kind, ids in refs["unused"].items():
        issues.extend(dict(source="check_model", kind="unused_definition", entity=kind, entity_id=n)
                      for n in ids[:ISSUE_SAMPLE])
        if len(ids) > ISSUE_SAMPLE:
            omissions.append("Unused definition index truncated")
    for pair in pairs["pairs"]:
        issues.append(dict(source="check_model" if pairs["mode"] == "within_tolerance" else "exact_coordinates",
                           kind="coincident_nodes", entity="node", entity_id=pair["a"], other_id=pair["b"],
                           distance=pair["distance"]))
    judged, failing = set(), 0
    for shape, metric, values in _metrics(quality):
        if values["non_finite"]:
            omissions.append(f"Non-finite {metric} values for {shape}")
        if "threshold" not in values:
            continue
        judged.add(metric)
        failing += values["failing"]
        if values["failing"] > len(values["failing_ids"]):
            omissions.append("Quality threshold identifiers truncated")
        for uid in values["failing_ids"]:
            issues.append(dict(source="check_model", kind="threshold_exceeded", entity=shape, entity_id=uid,
                               metric=metric, threshold=values["threshold"]))
    unused_limits = sorted(set(plan["thresholds"]) - judged)
    if unused_limits:
        omissions.append("No graded entities for one or more requested metrics")
    if len(issues) > ISSUE_SAMPLE:
        omissions.append("Combined issue index truncated")
    return dict(model_sha256=plan["identity"]["sha256"], read_only=True, solver_validated=False,
                coincident_nodes=pairs, caller_thresholds=plan["thresholds"], thresholds_not_applied=unused_limits,
                threshold_violations=failing, issues=issues[:ISSUE_SAMPLE], complete=not omissions,
                coverage_gaps=list(dict.fromkeys(omissions)),
                scope="Host and native observations are listed separately. Counts can overlap. No solver verdict.")


def merge(plan, outcome):
    """A failed or mismatched native check can never clear the model."""
    host = plan["host"]
    data = dict(outcome.data, check_model=host.data)
    if not outcome.execution_accepted:
        return JobResult(**{**outcome.model_dump(), "data": data})
    try:
        native = data["keyword_check"]
        if (fingerprint(plan["path"]) != plan["identity"]
                or native["model_sha256"] != plan["identity"]["sha256"]):
            raise ValueError("Host and native audit inputs differ")
        report = summarize(plan, native, data["counts"])
    except (ValueError, LookupError, OSError, TypeError, OverflowError) as exc:
        return JobResult(operation="run_recipe", status="failed", backend=outcome.backend, job_id=outcome.job_id,
                         data={"check_model": host.data, "recipe": data.get("recipe")}, evidence=outcome.evidence,
                         error=dict(type=type(exc).__name__, message=str(exc) or "Unverified model audit"),
                         artifacts=tuple(a.model_copy(update={"verification": "unverified"}) for a in outcome.artifacts))
    host_checks = [check for check in host.checks if check.name != "coincident_nodes"]
    checks = [*outcome.checks, *host_checks,
              CheckResult(name="audit_coverage", status="passed" if report["complete"] else "missing", required=False),
              CheckResult(name="caller_quality_limits", required=False,
                          status="failed" if report["threshold_violations"] else "missing"
                          if report["thresholds_not_applied"] else "passed" if plan["thresholds"] else "not_applicable"),
              CheckResult(name="coincident_nodes", required=False,
                          status="missing" if report["coincident_nodes"]["count"] is None else
                          "failed" if report["coincident_nodes"]["count"] else "passed"),
              CheckResult(name="unused_definitions", required=False,
                          status="failed" if any(host.data["references"]["unused"].values()) else "passed")]
    return JobResult(**{**outcome.model_dump(), "checks": checks, "scope": report["scope"],
                        "warnings": [*outcome.warnings, *host.warnings], "data": dict(data, model_audit=report)})
