"""Check fixed-range shell display averaging on a visible sheet, without launching LS-PrePost.

Use a completed averaging probe. Element values and the legend always refer to the
raw field. Only clear interior color bands discriminate display modes. No claims
about exact interpolated values or hidden, deleted or cross-material interfaces.
"""
import argparse
import hashlib
import itertools
import json
import re
from collections import defaultdict
from pathlib import Path

import numpy as np
from PIL import Image

from examples.workflows import shell_patches
from examples.workflows.fringe_readback import compare
from examples.workflows.fringe_titles import verify_titles
from examples.workflows.solid_fringe import (
    READERS,
    digest,
    make_program,
    require,
    stored_layout,
    verify_batch,
)
from ls_prepost_mcp.domain.model.access import root_guard
from ls_prepost_mcp.domain.results import lasso_backend as lb
from ls_prepost_mcp.domain.results.family import reading_family
from ls_prepost_mcp.fringe_presentation import result_name
from ls_prepost_mcp.gui_fringe import parse_field
from ls_prepost_mcp.native import commands as nc

MODES = ("none", "nodal", "minmax")


def vertex_values(connectivity, raw):
    """Average element scalars incident at each distinct user node."""
    require(connectivity.shape == (len(raw), 4) and np.issubdtype(connectivity.dtype, np.integer)
            and np.all(connectivity > 0) and raw.ndim == 1 and np.isfinite(raw).all() and np.ptp(raw) > 0,
            "Expected a nonconstant field on four-node shells")
    attached = defaultdict(list)
    for nodes, value in zip(connectivity, raw, strict=True):
        require(len(set(nodes)) == 4, "Only distinct four-node shells are supported")
        for uid in nodes:
            attached[int(uid)].append(float(value))
    pairs = {uid: (sum(v) / len(v), (min(v) + max(v)) / 2) for uid, v in attached.items()}
    node_fields = np.array([[pairs[uid] for uid in nodes] for nodes in connectivity])
    return np.concatenate((np.broadcast_to(raw[:, None, None], (*connectivity.shape, 1)), node_fields), axis=2)


def candidate_pixels(xy, values):
    """Select by geometry and predicted values alone, without consulting measured pixel colors."""
    require(xy.shape == values.shape[:2] + (2,) and values.shape[1:] == (4, 3),
            "Inconsistent projected field")
    low, high = values[:, :, 0].min(), values[:, :, 0].max()
    require(high > low and np.isfinite(values).all(), "Invalid element range")
    # The 3x3 patch extends one pixel from its center. Allow another 1.5 pixels
    # for registration uncertainty. A 4-pixel edge distance covers even the corners.
    offsets = 2.5 * np.array([[1, 1], [-1, 1], [1, -1], [-1, -1]])
    fractions = np.array([.08, .1, .12, .15, .2, .25, .3, .4, .5])
    samples = {}
    for face, field in zip(xy, values, strict=True):
        deltas = face.mean(axis=0) - face
        pixels = np.rint(face[:, None] + fractions[None, :, None] * deltas[:, None]).astype(int).reshape(-1, 2)
        edge = np.roll(face, -1, axis=0) - face
        normal = edge[:, ::-1] * [-1., 1.]
        normal /= np.linalg.norm(normal, axis=1, keepdims=True)
        dist = ((pixels[:, None] - face) * normal[None]).sum(axis=2)
        keep = (dist.min(axis=1) >= 4) | (dist.max(axis=1) <= -4)
        corners = pixels[:, None] + offsets[None]
        homogeneous = np.concatenate((corners, np.ones((*corners.shape[:2], 1))), axis=2)
        # A square can intersect either triangulation of a convex quad. For each
        # possibly intersecting triangle, bound its affine field over the whole
        # square. Keep a site only when every bound has the same band per mode.
        lower = np.full((len(pixels), 3), np.inf)
        upper = -lower
        for tri in itertools.combinations(range(4), 3):
            indexes = list(tri)
            weights = homogeneous @ np.linalg.inv(np.column_stack((face[indexes], np.ones(3))))
            possible = (weights.max(axis=1) >= -1e-7).all(axis=1)
            estimates = weights @ field[indexes]
            lower[possible] = np.minimum(lower[possible], estimates[possible].min(axis=1))
            upper[possible] = np.maximum(upper[possible], estimates[possible].max(axis=1))
        bounds = np.stack((lower[keep], upper[keep]))
        require(np.isfinite(bounds).all(), "Unbounded sample")
        bands = np.floor(10 * (high - bounds) / (high - low)).clip(0, 9).astype(int)
        for point, a, b in zip(pixels[keep], bands[0], bands[1], strict=True):
            if np.array_equal(a, b):
                key = tuple(point)
                require(key not in samples or np.array_equal(samples[key], a), "Overlapping color predictions")
                samples[key] = a
    require(samples, "No unambiguous color samples")
    return np.asarray(list(samples)), np.asarray(list(samples.values()))


