"""Verify visible four-node shell sheets in the 4.14 native desktop capture.

The caller has already checked the image header, title, scale and palette.
Use all projected interiors, independent of the observed colors, to distinguish
averaging modes even on the smaller raster.
"""

import hashlib
from itertools import combinations

import numpy as np
from PIL import Image

from . import fringe_shell as shell
from .fringe_shell import require


def _read(png, image):
    with Image.open(png, formats=("PNG",)) as raw:
        require(
            raw.size == (1657, 767) and raw.mode in ("RGB", "RGBA") and not raw.is_animated,
            "Unexpected desktop PNG",
        )
        pixels = np.asarray(raw)
    require(pixels.shape[2] == 3 or (pixels[:, :, 3] == 255).all(), "Transparent desktop PNG")
    rgb = pixels[:, :, :3]
    palette = np.asarray(image["palette"], dtype=float)
    require(
        np.array_equal(palette, rgb[[65, 94, 122, 150, 179, 207, 236, 264, 292, 321], 1600]),
        "Legend changed after readback",
    )
    return rgb, palette


def _project(rgb, quads):
    # Reserve the margins for labels, legend and axes. Reject any clipped model.
    outside = (rgb != 255).any(axis=2)
    outside[100:650, 160:1400] = False
    outside[:100, :600] = outside[:400, 1400:] = outside[650:, :160] = False
    require(not outside.any(), "Unexpected marks outside the model frame")
    frame = rgb[100:650, 160:1400]
    fill = (frame.max(axis=2) >= 64) & (frame.min(axis=2) <= 12)
    line = (frame == 0).all(axis=2)
    require((fill | line | (frame == 255).all(axis=2)).all(), "Unexpected desktop background")
    y, x = np.where(fill | line)
    require(
        x.size
        and x.min() > 1
        and y.min() > 1
        and x.max() < frame.shape[1] - 2
        and y.max() < frame.shape[0] - 2,
        "Missing or clipped shell silhouette",
    )
    box = np.array([[x.min(), y.min()], [x.max(), y.max()]])
    uv = quads @ shell.PROJECTION
    bounds = np.stack((uv.min(axis=(0, 1)), uv.max(axis=(0, 1))))
    span = np.ptp(bounds, axis=0)
    require(np.isfinite(uv).all() and (span > 0).all(), "Degenerate shell projection")
    # Each pair of rasterized endpoints may account for one pixel of rounding.
    pixels = np.ptp(box, axis=0)
    scale = (pixels / span).mean()
    require(np.max(np.abs(pixels - scale * span)) <= 1, "Incorrect projected aspect")
    xy = (uv - bounds.mean(axis=0)) * scale + box.mean(axis=0)
    return xy, line, fill


