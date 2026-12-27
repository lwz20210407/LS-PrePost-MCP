"""Q01 result_info: one inventory of a d3plot result folder, returned as JobResult/v1.

The numbers come from the shared LASSO overview (``domain.results.lasso_backend.overview`` with
the MPP binout catalogue of ``domain.results.mpp_shards``). The d3plot header words NEIPH / NEIPS /
NEIPB, read by the shared ``lasso_backend.header``, are reported beside the readable history-variable
counts, because LASSO moves stored strain tensors out of the history arrays and reports a family
without such an array as 0.
With ``native_check`` the same file family is opened by LS-PrePost (the existing embedded-Python
``inspect_model``) and its state count and state times are compared with LASSO's.
"""
from __future__ import annotations

import hashlib
import math
from pathlib import Path

from .core.contracts import Artifact, CheckResult, JobResult
from .domain.results.family import reading_family
from .jobs import atomic_json

TIME_RELATIVE_TOLERANCE = 1e-6
HEADER_MEANING = "header words: extra values per integration point, including stored strain tensors"
INLINE_TIME_LIMIT = 10000


def result_info(tools, path: str, native_check: bool) -> dict:
    from .domain.results import lasso_backend as lb

    if type(native_check) is not bool:
        raise ValueError("native_check must be true or false")
    source = tools._result_source(path)
    plan = _confine_family(tools, source)
    directory, manifest = tools.jobs.create("result_info", {"path": str(source), "native_check": native_check})
    try:
        with tools._guard(), reading_family(source, guard=plan.guard) as reader:
            manifest["inputs"] = list(reader.snapshot.records)
            overview = lb.overview(source)
            header = {**lb.header(source), "meaning": HEADER_MEANING}
    except Exception as error:  # reader failures of any kind are reported, not raised past the job record
        result = _result("failed", {"source": str(source)}, manifest["job_id"], error=_error(error))
        return _record(directory, manifest, result)
    warnings: list[str] = list(overview.get("warnings", []))
    data = {"source": str(source), "lasso_backend": overview["backend"], "state_index_base": 1,
            "states": overview["states"], "time_range": overview["time_range"], "times": overview["times"],
            "time_units": "as stored in the d3plot (model time unit; nothing converted)",
            "variables": overview["variables"], "elements": _elements(overview, header, lb.FAMILIES, warnings),
            "header": header, "parts": overview["parts"],
            "part_id_scope": overview.get("part_id_scope"),
            "part_title_mapping": overview.get("part_title_mapping"),
            "binout": {"files": overview["binout_files"], "databases": overview["binout_databases"],
                       "entries": overview["binout_entries"], "split_over_shards": overview["binout_split"]},
            "ascii_files": overview["ascii_files"]}
    checks = [CheckResult(name="lasso_overview", status="passed")]
    identity_unconfirmed = (overview.get("part_id_scope") == "unconfirmed_title_ids"
                            or overview.get("part_title_mapping") == "unconfirmed")
    if identity_unconfirmed:
        checks.append(CheckResult(name="part_identity", status="missing"))
        if not warnings:
            warnings.append("Part/title identity is unconfirmed")
    error = None
    if native_check:
        native, error = _native(tools, path)
        data["lsprepost"] = native
        checks.append(_agreement(overview, native, data))
    else:
        checks.append(CheckResult(name="backends_agree", status="not_applicable"))
    status = "partial" if error or identity_unconfirmed else "succeeded"
    artifacts = ()
    try:
        artifacts = _clock_artifacts(directory, data)
        with tools._guard():
            reader.snapshot.verify()
    except (OSError, ValueError) as failure:
        status, error = "failed", _error(failure)
        artifacts = ()
        checks.append(CheckResult(name="result_identity_or_artifact", status="failed"))
    result = _result(status, data, manifest["job_id"], checks=checks, artifacts=artifacts, warnings=tuple(warnings), error=error,
                     backend="lasso+lsprepost" if native_check else "lasso")
    return _record(directory, manifest, result)


def _clock_artifacts(directory, data):
    native = data.get("lsprepost") or {}
    if max(len(data["times"]), len(native.get("times") or [])) <= INLINE_TIME_LIMIT:
        return ()
    payload = {"reader_times": data["times"], "native_times": native.get("times"),
               "state_index_base": 1, "time_units": data["time_units"]}
    # Compare the full vectors first; response bounds do not truncate validation.
    data.update(times=None, times_storage="artifact", inline_time_limit=INLINE_TIME_LIMIT)
    if "times" in native:
        native.update(times=None, times_storage="artifact")
    output = directory / "state-times.json"
    atomic_json(output, payload)
    with output.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    return (Artifact(path=str(output), kind="json", sha256=digest, size_bytes=output.stat().st_size,
                     verification="verified", metadata={"reader_states": len(payload["reader_times"]),
                     "native_states": len(payload["native_times"]) if payload["native_times"] is not None else None,
                     "state_index_base": 1, "time_units": data["time_units"]}),)


def _confine_family(tools, source: Path) -> None:
    """Run every file the shared readers will open through the allowed-root check first.

    lasso's D3plot reads each file in the folder matching ``(<basename>)[0-9]+$`` (the same
    expression is rebuilt here); the binout catalogue reads every shard and the continuations
    lasso globs for it (``mpp_shards.lasso_reads``). A family member linked outside the configured
    roots is therefore refused before anything is opened. ASCII databases are only listed by name."""
    from .domain.results import mpp_shards

    folder = source.parent
    with tools._guard():
        family = tools._result_plan(str(source))
        for candidate in family.paths:
            tools.settings.input_path(str(candidate))
    if any(mpp_shards.SHARD.match(p.name) and p.is_file() for p in folder.iterdir()):
        for shard in mpp_shards.shards(folder):
            for file in mpp_shards.lasso_reads(shard):
                tools.settings.input_path(str(file))
    return family


