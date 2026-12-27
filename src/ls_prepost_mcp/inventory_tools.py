"""Q01 one-call full inventory, with independent reader and DataCenter child jobs."""

import json
import math
import os
from pathlib import Path

from . import inventory_checks, inventory_program
from .core.contracts import CheckResult, JobResult
from .domain.results import lasso_backend as lb
from .domain.results import mpp_shards
from .domain.results.family import reading_family
from .engine.environment import locate_config
from .fringe_validation import confirm_staging, digest, require
from .native.versions import require_capability
from .native_results import exceeds_staging_limit
from .result_overview import (
    _agreement,
    _clock_artifacts,
    _confine_family,
    _error,
    _record,
    _result,
    result_info,
)


def _siblings(service, source):
    files = {}
    for p in sorted(source.parent.iterdir()):
        if p.name not in lb.ASCII and not mpp_shards.FAMILY.fullmatch(p.name):
            continue
        guard = service.settings.input_path(str(p))
        require(guard == p == p.resolve(strict=True), "Redirected result catalogue file")
        before = p.stat()
        checksum = digest(p)
        after = p.stat()
        require((before.st_size, before.st_mtime_ns, before.st_ino) ==
                (after.st_size, after.st_mtime_ns, after.st_ino), "Result catalogue changed while reading")
        files[p.name] = dict(sha256=checksum, size_bytes=after.st_size, mtime_ns=after.st_mtime_ns)
    return files


def _reader(job, work, snapshot, nearby):
    require(job.operation == "result_info" and job.backend == "lasso" and job.error is None
            and job.status in ("partial", "succeeded"), f"Invalid inventory reader: {job.error}")
    checks = {item.name: item.status for item in job.checks}
    expected = dict(lasso_overview="passed", backends_agree="not_applicable")
    data = dict(job.data)
    if job.status == "partial":
        expected.update(part_identity="missing")
        require(job.warnings and (data["part_id_scope"] == "unconfirmed_title_ids"
                                  or data["part_title_mapping"] == "unconfirmed"),
                "Unexpected partial reader inventory")
    require(checks == expected, "Unexpected reader checks")
    manifest = work / "jobs" / job.job_id / "job.json"
    require(manifest.resolve(strict=True) == manifest, "Redirected reader result")
    record = json.loads(manifest.read_bytes())
    require(record["action"] == "result_info" and record["job_id"] == job.job_id
            and record["inputs"] == list(snapshot.records) and record["result"] == job.model_dump(mode="json"),
            "Reader result is bound to a different model or request")
    if data["times"] is None:
        artifact, = job.artifacts
        path = manifest.parent / "state-times.json"
        require(path == path.resolve(strict=True) == Path(artifact.path) and artifact.kind == "json"
                and artifact.verification == "verified" and artifact.size_bytes == path.stat().st_size
                and artifact.sha256 == digest(path) and data["times_storage"] == "artifact",
                "Changed reader state-time artifact")
        data["times"] = json.loads(path.read_bytes())["reader_times"]
    times = data["times"]
    require(data["state_index_base"] == 1 and len(times) == data["states"] > 0
            and all(type(t) in (int, float) and math.isfinite(t) for t in times)
            and data["time_range"] == [times[0], times[-1]], "Invalid reader time axis")
    table = data["binout"]
    files = sorted(name for name in nearby if mpp_shards.SHARD.fullmatch(name))
    require(table["files"] == files and table["databases"] == sorted({k.split("/")[0] for k in table["entries"]})
            and all(paths and sorted(set(paths)) == paths and set(paths) <= set(files)
                    for paths in table["entries"].values())
            and table["split_over_shards"] == {k: v for k, v in table["entries"].items() if len(v) > 1}
            and data["ascii_files"] == sorted(name for name in nearby if name in lb.ASCII),
            "Result catalogue or shard membership differs")
    return data


def _verify(service, snapshot, nearby, inputs, reader, native, directory):
    for name, checksum in native["sha256"].items():
        path = directory / name
        require(path == path.resolve(strict=True) and digest(path) == checksum, "Changed native inventory evidence")
    require(all(digest(path) == checksum for path, checksum in inputs.items()), "Executable or configuration changed")
    confirm_staging(directory, snapshot)
    with service._guard():
        snapshot.verify()
        require(_siblings(service, snapshot.plan.source) == nearby, "Result catalogue changed during comparison")
    _reader(reader, service.settings.workspace, snapshot, nearby)


