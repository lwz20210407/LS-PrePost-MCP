"""Q06 optional native reference for stored, ID-addressed scalar binout curves."""

from __future__ import annotations

import csv
import shutil
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from . import native_binout_scl as scl
from . import native_binout_xy as xy
from . import native_elout_xy as beam
from . import native_rbdout_xy as rbd
from . import native_rcforc_xy as rc
from . import native_spcforc_xy as spc
from .core.contracts import JobResult
from .domain.results import mpp_shards
from .jobs import fingerprint
from .native.versions import require_capability, require_rbdout_xy
from .native_energy import ATOL_FACTOR, RTOL, TIME_RTOL, digest, identity
from .native_numbers import parse_native_number
from .native_results import finish_native


def align_stored_ids(curve):
    """Restore two known LSDA entity axes without guessing any IDs from the column number."""
    kind = curve["database"], curve["branch"]
    name = curve["component"]
    if kind not in (("spcforc", None), ("elout", "beam")) or name not in scl.COMPONENTS[kind]:
        return curve
    times, values = curve["time"], np.asarray(curve["values"])
    if values.ndim not in (1, 2) or len(values) != len(times) or not values.size:
        raise ValueError("This binout component needs a nonempty scalar per entity and state")
    width = 1 if values.ndim == 1 else values.shape[1]
    metadata = dict(curve["entity_metadata"])
    if kind[0] == "spcforc":
        axis = "force_ids" if name.endswith("_force") else "moment_ids"
        ids = metadata.get(axis)
        if ids is None:
            # Existing static registries in other layouts keep their original semantics.
            return curve
        if curve["ids"] is not None and curve["ids"] != ids:
            raise ValueError("Conflicting SPCFORC entity ID registries")
    else:
        ids = curve["ids"]
        if ids is None or len(ids) == width:
            return curve
        if len(curve["shards"]) != 1 or len(ids) != len(times) * width:
            raise ValueError("Unaligned per-state ELOUT beam IDs")
        table = np.asarray(ids).reshape(len(times), width)
        if not np.all(table == table[0]):
            raise ValueError("ELOUT beam IDs vary by state, no fixed-column mapping is possible")
        ids = ids[:width]
        axis = "ids (identical at every stored state)"
    if (
        len(ids) != width
        or any(type(uid) is not int or not 1 <= uid <= 2_000_000_000 for uid in ids)
        or len(set(ids)) != len(ids)
    ):
        raise ValueError("Binout component needs an aligned, unique, positive entity ID registry")
    metadata["entity_id_source"] = axis
    return dict(curve, ids=ids, entity_metadata=metadata)


def _family(service, source):
    return {
        service.settings.input_path(str(p)): identity(p)
        for owner in mpp_shards.shards(source)
        for p in mpp_shards.lasso_reads(owner)
    }


@dataclass(frozen=True)
class InputPlan:
    files: dict
    owner: Path
    executable: dict
    file_version: str
    symbol: str


def prepare(service, source, options):
    if service._native_context.executor is not None:
        raise ValueError("Native binout comparison requires direct batch execution")
    name, branch = options["database"], options["branch"]
    if name == "rbdout" and branch is None and options["component"] == "global_dy":
        symbol = rbd.SYMBOL
    else:
        symbol = scl.symbol(name, branch, options["component"])
    key = name if branch is None else name + "/" + branch
    files = _family(service, source)
    catalog = mpp_shards.catalog(source)
    candidates = catalog["entries"].get(key, [])
    if len(candidates) != 1 or options["shard"] not in (None, candidates[0]):
        raise ValueError("Native binout comparison requires a uniquely owned branch and its owning shard")
    owner = source.with_name(candidates[0])
    if owner not in files or mpp_shards.lasso_reads(owner) != [owner]:
        raise ValueError("Native binout comparison requires a confirmed owner without size continuations")
    executable = service.settings.native_executable().resolve(strict=True)
    profile = require_capability(executable, "batch")
    if profile["version_source"] != "file_version_resource" or not profile["file_version"]:
        raise ValueError("Native binout comparison requires executable file version evidence")
    if name == "rbdout":
        require_rbdout_xy(profile)
    return InputPlan(files, owner, identity(executable), profile["file_version"], symbol)


