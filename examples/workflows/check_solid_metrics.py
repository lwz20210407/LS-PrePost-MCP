"""Check single-point solid results in batches, including the complete stored deletion mask."""
import argparse
import json
import math
import re
from pathlib import Path

import numpy as np

from examples.workflows import tensor_sampling
from examples.workflows.check_metrics import QUANTITIES, check_masks, compare, read_scalar, spectrum
from examples.workflows.solid_fringe import digest, require, stored_layout, verify_batch
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.domain.model.access import root_guard
from ls_prepost_mcp.domain.results.family import plan_family, reading_family
from ls_prepost_mcp.native_results import STRESS_KEYS, field_script
from ls_prepost_mcp.service import Service


def population(arrays, state):
    times = arrays["timesteps"]
    ids, owners = arrays["element_solid_ids"], arrays["element_solid_part_indexes"]
    require(type(state) is int and 1 <= state <= len(times) and times.ndim == 1
            and math.isfinite(times[state - 1]), "Existing one-based state required")
    time = float(times[state - 1])
    flags = arrays["element_solid_is_alive"][state - 1]
    require(owners.shape == ids.shape == flags.shape and owners.dtype.kind in "iu"
            and np.all(ids > 0) and np.all(owners >= 0)
            and np.all((flags == 0) | (flags == owners.astype(np.int64) + 1)), "Unknown stored deletion codes")
    rows = {int(uid): True if flag else None for uid, flag in zip(ids, flags, strict=True)}
    stored_layout(arrays, "solid", "von_mises", state, time, None, 1, rows)
    live = flags != 0
    values = arrays["element_solid_stress"][state - 1][live].astype(float).reshape(-1, 1, 6)
    require(values.size and np.isfinite(values).all(), "Expected finite live stresses")
    return time, ids[live].astype(np.int64), {uid for uid, flag in rows.items() if not flag}, values


def native_chunk(service, source, work, exe, ids, expected, staged, state, time):
    request = ids.tolist()
    result = service.extract_native_fields(str(source), "solid", request, [state], STRESS_KEYS, "mid",
                                           "as_stored", validity_policy="alive")
    require(result.get("status") == "succeeded" and result["action"] == "extract_native_fields"
            and re.fullmatch("[0-9a-f]{32}", result["job_id"]), f"Native export failed: {result.get('error')}")
    folder = work / "jobs" / result["job_id"]
    require(Path(result["job_directory"]) == folder == folder.resolve(strict=True)
            and json.loads((folder / "job.json").read_bytes()) == result, "Unexpected job path or manifest")
    version = verify_batch(folder, field_script("solid", request, [state], STRESS_KEYS, "0"), exe=exe)
    files = {f.name: digest(f) for f in folder.glob("d3plot*") if f.is_file() and f.resolve(strict=True) == f}
    data = result["data"]
    require(files == staged and data["row_count"] == len(request) and data["fields"] == STRESS_KEYS
            and data["backend"] == "lsprepost" and data["native_channel"] == "scl"
            and data["integration_point"] == "mid" and data["validity_policy"] == "alive"
            and data["physical_deletion_filter_applied"] is True, "Wrong native population, input or selector")
    raw, csv = folder / "native.csv", folder / "results.csv"
    spec, = result["artifacts"]
    require(raw.resolve(strict=True) == raw and csv.resolve(strict=True) == csv == Path(spec["path"])
            and spec["kind"] == "csv" and spec["validated"] is True and spec["sha256"] == digest(csv)
            and spec["row_count"] == len(ids), "Unexpected output artifact")
    observed = tensor_sampling.compare_csv(raw, request, state, time)
    require(np.array_equal(observed, tensor_sampling.compare_csv(csv, request, state, time)),
            "Native file differs from published rows")
    error = stress_errors(expected[:, 0, :], observed)
    return observed, dict(job_id=result["job_id"], version=version, count=len(request),
                          max_absolute_error=error, native_sha256=digest(raw), results_sha256=digest(csv))


