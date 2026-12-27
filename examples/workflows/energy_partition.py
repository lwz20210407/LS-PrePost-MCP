"""Compare GLSTAT and the sum of every MATSUM Part ID at identical binout times.

Run python -m examples.workflows.energy_partition input/binout fresh-output.
Only caller-supplied limits are sent to check_energy. The separate partition
differences are descriptive: no assumed tolerance, alignment or resampling.
"""

import argparse
import asyncio
import csv
import json
import math
from pathlib import Path

import numpy as np

from examples.workflows import registered_readback as shared
from examples.workflows.engineering_request import call
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.domain.results.energy import MAX_ROWS, PART_FIELDS, PART_HEADER, SERIES_HEADER
from ls_prepost_mcp.fringe_validation import artifact_paths, digest, require

ARTIFACTS = {"energy_balance.csv": "csv", "part_energy.csv": "csv", "summary.json": "json"}
COLUMNS = ("state", "time", "component", "global_value", "parts_sum", "global_minus_parts", "missing_parts")


def rows(path, header):
    with path.open("r", newline="", encoding="utf-8-sig") as stream:
        reader = csv.reader(stream, strict=True)
        require(next(reader, None) == list(header), "Unexpected energy CSV header")
        for row in reader:
            require(len(row) == len(header), "Ragged energy CSV")
            yield row


def numbers(row, columns):
    result = []
    for j in columns:
        if row[j] == "":
            result.append(np.nan)
        else:
            value = float(row[j])
            require(math.isfinite(value), "Nonfinite energy sample")
            result.append(value)
    return result


def tables(paths, summary):
    """Keep missing components distinct from recorded zero, including entirely absent fields."""
    parts = summary["parts"]
    ids = [part["part_id"] for part in parts.values()]
    states = summary["sample_count"]
    require(summary["part_status"] == "read" and len(ids) == summary["parts_analyzed"] and ids
            and all(type(uid) is int and uid > 0 and str(uid) == key
                    for uid, key in zip(ids, parts, strict=True)), "Incomplete MATSUM Part IDs")
    require(type(states) is int and 0 < states * len(ids) <= MAX_ROWS
            and all(item["sample_count"] == states for item in parts.values()),
            "Different time grid lengths or oversized MATSUM table")
    clock = np.empty(states)
    values = np.empty((states, len(PART_FIELDS)))
    columns = [SERIES_HEADER.index(key) for key in PART_FIELDS]
    count = 0
    for row in rows(paths["energy_balance.csv"], SERIES_HEADER):
        require(count < states, "Surplus GLSTAT state")
        clock[count] = float(row[0])
        values[count] = numbers(row, columns)
        count += 1
    require(count == states and np.isfinite(clock).all() and (np.diff(clock) > 0).all()
            and [clock[0], clock[-1]] == summary["time_range"], "Unconfirmed GLSTAT time grid")
    positions = {str(uid): k for k, uid in enumerate(ids)}
    counts = [0] * len(ids)
    array = np.empty((len(ids), states, len(PART_FIELDS)))
    columns = [PART_HEADER.index(key) for key in PART_FIELDS]
    for row in rows(paths["part_energy.csv"], PART_HEADER):
        require(row[1] in positions, "Unregistered MATSUM Part ID")
        k = positions[row[1]]
        state = counts[k]
        require(state < states and float(row[0]) == clock[state], "MATSUM and GLSTAT time grids differ")
        array[k, state] = numbers(row, columns)
        counts[k] += 1
    require(counts == [states] * len(ids), "Missing or repeated MATSUM rows")
    for j, key in enumerate(PART_FIELDS):
        require(int(np.isnan(values[:, j]).sum()) == summary["missing_samples"][key],
                "GLSTAT missing count differs from the report")
        for k, part in enumerate(parts.values()):
            require(int(np.isnan(array[k, :, j]).sum()) == part["missing_samples"][key],
                    "MATSUM missing count differs from the report")
    return clock, values, array