def _register_edges(xy, line):
    """Refine only the isotropic scale and translation from black mesh strokes.

    The two outermost raster pixels need not be the projected vertices. Use
    signed distances to straight edge interiors, excluding junctions. No
    quantity, requested averaging mode or observed fill color enters the fit.
    """
    center = (xy.min(axis=(0, 1)) + xy.max(axis=(0, 1))) / 2
    edges = np.roll(xy, -1, axis=1) - xy
    lengths = np.linalg.norm(edges, axis=2)
    require((lengths > 0).all(), "Degenerate projected edge")
    require(np.prod(np.ptp(xy, axis=1) + 6, axis=1).sum() <= 8_000_000, "Excessive projected footprint")
    equations, offsets = [], []
    for face, sides, widths in zip(xy, edges, lengths, strict=True):
        for start, side, length in zip(face, sides, widths, strict=True):
            if length <= 6:
                continue
            end = start + side
            left, top = np.maximum(np.floor(np.minimum(start, end)).astype(int) - 2, 0)
            right, bottom = np.ceil(np.maximum(start, end)).astype(int) + 3
            y, x = np.where(line[top:bottom, left:right])
            relative = np.column_stack((x + left, y + top)) - start
            tangent = side / length
            normal = np.array([-tangent[1], tangent[0]])
            along, distance = relative @ tangent, relative @ normal
            # One pixel of bounding-box quantization plus half a pixel of ink.
            part = (along >= 3) & (along <= length - 3) & (np.abs(distance) <= 1.5)
            if part.any():
                equation = [(start - center) @ normal, *normal]
                equations.append(np.broadcast_to(equation, (int(part.sum()), 3)))
                offsets.append(distance[part])
    if not offsets:
        return xy
    residual = np.concatenate(offsets)
    if np.max(np.abs(residual)) <= 0.5:
        return xy
    matrix = np.vstack(equations)
    delta, _, rank, _ = np.linalg.lstsq(matrix, residual, rcond=None)
    require(rank == 3 and np.isfinite(delta).all(), "Ambiguous projected registration")
    require(np.max(np.abs(matrix @ delta - residual)) <= 0.5, "Inconsistent projected mesh strokes")
    shift = (xy - center) * delta[0] + delta[1:]
    require(1 + delta[0] > 0 and np.max(np.abs(shift)) <= 1, "Excessive projected registration")
    # The complete silhouette, divider, coverage and color checks still follow.
    adjusted = xy + shift
    require((adjusted >= 1).all() and (adjusted <= np.array(line.shape[::-1]) - 2).all(),
            "Clipped registration")
    return adjusted


def _interiors(xy, line, fill):
    edge = np.roll(xy, -1, axis=1) - xy
    normal = edge[:, :, ::-1] * [-1.0, 1.0]
    turn = (normal * np.roll(edge, -1, axis=1)).sum(axis=2)
    require((turn > 0).all() or (turn < 0).all(), "Folded or degenerate projected mesh")
    normal *= np.sign(turn[0, 0]) / np.linalg.norm(normal, axis=2, keepdims=True)
    low, high = xy.min(axis=1), xy.max(axis=1)
    require(np.prod(high - low + 4, axis=1).sum() <= 8_000_000, "Excessive projected footprint")
    owner = np.full(fill.shape, -1, dtype=np.int16)
    occupied = np.zeros_like(line)
    cells = []
    for i, (face, n) in enumerate(zip(xy, normal, strict=True)):
        nearby = ((low[:i] < high[i]) & (low[i] < high[:i])).all(axis=1)
        for j in np.flatnonzero(nearby):
            axes = np.vstack((n, normal[j])).T
            a, b = face @ axes, xy[j] @ axes
            overlap = np.minimum(a.max(axis=0), b.max(axis=0)) - np.maximum(a.min(axis=0), b.min(axis=0))
            require(overlap.min() < 1e-6, "Occluding shell projections")
        center = face.mean(axis=0)
        # A 7x7 center patch, including rounding to the nearest pixel and an edge margin.
        require(((center - face) * n).sum(axis=1).min() > 6, "Insufficient visible shell interior")
        left, top = np.floor(low[i]).astype(int)
        right, bottom = np.ceil(high[i]).astype(int)
        yy, xx = np.mgrid[top : bottom + 1, left : right + 1]
        points = np.column_stack((xx.ravel(), yy.ravel()))
        x, y = points.T
        depth = ((points[:, None] - face) * n).sum(axis=2).min(axis=1)
        # Black one-pixel lines must lie on projected edges, never inside a face.
        occupied[y, x] |= np.abs(depth) <= 0.5
        require(fill[y[depth > 0.5], x[depth > 0.5]].all(), "Hole in projected face")
        inside = fill[y, x] & (depth > 0)
        require((owner[y[inside], x[inside]] == -1).all(), "Multiple owners for a projected pixel")
        owner[y[inside], x[inside]] = i
        require(
            inside.any() and np.abs(points[inside].mean(axis=0) - center).max() <= 0.5,
            "Shifted shell patch",
        )
        # Check the complete edge at intervals no larger than one pixel.
        for p, e in zip(face, edge[i], strict=True):
            sites = p + np.linspace(0, 1, int(np.ceil(np.linalg.norm(e))) + 1)[:, None] * e
            x, y = np.rint(sites).astype(int).T
            d = np.arange(-1, 2)
            require(
                line[y[:, None, None] + d[:, None], x[:, None, None] + d].any(axis=(1, 2)).all(),
                "Projected mesh line missing",
            )
        cells.append((points[inside] + [160, 100], depth[inside]))
    require(np.array_equal(owner >= 0, fill) and not (line & ~occupied).any(), "Unregistered shell pixels")
    for a, b in ((owner[1:], owner[:-1]), (owner[:, 1:], owner[:, :-1])):
        require(not ((a >= 0) & (b >= 0) & (a != b)).any(), "Missing divider between projected faces")
    return cells