def _elements(overview: dict, header: dict, families: dict, warnings: list[str]) -> dict:
    words = {"solid": header["neiph_solid"], "shell": header["neips_shell_tshell"],
             "tshell": header["neips_shell_tshell"], "beam": header["neipb_beam"]}
    out = {}
    for family, entry in overview["elements"].items():
        declared = words[family]
        readable = families[family][3] in overview["variables"]
        explained = 6 * (header["strain_tensor_stored"] + header["plastic_strain_tensor_stored"]
                         + header["thermal_strain_tensor_stored"])
        if declared and not readable and not (family == "solid" and declared <= explained):
            warnings.append(f"{family}: the header declares {declared} extra values per point but LASSO exposes "
                            "no history-variable array; history_variables=0 is not a measured HSV count")
        deleted = entry.get("deleted_at_last_state")
        if deleted is None:
            warnings.append(f"{family}: the d3plot stores no element-level deletion data (see "
                            "header.deletion_data_stored); deleted count is null, not 0")
        out[family] = {"count": entry["count"], "history_variables": entry["history_variables"],
                       "history_variables_source": "readable LASSO array (strain tensors excluded)",
                       "header_extra_values_per_point": declared, "deleted_at_last_state": deleted,
                       "deletion_meaning": "elements flagged deleted (zero MDLOPT code) at the last state"}
    return out


def _native(tools, path: str) -> tuple[dict, dict | None]:
    try:
        job = tools.inspect_model(path, "d3plot")
    except Exception as error:  # configuration / staging refusals happen before a native job exists
        return {"status": "failed", "job_id": None}, _error(error)
    if job.get("status") != "succeeded":
        return {"status": job.get("status"), "job_id": job.get("job_id"),
                "executable": job.get("executable")}, {
            "message": "LS-PrePost inspect_model did not succeed: "
            + str((job.get("error") or {}).get("message") or job.get("status")), "native": job.get("error")}
    reply = job.get("data") or {}
    native = {"status": job.get("status"), "job_id": job.get("job_id"),
              "states": (reply.get("counts") or {}).get("states"), "times": reply.get("state_times"),
              "executable": job.get("executable")}
    # An execution success is not a valid observation. Remove malformed numeric
    # payloads before constructing JobResult, which forbids nested NaN/Inf.
    invalid = []
    if type(native["states"]) is not int or native["states"] < 0:
        native["states"] = None
        invalid.append("state count must be a nonnegative integer")
    times = native["times"]
    if not _finite_times(times):
        native["times"] = None
        invalid.append("state times must be a nonempty finite numeric vector")
    else:
        native["times"] = [float(t) for t in times]
    if invalid:
        native["observation_errors"] = invalid
    if invalid:
        return native, {"message": "LS-PrePost returned an invalid observation: " + "; ".join(invalid)}
    return native, None


def _finite_times(times: object) -> bool:
    if not isinstance(times, (list, tuple)) or not times:
        return False
    try:
        return all(type(t) in (int, float) and math.isfinite(t) for t in times)
    except (ValueError, OverflowError):
        return False


def _agreement(overview: dict, native: dict, data: dict) -> CheckResult:
    if native.get("states") is None or native.get("times") is None:
        return CheckResult(name="backends_agree", status="missing")
    lasso_times, native_times = overview["times"], [float(t) for t in native["times"]]
    same_count = overview["states"] == native["states"] == len(native_times)
    tolerance = TIME_RELATIVE_TOLERANCE * max([abs(t) for t in lasso_times] or [0.0])
    difference = (max((abs(a - b) for a, b in zip(lasso_times, native_times)), default=0.0)
                  if len(lasso_times) == len(native_times) else None)
    # Even two finite timestamps can overflow when subtracted. Keep the failed
    # comparison serializable instead of replacing it with a contract exception.
    overflow = difference is not None and not math.isfinite(difference)
    if overflow:
        difference = None
    same_times = difference is not None and math.isfinite(difference) and difference <= tolerance
    data["comparison"] = {"lasso_states": overview["states"], "lsprepost_states": native["states"],
                          "state_counts_equal": same_count, "max_abs_time_difference": difference,
                          "time_tolerance": tolerance, "time_tolerance_rule": "1e-6 x largest |state time|",
                          "times_equal": same_times, "difference_overflow": overflow}
    return CheckResult(name="backends_agree", status="passed" if same_count and same_times else "failed")


def _result(status: str, data: dict, job_id: str, backend: str = "lasso", **fields) -> dict:
    return JobResult(operation="result_info", status=status, backend=backend, job_id=job_id, data=data,
                     scope="d3plot family with binout/ASCII files in the same folder; inputs unchanged",
                     **fields).model_dump(mode="json")


def _record(directory, manifest: dict, result: dict) -> dict:
    atomic_json(directory / "job.json", {**manifest, "status": result["status"], "result": result})
    return result


def _error(error: Exception) -> dict:
    return {"type": type(error).__name__, "message": str(error) or type(error).__name__}


__all__ = ["TIME_RELATIVE_TOLERANCE", "result_info"]