def stress_errors(expected, observed):
    """Bound single-precision SCL conversion independently for every component. No absolute floor."""
    require(expected.shape == observed.shape and expected.ndim == 2 and expected.shape[1] == 6
            and len(expected) and np.isfinite(expected).all() and np.isfinite(observed).all(),
            "Misaligned or nonfinite single-point tensors")
    difference = np.abs(expected - observed)
    require(np.all(difference <= np.finfo(np.float32).eps * np.abs(expected)),
            "Single-point native stresses exceed one float32 relative epsilon")
    return difference.max(axis=0).tolist()


def run(source, output, *, state, native_executable):
    plan = plan_family(source, guard=root_guard((source.absolute().parent,)))
    source, output = source.resolve(strict=True), output.resolve()
    require(not output.is_relative_to(source.parent), "Use an independent output folder")
    exe = native_executable.resolve(strict=True)
    snapshot = plan.capture()
    files = {Path(r["path"]).name: r["sha256"] for r in snapshot.records}
    require(len(files) == len(snapshot.records)
            and all(re.fullmatch(re.escape(source.name) + r"\d*", name) for name in files), "Ordinary family required")
    staged = {"d3plot" + name[len(source.name):]: h for name, h in files.items()}
    with reading_family(source, snapshot=snapshot) as reader:
        db = reader.open(state_array_filter=["timesteps", "element_solid_is_alive", "element_solid_stress"])
        time, ids, deleted, stored = population({str(getattr(k, "value", k)): v for k, v in db.arrays.items()}, state)
        del db
    total = len(ids) + len(deleted)
    output.mkdir(parents=True)
    work = output / "work"
    service = Service(Settings(work, exe, allowed_roots=(source.parent, output)))
    tensor = tensor_sampling.read_point(service, source, work, "solid", state, time, None, total, ids, stored, 1)
    batches, expected = [], {}
    for start in range(0, len(ids), 1000):
        snapshot.verify()
        group = slice(start, start + 1000)
        observed, proof = native_chunk(service, source, work, exe, ids[group], stored[group], staged, state, time)
        batches.append(proof)
        expected.update({int(k): spectrum(row) for k, row in zip(ids[group], observed, strict=True)})
    require(len({r["job_id"] for r in batches}) == len(batches) and len({r["version"] for r in batches}) == 1
            and len(expected) == len(ids), "Incomplete or mixed batch")
    request = dict(family="solid", part_id=None, state=state, time=time, entities=total, active=len(ids),
                   excluded=len(deleted), stored_points=1)
    checks = []
    for name in QUANTITIES:
        data, rows, proof = read_scalar(service, source, work, request, 1, name, "alive")
        require(all(alive is True for alive, _ in rows.values()), "Deleted ID in active scalar field")
        checks.append(dict(**proof, **compare({k: v for k, (_, v) in rows.items()}, expected, data, name, state)))
        if name == "triaxiality":
            _, removed, dropped = read_scalar(service, source, work, request, 1, name, "deleted")
            _, complete, unmasked = read_scalar(service, source, work, request, 1, name, "all")
            require(removed.keys() == deleted, "Deleted user IDs disagree with stored flags")
            check_masks(rows, removed, complete)
            checks.extend((dropped, unmasked))
    snapshot.verify()
    report = dict(**request, sources=files, tensor=tensor, native=batches, checks=checks, status="verified",
                  stress_rtol=float(np.finfo(np.float32).eps), rtol=2e-5, atol=2e-7,
                  scope="All active solids. Deleted values are never native-validated.")
    with (output / "metrics.json").open("x", encoding="utf8", newline="\n") as stream:
        json.dump(report, stream, allow_nan=False, indent=2)
    return report


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    cli.add_argument("--state", required=True, type=int)
    cli.add_argument("--native-executable", required=True, type=Path)
    cli.add_argument("--output", required=True, type=Path)
    report = run(**vars(cli.parse_args()))
    print(report["status"], report["active"], report["excluded"], len(report["native"]))
