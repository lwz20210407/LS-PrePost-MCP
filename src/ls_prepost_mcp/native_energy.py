"""Q12 opt-in SCLBinout comparison against the complete reader family, before delivery."""

import csv
import hashlib
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from . import native_energy_scl as scl
from .domain.results import energy, mpp_shards
from .jobs import fingerprint
from .native.versions import require_capability
from .native_numbers import parse_native_number
from .native_results import finish_native

RTOL = 2e-5
ATOL_FACTOR = 1e-6
TIME_RTOL = 1e-6


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def identity(path):
    entry = fingerprint(path)
    if not entry.get("sha256"):
        entry["sha256"] = digest(path)
        entry.pop("hash_note", None)
    return entry


@dataclass(frozen=True)
class Branch:
    ids: tuple[int, ...]
    times: np.ndarray
    components: tuple[str, ...]
    values: dict
    omitted: tuple[str, ...]

    @property
    def samples(self):
        return len(self.ids) * len(self.times) * len(self.components)

    def describe(self):
        return dict(
            entity_ids=list(self.ids) if self.ids != (0,) else [],
            components=list(self.components),
            samples=self.samples,
            states=len(self.times),
            stored_components_not_compared=list(self.omitted),
        )


def _branch(name, records):
    """Only fields present for the full population are admissible."""
    if not records:
        raise ValueError(f"No {name} records for the requested native comparison")
    ids = tuple(records)
    if name == "matsum" and any(type(i) is not int or not 1 <= i <= 2_000_000_000 for i in ids):
        raise ValueError("MATSUM comparison requires positive stored Part IDs")
    times = np.asarray(records[ids[0]]["time"], dtype=float)
    if (
        times.ndim != 1
        or not times.size
        or not np.isfinite(times).all()
        or not np.all(np.diff(times) > 0)
        or any(not np.array_equal(item["time"], times) for item in records.values())
    ):
        raise ValueError(f"Native {name} comparison requires one strictly increasing stored time axis")
    known = energy.ENERGIES if name == "glstat" else energy.PART_FIELDS
    stored = {key for key in known if any(v.get(key) is not None for v in records.values())}
    components = tuple(key for key in scl.FIELDS[name] if key in stored)
    if not components:
        raise ValueError(f"No supported stored {name} energy columns for native comparison")
    values = {}
    for uid, record in records.items():
        for key in components:
            y = np.asarray(record.get(key), dtype=float)
            if y.shape != times.shape or not np.isfinite(y).all():
                raise ValueError(f"Incomplete stored {name} {key} for {uid}")
            values[uid, key] = y
    return Branch(ids, times, components, values, tuple(sorted(stored.difference(components))))


def _plan(source, inputs, branches):
    """SCL reads only one staged file at a time. Resolve branch ownership across all ranks."""
    catalog = mpp_shards.catalog(source)
    files = {path.name: path for path in inputs}
    if len(files) != len(inputs) or set(catalog["shards"]) != {
        f for f in files if mpp_shards.SHARD.fullmatch(f)
    }:
        raise ValueError("Energy shard membership changed during native admission")
    plan = {}
    for name, spec in branches.items():
        found = catalog["entries"].get(name, [])
        if len(found) != 1 or found[0] not in files:
            raise ValueError(f"Native comparison requires one confirmed owner for {name}, found {found}")
        owner = files[found[0]]
        if mpp_shards.lasso_reads(owner) != [owner]:
            raise ValueError(f"Native comparison does not support {name} size continuations")
        plan.setdefault(owner, {})[name] = spec
    return plan


def compare(path, plan):
    """Read each series in original state order and require the full reader population."""
    index = {}
    for name, spec in plan.items():
        for (uid, key), values in spec.values.items():
            index[name, str(uid), key] = dict(
                count=0,
                max_time_error=0.0,
                max_abs_error=0.0,
                atol=ATOL_FACTOR * float(np.max(np.abs(values))),
            )
    total = sum(spec.samples for spec in plan.values())
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        rows = csv.reader(stream, strict=True)
        if next(rows, None) != list(scl.HEADER):
            raise ValueError("Invalid SCL energy table header")
        count = 0
        for row in rows:
            if row == ["ERROR", "unwritten_or_unstable_array"]:
                raise ValueError("SCLBinout returned an unwritten or unstable energy array")
            count += 1
            if len(row) != len(scl.HEADER) or count > total:
                raise ValueError("Malformed or surplus SCL energy rows")
            name, uid, key, state, raw_time, raw_value = row
            stats = index.get((name, uid, key))
            if stats is None:
                raise ValueError("Unexpected SCL branch, component or Part ID")
            spec = plan[name]
            i = stats["count"]
            if i >= len(spec.times) or state != str(i + 1):
                raise ValueError(
                    f"{name} {key} for {uid} has duplicate, missing or out-of-order native states"
                )
            try:
                time, value = parse_native_number(raw_time), parse_native_number(raw_value)
            except ValueError as exc:
                raise ValueError(f"{name} {key} for {uid} at state {state}: {exc}") from exc
            t = float(spec.times[i])
            delta = abs(time - t)
            if delta > TIME_RTOL * abs(t) or (i and time <= stats["last_time"]):
                raise ValueError(f"{name} {key} for {uid} native time axis differs at state {state}")
            expected = float(spec.values[int(uid), key][i])
            error = abs(value - expected)
            if error > stats["atol"] + RTOL * abs(expected):
                raise ValueError(f"{name} {key} for {uid} native value differs at state {state}")
            stats.update(
                count=i + 1,
                last_time=time,
                max_time_error=max(stats["max_time_error"], delta),
                max_abs_error=max(stats["max_abs_error"], error),
            )
    if count != total:
        raise ValueError(f"Incomplete SCL energy table, expected {total} and received {count}")
    return dict(
        samples=count,
        series=len(index),
        max_abs_error=max(v["max_abs_error"] for v in index.values()),
        max_time_error=max(v["max_time_error"] for v in index.values()),
    )