def measure(rgb, pixels, palette):
    regions = np.stack([rgb[y-1:y+2, x-1:x+2] for x, y in pixels])
    colors = regions[:, 1, 1]
    require((regions == colors[:, None, None]).all() and colors.max(axis=1).min() >= 64,
            "Mixed or obscured interior patch")
    unit = colors.astype(float) * 255 / colors.max(axis=1, keepdims=True)
    errors = np.abs(unit[:, None] - palette[None]).max(axis=2)
    require(errors.min(axis=1).max() <= 3 and np.sort(errors, axis=1)[:, 1].min() > 20,
            "Unrecognized or ambiguous color")
    return errors.argmin(axis=1)


def classify(expected, observed, requested):
    require(requested in (*MODES, "default") and expected.shape == (len(observed), 3) and observed.ndim == 1
            and np.all((observed >= 0) & (observed < 10)), "Invalid averaging samples")
    distinct = sum(len(set(row)) == 3 for row in expected)
    require(distinct > 0, "Cannot distinguish all three display modes")
    errors = dict(zip(MODES, (expected != observed[:, None]).sum(axis=0).tolist(), strict=True))
    matches = [name for name, n in errors.items() if n == 0]
    require(len(matches) == 1, f"No unique match for the observed display: {errors}")
    status = "succeeded" if matches == [requested] else "rejected"
    return dict(status="observed" if requested == "default" else status, requested=requested,
                observed=matches[0], patches=len(expected), distinct=distinct, mismatches=errors)


def averaging_program(s, time, bounds, quantity, layer, point, mode, *, avg_opt=0, legacy_spelling=False):
    require(type(avg_opt) is int and avg_opt in (0, 1), "Unknown SCL averaging option")
    require(mode in (*MODES, "default"), "Unknown averaging mode")
    require(type(legacy_spelling) is bool and (not legacy_spelling or mode == "nodal"),
            "Only the historical Nodal control has a legacy spelling")
    scl, commands = make_program(s, time, None, *bounds, "isometric-fit", family="shell",
                                 quantity=quantity, stored_point=point, layer=layer)
    # The CSV must be closed before native display averaging is requested.
    tag = f'SCLFringeDCToModel(SHELL,0,n,v,{s},"{result_name(quantity)}");'
    require(scl.count(tag) == 1 and scl.count("SCLFringeDCToModel(") == 1
            and scl.index("fclose(fp);") < scl.index(tag), "Unexpected buffer or export order")
    if avg_opt == 1:
        scl = scl.replace(tag, tag.replace("SHELL,0,", "SHELL,1,"))
    lines = commands.splitlines()
    require(lines.count(nc.averaging("none")) == 1, "Ambiguous presentation")
    index = lines.index(nc.averaging("none"))
    if mode == "default":
        del lines[index]
    elif mode == "nodal":
        # Preserve the rejected command spelling only for the recorded negative control.
        lines[index] = "range avgfrng nodal" if legacy_spelling else nc.averaging(mode)
    else:
        lines[index] = nc.averaging(mode)
    return scl, "\n".join(lines)


