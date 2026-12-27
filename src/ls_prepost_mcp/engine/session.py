"""Finite correlated requests in an existing process; never spawn or replay."""

import json
import time

from ..core.contracts import JobResult
from ..core.native_log import LogCursor, native_errors
from .jobs import SessionJob


class HostPreparationError(RuntimeError):
    """Host callback failed before transport submission; panel effects may remain."""


def _read_completion(path, deadline):
    """Windows may briefly deny opening an already published complete.json."""
    retries = 4
    while True:
        try:
            return path.read_text(encoding="utf8")
        except PermissionError as exc:
            if not retries:
                raise
            retries -= 1
            remaining = deadline - time.monotonic()
            if remaining > 0:
                time.sleep(min(0.05, remaining))
            if time.monotonic() >= deadline:
                raise TimeoutError("Native receipt unreadable before the session deadline") from exc


class SessionEngine:
    def run(self, job: SessionJob) -> JobResult:
        complete = job.directory / "complete.json"
        submitted = False
        cursor = None
        try:
            if complete.exists():
                raise ValueError("Refusing stale completion before submission")
            cursor = LogCursor.capture(job.log) if job.log is not None else None
            submitted = True  # Even a failed send may have reached the native process.
            job.submit()
            deadline = time.monotonic() + job.timeout
            while True:
                if complete.exists():
                    reply = json.loads(_read_completion(complete, deadline))
                    if not isinstance(reply, dict) or reply.get("job_id") != job.directory.name:
                        raise RuntimeError("Native response correlation mismatch")
                    if type(reply.get("ok")) is not bool:
                        raise ValueError("Native response success flag is not Boolean")
                    if cursor:
                        raw_log = cursor.read_bytes()
                        (job.directory / "native-session.log").write_bytes(raw_log)
                        log_text, log_info = cursor.decode_with_info(raw_log)
                        (job.directory / "native-session-log.json").write_text(
                            json.dumps(dict(source=str(cursor.path), offset=cursor.offset, **log_info)), encoding="utf8")
                        if log_info["lossy"]:
                            raise UnicodeError("Native session log required replacement decoding; inspect raw bytes and LSPP_NATIVE_LOG_ENCODING")
                    diagnostics = native_errors(log_text) if cursor else []
                    if diagnostics:
                        reply = dict(reply, ok=False, error=dict(type="NativeDiagnostics", message="; ".join(diagnostics)))
                    if not reply["ok"]:
                        error = dict(reply["error"]) if isinstance(reply.get("error"), dict) else {}
                        message = error.get("message")
                        if not isinstance(message, str) or not message.strip():
                            error["message"] = "Native reply reported failure without a diagnostic"
                        reply = dict(reply, error=error)
                    if job.verify is not None:
                        result = JobResult.model_validate(job.verify(reply))
                        if result.operation != job.operation or result.job_id != job.directory.name:
                            raise ValueError("Session verifier returned a different job identity")
                        return result
                    return JobResult(operation=job.operation, job_id=job.directory.name,
                                     status="unverified" if reply["ok"] else "failed", backend="lsprepost",
                                     data=reply, error=None if reply["ok"] else reply.get("error"))
                if not job.is_alive():
                    raise RuntimeError("Owned LS-PrePost exited before completion; inspect native logs before recovery")
                if time.monotonic() >= deadline:
                    raise TimeoutError("Native operation outcome uncertain; inspect session or restore checkpoint")
                time.sleep(0.05)
        except Exception as exc:
            if isinstance(exc, HostPreparationError):
                submitted = False
            message = str(exc)
            log_error = None
            if cursor is not None and (submitted or isinstance(exc, HostPreparationError)):
                try:
                    raw_log = cursor.read_bytes()
                    (job.directory / "native-session.log").write_bytes(raw_log)
                    _, log_info = cursor.decode_with_info(raw_log)
                    (job.directory / "native-session-log.json").write_text(
                        json.dumps(dict(source=str(cursor.path), offset=cursor.offset, **log_info)), encoding="utf8")
                except (OSError, ValueError, LookupError) as log_exc:
                    log_error = str(log_exc)
            details = dict(submitted=submitted, replayed=False, log_error=log_error)
            if isinstance(exc, HostPreparationError):
                details["phase"] = "host_preparation"
            return JobResult(operation=job.operation, job_id=job.directory.name, backend="lsprepost",
                             status="unverified" if submitted else "failed",
                             data=details,
                             error=dict(type=type(exc).__name__, message=message if message.strip() else type(exc).__name__))
