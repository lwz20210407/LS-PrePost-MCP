"""Check a result_info inventory and optionally compare one fresh native batch via MCP.

Example: python -m examples.workflows.inventory_readback D:/case/d3plot D:/proof
Adding --native-executable PATH runs one isolated DataCenter batch. By default no
native process starts. Part IDs inferred only from title records stay unconfirmed.
"""

import argparse
import asyncio
import json
import math
import os
import re
import sys
from pathlib import Path

import numpy as np
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from examples.workflows import inventory_observation as probe
from examples.workflows.engineering_request import ROOT, call
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.domain.model.access import confined, root_guard
from ls_prepost_mcp.domain.results import lasso_backend as lb
from ls_prepost_mcp.domain.results import mpp_shards
from ls_prepost_mcp.domain.results.family import plan_family, reading_family
from ls_prepost_mcp.engine.environment import locate_config
from ls_prepost_mcp.fringe_validation import confirm_staging, digest, require
from ls_prepost_mcp.post_backend import selected_database
from ls_prepost_mcp.result_overview import TIME_RELATIVE_TOLERANCE


def positive_ids(values, count, name):
    require(type(count) is int and count >= 0 and type(values) is list and len(values) == count
            and all(type(v) is int and v > 0 for v in values) and len(set(values)) == count,
            f"Invalid or duplicate {name} user IDs")
    return set(values)


def clock(times, observed):
    count, native = observed["num_states"], observed["times"]
    require(type(count) is int and type(observed["current_state"]) is int
            and len(times) == count == observed["current_state"] and isinstance(native, list)
            and len(native) == count and all(type(v) in (float, int) and math.isfinite(v) for v in native),
            "Native state count or time vector differs")
    tolerance = TIME_RELATIVE_TOLERANCE * max(map(abs, times))
    deviation = max(abs(x - y) for x, y in zip(times, native, strict=True))
    require(math.isfinite(deviation) and deviation <= tolerance, "Native time axis differs")
    return dict(states=count, time_tolerance=tolerance, max_abs_time_difference=deviation)


def part_check(data, observed):
    rows = observed["parts"]
    require(type(observed["num_parts"]) is int and observed["num_parts"] == observed["num_validparts"]
            and all(type(row["title"]) is str for row in rows), "Unresolved native Part list")
    ids = positive_ids([row["id"] for row in rows], observed["num_validparts"], "native Part")
    if data["part_id_scope"] != "stored_user_ids":
        require(all(p["title"] is None for p in data["parts"]), "Title-only data claims Part ownership")
        return dict(confirmed=False, native_count=len(ids), reason="Unconfirmed reader user IDs")
    declared = positive_ids([p["id"] for p in data["parts"]], len(data["parts"]), "reader Part")
    require(declared == ids, "Mismatched Part identities")
    if data["part_title_mapping"] not in ("stored_user_ids", "internal_ordinal"):
        require(all(p["title"] is None for p in data["parts"]), "Unresolved Part title mapping")
        return dict(confirmed=False, native_count=len(ids), reason="No confirmed titles")
    require({p["id"]: p["title"] for p in data["parts"]} == {r["id"]: r["title"].strip() for r in rows},
            "Native Part titles differ by user ID")
    return dict(confirmed=True, native_count=len(ids), mapping=data["part_title_mapping"])


def history_check(name, row, stored, alive, native, order):
    """Find matches across the complete live population. Never assume a point ordering."""
    n = row["history_variables"]
    channels = native["channels"]
    if not n:
        require(not channels and stored is None, "Unexpected history arrays")
        return {}
    labels = ("LOWER", "MIDDLE", "UPPER") if name == "shell" else ("1",)
    expected = {f"{index}.{label}" for index in range(1, n + 1) for label in labels}
    require(set(channels) == expected and stored is not None and stored.ndim == 4
            and stored.shape[:2] == (1, len(alive)) and stored.shape[3] == n
            and stored.shape[2] > 0 and alive.any(), "Misaligned history channels")
    source = stored[0, alive].astype(float)
    require(np.isfinite(source).all(), "Nonfinite stored live history variables")
    population = {}
    for key, raw in sorted(channels.items()):
        require(type(raw) is list and len(raw) == len(alive)
                and all(type(x) in (float, int) and math.isfinite(x) for x in raw),
                "Invalid native history values")
        native_values = np.asarray(raw, dtype=float)[order][alive]
        index = int(key.split(".")[0]) - 1
        target = source[:, :, index]
        with np.errstate(over="ignore"):
            err = np.abs(native_values[:, None] - target)
        # Same component tolerance as the Q03 tensor point comparison.
        atol = 1e-6 * np.max(np.abs(native_values))
        matched = np.flatnonzero(np.all(err <= atol + 2e-5 * np.abs(target), axis=0))
        require(matched.size, f"No stored point matches {name} history {key}")
        population[key] = dict(matches=(matched + 1).tolist(), checked=int(alive.sum()),
                               max_abs_error=err[:, matched].max(axis=0).tolist())
    return population