def full_inventory(service, path):
    if service._native_context.executor is not None:
        raise ValueError("Full inventory requires direct batch execution")
    source = service._result_source(path)
    plan = _confine_family(service, source)
    work = service.settings.workspace
    directory, manifest = service.jobs.create("result_info", dict(path=str(source), native_check=True,
                                                                  native_scope="inventory"))
    uid = manifest["job_id"]
    jobs = manifest["jobs"] = {}
    stage = "preflight"
    backend = "lasso"
    try:
        require(not exceeds_staging_limit(plan.paths), "Inventory exceeds 1000 input files / 2 GiB")
        with service._guard():
            snapshot = plan.capture()
            nearby = _siblings(service, source)
        manifest.update(inputs=list(snapshot.records), sibling_files=nearby)
        stage = "reader"
        reader = JobResult.model_validate(result_info(service, str(source), False))
        jobs["reader"] = reader.job_id
        data = _reader(reader, work, snapshot, nearby)
        request = inventory_checks.request(data)
        with service._guard(), reading_family(source, snapshot=snapshot):
            arrays = inventory_checks.load(source, data, request)
        executable = service.settings.native_executable().resolve(strict=True)
        cap = require_capability(executable, "batch")
        require(cap["version_source"] == "file_version_resource" and cap["file_version"],
                "Inventory requires a native file version resource")
        config = locate_config(executable, os.environ)
        require(config is not None, "An initialized configuration is required for inventory")
        config = config.resolve(strict=True)
        pinned = {executable: digest(executable), config: digest(config)}
        manifest.update(executable_sha256=pinned[executable], config_sha256=pinned[config], native_request=request)
        with service._guard():
            snapshot.verify()
            require(_siblings(service, source) == nearby, "Result catalogue changed before comparison")
        stage = "native"
        native = JobResult.model_validate(service.run_script(
            language="python", code=inventory_program.for_version(cap["file_version"]), model=str(source),
            file_type="d3plot",
            outputs=inventory_program.OUTPUTS, parameters=request))
        jobs["native"] = native.job_id
        observed, proof = inventory_program.observe(native, work, executable, cap["file_version"],
                                                    config, snapshot, request)
        backend = "lasso+lsprepost"
        stage = "clock"
        require(type(observed["current_state"]) is int and observed["current_state"] == data["states"]
                and type(observed["num_states"]) is int and isinstance(observed["times"], list)
                and all(type(t) in (int, float) and math.isfinite(t) for t in observed["times"]),
                "Invalid native state registry")
        data["lsprepost"] = dict(status=native.status, job_id=native.job_id, states=observed["num_states"],
                                 times=observed["times"], executable=dict(path=str(executable), sha256=pinned[executable]))
        clock = _agreement(data, data["lsprepost"], data)
        require(clock.status == "passed", "Native state count or time axis differs")
        stage = "comparison"
        comparison = inventory_checks.compare(data, arrays, observed, request)
        stage = "verification"
        _verify(service, snapshot, nearby, pinned, reader, proof, work / "jobs" / native.job_id)
        confirmed = comparison["parts"]["confirmed"] and reader.status == "succeeded"
        checks = [CheckResult(name=name, status="passed") for name in
                  ("lasso_overview", "native_inventory", "last_state_active_ids", "requested_values", "input_identity")]
        checks.extend((clock, CheckResult(name="part_identity", status="passed" if confirmed else "missing")))
        warnings = list(reader.warnings)
        if not confirmed:
            warnings.append("Native Part IDs and titles are not certified for reader selections")
        data["inventory"] = dict(**comparison, native=proof, reader_job_id=reader.job_id,
                                 scope="Final-state live IDs. Only listed solid/shell variables were compared. "
                                       "Matches identify numerical candidates, not universal layer order or HSV capacity.")
        artifacts = _clock_artifacts(directory, data)
        result = _result("succeeded" if confirmed else "partial", data, uid, backend,
                         checks=checks, warnings=warnings, artifacts=artifacts)
    except Exception as exc:
        result = _result("failed", {}, uid, backend, error={**_error(exc), "stage": stage, "jobs": jobs})
    return _record(directory, manifest, result)