def _columns(data):
    ids = data["ids"]
    if data["database"] == "glstat":
        if ids is not None or data["column_key"]:
            raise ValueError("Expected a scalar GLSTAT channel")
        return [(0, -1)]
    if (
        not ids
        or len(ids) > 1000
        or any(type(uid) is not int or not 1 <= uid <= 2_000_000_000 for uid in ids)
    ):
        raise ValueError("Native binout comparison requires 1..1000 stored entity curves")
    if data["database"] == "rcforc":
        if data["column_key"] != ["entity_id", "side"]:
            raise ValueError("Native RCFORC requires both contact ID and the stored side")
        registry = data["entity_metadata"]["side"]
        sides = [registry[index] for index in data["stored_columns"]]
        if any(type(side) is not int or side not in (0, 1) for side in sides):
            raise ValueError("Expected raw RCFORC side flags 0 or 1")
    else:
        if data["column_key"] != ["entity_id"]:
            raise ValueError("Native binout requires unique, unambiguous entity IDs")
        sides = [-1] * len(ids)
    columns = list(zip(ids, sides, strict=True))
    if len(set(columns)) != len(columns):
        raise ValueError("Repeated binout curve identity")
    return columns


def _sample(time, value, source, column, state):
    """A malformed decimal must fail before any numerical tolerance is applied."""
    try:
        return parse_native_number(time), parse_native_number(value)
    except ValueError as exc:
        raise ValueError(f"Binout {source} column {column} at state {state}: {exc}") from exc


def _reference(path, data, columns):
    states = data["state_count"]
    if type(states) is not int or states < 1 or not 1 <= states * len(columns) <= 1_000_000:
        raise ValueError("Unexpected native comparison size")
    times = np.empty(states)
    values = np.empty((len(columns), states))
    with path.open("r", encoding="utf8", newline="") as stream:
        rows = csv.reader(stream, strict=True)
        if next(rows, None) != ["time", *data["column_key"], data["component"]]:
            raise ValueError("Unexpected binout reader CSV header")
        for index in range(states):
            for j, (uid, side) in enumerate(columns):
                row = next(rows, None)
                key = [] if uid == 0 else [str(uid)] if side == -1 else [str(uid), str(side)]
                if row is None or len(row) != len(key) + 2 or row[1:-1] != key:
                    raise ValueError("Missing or reordered binout reader samples")
                t, values[j, index] = _sample(row[0], row[-1], "reader", j + 1, index + 1)
                if j == 0:
                    times[index] = t
                elif times[index] != t:
                    raise ValueError("Unaligned reader times")
        if next(rows, None) is not None or data["row_count"] != values.size:
            raise ValueError("Unexpected binout reader row count")
    if not np.isfinite(values).all() or not np.isfinite(times).all() or not np.all(np.diff(times) > 0):
        raise ValueError("Finite values and strictly increasing binout times required")
    return times, values


def compare(path, columns, times, reference):
    """Cross-check the user ID, contact side, state, time and value on every row."""
    positions = {(str(uid), str(side)): i for i, (uid, side) in enumerate(columns)}
    counts = [0] * len(columns)
    x = np.empty_like(reference)
    y = np.empty_like(reference)
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        rows = csv.reader(stream, strict=True)
        if next(rows, None) != list(scl.HEADER):
            raise ValueError("Unexpected native binout table header")
        for row in rows:
            if row == ["ERROR", "idtype_not_reset"]:
                raise ValueError(
                    "SCLBinoutInit failed to reset idtype. This binding cannot verify a "
                    "side, SPC ID type or element type. Try LS-PrePost 4.14 or native_check=false."
                )
            if row == ["ERROR", "unwritten_or_unstable_array"]:
                raise ValueError("SCLBinout returned an unwritten or unstable array")
            if len(row) != len(scl.HEADER) or tuple(row[:2]) not in positions:
                raise ValueError("Unexpected native binout ID or side")
            j = positions[tuple(row[:2])]
            k = counts[j]
            if k >= len(times) or row[2] != str(k + 1):
                raise ValueError("Skipped or duplicated native binout state")
            x[j, k], y[j, k] = _sample(row[3], row[4], "native", j + 1, k + 1)
            counts[j] += 1
    if any(n != len(times) for n in counts):
        raise ValueError("Missing native binout curves or states")
    return _agreement(columns, times, reference, x, y)


