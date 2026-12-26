"""Offline shell color checks for completed solid_fringe runs. No native execution.

Requires a single visible, non-overlapping sheet of four-node shells, the tested
isometric camera, recognizable outlines, unaveraged colors and a readable PNG. Checks a
9x9 pixel patch at each projected center, not an exact scalar reconstruction.
"""
import argparse
import hashlib
import json
import math
import re
from collections import Counter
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
from ls_prepost_mcp.gui_fringe import parse_field

# Orthographic isometric x. Image rows increase downwards.
PROJECTION = np.array([[-1., 1., 0.], [1., 1., -2.]]).T / [1., math.sqrt(3)]


class PatchError(ValueError):
    def __init__(self, code, message):
        self.code = code
        super().__init__(message)


def require(condition, message, code="unreadable"):
    if not condition:
        raise PatchError(code, message)


def register(rgb, quads):
    # Use only the silhouette to estimate one scale and a translation. Exclude
    # the top captions, bottom-left axes and color bar, independent of bin values.
    ink = (rgb.min(axis=2) <= 12) & (rgb.max(axis=2) >= 64)
    ink[:190] = False
    ink[:, 3165:] = False
    ink[2200:, :350] = False
    y, x = np.where(ink)
    require(x.size and x.min() > 0 and x.max() < 3164 and y.min() > 190 and y.max() < 2549,
            "Missing or clipped shell silhouette")
    box = np.array([[x.min(), y.min()], [x.max(), y.max()]])
    uv = (quads @ PROJECTION).reshape(-1, 2)
    require(np.isfinite(uv).all() and np.all(np.ptp(uv, axis=0) > 0), "Degenerate projected bounds")
    axes = np.ptp(box, axis=0) / np.ptp(uv, axis=0)
    scale = float(axes.mean())
    require(abs(axes[0] - axes[1]) < .002 * scale, "Aspect ratio differs from projected shell geometry")
    shift = box.mean(axis=0) - scale * (uv.max(axis=0) + uv.min(axis=0)) / 2
    return (uv * scale + shift).reshape(-1, 4, 2), int(ink.sum()), scale, shift


def mesh_centers(rgb, xy, colored, *, boundary_only=False):
    centers = xy.mean(axis=1)
    edges = np.roll(xy, -1, axis=1) - xy
    normals = edges[:, :, ::-1] * [-1., 1.]
    turns = (normals * np.roll(edges, -1, axis=1)).sum(axis=2)
    require(np.all(turns > 0) or np.all(turns < 0), "Nonconvex, degenerate or folded shell projection")
    areas = (normals * (centers[:, None] - xy)).sum(axis=2)
    require(.95 < 2 * colored / abs(areas.sum()) < 1.01, "Visible area disagrees with projected mesh")
    normals /= np.linalg.norm(normals, axis=2, keepdims=True)
    distance = (normals * (centers[:, None] - xy)).sum(axis=2)
    require(np.min(np.abs(distance)) > 12, "Insufficient interior for an unambiguous patch")

    # Each convex pair must have a separating axis. Adjacent faces can share an edge.
    low, high = xy.min(axis=1), xy.max(axis=1)
    for i, face in enumerate(xy):
        neighbors = ((low[:i] < high[i]) & (low[i] < high[:i])).all(axis=1)
        for j in np.flatnonzero(neighbors):
            axes = np.vstack((normals[i], normals[j])).T
            a, b = face @ axes, xy[j] @ axes
            common = np.minimum(a.max(axis=0), b.max(axis=0)) - np.maximum(a.min(axis=0), b.min(axis=0))
            require(common.min() < 1e-6, "Occluding shell projections")

    # In the tested 4.10 and 4.12 captures the color silhouette meets white
    # at the perimeter. Other profiles have black internal mesh lines too.
    # Never fall back after a failed mesh test.
    starts = xy.reshape(-1, 2)
    ends = np.roll(xy, -1, axis=1).reshape(-1, 2)
    if boundary_only:
        keys = [tuple(sorted((tuple(a), tuple(b)))) for a, b in zip(starts, ends, strict=True)]
        counts = Counter(keys)
        outer = [counts[key] == 1 for key in keys]
        require(any(outer) and max(counts.values()) <= 2, "Ambiguous shell perimeter")
        starts, ends = starts[outer], ends[outer]
    probes = np.concatenate([starts + t * (ends - starts) for t in (0., .25, .5, .75)])
    points = np.unique(np.rint(probes).astype(int), axis=0)
    height, width = rgb.shape[:2]
    line_color = 255 if boundary_only else 0
    for x, y in points:
        require(2 <= x < width-2 and 2 <= y < height-2, "Clipped projected edge")
        neighborhood = rgb[y-2:y+3, x-2:x+3]
        has_fill = (neighborhood.min(axis=2) <= 12) & (neighborhood.max(axis=2) >= 64)
        require(has_fill.any() and (neighborhood == line_color).all(axis=2).any(),
                "Projected mesh line missing")
    return np.rint(centers).astype(int), len(points)


def patch_bands(rgb, centers, palette):
    patches = np.stack([rgb[y-4:y+5, x-4:x+5] for x, y in centers])
    colors = patches[:, 4, 4]
    require((patches == colors[:, None, None]).all() and colors.max(axis=1).min() >= 64,
            "Mixed, obscured or dark center patch")
    # Lighting scales the RGB components. Recover chromaticity without using field values.
    normalized = 255.0 * colors.astype(float) / colors.max(axis=1, keepdims=True)
    errors = np.abs(normalized[:, None] - palette[None]).max(axis=2)
    require(errors.min(axis=1).max() <= 3 and np.sort(errors, axis=1)[:, 1].min() > 20,
            "Patch does not have a unique legend color")
    return errors.argmin(axis=1), colors


def align(ids, expected, observed):
    require(len(ids) == len(expected) == len(observed) and set(ids) == expected.keys() == observed.keys(),
            "Missing, duplicate or foreign user element IDs", "id_mismatch")
    a = np.array([expected[uid] for uid in ids], dtype=float)
    b = np.array([observed[uid] for uid in ids], dtype=float)
    require(np.isfinite(a).all() and np.isfinite(b).all() and np.ptp(a) > 0, "Invalid scalar range")
    if not np.allclose(a, b, rtol=1e-6, atol=0):
        permutation = np.allclose(np.sort(a), np.sort(b), rtol=1e-6, atol=0)
        raise PatchError("id_mismatch" if permutation else "field_mismatch",
                         "Native values disagree with the stored field by user ID")
    return a


def check_bands(ids, values, seen):
    expected = np.floor(10 * (values.max() - values) / np.ptp(values)).clip(0, 9).astype(int)
    wrong = np.flatnonzero(expected != seen)
    if len(wrong):
        examples = [int(ids[i]) for i in wrong[:8]]
        raise PatchError("color_mismatch", f"{len(wrong)} unexpected color bands, including IDs {examples}")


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
