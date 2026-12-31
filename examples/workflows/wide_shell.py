"""Check a native shell stress layer for every live user ID at one state.

Without --native-executable, verify only the stored-point CSV/NPZ files and
show the batch plan. Native jobs run serially, one staged family per job.
Only 'matched' identifies a verified CSV/NPZ pair in comparison.json.
"""

import argparse
import hashlib
import json
import shutil
from pathlib import Path

import numpy as np

from examples.workflows import tensor_sampling as sampling
from examples.workflows.solid_fringe import digest, require
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.domain.model.access import root_guard
from ls_prepost_mcp.domain.results.family import plan_family, reading_family
from ls_prepost_mcp.field_contracts import ResultSelection
from ls_prepost_mcp.native_results import exceeds_staging_limit
from ls_prepost_mcp.result_validity import reject_adaptive_family
from ls_prepost_mcp.service import Service


def population(arrays, state, part_id):
    require("element_shell_is_alive" in arrays, "Stored shell deletion flags required")
    time, total, ids, stored = sampling.reference(arrays, "shell", state, part_id)
    # Reject even partially overlapping native time tolerance intervals.
    others = np.delete(arrays["timesteps"].astype(float), state - 1)
    require(
        np.all(np.abs(others - time) > 1e-6 * np.abs(others) + 1e-6 * abs(time)),
        "Overlapping state time tolerances",
    )
    ResultSelection("shell", ids.tolist(), [state])
    return time, total, ids, stored


def groups(ids, batch_size):
    require(type(batch_size) is int and 1 <= batch_size <= 1000, "Batch size must be 1..1000")
    require(
        ids.ndim == 1
        and ids.dtype.kind in "iu"
        and len(ids)
        and np.all(ids > 0)
        and len(np.unique(ids)) == len(ids),
        "Unique live shell IDs required",
    )
    for start in range(0, len(ids), batch_size):
        yield slice(start, min(start + batch_size, len(ids)))


def id_hash(ids):
    return hashlib.sha256(ids.astype("<i8", copy=False).tobytes()).hexdigest()


def reconcile(ids, stored, observed, batches, batch_size, layer):
    """A high global component maximum cannot relax the tolerance within a quieter batch."""
    require(observed.shape == (len(ids), 6) and stored.shape[0] == len(ids), "Incomplete native population")
    require(
        len({b["job_id"] for b in batches}) == len(batches)
        and len({b["version"] for b in batches}) == 1
        and batches[0]["version"],
        "Repeated job or mixed file versions",
    )
    for group, item in zip(groups(ids, batch_size), batches, strict=True):
        require(
            item["count"] == len(ids[group])
            and item["ids_sha256"] == id_hash(ids[group])
            and item["selector"] == layer,
            "Wrong batch ID coverage or layer",
        )
        local = sampling.candidates(stored[group], observed[group])
        require(all(item[k] == v for k, v in local.items()), "Changed batch comparison")
    full = sampling.candidates(stored, observed)
    if len(full["matches"]) != 1:
        return full, "Expected exactly one stored point across all live user IDs"
    if any(b["matches"] != full["matches"] for b in batches):
        return full, "Each batch must independently resolve the same single stored point"
    return full, None


def checked(work, item, name):
    path = work / "jobs" / item["job_id"] / name
    require(
        path.resolve(strict=True) == path and digest(path) == item["sha256"][name], "Changed batch artifact"
    )
    return path


