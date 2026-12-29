"""Independent offline check of unaveraged shell colors with a thickness control.

Use two verified headless PNGs for exactly the same visible shell sheet, build,
frame, part and camera. The caller supplies the deformed mesh and raw fields by
user ID. This check does not execute LS-PrePost or change single-image results.
"""

import hashlib

import numpy as np
from PIL import Image

from ls_prepost_mcp import fringe_shell as shell
from ls_prepost_mcp.fringe_image import compare, decode_title, read_fringe
from ls_prepost_mcp.fringe_shell import require
from ls_prepost_mcp.fringe_validation import READERS, digest
from ls_prepost_mcp.native.fringe_layouts import fringe_layout


def measure_pair(control, target, palette):
    """Use only the control to estimate the neutral offset and intensity at each site."""
    require(
        control.shape == target.shape and control.ndim == 2 and control.shape[1] == 3
        and len(control) and target.dtype == control.dtype == np.uint8,
        "Expected paired RGB samples",
    )
    # Every native legend entry has one channel at 0 and one at 255. The two
    # captures must agree on both endpoints before any band is identified.
    require(
        palette.shape == (10, 3) and (palette.min(axis=1) == 0).all() and (palette.max(axis=1) == 255).all(),
        "Expected full-range legend bands",
    )
    floor = control.min(axis=1, keepdims=True).astype(float)
    peak = control.max(axis=1, keepdims=True).astype(float)
    require((floor <= 12).all() and (peak - floor >= 64).all(), "Insufficient control contrast")
    require(
        np.array_equal(target.min(axis=1, keepdims=True), floor)
        and np.array_equal(target.max(axis=1, keepdims=True), peak),
        "Inconsistent lighting between renders",
    )

    def read(colors):
        normalized = (colors - floor) * 255.0 / (peak - floor)
        errors = np.abs(normalized[:, None] - palette[None]).max(axis=2)
        first, second = np.sort(errors, axis=1)[:, :2].T
        require(first.max() <= 3 and second.min() > 20, "Unrecognized or ambiguous paired color")
        return errors.argmin(axis=1), dict(max_error=float(first.max()), min_second=float(second.min()))

    reference, ref_stats = read(control)
    observed, stats = read(target)
    return reference, observed, dict(control=ref_stats, target=stats, nonzero_offset=int((floor > 0).sum()))


def _uniform(rgb, points, radius):
    colors = rgb[points[:, 1], points[:, 0]]
    for x, y in points:
        patch = rgb[y - radius:y + radius + 1, x - radius:x + radius + 1]
        require(patch.shape == (2 * radius + 1, 2 * radius + 1, 3) and (patch == rgb[y, x]).all(),
                "Mixed or obscured patch in paired render")
    return colors


def _read(png, quantity, time, values, version, quads):
    before = digest(png)
    image = read_fringe(png, quantity=quantity)
    require(not compare(image, time=time, values=values, quantity=quantity), "Incorrect image legend")
    with Image.open(png, formats=("PNG",)) as raw:
        rgb = np.asarray(raw)[:, :, :3]
    require(before == digest(png), "PNG changed during inspection")
    xy, count, _, _ = shell.register(rgb, quads)
    centers, _ = shell.mesh_centers(rgb, xy, count, boundary_only=fringe_layout(version).boundary_only)
    palette = rgb[169:889:72, 3193] if image["time_digits"] == 6 else rgb[145:745:60, 3193]
    return rgb, xy, count, centers, palette


def _lighting(rgb):
    # Same exclusion zones as fringe_shell.register. Include the entire fill,
    # even if a particular pixel is too close to an edge for band prediction.
    floor = rgb.min(axis=2)
    peak = rgb.max(axis=2)
    fill = (floor <= 12) & (peak >= 64)
    fill[:190] = False
    fill[:, 3165:] = False
    fill[2200:, :350] = False
    return fill, floor[fill], peak[fill]


def check(thickness_png, field_png, *, version, time, mesh, thickness, quantity, field):
    """Confirm both fields and distinguish all three predicted modes at preselected sites."""
    ids, quads, connectivity = mesh
    require(quantity in READERS and field.keys() == thickness.keys() == set(ids)
            and 0 < len(ids) == len(field) <= 1000 and quads.shape == (len(ids), 4, 3), "Expected two distinct fields on the same shell IDs")
    control, xy, count, centers, palette = _read(thickness_png, "thickness", time, thickness, version, quads)
    target, projected, colored, points, colors = _read(field_png, quantity, time, field, version, quads)
    require(np.array_equal(palette, colors) and np.array_equal(xy, projected)
            and count == colored and np.array_equal(centers, points), "Mismatched projected sheets")

    require(decode_title(control, version) == decode_title(target, version), "Inconsistent model titles")
    ref = _lighting(control)
    require(ref[0].sum() == count and all(np.array_equal(a, b) for a, b in zip(ref, _lighting(target), strict=True)),
            "Different rendered coverage or lighting")

    # Predict sites and all rival bands without any dependence on sampled colors.
    raw = np.array([field[int(uid)] for uid in ids], dtype=float)
    depth = np.array([thickness[int(uid)] for uid in ids], dtype=float)
    samples, rivals = shell.candidate_pixels(xy, shell.vertex_values(connectivity, raw))
    size = len(centers)
    sites = np.vstack((centers, samples))

    def patches(rgb):
        return np.vstack((_uniform(rgb, centers, 4), _uniform(rgb, samples, 1)))

    a, b = patches(control), patches(target)
    reference, observed, stats = measure_pair(a, b, palette)
    shell.check_bands(ids, depth, reference[:size])
    shell.check_bands(ids, raw, observed[:size])
    # The control must explain every additional site too, not only the centers.
    owners = np.full(len(samples), -1, dtype=int)
    for i, face in enumerate(xy):
        inside = ((samples >= face.min(axis=0)) & (samples <= face.max(axis=0))).all(axis=1)
        edges = np.roll(face, -1, axis=0) - face
        normal = edges[:, ::-1] * [-1., 1.]
        normal /= np.linalg.norm(normal, axis=1, keepdims=True)
        distance = ((samples[inside, None] - face) * normal).sum(axis=2)
        rows = np.flatnonzero(inside)[(distance.min(axis=1) >= 4) | (distance.max(axis=1) <= -4)]
        require((owners[rows] == -1).all(), "Multiple owners for a sample")
        owners[rows] = i
    require((owners >= 0).all(), "Unassigned sample")
    require(np.array_equal(reference[size:], reference[owners]) and np.array_equal(observed[size:], observed[owners]),
            "Patch disagrees with element center")
    proof = shell.classify(rivals, observed[size:], "none")
    require(proof["status"] == "succeeded", "Unconfirmed unaveraged display")
    rows = np.column_stack((np.r_[ids, ids[owners]], sites, a, b, reference, observed)).astype("<i4")
    proof.update(method="paired_thickness", elements=size, colors=stats, matched_intensity_pixels=count,
                 samples_sha256=hashlib.sha256(rows).hexdigest())
    return proof