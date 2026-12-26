"""Resolve a native stress selector against every stored point for one state and ID set.

The default mode verifies LASSO's CSV and NPZ exports against the stored arrays
without launching LS-PrePost. Only --native-executable enables native comparison.
Neither numerical agreement nor a selector name establishes a universal layer map.
"""
import argparse
import csv
import json
import math
import re
from pathlib import Path

import numpy as np

from examples.workflows.solid_fringe import artifact_paths, digest, require, verify_batch
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.domain.model.access import root_guard
from ls_prepost_mcp.domain.results.export import read_field
from ls_prepost_mcp.domain.results.family import plan_family, reading_family
from ls_prepost_mcp.domain.results.lasso_backend import STRESS
from ls_prepost_mcp.field_contracts import SamplingSpec
from ls_prepost_mcp.native_results import STRESS_KEYS, field_script
from ls_prepost_mcp.service import Service

RTOL = 2e-5
UNITS = "as_stored"
LAYERS = ("mid", "inner", "outer")


def reference(arrays, family, state, part_id):
    key = "element_" + family + "_"
    times, ids = arrays["timesteps"], arrays[key + "ids"]
    codes, owners = arrays[key + "is_alive"], arrays[key + "part_indexes"]
    values = arrays[key + "stress"]
    shape = (len(times), len(ids))
    require(type(state) is int and 1 <= state <= len(times) and times.ndim == 1
            and np.isfinite(times).all(), "Expected an existing 1-based state")
    require(ids.ndim == 1 and ids.dtype.kind in "iu" and np.all(ids > 0)
            and len(np.unique(ids)) == len(ids) and owners.shape == ids.shape
            and owners.dtype.kind in "iu" and np.all(owners >= 0), "Invalid element identity or ownership")
    require(codes.shape == shape and values.ndim == 4 and values.shape[:2] == shape
            and 2 <= values.shape[2] <= 99 and values.shape[3] == 6,
            "Requires explicit multiple stored points, six components and deletion data")
    status = codes[state - 1]
    require(np.all((status == 0) | (status == owners.astype(np.int64) + 1)),
            "Unrecognized deletion or material codes")
    take = np.ones(len(ids), dtype=bool)
    if part_id is not None:
        parts = arrays.get("part_ids")
        require(type(part_id) is int and part_id > 0 and parts is not None and parts.ndim == 1
                and parts.dtype.kind in "iu" and np.count_nonzero(parts == part_id) == 1
                and np.all(owners < len(parts)), "A confirmed user Part ID is required")
        take = parts[owners] == part_id
    live = take & (status != 0)
    matrices = values[state - 1, live].astype(float)
    require(len(matrices) and np.isfinite(matrices).all(), "No finite active population")
    return float(times[state - 1]), int(take.sum()), ids[live].astype(np.int64), matrices


def lookup(ids, selected):
    positions = {int(uid): i for i, uid in enumerate(ids)}
    require(1 <= len(selected) <= 1000 and len(set(selected)) == len(selected)
            and all(type(uid) is int and uid in positions for uid in selected),
            "Request 1..1000 unique live user IDs in this selection")
    return [positions[uid] for uid in selected]


def candidates(stored, observed):
    """Use the same per-component tolerances as extract_field(native_check=True)."""
    require(stored.ndim == 3 and stored.shape[0] > 0 and stored.shape[1] >= 2 and stored.shape[2] == 6
            and observed.shape == (stored.shape[0], 6) and np.isfinite(stored).all()
            and np.isfinite(observed).all(), "Misaligned or nonfinite stress tensors")
    atol = 1e-6 * np.max(np.abs(observed), axis=0)
    errors = np.abs(stored - observed[:, None, :])
    rejected = errors > atol + RTOL * np.abs(stored)
    misses = np.any(rejected, axis=2).sum(axis=0)
    return {"matches": (np.flatnonzero(misses == 0) + 1).tolist(),
            "mismatched_entities": misses.tolist(), "mismatched_components": rejected.sum(axis=(0, 2)).tolist(),
            "max_absolute_error": errors.max(axis=(0, 2)).tolist(), "atol": atol.tolist(), "rtol": RTOL}


