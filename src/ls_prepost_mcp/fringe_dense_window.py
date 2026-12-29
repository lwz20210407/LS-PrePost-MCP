"""Paired native proof for small, visible shell faces on the desktop raster."""

import hashlib

import numpy as np

from . import fringe_shell as shell
from . import fringe_window_shell as window
from .fringe_dense_projection import register
from .fringe_shell import require


def _cells(xy, line, fill):
    # Check every interior pixel, plus continuous separation even where two
    # overlapping faces would not share a pixel center.
    edges = np.roll(xy, -1, axis=1) - xy
    normals = edges[:, :, ::-1] * [-1.0, 1.0]
    turn = (normals * np.roll(edges, -1, axis=1)).sum(axis=2)
    require((turn > 0).all() or (turn < 0).all(), "Folded or degenerate projected mesh")
    normals *= np.sign(turn[0, 0]) / np.linalg.norm(normals, axis=2, keepdims=True)
    low, high = xy.min(axis=1), xy.max(axis=1)
    require(np.prod(high - low + 4, axis=1).sum() <= 8_000_000, "Excessive projected footprint")
    occupied = np.zeros_like(fill)
    cells = []
    for i, (face, normal) in enumerate(zip(xy, normals, strict=True)):
        nearby = ((low[:i] < high[i]) & (low[i] < high[:i])).all(axis=1)
        for j in np.flatnonzero(nearby):
            axes = np.vstack((normal, normals[j])).T
            a, b = face @ axes, xy[j] @ axes
            overlap = np.minimum(a.max(axis=0), b.max(axis=0)) - np.maximum(a.min(axis=0), b.min(axis=0))
            require(overlap.min() < 1e-6, "Occluding shell projections")
        left, top = np.floor(low[i]).astype(int)
        right, bottom = np.ceil(high[i]).astype(int)
        y, x = np.where(~line[top:bottom + 1, left:right + 1])
        points = np.column_stack((x + left, y + top))
        depth = ((points[:, None] - face) * normal).sum(axis=2).min(axis=1)
        inside = depth > 0
        pixels = points[inside]
        x, y = pixels.T
        center = np.rint(face.mean(axis=0)).astype(int)
        require(len(pixels) >= 49 and (pixels == center).all(axis=1).any(), "Insufficient visible face")
        require(not occupied[y, x].any(), "Multiple owners for a fill pixel")
        occupied[y, x] = True
        cells.append((pixels, depth[inside]))
    require(np.array_equal(occupied, fill), "Fill mask does not match the complete shell mesh")
    return cells


def _bands(pixels, palette, floor, peak):
    unit = (pixels - floor) * 255 / (peak - floor)
    error = abs(unit[:, None] - palette).max(axis=2)
    require(error.min(axis=1).max() <= 3 and np.sort(error, axis=1)[:, 1].min() > 20,
            "Unrecognized or ambiguous shell color")
    return error.argmin(axis=1)


def _paired_colors(rgb, palette, control, reference, fill):
    pixels = rgb[100:650, 160:1400][fill].astype(float)
    other = control[100:650, 160:1400][fill].astype(float)
    # The independent thickness view fixes both the color offset and gain.
    # Never estimate or optimize either from the requested mode.
    floor, peak = other.min(axis=1, keepdims=True), other.max(axis=1, keepdims=True)
    require((floor <= 12).all() and (peak - floor >= 64).all(), "Insufficient control contrast")
    require(np.array_equal(floor, pixels.min(axis=1, keepdims=True))
            and np.array_equal(peak, pixels.max(axis=1, keepdims=True)), "Control illumination differs")
    seen = np.full(fill.shape, -1, dtype=np.int8)
    thickness = np.full_like(seen, -1)
    thickness[fill] = _bands(other, reference, floor, peak)
    seen[fill] = _bands(pixels, palette, floor, peak)
    return seen, thickness


