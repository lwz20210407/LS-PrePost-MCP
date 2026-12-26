"""Offline shell color checks for completed solid_fringe runs. No native execution.

Requires a single visible, non-overlapping sheet of four-node shells, the tested
isometric camera, recognizable outlines, unaveraged colors and a readable PNG. Checks a
9x9 pixel patch at each projected center, not an exact scalar reconstruction.
"""
import argparse
import hashlib
import json
import re
from pathlib import Path

import numpy as np
from PIL import Image

from examples.workflows.fringe_readback import compare, read_fringe
from examples.workflows.solid_fringe import (
    READERS,
    digest,
    make_program,
    resolve_frame,
    selector,
    verify_batch,
)
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.domain.model.access import root_guard
from ls_prepost_mcp.domain.results import lasso_backend as lb
from ls_prepost_mcp.domain.results.family import reading_family
from ls_prepost_mcp.fringe_shell import (
    PROJECTION,
    PatchError,
    align,
    check_bands,
    mesh_centers,
    patch_bands,
    register,
    require,
)
from ls_prepost_mcp.gui_fringe import parse_field

__all__ = ['PROJECTION', 'PatchError', 'require', 'register', 'mesh_centers', 'patch_bands', 'align', 'check_bands', 'check']


def frame(state, recorded, time=None, captured=None):
    require(type(state) is int and state > 0 and type(recorded) is int and state == recorded and time == captured,
            "Expected state or stored time differs from capture", "frame_mismatch")


def verify_request(info, report, state):
    requested = report.get("requested_time")
    index, time = resolve_frame(info, state if requested is None else None, requested, report["part_id"])
    frame(state, index, time, report["time"])
    offset = None if requested is None else time - requested
    require(offset == report.get("time_offset"), "Incorrect time offset", "frame_mismatch")


def verify_program(folder, report, values):
    view = report["view"]
    zoom = report.get("zoom")
    if view == "isometric-fit":
        require(zoom in (None, 1.0), "Invalid camera preset", "artifact_mismatch")
        zoom = None
    script, commands = make_program(
        report["state"], report["time"], report["part_id"], min(values), max(values), view,
        family="shell", quantity=report["quantity"], stored_point=report["stored_point"],
        layer=report["layer"], zoom=zoom)
    for name, source in (("program.cfile", commands), ("field.scl", script)):
        path = folder / name
        require(path.resolve(strict=True) == path and path.read_text(encoding="utf8") == source,
                "Changed camera or sampling program", "artifact_mismatch")
    return script, commands