def compare_csv(path, ids, state, time):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = csv.reader(stream)
        require(next(rows, None) == ["state", "time", "entity_id", *STRESS_KEYS], "Wrong native tensor columns")
        observed = {}
        for row in rows:
            require(len(row) == 9 and row[0] == str(state) and math.isfinite(float(row[1]))
                    and abs(float(row[1]) - time) <= 1e-6 * abs(time), "Wrong native state or time")
            uid = int(row[2])
            require(uid not in observed and uid in ids, "Unexpected or duplicate native user ID")
            observed[uid] = list(map(float, row[3:]))
    require(set(observed) == set(ids), "Missing native user IDs")
    values = np.array([observed[uid] for uid in ids], dtype=float)
    require(np.isfinite(values).all(), "Nonfinite native data")
    return values


def read_point(service, source, work, family, state, time, part_id, total, ids, stored, point):
    parts = None if part_id is None else [part_id]
    result = JobResult.model_validate(service.extract_field(
        str(source), family, "stress", state=state, mask="alive", units=UNITS,
        part_ids=parts, output_format="both", stored_point=point, native_check=False))
    paths = artifact_paths(result, work, {"stress.csv": "csv", "stress.npz": "npz"})
    data = result.data
    sampling, mask = data["sampling"], data["mask_policy"]
    require(data["state"] == state and data["time"] == time and data["part_ids"] == parts
            and data["family"] == family and data["quantity"] == "stress" and tuple(data["components"]) == STRESS
            and data["units"] == UNITS and data["coordinate_system"] == "as stored"
            and data["shape"] == [len(ids), 6] and data["active_count"] == data["finite_count"] == len(ids)
            and sampling["index"] == point and sampling["count"] == stored.shape[1] and sampling["kind"] == "stored_point"
            and mask["mode"] == "alive" and mask["elements"] == total and mask["rows"] == len(ids)
            and mask["excluded"] == total - len(ids) and mask["deletion_status"] == "stored",
            "Reader metadata or population disagrees with stored arrays")
    for path in paths.values():
        output = read_field(path)
        meta = output["meta"]
        keys = ("backend", "quantity", "components", "family", "time", "state", "units", "part_ids",
                "sampling", "mask_policy", "coordinate_system", "state_index_base")
        require(all(meta.get(k) == data[k] for k in keys) and meta["rows"] == len(ids)
                and np.array_equal(output["ids"], ids) and np.array_equal(output["alive"], np.ones(len(ids), bool))
                and np.array_equal(output["values"], stored[:, point - 1, :]), "Export differs from raw tensors")
    return dict(point=point, job_id=result.job_id, sha256={name: digest(p) for name, p in paths.items()})


def native_point(service, source, work, exe, family, state, time, selected, stored, selector, snapshots):
    sample = SamplingSpec.native_fields(family, selector, STRESS_KEYS)
    manifest = service.extract_native_fields(str(source), family, selected, [state], STRESS_KEYS,
                                             selector, UNITS, validity_policy="alive")
    require(manifest.get("status") == "succeeded" and manifest.get("action") == "extract_native_fields"
            and re.fullmatch(r"[0-9a-f]{32}", manifest.get("job_id", "")),
            f"Native extraction failed: {manifest.get('error')}")
    folder = work / "jobs" / manifest["job_id"]
    require(folder.resolve(strict=True) == folder and Path(manifest["job_directory"]) == folder
            and json.loads((folder / "job.json").read_bytes()) == manifest, "Unbound native job")
    script = field_script(family, selected, [state], STRESS_KEYS, sample.native_selector)
    version = verify_batch(folder, script, exe=exe)
    staged = {p.name: digest(p) for p in folder.glob("d3plot*") if p.is_file() and p.resolve(strict=True) == p}
    require(staged == snapshots, "Staged result family differs")
    data = manifest["data"]
    require(data["backend"] == "lsprepost" and data["native_channel"] == "scl" and data["fields"] == STRESS_KEYS
            and data["integration_point"] == selector and data["row_count"] == len(selected)
            and data["validity_policy"] == "alive" and data["physical_deletion_filter_applied"] is True,
            "Inconsistent native sampling, count or validity")
    artifact, = manifest["artifacts"]
    csv_path = folder / "results.csv"
    require(artifact["kind"] == "csv" and artifact["validated"] is True and artifact["row_count"] == len(selected)
            and Path(artifact["path"]) == csv_path.resolve(strict=True) == csv_path
            and digest(csv_path) == artifact["sha256"], "Changed native artifact")
    raw_path = folder / "native.csv"
    observed = compare_csv(csv_path, selected, state, time)
    require(raw_path.resolve(strict=True) == raw_path
            and np.array_equal(observed, compare_csv(raw_path, selected, state, time)), "Changed native rows")
    return dict(job_id=manifest["job_id"], version=version, selector=selector,
                sha256={p: digest(folder / p) for p in ("native.csv", "results.csv", "commands.cfile", "extract.scl")},
                **candidates(stored, observed))


