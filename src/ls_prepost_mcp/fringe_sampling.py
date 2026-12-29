"""Resolve one named native shell layer on one saved frame, without assuming an order."""

import csv
import json
import math
import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .domain.results.family import reading_family
from .domain.results.invariants import invariants
from .field_contracts import ResultSelection, SamplingSpec
from .fringe_validation import LAYERS, confirm_staging, digest, require, verify_batch
from .gui_fringe import LIMIT
from .jobs import fingerprint
from .native_results import STRESS_KEYS, field_script
from .result_validity import PhysicalValidity

RTOL = 2e-5
TIME_RTOL = 2e-7


@dataclass(frozen=True)
class Selection:
    ids: list[int]
    population: set[int]
    stored: np.ndarray
    validity: dict


def selection(arrays, state, time, part_id):
    """One complete live population. Stored deletion codes are material slots, not booleans."""
    times = arrays["timesteps"]
    ids, owners = arrays["element_shell_ids"], arrays["element_shell_part_indexes"]
    codes, stress = arrays["element_shell_is_alive"], arrays["element_shell_stress"]
    shape = (len(times), len(ids))
    require(times.ndim == 1 and np.isfinite(times).all() and type(state) is int
            and 1 <= state <= len(times) and float(times[state - 1]) == time, "Invalid shell frame")
    require(ids.ndim == 1 and len(ids) <= LIMIT and ids.dtype.kind in "iu" and np.all(ids > 0) and np.all(ids <= 2_000_000_000)
            and len(np.unique(ids)) == len(ids), "Invalid or duplicate shell user IDs")
    require(stress.ndim == 4 and stress.shape[:2] == shape and 2 <= stress.shape[2] <= 99
            and stress.shape[3] == 6 and stress.dtype.kind == "f" and codes.shape == shape
            and codes.dtype.kind in "iuf", "Expected deletion flags and 2..99 stored six-component shell points")
    parts = arrays.get("part_ids")
    require(owners.shape == ids.shape and owners.dtype.kind in "iu" and np.all(owners >= 0)
            and np.all(owners < 2_000_000_000)
            and (parts is None or parts.size == 0 or (parts.ndim == 1 and parts.dtype.kind in "iu"
                                                      and np.all(owners < len(parts)))),
            "Invalid stored shell ownership")
    status = codes[state - 1]
    require(np.all((status == 0) | (status == owners.astype(np.int64) + 1)), "Unexpected shell deletion codes")
    take = np.ones(len(ids), dtype=bool)
    if part_id is not None:
        require(type(part_id) is int and part_id > 0 and parts is not None
                and np.count_nonzero(parts == part_id) == 1,
                "Expected a unique stored shell Part ID")
        take = parts[owners] == part_id
    live = take & (status != 0)
    require(1 <= np.count_nonzero(live) <= 1000, "Automatic shell matching requires 1..1000 live shells")
    active = ids[live].tolist()
    values = stress[state - 1, live].astype(float)
    require(np.isfinite(values).all(), "Nonfinite live shell stress")
    validity = PhysicalValidity("shell", ids, status[None], {state: 0}, times[state - 1:state])
    return Selection(active, set(ids[take].tolist()), values, validity.describe(active, [state]))


def match(stored, native):
    """Use the same tolerance as Q03 tensor comparison, separately for each component."""
    require(native.shape == (len(stored), 6) and np.isfinite(native).all(), "Invalid native tensor")
    atol = 1e-6 * np.max(np.abs(native), axis=0)
    error = np.abs(stored - native[:, None, :])
    misses = (error > atol + RTOL * np.abs(stored)).any(axis=2).sum(axis=0)
    matches = (np.flatnonzero(misses == 0) + 1).tolist()
    require(len(matches) == 1, f"Expected exactly one six-component shell match, found {matches}")
    return dict(point=matches[0], compared_points=len(misses), mismatched_entities=misses.tolist(),
                rtol=RTOL, atol=atol.tolist(), max_absolute_error=float(error[:, matches[0] - 1].max()))


def _native_number(token):
    """LS-PrePost prints ASCII decimal values. A nonzero token may not become a measured zero."""
    require(re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?", token),
            "Invalid native tensor number")
    value = float(token)
    require(math.isfinite(value), "Nonfinite native tensor number")
    if value == 0:
        require(not re.search("[1-9]", re.split("[eE]", token)[0]), "Underflow in native tensor number")
    return value


def _table(path, ids, state, time):
    values = {}
    expected = set(ids)
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = csv.reader(stream)
        require(next(rows, None) == ["state", "time", "entity_id", *STRESS_KEYS], "Unexpected tensor columns")
        for row in rows:
            require(len(row) == 9 and row[0] == str(state) and math.isclose(_native_number(row[1]), time, rel_tol=TIME_RTOL),
                    "Wrong native tensor state or time")
            uid = int(row[2])
            require(str(uid) == row[2] and uid in expected and uid not in values, "Unexpected native tensor ID")
            values[uid] = [_native_number(x) for x in row[3:]]
    require(values.keys() == expected, "Incomplete native tensor population")
    return np.asarray([values[uid] for uid in ids])