def _bands(points, face, field, low, high, pad, *, diagonal=None):
    """Bound all three affine fields over a square under either triangulation."""
    lower = np.full((len(points), 3), np.inf)
    upper = -lower
    samples = np.column_stack((points, np.ones(len(points))))
    for tri in combinations(range(4), 3):
        if diagonal is not None and not set(diagonal).issubset(tri):
            continue
        indexes = list(tri)
        inv = np.linalg.inv(np.column_stack((face[indexes], np.ones(3))))
        # A linear function's excursion on the square is pad times the L1 norm
        # of its gradient. Include every triangle that may intersect it.
        possible = (samples @ inv + pad * np.abs(inv[:2]).sum(axis=0) >= -1e-7).all(axis=1)
        plane = inv @ field[indexes]
        delta = pad * np.abs(plane[:2]).sum(axis=0)
        value = samples[possible] @ plane
        lower[possible] = np.minimum(lower[possible], value - delta)
        upper[possible] = np.maximum(upper[possible], value + delta)
    bounds = np.stack((upper, lower))
    require(np.isfinite(bounds).all(), "Unbounded interior samples")
    return np.floor(10 * (high - bounds) / (high - low)).clip(0, 9).astype(int)


def _interval_proof(expected, observed, mode, conflicts, interior, coherent, digest):
    """No single stable patch separates all three modes. Require independent spatial witnesses."""
    require(len(observed) > 0 and len(np.unique(observed)) > 1, "Insufficient distinct color evidence")
    winners = np.flatnonzero(conflicts == 0)
    require(len(winners) == 1, "No unique conflict-free averaging mode")
    winner = int(winners[0])
    mismatch = (expected != observed[:, None]).sum(axis=0)
    require(
        mismatch[winner] == 0 and coherent[winner] == 0,
        "No consistent triangulation or stable interior patches",
    )
    # Each row belongs to a different user element. Only contradictory pixels
    # at least four pixels from a mesh edge count toward independent witnesses.
    witnesses = (interior >= 2).sum(axis=0)
    require(
        all(count >= 2 for i, count in enumerate(witnesses) if i != winner),
        "Other averaging modes lack independent multi-pixel witnesses",
    )

    def counts(values):
        return dict(zip(shell.MODES, values.tolist(), strict=True))

    chosen = shell.MODES[winner]
    return dict(
        status="succeeded" if chosen == mode else "rejected",
        requested=mode,
        observed=chosen,
        patches=len(observed),
        distinct=0,
        mismatches=counts(mismatch),
        method="unique_projected_interval",
        incompatible_interior_pixels=counts(interior.sum(axis=0)),
        multi_pixel_elements=counts(witnesses),
        coherent_diagonal_conflicts=counts(coherent),
        interval_sha256=digest,
    )