def compare(paths, summary, destination):
    """Write signed differences. A missing term leaves the sum and difference empty."""
    clock, values, parts = tables(paths, summary)
    report = {}
    with destination.open("x", encoding="utf8", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(COLUMNS)
        for j, key in enumerate(PART_FIELDS):
            maximum = None
            count = 0
            for i, time in enumerate(clock):
                observed = float(values[i, j]) if np.isfinite(values[i, j]) else None
                population = parts[:, i, j]
                missing = int(np.isnan(population).sum())
                total = None if missing else math.fsum(population)
                delta = None
                if observed is not None and total is not None:
                    delta = observed - total
                    require(math.isfinite(delta), "Nonfinite energy difference")
                    count += 1
                    if maximum is None or abs(delta) > abs(maximum["difference"]):
                        maximum = dict(state=i + 1, time=float(time), global_value=observed,
                                       parts_sum=total, difference=delta)
                writer.writerow((i + 1, float(time), key, observed, total, delta, missing))
            report[key] = dict(compared=count, unavailable=len(clock) - count, largest_absolute_gap=maximum)
    return report


def inspect(job, work, source, files, native, limits, units, time_units):
    require(job.operation == "check_energy" and job.error is None and job.status == "succeeded",
            f"Complete GLSTAT and MATSUM reports required, check {job.job_id}: {job.error or job.warnings}")
    paths = artifact_paths(job, work, ARTIFACTS)
    folder = paths["summary.json"].parent
    manifest = folder / "job.json"
    require(manifest.resolve(strict=True) == manifest, "Redirected energy manifest")
    record = json.loads(manifest.read_bytes())
    data = job.data
    params = record["parameters"]
    require(record["result"] == job.model_dump(mode="json") and record["job_id"] == job.job_id
            and json.loads(paths["summary.json"].read_bytes()) == data and data["time_monotonic"] is True
            and data["input_format"] == params["input_format"] == "binout" and Path(params["path"]) == source
            and data["units"] == params["units"] == units and data["time_units"] == params["time_units"] == time_units
            and params["include_parts"] is True and params["native_check"] is native
            and all(params[k] == v for k, v in limits.items()), "Unconfirmed energy result or options")
    inputs = record["inputs"]
    require(len(inputs) == len(files) and {Path(r["path"]) for r in inputs} == files.keys()
            and inputs == data["input_identities"], "Energy input family changed")
    for item in inputs:
        expected = files[Path(item["path"])]
        expected_hash = expected["sha256"] if native or expected["size"] <= 64 * 1024 * 1024 else None
        require(item["size"] == expected["size"] and item["mtime_ns"] == expected["mtime_ns"]
                and item.get("sha256") == expected_hash, "Energy input changed")
    proof = data.get("native_comparison")
    if native:
        require(proof and proof["status"] == "verified_subset"
                and set(proof["branches"]) == {"glstat", "matsum"}
                and proof["branches"]["matsum"]["entity_ids"] == [v["part_id"] for v in data["parts"].values()]
                and record["native_jobs"] == [r["job_id"] for r in proof["jobs"]]
                and all(r.get("sha256") for r in inputs), "Missing native comparison")
    else:
        require(proof is None and not record.get("native_jobs"), "Unexpected native job")
    return paths


async def run(source, output, units="as_stored", time_units="as_stored", profile="compact",
              native_executable=None, kinetic_ratio_limit=None, hourglass_ratio_limit=None,
              sliding_ratio_limit=None, residual_ratio_limit=None):
    limits = dict(kinetic_ratio_limit=kinetic_ratio_limit, hourglass_ratio_limit=hourglass_ratio_limit,
                  sliding_ratio_limit=sliding_ratio_limit, residual_ratio_limit=residual_ratio_limit)
    async with shared.connect(source, output, units, time_units, profile, native_executable) as client:
        native = client.executable is not None
        result = await call(client.session, profile, "check_energy", path=str(client.source),
                            units=units, time_units=time_units, input_format="binout", include_parts=True,
                            native_check=native, **{k: v for k, v in limits.items() if v is not None})
        job = JobResult.model_validate(result)
        paths = inspect(job, client.work, client.source, client.files, native, limits, units, time_units)
        destination = client.work.parent / "partition.csv"
        comparison = compare(paths, job.data, destination)
        artifact_paths(job, client.work, ARTIFACTS)
        data = job.data
        summary = dict(
            job_id=job.job_id, profile=profile, inputs={p.name: info["sha256"] for p, info in client.files.items()},
            artifacts={Path(a.path).name: a.sha256 for a in job.artifacts},
            units=units, time_units=time_units, states=data["sample_count"], time_range=data["time_range"],
            part_ids=[item["part_id"] for item in data["parts"].values()],
            checks=data["checks"], check_energy_verdict=data["verdict"], warnings=data["warnings"],
            native_comparison=data.get("native_comparison"), components=comparison,
            csv=destination.name, csv_sha256=digest(destination),
            scope="GLSTAT minus all stored MATSUM parts at identical times. No partition pass/fail criterion.",
        )
    require(digest(destination) == summary["csv_sha256"], "Partition CSV changed")
    with (destination.parent / "summary.json").open("x", encoding="utf8") as stream:
        json.dump(summary, stream, indent=2, allow_nan=False)
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--units", default="as_stored")
    parser.add_argument("--time-units", default="as_stored")
    parser.add_argument("--profile", choices=("compact", "full"), default="compact")
    parser.add_argument("--native-executable", type=Path)
    for option in ("kinetic", "hourglass", "sliding", "residual"):
        parser.add_argument(f"--{option}-ratio-limit", type=float)
    args = parser.parse_args()
    asyncio.run(run(**vars(args)))
    print(args.output / "summary.json")