def _verified_export(folder, job, chosen, snapshot, exe, version, state, time, layer, units):
    """Bind both CSVs to the exact native job, its physical mask, SCL and staged family."""
    ids = chosen.ids
    params, data = job["parameters"], job["data"]
    spec = data["field_spec"]
    sampling = SamplingSpec.native_fields("shell", layer, STRESS_KEYS)
    require(job["job_directory"] == str(folder) and job["executable"] == fingerprint(exe)
            and job["inputs"] == [fingerprint(p) for p in snapshot.plan.paths]
            and job["backend"] == "lsprepost" and job["native_channel"] == "scl",
            "Native shell job input or executable changed")
    require(params["domain"] == "shell" and params["entity_ids"] == ids and params["states"] == [state]
            and params["fields"] == data["fields"] == STRESS_KEYS and params["units"] == units
            and params["integration_point"] == data["integration_point"] == layer
            and params["field_spec"] == spec and spec["selection"] == ResultSelection("shell", ids, [state]).describe()
            and spec["sampling"] == sampling.describe() and spec["fields"] == STRESS_KEYS
            and spec["sampling_by_field"] == dict.fromkeys(STRESS_KEYS, sampling.describe())
            and spec["units"]["label"] == units, "Native shell sampling mismatch")
    require(params["validity_policy"] == data["validity_policy"] == "alive"
            and data["physical_deletion_filter_applied"] is True and data["validity"] == chosen.validity
            and data["excluded_deleted_count"] == 0
            and data["row_count"] == data["requested_row_count"] == data["unfiltered_native_row_count"] == len(ids),
            "Native shell mask or population mismatch")
    program = field_script("shell", ids, [state], STRESS_KEYS, sampling.native_selector)
    require(verify_batch(folder, program, exe=exe) == version
            and job["process"]["capabilities"]["version_source"] == "file_version_resource",
            "Native shell version changed")
    confirm_staging(folder, snapshot)
    names = ("job.json", "physical-validity.json", "results.csv", "native.csv",
             "extract.scl", "commands.cfile", "lspost.msg", "engine-result.json")
    for name in names:
        path = folder / name
        require(path.resolve(strict=True) == path, "Redirected shell evidence")
    require(json.loads((folder / "physical-validity.json").read_bytes()) == chosen.validity
            and json.loads((folder / "engine-result.json").read_bytes()) == job["engine_result"]
            and json.loads((folder / "job.json").read_bytes()) == json.loads(json.dumps(job, allow_nan=False)),
            "Native shell receipt changed")
    table = folder / "results.csv"
    artifact, = job["artifacts"]
    require(artifact["kind"] == "csv" and artifact["validated"] is True and artifact["row_count"] == len(ids)
            and Path(artifact["path"]) == table and artifact["sha256"] == digest(table)
            and artifact["size"] == table.stat().st_size, "Native tensor artifact mismatch")
    native = _table(table, ids, state, time)
    require(np.array_equal(native, _table(folder / "native.csv", ids, state, time)), "Native tensor export changed")
    return native, {name: digest(folder / name) for name in names}


def _scalar(values, quantity):
    if quantity in STRESS_KEYS:
        return values[:, STRESS_KEYS.index(quantity)]
    return invariants(values)[quantity]


@dataclass(frozen=True)
class ShellPoint:
    chosen: Selection
    native: np.ndarray
    folder: Path
    proof: dict

    def verify(self, values, population, count, quantity, *, plotted=False):
        require(self.proof["compared_points"] == count and self.chosen.population == population.keys()
                and set(self.chosen.ids) == values.keys(), "Shell selection or point count changed")
        tensor = self.native if plotted else self.chosen.stored[:, self.proof["point"] - 1]
        expected = _scalar(tensor, quantity)
        actual = np.asarray([values[uid] for uid in self.chosen.ids])
        require(np.isfinite(expected).all() and np.allclose(actual, expected, rtol=1e-6 if plotted else 1e-10, atol=0),
                "Scalar field differs from the matched shell tensors")
        for name, checksum in self.proof["sha256"].items():
            path = self.folder / name
            require(path.resolve(strict=True) == path and digest(path) == checksum, "Changed shell evidence")


def resolve(service, snapshot, exe, version, state, time, part_id, layer, jobs, *, averaged, units="as_stored"):
    """No universal layer map. Recompute for every request, including another state or Part."""
    require(layer in LAYERS and version is not None, "Shell auto requires an explicit layer and verified build")
    with reading_family(snapshot.plan.source, snapshot=snapshot) as reader:
        db = reader.open(state_array_filter=["timesteps", "element_shell_is_alive", "element_shell_stress"])
        require(db.header.has_element_deletion_data and not db.header.n_adapted_element_pairs,
                "Shell auto requires a stored mask on a single mesh")
        chosen = selection({str(getattr(k, "value", k)): v for k, v in db.arrays.items()}, state, time, part_id)
    del db
    require(not averaged or len(chosen.population) == len(chosen.ids), "Cannot average across deleted shells")
    job = service.extract_native_fields(str(snapshot.plan.source), "shell", list(chosen.ids), [state],
                                        list(STRESS_KEYS), layer, units, validity_policy="alive")
    jobs["tensor"] = job.get("job_id")
    require(job["status"] == "succeeded" and job["action"] == "extract_native_fields"
            and re.fullmatch("[0-9a-f]{32}", job["job_id"]), f"Failed native shell export: {job.get('error')}")
    folder = service.settings.workspace / "jobs" / job["job_id"]
    native, hashes = _verified_export(folder, job, chosen, snapshot, exe, version, state, time, layer, units)
    snapshot.verify()
    proof = match(chosen.stored, native)
    proof.update(method="unique_six_component_match", native_layer=layer, components=list(STRESS_KEYS),
                 file_version=version, state=state, time=time, part_id=part_id, units=units,
                 selection=job["data"]["field_spec"]["selection"],
                 active=len(chosen.ids), excluded=len(chosen.population) - len(chosen.ids), sha256=hashes)
    return ShellPoint(chosen, native, folder, proof)