def _agreement(columns, times, reference, x, y):
    if x.shape != reference.shape or y.shape != reference.shape:
        raise ValueError("Native binout sample matrix differs from the reader")
    if not (np.isfinite(x).all() and np.isfinite(y).all() and (np.diff(x, axis=1) > 0).all()):
        raise ValueError("Native binout samples must be finite and strictly ordered")
    time_error = np.abs(x - times)
    if (time_error > TIME_RTOL * np.abs(times)).any():
        raise ValueError("Native binout time axis differs from the reader")
    atol = ATOL_FACTOR * np.max(np.abs(reference), axis=1)
    error = np.abs(y - reference)
    different = error > atol[:, None] + RTOL * np.abs(reference)
    if different.any():
        j, k = np.argwhere(different)[0]
        raise ValueError(f"Native binout value differs for column {j + 1} at state {k + 1}")
    return dict(
        series=len(columns),
        samples=int(y.size),
        max_time_error=float(time_error.max()),
        max_abs_error=float(error.max()),
        time_rtol=TIME_RTOL,
        time_atol=0.0,
        value_rtol=RTOL,
        value_atol_by_curve=atol.tolist(),
        curve_order="Reader CSV column order by stored ID and contact side, where applicable",
    )


def verify(service, source, plan, manifest, result):
    data = result["data"]
    params = manifest["parameters"]
    owner = plan.owner
    executable = Path(plan.executable["path"])
    if (
        result.get("status") != "succeeded"
        or result["job_id"] != manifest["job_id"]
        or data["shards"] != [owner.name]
        or data["repeated_times_dropped"] != 0
        or any(params[key] != data[key] for key in ("database", "branch", "component", "units", "time_units"))
    ):
        raise ValueError("Binout reader scope does not match the admitted native owner")
    columns = _columns(data)
    (artifact,) = result["artifacts"]
    reader_csv = service.jobs.root / result["job_id"] / "database.csv"
    if (
        Path(artifact["path"]) != reader_csv
        or reader_csv.resolve(strict=True) != reader_csv
        or artifact["verification"] != "verified"
        or digest(reader_csv) != artifact["sha256"]
    ):
        raise ValueError("Unverified binout reader artifact")
    times, values = _reference(reader_csv, data, columns)
    native_options = {
        key: params[key] for key in ("database", "branch", "component", "units", "time_units", "entity_ids")
    }
    if data["database"] == "rbdout":
        request = rbd.select(plan, data)
        source_registry = rbd.registry(owner, request, len(times))
    else:
        request = spc.select(plan, data) or rc.select(plan, data, columns) or beam.select(plan, data)
    method = "command_file" if request else "scl"
    group = "elout/beam" if isinstance(request, beam.Request) else data["database"]
    symbol = f"{group}/{request.component}" if request else plan.symbol
    native_options.update(shard=owner.name, symbol=symbol, states=len(times))
    files = {}

    def guard(directory):
        copy = directory / "input_data"
        if copy.resolve(strict=True) != copy or digest(copy) != plan.files[owner]["sha256"]:
            raise ValueError("Staged binout differs from the admitted owner")

    def checked_copy(directory):
        staged = directory / owner.name
        if (
            list(directory.glob("binout*")) != [staged]
            or staged.resolve(strict=True) != staged
            or digest(staged) != plan.files[owner]["sha256"]
        ):
            raise ValueError("Native XY requires one unchanged staged binout")
        return staged

    def build(directory):
        guard(directory)
        if request:
            with (directory / "input_data").open("rb") as source_file, (directory / owner.name).open("xb") as out:
                shutil.copyfileobj(source_file, out)
            checked_copy(directory)
            request.write(directory)
            files["commands.cfile"] = digest(directory / "commands.cfile")
            return
        scl.write(directory, data["database"], data["branch"], data["component"], columns, len(times))
        files.update({n: digest(directory / n) for n in ("commands.cfile", "database.scl")})

    def parse(directory):
        guard(directory)
        if any(digest(directory / name) != value for name, value in files.items()):
            raise ValueError("Native binout comparison commands changed")
        path = directory / "database-native.csv"
        if path.resolve(strict=True) != path:
            raise ValueError("Unexpected native binout output path")
        stamp = identity(path)
        if request:
            staged = checked_copy(directory)
            if isinstance(request, rbd.Request):
                x, y, registry = rbd.read_xy(path, request, len(times), source_registry)
            else:
                if isinstance(request, rc.Request):
                    title = rc.title(staged, request, data["stored_columns"])
                    registry = dict(contact_columns=[list(pair) for pair in columns])
                elif isinstance(request, beam.Request):
                    title = beam.title(staged, request, len(times))
                    registry = dict(beam_id=request.beam_id, beam_id_states=len(times))
                else:
                    title = spc.title(staged)
                    registry = dict(node_registry=data["entity_metadata"]["entity_id_source"])
                x, y = xy.read_xy(path, request, title, len(times), len(columns))
            compared = _agreement(columns, times, values, x, y)
            compared.update(native_method="binaski plot", **registry)
            checked_copy(directory)
        else:
            compared = compare(path, columns, times, values)
        if stamp != identity(path):
            raise ValueError("Native binout table changed during comparison")
        compared.update(csv_sha256=stamp["sha256"], script_sha256=files)
        return compared, [dict(**stamp, kind="csv", row_count=compared["samples"], validated=True)]

    if _family(service, source) != plan.files or identity(executable) != plan.executable:
        raise ValueError("Binout family or executable changed before native comparison")
    job = finish_native(
        service.settings,
        service.jobs,
        "verify_binout_database",
        native_options,
        owner,
        build,
        parse,
        channel=method,
    )
    manifest["native_job"] = job["job_id"]
    if job["status"] != "succeeded":
        raise ValueError("Native binout verification failed: " + job["error"]["message"])
    if (
        service.jobs.get(job["job_id"]) != job
        or job["action"] != "verify_binout_database"
        or job["native_channel"] != method
        or job["parameters"] != native_options
        or job["inputs"] != [fingerprint(owner)]
        or job["executable"] != fingerprint(executable)
    ):
        raise ValueError("Inconsistent native binout job receipt")
    if (
        _family(service, source) != plan.files
        or identity(executable) != plan.executable
        or digest(reader_csv) != artifact["sha256"]
        or digest(service.jobs.root / job["job_id"] / "database-native.csv") != job["data"]["csv_sha256"]
    ):
        raise ValueError("Binout input, executable or output changed during native comparison")
    data["native_comparison"] = dict(
        **job["data"],
        status="verified",
        backend="lsprepost",
        file_version=plan.file_version,
        job_id=job["job_id"],
        symbol=symbol,
        owner=owner.name,
        executable_sha256=plan.executable["sha256"],
        family_sha256={p.name: stamp["sha256"] for p, stamp in plan.files.items()},
    )
    result["checks"] = [
        {"name": "native_binout_agreement", "status": "passed"},
        {"name": "input_bytes_unchanged", "status": "passed"},
    ]
    return JobResult.model_validate(result).model_dump(mode="json")