def run(source, output, *, state, layer, part_id=None, batch_size=1000, native_executable=None):
    require(layer in sampling.LAYERS, "Explicit shell layer required")
    plan = plan_family(source, guard=root_guard((source.absolute().parent,)))
    source, output = source.resolve(strict=True), output.resolve()
    require(not output.is_relative_to(source.parent), "Use a fresh output directory outside the input folder")
    exe = None if native_executable is None else native_executable.resolve(strict=True)
    reject_adaptive_family(source)
    if exe is not None:
        require(not exceeds_staging_limit(plan.paths), "Family exceeds native staging limits")
    snapshot = plan.capture()
    files = {Path(r["path"]).name: r["sha256"] for r in snapshot.records}
    staged = {"d3plot" + name[len(source.name) :]: sha for name, sha in files.items()}
    fields = ["timesteps", "element_shell_is_alive", "element_shell_stress"]
    with reading_family(source, snapshot=snapshot) as reader:
        db = reader.open(state_array_filter=fields)
        require(
            db.header.has_element_deletion_data and not db.header.n_adapted_element_pairs,
            "Ordinary shell family with physical deletion flags required",
        )
        arrays = {str(getattr(k, "value", k)): v for k, v in db.arrays.items()}
        time, total, ids, stored = population(arrays, state, part_id)
        del db, arrays

    chunks = list(groups(ids, batch_size))
    staged_bytes = sum(r["size_bytes"] for r in snapshot.records) * len(chunks)
    output.mkdir(parents=True)
    work = output / "work"
    service = Service(Settings(work, exe, allowed_roots=(source.parent, output)))
    points = stored.shape[1]
    reader_jobs = [
        sampling.read_point(service, source, work, "shell", state, time, part_id, total, ids, stored, index)
        for index in range(1, points + 1)
    ]
    snapshot.verify()
    report = dict(
        family="shell",
        quantity="stress",
        components=list(sampling.STRESS),
        units=sampling.UNITS,
        coordinate_system="as stored",
        sources=files,
        part_id=part_id,
        state=state,
        state_index_base=1,
        time=time,
        entities=total,
        active=len(ids),
        excluded=total - len(ids),
        mask="alive",
        deletion_status="stored",
        ids_sha256=id_hash(ids),
        stored_points=points,
        requested_layer=layer,
        reader=reader_jobs,
        native=[],
        batch_size=batch_size,
        planned_batches=len(chunks),
        planned_native_input_bytes=staged_bytes,
        scope="One state and its selected active shell IDs only. No CMPFLG transform or general layer map.",
    )
    if exe is None:
        report.update(
            status="reader_verified",
            indistinguishable_candidates={
                str(i + 1): sampling.candidates(stored, stored[:, i, :])["matches"] for i in range(points)
            },
        )
    else:
        require(staged_bytes < shutil.disk_usage(output).free, "Insufficient space for staged families")
        for group in chunks:
            snapshot.verify()
            item = sampling.native_point(
                service,
                source,
                work,
                exe,
                "shell",
                state,
                time,
                ids[group].tolist(),
                stored[group],
                layer,
                staged,
            )
            snapshot.verify()
            report["native"].append(dict(**item, count=len(ids[group]), ids_sha256=id_hash(ids[group])))

        observed = np.empty((len(ids), 6))
        for group, item in zip(chunks, report["native"], strict=True):
            path = checked(work, item, "results.csv")
            observed[group] = sampling.compare_csv(path, ids[group].tolist(), state, time)
        full, reason = reconcile(ids, stored, observed, report["native"], batch_size, layer)
        report.update(comparison=full, file_version=report["native"][0]["version"])
        if reason:
            report.update(status="rejected", reason=reason)
        else:
            (point,) = full["matches"]
            chosen = reader_jobs[point - 1]
            report.update(
                status="matched",
                mapping={layer: point},
                verified={
                    name: checked(work, chosen, name).relative_to(output).as_posix()
                    for name in chosen["sha256"]
                },
            )

    for job in reader_jobs + report["native"]:
        for name in job["sha256"]:
            checked(work, job, name)
    snapshot.verify()
    with (output / "comparison.json").open("x", encoding="utf8", newline="\n") as stream:
        json.dump(report, stream, indent=2, allow_nan=False)
    return report


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument("--state", type=int, required=True)
    cli.add_argument("--layer", choices=sampling.LAYERS, required=True)
    cli.add_argument("--part-id", type=int)
    cli.add_argument("--batch-size", type=int, default=1000)
    cli.add_argument("--native-executable", type=Path)
    report = run(**vars(cli.parse_args()))
    keys = (
        "status",
        "active",
        "planned_batches",
        "planned_native_input_bytes",
        "mapping",
        "reason",
        "verified",
    )
    print(json.dumps({k: report[k] for k in keys if k in report}))
    if report["status"] == "rejected":
        raise SystemExit(2)


if __name__ == "__main__":
    main()
