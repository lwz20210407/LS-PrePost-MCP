"""One bounded, serial Q03 comparison, with independently verifiable child jobs."""
from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

import numpy as np

from .domain.results import lasso_backend as lb
from .field_contracts import ResultSelection, SamplingSpec
from .fringe_sampling import RTOL, TIME_RTOL, _table, _verified_export
from .fringe_validation import confirm_staging, digest, require, verify_batch
from .jobs import fingerprint
from .native.versions import require_capability
from .native_field_table import NativeFieldTimeError
from .native_results import STAGING_BYTE_LIMIT, STAGING_FILE_LIMIT, STRESS_KEYS, field_script

BATCH_SIZE = 1000
MAX_ROWS = 100_000


def plan(workspace, records, count):
    """A child keeps its entire staged family as evidence. Budget for all copies before launch."""
    require(1 <= count <= MAX_ROWS, f"Native tensor comparison requires 1..{MAX_ROWS} returned entities")
    batches = (count + BATCH_SIZE - 1) // BATCH_SIZE
    files = len(records) * batches
    size = sum(r["size_bytes"] for r in records) * batches
    require(files <= STAGING_FILE_LIMIT and size <= STAGING_BYTE_LIMIT,
            f"Combined native tensor staging exceeds 1000 files / 2 GiB ({files} files, {size} bytes)")
    require(shutil.disk_usage(workspace).free > size, "Insufficient workspace space for all staged input copies")
    return dict(planned=batches, batch_limit=BATCH_SIZE, staged_files=files, staged_bytes=size, entities=count)


def _explicit(folder, job, ids, snapshot, exe, version, state, time, layer, family, units):
    """Verify a raw SCL export. Physical filtering was already applied by the tensor reader."""
    params, data = job["parameters"], job["data"]
    spec = data["field_spec"]
    sampling = SamplingSpec.native_fields(family, layer, STRESS_KEYS)
    require(job["job_directory"] == str(folder) and job["executable"] == fingerprint(exe)
            and job["inputs"] == [fingerprint(p) for p in snapshot.plan.paths]
            and job["backend"] == "lsprepost" and job["native_channel"] == "scl",
            "Native tensor job input or executable changed")
    require(params["domain"] == family and params["entity_ids"] == ids and params["states"] == [state]
            and params["fields"] == data["fields"] == STRESS_KEYS and params["units"] == units
            and params["integration_point"] == data["integration_point"] == layer
            and params["field_spec"] == spec and spec["selection"] == ResultSelection(family, ids, [state]).describe()
            and spec["sampling"] == sampling.describe() and spec["fields"] == STRESS_KEYS
            and spec["sampling_by_field"] == dict.fromkeys(STRESS_KEYS, sampling.describe())
            and spec["units"]["label"] == units, "Native tensor sampling mismatch")
    require(params["validity_policy"] == data["validity_policy"] == "raw"
            and data["physical_deletion_filter_applied"] is False and data["validity"] is None
            and data["excluded_deleted_count"] is None
            and data["row_count"] == data["requested_row_count"] == data["unfiltered_native_row_count"] == len(ids),
            "Native tensor population mismatch")
    program = field_script(family, ids, [state], STRESS_KEYS, sampling.native_selector)
    require(verify_batch(folder, program, exe=exe) == version
            and job["process"]["capabilities"]["version_source"] == "file_version_resource",
            "Native tensor version changed")
    confirm_staging(folder, snapshot)
    names = ("job.json", "results.csv", "native.csv", "extract.scl", "commands.cfile", "lspost.msg", "engine-result.json")
    for name in names:
        path = folder / name
        require(path.resolve(strict=True) == path, "Redirected tensor evidence")
    require(json.loads((folder / "engine-result.json").read_bytes()) == job["engine_result"]
            and json.loads((folder / "job.json").read_bytes()) == json.loads(json.dumps(job, allow_nan=False)),
            "Native tensor receipt changed")
    table = folder / "results.csv"
    artifact, = job["artifacts"]
    require(artifact["kind"] == "csv" and artifact["validated"] is True and artifact["row_count"] == len(ids)
            and Path(artifact["path"]) == table and artifact["sha256"] == digest(table)
            and artifact["size"] == table.stat().st_size, "Native tensor artifact mismatch")
    native = _table(table, ids, state, time)
    require(np.isfinite(native).all() and np.array_equal(native, _table(folder / "native.csv", ids, state, time)),
            "Nonfinite or inconsistent native tensor export")
    return native, {name: digest(folder / name) for name in names}


def _compare(values, native, ids):
    atol = 1e-6 * np.max(np.abs(native), axis=0)
    bad = np.argwhere(~np.isclose(native, values, rtol=RTOL, atol=atol))
    if bad.size:
        i, j = bad[0]
        raise ValueError(f"Native/LASSO stress disagreement at user ID {ids[i]}, {STRESS_KEYS[j]}: "
                         f"native={native[i, j]}, reader={values[i, j]}")
    return dict(atol=atol.tolist(), max_absolute_error=float(np.max(np.abs(values - native))))


