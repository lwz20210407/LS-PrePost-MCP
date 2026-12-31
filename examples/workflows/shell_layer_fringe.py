"""Choose a shell point by all six stress components before rendering its von Mises fringe."""

import argparse
import csv
import hashlib
import json
import re
from pathlib import Path

import numpy as np

from examples.workflows import tensor_sampling as tensor
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.domain.model.access import root_guard
from ls_prepost_mcp.domain.results.export import read_field
from ls_prepost_mcp.domain.results.family import plan_family
from ls_prepost_mcp.domain.results.invariants import invariants
from ls_prepost_mcp.fringe_validation import artifact_paths, digest, reader_values, require
from ls_prepost_mcp.gui_fringe import parse_field
from ls_prepost_mcp.service import Service


def select(report, layer):
    """Do not infer layer order by convention or accept ties in an all-zero field."""
    require(report["status"] == "matched" and report["family"] == "shell"
            and report["quantity"] == "stress" and report["components"] == list(tensor.STRESS)
            and report["units"] == "as_stored" and report["requested_selectors"] == [layer]
            and layer in tensor.LAYERS and len(report["native"]) == 1,
            "No unique six-component match for the requested shell layer")
    mapping = tensor.resolve(report["native"])
    require(mapping == report["mapping"] and list(mapping) == [layer], "Inconsistent layer mapping")
    point = mapping[layer]
    ids = report["selected_user_ids"]
    require(type(point) is int and 1 <= point <= report["stored_points"] == len(report["reader"])
            and 1 <= len(ids) == len(set(ids)) == report["active"] <= 1000
            and all(type(i) is int and i > 0 for i in ids),
            "Missing or duplicate active IDs or invalid point")
    return point


def checked_job(work, ident):
    require(isinstance(ident, str) and re.fullmatch(r"[a-f0-9]{32}", ident), "Invalid job ID")
    path = work / "jobs" / ident / "job.json"
    require(path.resolve(strict=True) == path, "Redirected job record")
    job = json.loads(path.read_bytes())
    require(job["job_id"] == ident and job["status"] == "succeeded", "Wrong or failed job")
    return path.parent, job


def tensor_values(root, report, point):
    row = report["reader"][point - 1]
    folder, job = checked_job(root / "work", row["job_id"])
    require(row["point"] == point and job["result"]["job_id"] == folder.name, "Unbound reader point")
    path = folder / "stress.npz"
    require(path.resolve(strict=True) == path and digest(path) == row["sha256"]["stress.npz"],
            "Changed tensor export")
    field = read_field(path)
    meta = field["meta"]
    parts = None if report["part_id"] is None else [report["part_id"]]
    require(meta["family"] == "shell" and meta["quantity"] == "stress"
            and meta["components"] == report["components"] and meta["units"] == "as_stored"
            and meta["state"] == report["state"] and meta["time"] == report["time"] and meta.get("part_ids") == parts
            and job["result"]["data"]["part_ids"] == parts
            and meta["sampling"]["index"] == point and meta["sampling"]["count"] == report["stored_points"]
            and field["ids"].tolist() == report["selected_user_ids"] and np.all(field["alive"]),
            "Inconsistent tensor selection")
    raw = field["values"]
    native, = report["native"]
    folder, job = checked_job(root / "work", native["job_id"])
    native_path = folder / "native.csv"
    require(native_path.resolve(strict=True) == native_path and digest(native_path) == native["sha256"]["native.csv"],
            "Changed native tensor")
    measured = tensor.compare_csv(native_path, report["selected_user_ids"], report["state"], report["time"])
    limits = np.asarray(native["atol"]) + tensor.RTOL * np.abs(raw)
    require(np.isfinite(raw).all() and np.array_equal(np.asarray(native["atol"]), 1e-6 * np.max(np.abs(measured), axis=0))
            and np.all(np.abs(raw - measured) <= limits), "Native tensor differs from the selected point")
    return raw, measured


def crosscheck(ids, raw, measured, live, extrema):
    require(set(ids) == set(live) and len(ids) == len(live) > 0
            and raw.shape == measured.shape == (len(ids), 6), "Incomplete tensor or scalar population")
    values = invariants(raw)["von_mises"]
    native = invariants(measured)["von_mises"]
    scalar = np.asarray([live[i] for i in ids], dtype=float)
    require(np.isfinite(scalar).all() and np.isfinite(native).all() and np.isfinite(values).all()
            and np.allclose(values, scalar, rtol=1e-10, atol=0), "Field disagrees with tensor-derived von Mises")
    require(extrema["count"] == len(ids), "Wrong extrema count")
    for label, fn in (("min", min), ("max", max)):
        row = extrema[label]
        require(row["id"] in live and live[row["id"]] == row["value"] == fn(live.values()),
                "Wrong fringe extrema or user IDs")
    return values, native, scalar


def native_plot_values(work, data, ids, scalar, native_vm):
    """Read the values written while the same SCL program generated the PNG."""
    folder, _ = checked_job(work, data["jobs"]["render"])
    csv_path = folder / "native.csv"
    marker = folder / "field-ready.txt"
    for path in (csv_path, marker):
        require(path.resolve(strict=True) == path and digest(path) == data["sha256"][path.name],
                "Changed rendering evidence")
    parts = [data["part_id"]] if data["part_id"] is not None else range(1, 2_000_000_001)
    rows, total = parse_field(csv_path, marker, "shell", "von_mises", data["state"], data["time"], parts)
    values = {uid: value for _, _, uid, _, value in rows}
    active = set(ids)
    require(len(rows) == data["native_rows"] and total >= data["total_in_scope"]
            and active <= values.keys() and len(values) in (len(ids), data["total_in_scope"]),
            "Incomplete native plot population")
    plotted = np.array([values[i] for i in ids])
    require(np.allclose(plotted, scalar, rtol=1e-6, atol=0)
            and np.allclose(plotted, native_vm, rtol=1e-6, atol=0)
            and np.max(np.abs(plotted - scalar)) == data["max_abs_error"],
            "Native image field differs from the two tensor calculations")
    return plotted