def _compare_owner(service, owner, spec, expected, binary, params, jobs):
    files = {}

    def verify_stage(directory):
        staged = directory / "input_data"
        if staged.resolve(strict=True) != staged or digest(staged) != expected["sha256"]:
            raise ValueError("Native energy input differs from the identified shard")

    def build(directory):
        verify_stage(directory)
        scl.write(directory, spec)
        files.update({name: digest(directory / name) for name in ("commands.cfile", "energy.scl")})

    def parse(directory):
        verify_stage(directory)
        if any(digest(directory / name) != value for name, value in files.items()):
            raise ValueError("Native energy commands changed during execution")
        path = directory / "energy-native.csv"
        if path.resolve(strict=True) != path:
            raise ValueError("Unexpected native energy output path")
        stamp = identity(path)
        result = compare(path, spec)
        if identity(path) != stamp:
            raise ValueError("Native energy table changed during comparison")
        result.update(
            script_sha256=files,
            csv_sha256=stamp["sha256"],
            shard=owner.name,
            input_sha256=expected["sha256"],
            executable_sha256=binary["sha256"],
        )
        return result, [dict(**stamp, kind="csv", validated=True, row_count=result["samples"])]

    parameters = dict(
        units=params["units"],
        time_units=params["time_units"],
        branches={name: b.describe() for name, b in spec.items()},
    )
    receipt = finish_native(
        service.settings, service.jobs, "verify_binout_energy", parameters, owner, build, parse, channel="scl"
    )
    jobs.append(receipt["job_id"])
    if receipt["status"] != "succeeded":
        raise ValueError("SCLBinout energy comparison failed: " + receipt["error"]["message"])
    if service.jobs.get(receipt["job_id"]) != receipt:
        raise ValueError("Native energy receipt changed")
    if (
        receipt.get("inputs") != [fingerprint(owner)]
        or receipt.get("executable") != fingerprint(Path(binary["path"]))
        or receipt.get("parameters") != parameters
        or receipt.get("action") != "verify_binout_energy"
    ):
        raise ValueError("Native energy child source, executable or parameters differ")
    path = service.jobs.root / receipt["job_id"] / "energy-native.csv"
    if receipt["data"]["csv_sha256"] != digest(path):
        raise ValueError("Native energy artifact changed after comparison")
    return dict(job_id=receipt["job_id"], **receipt["data"])


def verify(service, source, records, parts, inputs, manifest):
    if service._native_context.executor is not None:
        raise ValueError("Native energy comparison requires direct batch execution")
    params = manifest["parameters"]
    branches = {"glstat": _branch("glstat", {0: records})}
    if params["include_parts"]:
        branches["matsum"] = _branch("matsum", parts)
    samples = sum(b.samples for b in branches.values())
    if samples > energy.MAX_ROWS:
        raise ValueError("Native energy comparison exceeds one million scalar samples")
    plan = _plan(source, inputs, branches)
    executable = service.settings.native_executable().resolve(strict=True)
    profile = require_capability(executable, "batch")
    if profile["version_source"] != "file_version_resource" or not profile["file_version"]:
        raise ValueError("Native energy comparison requires executable file version evidence")
    binary = identity(executable)
    manifest.update(executable=binary, native_jobs=[])
    results = []
    for owner, spec in plan.items():
        if identity(owner) != inputs[owner] or identity(executable) != binary:
            raise ValueError("Native energy input or executable changed before comparison")
        results.append(
            _compare_owner(service, owner, spec, inputs[owner], binary, params, manifest["native_jobs"])
        )
    if identity(executable) != binary:
        raise ValueError("Native energy executable changed during comparison")
    return dict(
        status="verified_subset",
        backend="lsprepost",
        file_version=profile["file_version"],
        executable_sha256=binary["sha256"],
        sample_count=samples,
        series_count=sum(r["series"] for r in results),
        jobs=results,
        branches={name: spec.describe() for name, spec in branches.items()},
        shard_owners={name: path.name for path, subset in plan.items() for name in subset},
        time_rtol=TIME_RTOL,
        time_atol=0.0,
        value_rtol=RTOL,
        value_atol_factor=ATOL_FACTOR,
        reference="Each stored curve, atol = value_atol_factor * max(abs(reader values))",
        scope="Supported raw GLSTAT and requested MATSUM columns only. Derived metrics and thresholds are excluded.",
    )