def compare(data, arrays, observed):
    result = clock(data["times"], observed)
    result["parts"] = part_check(data, observed)
    result["elements"] = {}
    require(type(observed["num_nodes"]) is int and observed["num_nodes"] == len(arrays["node_ids"]),
            "Native node count differs")
    require(set(observed["elements"]) == set(data["elements"]) == {
        name for name, fields in lb.FAMILIES.items() if len(arrays.get(fields[0], []))
    }, "Element family mismatch")
    active = positive_ids(observed["active"], observed["num_active"], "active element")
    all_ids = set()
    for name, row in data["elements"].items():
        ids, flags, _, hsv, _, _ = lb.FAMILIES[name]
        native = observed["elements"][name]
        stored = positive_ids(arrays[ids].tolist(), row["count"], f"reader {name}")
        registered = positive_ids(native["ids"], native["count"], f"native {name}")
        require(stored == registered and not all_ids.intersection(stored),
                f"Native IDs differ or model-wide IDs overlap for {name}")
        all_ids.update(stored)
        require(flags in arrays and arrays[flags].shape == (1, row["count"]),
                f"No aligned deletion data for {name}")
        codes = arrays[flags][0]
        require(codes.dtype.kind in "biuf" and np.isfinite(codes).all() and np.all(codes >= 0)
                and np.all(codes == np.floor(codes)), "Invalid deletion codes")
        alive = codes != 0
        deleted = row["deleted_at_last_state"]
        require(type(deleted) is int and deleted == int((~alive).sum())
                and active.intersection(stored) == set(arrays[ids][alive].tolist()),
                f"Last-state active population differs for {name}")
        positions = {uid: i for i, uid in enumerate(native["ids"])}
        order = [positions[int(uid)] for uid in arrays[ids]]
        channels = history_check(name, row, arrays.get(hsv), alive, native, order)
        result["elements"][name] = dict(count=len(stored), deleted=deleted, active=len(stored) - deleted,
                                         channels=channels)
    require(type(observed["num_elements"]) is int and len(all_ids) == observed["num_elements"]
            and active <= all_ids, "Native model-wide element identity differs")
    result["nodes"] = observed["num_nodes"]
    return result


def siblings(folder, guard):
    """Catalogue and bind the files beside the result without following an escaping link."""
    files = {}
    for path in sorted(folder.iterdir()):
        guard(path)
        if path.is_file() and (path.name in lb.ASCII or mpp_shards.FAMILY.fullmatch(path.name)):
            files[path.name] = digest(path)
    return files


def reader(job, work, snapshot, nearby):
    data = job.data
    checks = {c.name: c.status for c in job.checks}
    expected = {"lasso_overview": "passed", "backends_agree": "not_applicable"}
    if job.status == "partial":
        expected["part_identity"] = "missing"
        require(job.warnings and (data["part_id_scope"] == "unconfirmed_title_ids"
                                  or data["part_title_mapping"] == "unconfirmed"), "Unexpected partial result")
    require(job.operation == "result_info" and job.backend == "lasso" and job.error is None
            and job.status in ("partial", "succeeded") and checks == expected
            and re.fullmatch("[0-9a-f]{32}", job.job_id or ""), f"Invalid reader job: {job.error}")
    manifest = work / "jobs" / job.job_id / "job.json"
    require(manifest.resolve(strict=True) == manifest, "Redirected reader job")
    record = json.loads(manifest.read_bytes())
    require(record["inputs"] == list(snapshot.records) and record["result"] == job.model_dump(mode="json"),
            "Unbound reader result")
    if data["times"] is None:
        artifact, = job.artifacts
        path = manifest.parent / "state-times.json"
        require(path.resolve(strict=True) == path == Path(artifact.path) and artifact.kind == "json"
                and artifact.verification == "verified" and artifact.size_bytes == path.stat().st_size
                and artifact.sha256 == digest(path) and data["times_storage"] == "artifact",
                "Changed reader state-time file")
        data = {**data, "times": json.loads(path.read_bytes())["reader_times"]}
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
            and data["ascii_files"] == sorted(name for name in nearby if name in lb.ASCII), "Sibling files differ")
    return data