def run(source, output, *, state, layer, native_executable, part_id=None, zoom=1.0):
    require(layer in tensor.LAYERS and type(state) is int and state > 0
            and type(zoom) in (int, float) and 0.1 <= zoom <= 10, "Invalid shell layer, state or zoom")
    source, output = source.absolute(), output.absolute()
    root_guard((output.parent,))(output)
    require(not output.resolve().is_relative_to(source.parent.resolve()) and not output.exists(),
            "Select a new output folder outside the result family")
    exe = native_executable.resolve(strict=True)
    software = digest(exe)
    snapshot = plan_family(source, guard=root_guard((source.parent,))).capture()
    files = {Path(row["path"]).name: row["sha256"] for row in snapshot.records}
    fingerprint = hashlib.sha256("".join(f"{k}\t{v}\n" for k, v in sorted(files.items())).encode()).hexdigest()
    root = output / "sampling"
    report = tensor.run(source, root, state=state, family="shell", selectors=[layer],
                        part_id=part_id, native_executable=exe)
    snapshot.verify()
    require(files == report["sources"] and report["state"] == state and report["part_id"] == part_id
            and report == json.loads((root / "comparison.json").read_bytes()), "Different input or layer receipt")
    point = select(report, layer)
    raw, measured = tensor_values(root, report, point)
    work = output / "render"
    service = Service(Settings(work, exe, allowed_roots=(source.parent, output)))
    image = JobResult.model_validate(service.render_fringe(
        str(source), family="shell", quantity="von_mises", state=state, layer=layer, part_id=part_id,
        stored_point=point, units="as_stored", time_units="as_stored", averaging="none", zoom=zoom,
    ))
    png = artifact_paths(image, work, {"fringe.png": "png"})["fringe.png"]
    _, job = checked_job(work, image.job_id)
    data = image.data
    require(job["result"] == image.model_dump(mode="json") and data["family_sha256"] == fingerprint
            and data["state"] == state and data["time"] == report["time"] and data["layer"] == layer
            and data["part_id"] == part_id and data["stored_point"] == point
            and data["stored_points"] == report["stored_points"] and data["family"] == "shell"
            and data["quantity"] == "von_mises" and data["file_version"] == report["native"][0]["version"]
            and data["alive"] == report["active"] and data["deleted"] == report["excluded"],
            "Inconsistent frame, version or shell layer")
    folder, receipt = checked_job(work, data["jobs"]["reader"])
    path = folder / f"shell_von_mises_state_{state}.csv"
    require(path.resolve(strict=True) == path and digest(path) == data["sha256"]["live_csv"], "Changed scalar CSV")
    values = reader_values(receipt["result"]["data"], path, state, data["time"],
                           None if part_id is None else [part_id], "alive", family="shell", quantity="von_mises",
                           stored_point=point, layer=layer)
    ids = report["selected_user_ids"]
    stored_vm, native_vm, scalar = crosscheck(ids, raw, measured, values, data["extrema"])
    plotted = native_plot_values(work, data, ids, scalar, native_vm)
    snapshot.verify()
    require(digest(exe) == software and digest(png) == data["sha256"]["fringe.png"], "Executable or image changed")
    table = output / "comparison.csv"
    with table.open("x", encoding="utf8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["shell_id", "stored_tensor_mises", "native_tensor_mises", "fringe_input_mises", "native_fringe_mises"])
        writer.writerows(zip(ids, stored_vm, native_vm, scalar, plotted, strict=True))
    summary = dict(status="matched", family_sha256=fingerprint, part_id=part_id, state=state, time=data["time"],
                   layer=layer, stored_point=point, units="as_stored", active=len(ids), deleted=report["excluded"],
                   version=data["file_version"], software_sha256=software, zoom=zoom, render_job=image.job_id,
                   native_tensor_job=report["native"][0]["job_id"], extrema=data["extrema"],
                   image=str(png.relative_to(output).as_posix()), image_sha256=digest(png), csv_sha256=digest(table),
                   max_abs_tensor_scalar=float(np.max(np.abs(stored_vm - scalar))),
                   max_abs_native_tensor_scalar=float(np.max(np.abs(native_vm - scalar))),
                   max_abs_native_fringe_scalar=data["max_abs_error"],
                   max_abs_native_fringe_tensor=float(np.max(np.abs(plotted - native_vm))),
                   scope="Selected frame and live IDs only. No general layer order, pixel ownership or unit conversion.")
    with (output / "summary.json").open("x", encoding="utf8") as stream:
        json.dump(summary, stream, indent=2, allow_nan=False)
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--native-executable", type=Path, required=True)
    parser.add_argument("--state", type=int, required=True)
    parser.add_argument("--layer", choices=tensor.LAYERS, required=True)
    parser.add_argument("--part-id", type=int)
    parser.add_argument("--zoom", type=float, default=1.0)
    print(json.dumps(run(**vars(parser.parse_args())), indent=2, allow_nan=False))