def check(source, capture):
    report = json.loads(capture.read_bytes())
    state, time = report["state"], report["time"]
    mode, field = report["averaging"], report["quantity"]
    # Original probe files used the literal command token. New receipts separate
    # the user-facing mode from the spelling used for the negative control.
    legacy = report.get("legacy_spelling", mode == "nodal")
    if mode == "node":
        mode = "nodal"
    avg_opt = report.get("avg_opt", 0)
    point, layer = report["stored_point"], report["layer"]
    version, job = report["file_version"], report["job_id"]
    require(report["status"] == "raw_verified" and re.fullmatch("[0-9a-f]{32}", job)
            and field in READERS and mode in (*MODES, "default"), "Invalid averaging probe")
    folder = capture.resolve(strict=True).parent / "work" / "jobs" / job
    png, csv, marker = (folder / key for key in ("fringe.png", "native.csv", "field-ready.txt"))

    def verify_outputs():
        for path in (png, csv, marker):
            require(path.resolve(strict=True) == path and digest(path) == report["hashes"][path.name],
                    "Changed or redirected output")

    verify_outputs()
    with reading_family(source, guard=root_guard((source.absolute().parent,))) as reader:
        files = sorted((Path(r["path"]).name, r["sha256"]) for r in reader.snapshot.records)
        fingerprint = hashlib.sha256("".join(f"{k}\t{v}\n" for k, v in files).encode()).hexdigest()
        require(fingerprint == report["source_sha256"], "Wrong source result family")
        data = lb.field(source, "shell", READERS[field], state=state-1, mask="all", stored_point=point)
        require(data["time"] == time and data["sampling"]["index"] == point and np.all(data["alive"]),
                "Expected live shells and the requested layer and time")
        key = "element_shell_" + ("effective_plastic_strain" if field == "effective_plastic_strain" else "stress")
        db = reader.open(state_array_filter=["timesteps", "node_displacement", "element_shell_is_alive", key])
        a = {str(getattr(k, "value", k)): v for k, v in db.arrays.items()}
        values = {int(k): float(v) for k, v in zip(data["ids"], data["values"], strict=True)}
        stored_layout(a, "shell", field, state, time, None, data["sampling"]["count"], values)
        bounds = [min(values.values()), max(values.values())]
        require(bounds == report["range"], "Unexpected display limits")
        scl, commands = averaging_program(state, time, bounds, field, layer, point, mode,
                                          avg_opt=avg_opt, legacy_spelling=legacy)
        require(verify_batch(folder, scl, commands) == version, "Unexpected native version")
        rows, total = parse_field(csv, marker, "shell", field, state, time, range(1, 2_000_000_001))
        native = {uid: value for _, _, uid, _, value in rows}
        require(total == len(values) and native.keys() == values.keys(), "Wrong raw fringe population")
        ids = a["element_shell_ids"]
        stored = shell_patches.align(ids, values, native)
        labels, image = verify_titles(db.header, png, version, field, state, "shell", scl, avg_opt=avg_opt)
        for items in (native, values):
            require(not compare(image, time=time, values=items, quantity=field), "Raw image labels disagree")
        nodes, conn = a["node_ids"], a["element_shell_node_indexes"]
        require(nodes.ndim == 1 and len(nodes) == len(np.unique(nodes)) and conn.shape == (len(ids), 4)
                and np.issubdtype(conn.dtype, np.integer) and conn.min() >= 0 and conn.max() < len(nodes),
                "Missing or ambiguous shell connectivity")
        coord = a["node_displacement"][state-1]
        require(coord.shape == (len(nodes), 3), "Invalid deformed coordinates")
        quads, connectivity = coord[conn].astype(float), nodes[conn]
    with Image.open(png) as raw:
        rgb = np.asarray(raw)[:, :, :3]
    xy, count, _, _ = shell_patches.register(rgb, quads)
    shell_patches.mesh_centers(rgb, xy, count, boundary_only=version.startswith(("4.10.", "4.12.")))
    values = vertex_values(connectivity, stored)
    pixels, expected = candidate_pixels(xy, values)
    palette = rgb[169:889:72, 3193] if image["time_digits"] == 6 else rgb[145:745:60, 3193]
    observed = measure(rgb, pixels, palette)
    result = classify(expected, observed, mode)
    verify_outputs()
    details = np.column_stack((pixels, expected, observed)).astype("<i4")
    command = next((line for line in commands.splitlines() if line.startswith("range avgfrng ")), None)
    result.update(file_version=version, avg_opt=avg_opt, legacy_spelling=legacy, command=command,
                  state=state, time=time, labels=labels, layer=layer,
                  stored_point=point, elements=len(ids), nodes=len(np.unique(connectivity)), job_id=job,
                  family_sha256=fingerprint, hashes=report["hashes"], samples_sha256=hashlib.sha256(details).hexdigest())
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--capture", type=Path, required=True, help="Path to the original probe.json")
    output = check(**vars(parser.parse_args()))
    print(json.dumps(output, indent=2, allow_nan=False))
    raise SystemExit(int(output["status"] == "rejected"))
