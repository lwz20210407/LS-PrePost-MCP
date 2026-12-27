"""Read-only interpretation of the bundled P09 Keyword Check recipe."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

from ..core.contracts import CheckResult, JobResult
from ..core.native_log import decode_with_info
from ..gui_quality import parse_keyword_report
from ..jobs import fingerprint
from ..native import commands as nc

REPORT = "findings.txt"
COMMANDS = ["modelcheck checkgeneral", nc.modelcheck_report(REPORT)]
HEADINGS = {"*Warning": "warning", "*Error": "error", "*Undefined": "undefine", "*Unreferenced": "unref"}
ID = re.compile(r"(\S+)\(ID:\s*([1-9][0-9]*)\)", re.I)
LIMIT = 100


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def summarize(text, *, version):
    """Reconcile both the report table and its diagnostic lines, without inferring an ID."""
    report = parse_keyword_report(text)
    rows = {item["keyword"]: item for item in report["categories"]}
    totals = report["totals"]
    _require(rows and all(sum(row[k] for row in rows.values()) == n for k, n in totals.items()),
             "Keyword Check totals disagree with category counts")
    seen, issues, group, current = {}, [], None, None
    for line in report["details"]:
        if line in HEADINGS:
            _require(group is not None, "Missing Keyword Check category")
            current = HEADINGS[line]
            _require(current not in seen[group] and rows[group][current] > 0, "Unexpected diagnostic heading")
            seen[group][current] = 0
            continue
        if line.startswith("*"):
            group, current = line[1:], None
            _require(group in rows and group not in seen, "Unexpected or repeated Keyword Check category")
            seen[group] = {}
            continue
        _require(group is not None, "Diagnostic outside a Keyword Check category")
        _require(version != "4.14.0.1" or current is not None, "Missing diagnostic heading on 4.14")
        active = [k for k in totals if rows[group][k]]
        # Older reports have no category headings. Do not guess the severity
        # of a line when the group contains several kinds of diagnostics.
        kind = current if current is not None else active[0] if len(active) == 1 else None
        seen[group][kind] = seen[group].get(kind, 0) + 1
        match = ID.match(line)
        issues.append(dict(category=group, kind=kind, text=line,
                           entity=match[1] if match else None, entity_id=int(match[2]) if match else None))
    _require(set(seen) == set(rows), "Missing Keyword Check category details")
    for group, by_kind in seen.items():
        row = rows[group]
        _require(sum(by_kind.values()) == sum(row[k] for k in totals), "Incomplete Keyword Check details")
        for key in totals:
            if version == "4.14.0.1" or None not in by_kind:
                _require(row[key] == by_kind.get(key, 0), "Inconsistent Keyword Check detail counts")
    return dict(file_version=version, totals=totals, categories=report["categories"], issue_count=len(issues),
                issues=issues[:LIMIT], issues_truncated=len(issues) > LIMIT, has_findings=report["has_findings"],
                contacts_checked=False, solver_validated=False, read_only=True,
                scope="Native Keyword Check only. Check mesh quality, duplicate definitions and input warnings separately.")


def _file(path, maximum):
    _require(path.resolve(strict=True) == path and path.is_file() and path.stat().st_nlink == 1
             and 0 < path.stat().st_size <= maximum, "Missing, linked or oversized Keyword Check evidence")
    return path.read_bytes()


def _inspect(service, outcome, model):
    _require(outcome.job_id and re.fullmatch("[0-9a-f]{32}", outcome.job_id), "Invalid Keyword Check job ID")
    manifest = service.jobs.get(outcome.job_id)
    directory = service.jobs.root / outcome.job_id
    proc = manifest["process"]
    _require(manifest["job_id"] == outcome.job_id and manifest["action"] == "execute_native_program"
             and manifest["status"] == "succeeded" and manifest["backend"] == "lsprepost"
             and manifest["job_directory"] == str(directory) and manifest["native_channel"] == "cfile"
             and proc["returncode"] == 0 and proc["timed_out"] is proc["graphics"] is False
             and proc["configuration"]["source_modified"] is False and not proc["diagnostics"]
             and proc["engine_error"] is None, "Unverified Keyword Check execution")
    version = proc["capabilities"]["file_version"]
    path = service.settings.input_path(model)
    identity = fingerprint(path)
    _require(identity["sha256"] and manifest["inputs"] == [identity]
             and hashlib.sha256(_file(directory / "input_data", 64 * 1024**2)).hexdigest() == identity["sha256"],
             "Unbound or changed Keyword Check input")
    artifact, = outcome.artifacts
    report_path = directory / REPORT
    raw = _file(report_path, 16 * 1024**2)
    _require(artifact.verification == "verified" and artifact.kind == "text" and Path(artifact.path) == report_path
             and len(raw) == artifact.size_bytes and hashlib.sha256(raw).hexdigest() == artifact.sha256,
             "Keyword Check artifact identity mismatch")
    program = _file(directory / "program.cfile", 4096)
    _require(program.decode("ascii").splitlines() == COMMANDS and manifest["data"]["declared_contract_verified"] is True
             and manifest["data"]["bundle_sha256"] == outcome.data["bundle_sha256"] == hashlib.sha256(program).hexdigest(),
             "Unexpected Keyword Check program")
    lines = _file(directory / "lspost.cfile", 64 * 1024).decode("ascii").splitlines()
    _require([line for line in lines if not line.startswith("$#")] == [
        "new", nc.open_model("input_data"), COMMANDS[0], "selectentity getalllabel",
        "selectentity getalllabel", COMMANDS[1], nc.run_script("complete.scl", "scl"), "exit",
    ], "Missing or unexpected Keyword Check command echo")
    log, info = decode_with_info(_file(directory / "lspost.msg", 16 * 1024**2))
    _require(not info["lossy"] and not outcome.data["native_echo"]["decoding_lossy"],
             "Unreadable Keyword Check log")
    warnings = [s.strip() for s in log.splitlines() if re.match(r"\s*(?:\*+\s*)?(?:error|warning)\b", s, re.I)]
    text, info = decode_with_info(raw)
    _require(not info["lossy"], "Unreadable Keyword Check report")
    check = summarize(text, version=version)
    return dict(check, model_sha256=identity["sha256"], report_sha256=artifact.sha256,
                log_warning_or_error_count=len(warnings), log_warnings_or_errors=warnings[:LIMIT],
                log_truncated=len(warnings) > LIMIT)


def interpret(service, outcome: JobResult, model: str) -> JobResult:
    """Keep execution success and model findings distinct. Failed proof never publishes verified artifacts."""
    if not outcome.execution_accepted:
        return outcome
    try:
        data = _inspect(service, outcome, model)
    except (OSError, ValueError, TypeError, LookupError) as exc:
        return JobResult(operation="run_recipe", status="failed", backend=outcome.backend, job_id=outcome.job_id,
                         data=outcome.data, evidence=outcome.evidence, checks=outcome.checks, warnings=outcome.warnings,
                         error=dict(type=type(exc).__name__, message=str(exc) or "Cannot verify Keyword Check report"),
                         artifacts=tuple(a.model_copy(update={"verification": "unverified"}) for a in outcome.artifacts))
    checks = [CheckResult(name="keyword_report", status="passed"),
              CheckResult(name="keyword_findings", status="failed" if data["has_findings"] else "passed",
                          required=False, source_path=("data", "keyword_check", "has_findings")),
              CheckResult(name="input_diagnostics", status="failed" if data["log_warning_or_error_count"] else "passed",
                          required=False, source_path=("data", "keyword_check", "log_warning_or_error_count"))]
    return JobResult(**{**outcome.model_dump(), "data": dict(outcome.data, keyword_check=data),
                        "checks": [*outcome.checks, *checks], "scope": data["scope"]})