async def run(source, output, profile="compact", native_executable=None):
    require(profile in ("compact", "full"), "Unknown MCP profile")
    roots = tuple(Path(p) for p in os.getenv("LSPP_ALLOWED_ROOTS", "").split(os.pathsep) if p)
    guard = root_guard(roots or (source.absolute().parent,))
    guard(source.absolute())
    source, output = source.resolve(strict=True), output.resolve()
    require(not output.is_relative_to(source.parent) and os.pathsep not in str(source.parent),
            "Use a fresh workspace outside the source folder")
    with confined(guard):
        snapshot = plan_family(source, guard).capture()
        nearby = siblings(source.parent, guard)
    output.mkdir(parents=True, exist_ok=False)
    work = output / "work"
    env = dict(os.environ, LSPP_WORKSPACE=str(work), LSPP_TOOL_PROFILE=profile,
               LSPP_ALLOWED_ROOTS=str(source.parent), PYTHONPATH=os.pathsep.join((str(ROOT / "src"), str(ROOT))))
    for key in ("LSPP_EXECUTABLE", "LSPP_EXECUTABLES"):
        env.pop(key, None)
    native = {}
    if native_executable:
        executable = native_executable.resolve(strict=True)
        config = locate_config(executable, env)
        require(config is not None, "A known source configuration is required")
        native = {executable: digest(executable), config: digest(config)}
        env["LSPP_EXECUTABLE"] = str(executable)
    server = StdioServerParameters(command=sys.executable, args=["-B", "-m", "ls_prepost_mcp.server"],
                                   cwd=str(output), env=env)
    try:
        async with stdio_client(server) as (rx, tx), ClientSession(rx, tx) as session:
            await session.initialize()
            job = JobResult.model_validate(await call(session, profile, "result_info", path=str(source)))
            data = reader(job, work, snapshot, nearby)
            request = probe.parameters(data) if native else None
            summary = dict(profile=profile, reader_job_id=job.job_id, reader_status=job.status,
                           warnings=list(job.warnings), states=data["states"], time_range=data["time_range"],
                           elements=data["elements"], parts=data["parts"], part_id_scope=data["part_id_scope"],
                           part_title_mapping=data["part_title_mapping"], variables=data["variables"],
                           header=data["header"], binout=data["binout"], ascii_files=data["ascii_files"],
                           siblings_sha256=nearby, family_sha256={
                               Path(r["path"]).name: r["sha256"] for r in snapshot.records},
                           native_run=bool(native))
            if native:
                fields = [key for f in data["elements"] for key in (lb.FAMILIES[f][1], lb.FAMILIES[f][3])
                          if key in data["variables"]]
                with confined(guard), reading_family(source, snapshot=snapshot):
                    db, _ = selected_database(source, [data["states"]], fields)
                native_job = JobResult.model_validate(await call(
                    session, profile, "run_script", language="python", code=probe.SCRIPT, model=str(source),
                    file_type="d3plot", outputs=probe.OUTPUTS, parameters=request))
        if native:
            observed, proof = probe.observe(native_job, work, executable, config, snapshot, request)
            comparison = compare(data, db.arrays, observed)
            confirm_staging(work / "jobs" / native_job.job_id, snapshot)
            summary.update(comparison=comparison, native=proof, executable_sha256=native[executable],
                           config_sha256=native[config],
                           scope="Every state time, IDs, last-state deletion and readable channels on live elements. "
                                 "A numerical match does not certify a universal layer map or native channel ceiling.")
    finally:
        with confined(guard):
            snapshot.verify()
            require(siblings(source.parent, guard) == nearby, "Sibling file identity changed")
        require(all(digest(p) == checksum for p, checksum in native.items()), "Executable/configuration changed")
    with (output / "summary.json").open("x", encoding="utf8") as stream:
        json.dump(summary, stream, allow_nan=False, indent=2)
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--profile", choices=["compact", "full"], default="compact")
    parser.add_argument("--native-executable", type=Path)
    args = parser.parse_args()
    report = asyncio.run(run(**vars(args)))
    print(json.dumps(report, allow_nan=False, indent=2))