def _classify(mode, data, interior, conflicts, coherent):
    result = shell.classify(data[:, 2:5], data[:, 5], mode)
    winner = shell.MODES.index(result["observed"])
    require(conflicts[winner] == coherent[winner] == 0, "Inconsistent projected field", "color_mismatch")
    witnesses = (interior >= 2).sum(axis=0)
    require(all(count >= 2 for k, count in enumerate(witnesses) if k != winner),
            "Other averaging modes lack independent multi-pixel witnesses")

    def counts(values):
        return dict(zip(shell.MODES, values.tolist(), strict=True))

    result.update(
        method="paired_thickness_exact_mesh",
        incompatible_pixels=counts(conflicts),
        incompatible_interior_pixels=counts(interior.sum(axis=0)),
        multi_pixel_elements=counts(witnesses),
        coherent_diagonal_conflicts=counts(coherent),
        samples_sha256=hashlib.sha256(data.astype("<i4").tobytes()).hexdigest(),
    )
    return result


def _compare(mode, ids, xy, fields, cells, depth, stored, rgb, seen, thickness):
    expected = np.floor(10 * (depth.max() - depth) / np.ptp(depth)).clip(0, 9).astype(int)
    signature = hashlib.sha256()
    conflicts = np.zeros(3, dtype=int)
    coherent = np.zeros(3, dtype=int)
    low, high = stored.min(), stored.max()
    samples, interior = [], []
    frame = rgb[100:650, 160:1400]
    for uid, face, field, (pixels, distance), band in zip(ids, xy, fields, cells, expected, strict=True):
        x, y = pixels.T
        require((thickness[y, x] == band).all(), "Control thickness does not match user ID")
        observed = seen[y, x]
        # Use both triangulations. One consistent diagonal must explain each
        # face. A rival pixel is contradictory only if neither diagonal works.
        one, two = (window._bands(pixels, face, field, low, high, 1.5, diagonal=d)
                    for d in ((0, 2), (1, 3)))

        def misses(bounds):
            return (observed[:, None] < bounds[0]) | (observed[:, None] > bounds[1])

        first, second = misses(one), misses(two)
        coherent += np.minimum(first.sum(axis=0), second.sum(axis=0))
        bad = first & second
        deep = distance >= 4
        conflicts += bad.sum(axis=0)
        interior.append(bad[deep].sum(axis=0))
        evidence = np.column_stack((np.full(len(pixels), uid), pixels, deep, thickness[y, x], observed, *one, *two))
        signature.update(evidence.astype("<i8").tobytes())
        lower, upper = window._bands(pixels[deep], face, field, low, high, 2.5)
        stable = (lower == upper).all(axis=1)
        sites = pixels[deep][stable]
        x, y = sites.T
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                require(np.array_equal(frame[y + dy, x + dx], frame[y, x]), "Mixed or obscured interior patch")
        samples.append(np.column_stack((sites + [160, 100], lower[stable], seen[y, x])))
    result = _classify(mode, np.concatenate(samples), np.stack(interior), conflicts, coherent)
    result["interval_sha256"] = signature.hexdigest()
    return result


def inspect_pair(png, image, version, mode, mesh, live, native, control_png, control_image, thickness):
    require(version == "4.14.0.1" and mode in ("nodal", "minmax"), "Unsupported dense shell profile")
    ids, quads, connectivity = mesh
    require(1 <= len(ids) <= 1000 and np.issubdtype(ids.dtype, np.integer)
            and (ids > 0).all() and quads.shape == (len(ids), 4, 3), "Invalid dense shell mesh")
    stored = shell.align(ids, live, native)
    fields = shell.vertex_values(connectivity, stored)
    depth = shell.align(ids, thickness, thickness)
    require((depth > 0).all(), "Nonpositive control thickness")
    rgb, palette = window._read(png, image)
    control, reference = window._read(control_png, control_image)
    xy, line, fill = window._project(control, quads)
    other = window._project(rgb, quads)
    require(all(np.array_equal(a, b) for a, b in zip((xy, line, fill), other, strict=True)),
            "Different control and target geometry")
    xy = register(xy, line)
    cells = _cells(xy, line, fill)
    seen, bands = _paired_colors(rgb, palette, control, reference, fill)
    result = _compare(mode, ids, xy, fields, cells, depth, stored, rgb, seen, bands)
    result.update(
        elements=len(ids), nodes=len(np.unique(connectivity)),
        colored_pixels=int(fill.sum()), mesh_pixels=int(line.sum()),
        min_face_pixels=min(len(points) for points, _ in cells),
        projection_sha256=hashlib.sha256(np.rint(xy * 256).astype("<i4").tobytes()).hexdigest(),
    )
    return result