def inspect_display(png, image, version, mode, mesh, live, native):
    """Compare independently predicted shell bands with the verified native palette."""
    require(version == "4.14.0.1" and mode in shell.MODES, "Unsupported desktop shell profile")
    ids, quads, connectivity = mesh
    require(
        1 <= len(ids) <= 1000
        and np.issubdtype(ids.dtype, np.integer)
        and (ids > 0).all()
        and quads.shape == (len(ids), 4, 3),
        "Expected four-node shells with positive user IDs",
    )
    stored = shell.align(ids, live, native)
    fields = shell.vertex_values(connectivity, stored)
    rgb, palette = _read(png, image)
    xy, line, fill = _project(rgb, quads)
    xy = _register_edges(xy, line)
    cells = _interiors(xy, line, fill)
    xy += [160, 100]
    low, high = stored.min(), stored.max()
    samples = []
    incompatible = np.zeros(3, dtype=int)
    interior = []
    coherent = np.zeros(3, dtype=int)
    signature = hashlib.sha256()
    for uid, face, field, (pixels, depth) in zip(ids, xy, fields, cells, strict=True):
        # Classify every fill pixel. No missing, foreign or ambiguous colors.
        colors = rgb[pixels[:, 1], pixels[:, 0]].astype(float)
        norm = colors * 255 / colors.max(axis=1, keepdims=True)
        error = np.abs(norm[:, None] - palette).max(axis=2)
        require(
            error.min(axis=1).max() <= 3 and np.sort(error, axis=1)[:, 1].min() > 20,
            "Unrecognized or ambiguous shell color",
        )
        seen = error.argmin(axis=1)
        if mode == "none":
            level = int(np.clip(np.floor(10 * (high - field[0, 0]) / (high - low)), 0, 9))
            require((seen == level).all(), "Wrong element color", "color_mismatch")
            samples.append(np.column_stack((pixels, seen)))
            continue
        # As in the larger capture, require 4 pixels to the edge, a uniform
        # 3x3 patch and another 1.5 pixels for registration uncertainty.
        # Test both diagonals. A single diagonal must explain every colored
        # pixel of a face. For excluding rivals, use the wider union envelope.
        one, two = (_bands(pixels, face, field, low, high, 1.5, diagonal=d) for d in ((0, 2), (1, 3)))

        def misses(bounds):
            return ((seen[:, None] < bounds[0]) | (seen[:, None] > bounds[1])).sum(axis=0)

        coherent += np.minimum(misses(one), misses(two))
        lower, upper = np.minimum(one[0], two[0]), np.maximum(one[1], two[1])
        bad = (seen[:, None] < lower) | (seen[:, None] > upper)
        incompatible += bad.sum(axis=0)
        deep = depth >= 4
        interior.append(bad[deep].sum(axis=0))
        evidence = np.column_stack((np.full(len(pixels), uid), pixels, deep, seen, *one, *two))
        signature.update(evidence.astype("<i8").tobytes())
        sites = pixels[deep]
        first, last = _bands(sites, face, field, low, high, 2.5)
        keep = (first == last).all(axis=1)
        samples.append(np.column_stack((sites[keep], first[keep])))
    data = np.concatenate(samples)
    if mode == "none":
        result = dict(status="succeeded", requested=mode, observed=mode, checked_pixels=len(data))
    else:
        require(len(data) > 0, "No unambiguous interior patches")
        observed = shell.measure(rgb, data[:, :2], palette)
        expected = data[:, 2:]
        if any(len(set(row)) == 3 for row in expected):
            # A failed three-way comparison is terminal, never a fallback trigger.
            result = shell.classify(expected, observed, mode)
        else:
            result = _interval_proof(
                expected, observed, mode, incompatible, np.stack(interior), coherent, signature.hexdigest()
            )
        require(
            incompatible[shell.MODES.index(result["observed"])] == 0,
            "Fill color outside the projected field interval",
            "color_mismatch",
        )
        result["incompatible_pixels"] = dict(zip(shell.MODES, incompatible.tolist(), strict=True))
        data = np.column_stack((data, observed))
    result.update(
        elements=len(ids),
        nodes=len(np.unique(connectivity)),
        colored_pixels=int(fill.sum()),
        samples_sha256=hashlib.sha256(data.astype("<i4").tobytes()).hexdigest(),
    )
    return result