def check(source, summary, state):
    report = json.loads(summary.read_bytes())
    frame(state, report["state"])
    part, point, layer = report["part_id"], report["stored_point"], report["layer"]
    quantity = report["quantity"]
    require(report["status"] == "succeeded" and report["family"] == "shell"
            and report["view"] in ("isometric", "isometric-fit") and report["averaging"] == "none"
            and report["units"] == "as_stored" and report["mask"] == "stored_alive"
            and selector("shell", quantity, point, layer) == report["native_selector"]
            and READERS[quantity] == report["reader_quantity"], "Not a verified isometric shell report")
    job, overview = report["jobs"]["render"], report["jobs"]["overview"]
    require(all(re.fullmatch("[0-9a-f]{32}", uid) for uid in (job, overview)), "Bad evidence job ID")
    jobs = summary.resolve().parent / "work" / "jobs"
    folder = jobs / job
    info = JobResult.model_validate(json.loads((jobs / overview / "job.json").read_bytes())["result"])
    process = json.loads((folder / "job.json").read_bytes())
    require(info.job_id == overview and process["job_id"] == job and process["status"] == "succeeded"
            and process["process"]["capabilities"]["file_version"] == report["file_version"],
            "Unexpected overview or renderer identity", "artifact_mismatch")
    verify_request(info, report, state)
    paths = [folder / name for name in ("fringe.png", "native.csv", "field-ready.txt")]
    png, csv, ready = paths

    def verify():
        for path in paths:
            require(path.resolve(strict=True) == path and digest(path) == report["sha256"][path.name],
                    "Changed or redirected render evidence", "artifact_mismatch")

    verify()
    try:
        decoded = read_fringe(png, quantity=quantity)
    except ValueError as exc:
        raise PatchError("unreadable", str(exc)) from exc
    parts = None if part is None else [part]
    with reading_family(source, guard=root_guard((source.absolute().parent,))) as reader:
        records = sorted((Path(r["path"]).name, r["sha256"]) for r in reader.snapshot.records)
        fingerprint = hashlib.sha256("".join(f"{k}\t{v}\n" for k, v in records).encode()).hexdigest()
        require(fingerprint == report["family_sha256"], "Wrong result family", "artifact_mismatch")
        field = lb.field(source, "shell", READERS[quantity], state=state-1, mask="alive",
                         part_ids=parts, stored_point=point)
        frame(state, field["state"] + 1, field["time"], report["time"])
        require(field["sampling"]["count"] == report["stored_points"] and field["sampling"]["index"] == point,
                "Changed shell sampling", "field_mismatch")
        expected = {int(k): float(v) for k, v, live in zip(
            field["ids"], field["values"], field["alive"], strict=True) if live}
        plot = reader.open(state_array_filter=["node_displacement"])
        arrays = {str(getattr(k, "value", k)): v for k, v in plot.arrays.items()}
        mask = np.isin(arrays["element_shell_ids"], list(expected))
        ids = arrays["element_shell_ids"][mask]
        nodes = arrays["element_shell_node_indexes"][mask]
        xyz = arrays["node_displacement"][state-1]
        require(nodes.shape == (len(ids), 4) and nodes.size and nodes.min() >= 0
                and nodes.max() < len(xyz), "Only four-node shell connectivity is supported")
        quads = xyz[nodes].astype(float)

    rows, _ = parse_field(csv, ready, "shell", quantity, state, report["time"],
                          parts or range(1, 2_000_000_001))
    observed = {uid: value for _, _, uid, _, value in rows if uid in expected}
    require(len(rows) == report["native_rows"] and len(expected) == report["alive"]
            and {r[2] for r in rows} in (set(expected), set(field["ids"])), "Wrong element set", "id_mismatch")
    values = align(ids, expected, observed)
    script, commands = verify_program(folder, report, expected.values())
    try:
        verify_batch(folder, script, commands)
    except (ValueError, OSError) as exc:
        raise PatchError("artifact_mismatch", str(exc)) from exc
    require(decoded == report["image"], "Reported labels differ from image", "artifact_mismatch")
    for source_values in (expected, observed):
        errors = compare(decoded, time=report["time"], values=source_values, quantity=quantity)
        require("time" not in errors, "PNG time differs", "frame_mismatch")
        require(not errors, f"Labels conflict with source field {errors}", "field_mismatch")
    with Image.open(png) as image:
        rgb = np.asarray(image)[:, :, :3]
    xy, colored, scale, shift = register(rgb, quads)
    boundary_only = report["file_version"].startswith(("4.10.", "4.12."))
    centers, samples = mesh_centers(rgb, xy, colored, boundary_only=boundary_only)
    palette = rgb[169:889:72, 3193] if decoded["time_digits"] == 6 else rgb[145:745:60, 3193]
    seen, colors = patch_bands(rgb, centers, palette)
    check_bands(ids, values, seen)
    verify()
    return dict(status="succeeded", state=state, time=field["time"], quantity=quantity, part_id=part,
                file_version=report["file_version"], view=report["view"], zoom=report.get("zoom"),
                stored_point=point, layer=layer, family_sha256=fingerprint, png_sha256=report["sha256"][png.name],
                scale=scale, translation=shift.tolist(), mesh_samples=samples, center_count=len(ids),
                mesh_check="boundary_only" if boundary_only else "all_edges",
                overview_status=info.status, requested_time=report.get("requested_time"),
                patches=[dict(id=int(uid), center=p.tolist(), rgb=c.tolist(), band_from_top=int(b)+1)
                         for uid, p, c, b in zip(ids, centers, colors, seen, strict=True)])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--summary", type=Path, required=True)
    parser.add_argument("--state", type=int, required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(check(**vars(args)), allow_nan=False))
    except (ValueError, OSError, KeyError, TypeError, IndexError, ImportError) as exc:
        print(json.dumps(dict(status="failed", code=getattr(exc, "code", "unreadable"), detail=str(exc))))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