def resolve(observations):
    require(bool(observations), "Missing native observations")
    mapping = {}
    for item in observations:
        require(len(item["matches"]) == 1, f"{item['selector']} matched {item['matches']}, expected exactly one point")
        require(item["selector"] not in mapping and item["matches"][0] not in mapping.values(),
                "Distinct requested labels did not select distinct stored points")
        mapping[item["selector"]] = item["matches"][0]
    return mapping


def run(source, output, *, state, family, part_id=None, selectors=None, entity_ids=None, native_executable=None):
    require(family in ("shell", "solid"), "Select shell or solid")
    if selectors is None:
        selectors = list(LAYERS) if family == "shell" else ["1"]
    require(len(selectors) and len(selectors) == len(set(selectors)), "Distinct native selectors required")
    for selector in selectors:
        SamplingSpec.native_fields(family, selector, STRESS_KEYS)
    plan = plan_family(source, guard=root_guard((source.absolute().parent,)))
    source, output = source.resolve(strict=True), output.resolve()
    require(not output.is_relative_to(source.parent), "Choose a fresh directory outside the result folder")
    exe = None if native_executable is None else native_executable.resolve(strict=True)
    snapshot = plan.capture()
    files = {Path(r["path"]).name: r["sha256"] for r in snapshot.records}
    require(len(files) == len(snapshot.records)
            and all(re.fullmatch(re.escape(source.name) + r"\d*", name) for name in files),
            "Requires one ordinary result family without adaptive remeshing")
    staged = {"d3plot" + name[len(source.name):]: h for name, h in files.items()}
    key = "element_" + family + "_"
    with reading_family(source, snapshot=snapshot) as reader:
        db = reader.open(state_array_filter=["timesteps", key + "is_alive", key + "stress"])
        arrays = {str(getattr(k, "value", k)): v for k, v in db.arrays.items()}
        time, total, ids, stored = reference(arrays, family, state, part_id)
        del db, arrays
    selected = ids.tolist() if entity_ids is None else entity_ids
    row_indices = lookup(ids, selected)
    require(all(label in LAYERS or int(label) <= stored.shape[1] for label in selectors),
            "Selector exceeds stored point count")
    output.mkdir(parents=True)
    work = output / "work"
    service = Service(Settings(work, exe, allowed_roots=(source.parent, output)))
    artifacts = [read_point(service, source, work, family, state, time, part_id, total, ids, stored, index)
                 for index in range(1, stored.shape[1] + 1)]
    snapshot.verify()
    values = stored[row_indices]
    report = dict(family=family, quantity="stress", components=list(STRESS), units=UNITS, part_id=part_id,
                  entities=total, active=len(ids), excluded=total - len(ids), state=state, time=time,
                  selected_user_ids=selected, stored_points=stored.shape[1], reader=artifacts, sources=files,
                  coordinate_system="as stored", requested_selectors=list(selectors), native=[],
                  limits="Only these active IDs and this state. No CMPFLG transform or general layer correspondence.")
    if exe is None:
        report["status"] = "reader_verified"
        report["indistinguishable_candidates"] = {
            str(i+1): candidates(values, values[:, i, :])["matches"] for i in range(stored.shape[1])
        }
    else:
        for selector in selectors:
            snapshot.verify()
            item = native_point(service, source, work, exe, family, state, time, selected, values, selector, staged)
            snapshot.verify()
            report["native"].append(item)
        try:
            report["mapping"] = resolve(report["native"])
            report["status"] = "matched"
        except ValueError as exc:
            report.update(status="rejected", reason=str(exc))
    with (output / "comparison.json").open("x", encoding="utf8", newline="\n") as stream:
        json.dump(report, stream, indent=2, allow_nan=False)
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--family", choices=["shell", "solid"], required=True)
    p.add_argument("--state", type=int, required=True)
    p.add_argument("--part-id", type=int)
    p.add_argument("--entity-ids", type=int, nargs="+")
    p.add_argument("--selectors", nargs="+")
    p.add_argument("--native-executable", type=Path)
    report = run(**vars(p.parse_args()))
    print(json.dumps({k: report[k] for k in ("status", "stored_points", "active", "mapping", "reason") if k in report}))
    if report["status"] == "rejected":
        raise SystemExit(2)


if __name__ == "__main__":
    main()