def run(service, snapshot, manifest, family, ids, state, time, layer, units, *, values=None, shell=None):
    """Never fall back to a subset. Record the current child even if native validation fails."""
    progress = manifest["native_batches"] = dict(stage="preflight", completed=0, batches=[])
    workspace = service.settings.workspace
    progress.update(plan(workspace, snapshot.records, len(ids)))
    require(service._native_context.executor is None, "Multi-batch tensors require direct batch execution")
    with service._guard():
        times = lb.state_times(snapshot.plan.source).astype(float)
    require(1 <= state <= len(times) and times[state-1] == time, "Unexpected tensor state or time")
    others = np.delete(times, state-1)
    require(np.all(np.abs(others - time) > 1e-6 * (np.abs(others) + abs(time))),
            "Overlapping native state time tolerances")
    exe = service.settings.native_executable().resolve(strict=True)
    profile = require_capability(exe, "batch")
    version = profile["file_version"]
    require(profile["version_source"] == "file_version_resource" and version,
            "Multi-batch tensors require an executable file version resource")
    selection = ResultSelection(family, ids, [state]).describe()
    selection["full_request_location"] = "jobs.tensor_batches in order, child parameters.entity_ids"
    progress.update(selection=selection, file_version=version, exe=str(exe), exe_sha256=digest(exe))
    jobs = manifest.setdefault("jobs", {})["tensor_batches"] = []
    for start in range(0, len(ids), BATCH_SIZE):
        group = ids[start:start+BATCH_SIZE]
        item = dict(batch=len(jobs)+1, first_row=start+1, last_row=start+len(group),
                    first_id=group[0], last_id=group[-1], count=len(group),
                    selection_sha256=ResultSelection(family, group, [state]).describe()["ordered_selection_sha256"])
        progress["batches"].append(item)
        progress.update(stage="native", current=item["batch"])
        with service._guard():
            snapshot.verify()
        job = service.extract_native_fields(str(snapshot.plan.source), family, list(group), [state],
                                            list(STRESS_KEYS), layer, units,
                                            validity_policy="raw" if shell is None else "alive")
        uid = item["job_id"] = job.get("job_id")
        require(isinstance(uid, str) and re.fullmatch("[0-9a-f]{32}", uid) and uid not in jobs,
                "Missing or repeated native tensor job ID")
        jobs.append(uid)
        # The raw clock may be rejected before the child publishes its CSV.
        # Classify that failure alongside other state-time evidence checks.
        error = job.get("error")
        if isinstance(error, dict) and error.get("type") == NativeFieldTimeError.__name__:
            progress.update(stage="evidence")
        require(job["status"] == "succeeded" and job["action"] == "extract_native_fields",
                f"Native tensor child failed: {job.get('error')}")
        progress.update(stage="evidence")
        folder = workspace / "jobs" / uid
        config = job["process"]["configuration"]
        checksum = config["source_sha256"]
        require(config["source_modified"] is False and re.fullmatch("[0-9a-f]{64}", checksum)
                and Path(config["directory"]) == folder / "native-config"
                and progress.setdefault("config_sha256", checksum) == checksum, "Native configuration changed")
        args = (snapshot, exe, version, state, time, layer)
        if shell is None:
            native, hashes = _explicit(folder, job, group, *args, family, units)
        else:
            native, hashes = _verified_export(folder, job, shell.subset(start, group), *args, units)
        item.update(sha256=hashes)
        with service._guard():
            snapshot.verify()
        progress.update(stage="comparison")
        if shell is None:
            item.update(_compare(values[start:start+len(group)], native, group))
        else:
            item.update(shell.compare(start, native))
        progress["completed"] += 1
    progress.pop("current")
    progress.update(stage="aggregation")
    return progress


def compare(service, snapshot, manifest, raw, layer):
    progress = run(service, snapshot, manifest, raw["family"], raw["ids"].tolist(), raw["state"], raw["time"],
                   layer, raw["units"], values=raw["values"])
    groups = progress["batches"]
    return dict(backend="lsprepost", job_ids=manifest["jobs"]["tensor_batches"], entities=progress["entities"],
                components=list(lb.STRESS), native_selector=layer, reader_sampling=raw["sampling"],
                file_version=progress["file_version"], selection=progress["selection"],
                rtol=RTOL, time_rtol=TIME_RTOL, time_atol=0., batch_count=len(groups),
                atol_by_batch=[b["atol"] for b in groups],
                atol_rule="1e-6 times each native component's maximum absolute value within that batch",
                max_absolute_error=max(b["max_absolute_error"] for b in groups),
                sampling="Numerical agreement for these IDs and selector only. No general layer remapping.")


def verify(progress, workspace, snapshot):
    progress.update(stage="final_verification")
    require(digest(Path(progress["exe"])) == progress["exe_sha256"], "Native executable changed")
    require(progress["completed"] == progress["planned"] == len(progress["batches"]), "Incomplete tensor batches")
    for item in progress["batches"]:
        progress["current"] = item["batch"]
        folder = workspace / "jobs" / item["job_id"]
        confirm_staging(folder, snapshot)
        for name, checksum in item["sha256"].items():
            path = folder / name
            require(path.resolve(strict=True) == path and digest(path) == checksum,
                    f"Native tensor evidence changed: {name}")
    progress.pop("current")
    progress.update(stage="publication")


def failure(progress, error):
    detail = dict(stage=progress["stage"], completed=progress["completed"],
                  planned=progress.get("planned"), published=False)
    if "current" in progress:
        item = progress["batches"][progress["current"] - 1]
        detail.update({k: item.get(k) for k in ("batch", "first_row", "last_row", "first_id", "last_id", "job_id")})
        error["message"] = f"Native tensor batch {detail['batch']}/{detail['planned']}: {error['message']}"
    progress["failure"] = error["native_batches"] = detail
