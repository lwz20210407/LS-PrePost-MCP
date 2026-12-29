"""Register a dense shell mesh from black strokes, without inspecting any fill colors.

Only a uniform scale and translation may change. The search proposes poses,
never verdicts. A pose must reproduce the complete one-pixel mesh bitmap.
"""

from itertools import product

import numpy as np

from .fringe_shell import PROJECTION, require

_GRID = 256  # subpixel units per pixel
_OCTANTS = np.array(list(product((-1, 1), repeat=3)))


def needs_dense(quads):
    """Select a proof before image inspection, based on the best possible fit."""
    uv = quads @ PROJECTION
    span = np.ptp(uv, axis=(0, 1))
    edges = np.roll(uv, -1, axis=1) - uv
    lengths = np.linalg.norm(edges, axis=2)
    require(np.isfinite(uv).all() and (span > 0).all() and (lengths > 0).all(), "Degenerate shell")
    normals = edges[:, :, ::-1] * [-1.0, 1.0] / lengths[..., None]
    depths = np.abs(((uv.mean(axis=1, keepdims=True) - uv) * normals).sum(axis=2))
    # The conventional 7x7 proof needs a six-pixel margin on every face.
    return bool(depths.min() * min(1236 / span[0], 546 / span[1]) <= 6)


def raster(vertices, shape):
    """Exact diamond intersection for each line segment on the subpixel grid."""
    first = vertices.reshape(-1, 2)
    last = np.roll(vertices, -1, axis=1).reshape(-1, 2)
    side = last - first
    major = np.argmax(abs(side), axis=1)
    ix = np.arange(len(side))
    run = side[ix, major]
    require((run != 0).all(), "Degenerate subpixel edge")
    # At most one pixel center on each major-axis scanline can be covered.
    counts = (abs(run) + _GRID - 1) // _GRID + 2
    require(counts.sum() <= 1_000_000, "Excessive projected line length")
    row = np.repeat(ix, counts)
    offset = np.arange(len(row)) - (np.cumsum(counts) - counts)[row]
    origin = first[ix, major]
    main = (np.minimum(origin, last[ix, major]) // _GRID)[row] + offset
    t = (main * _GRID - origin[row]) / run[row]
    level = first[ix, 1 - major][row] + t * side[ix, 1 - major][row]
    other = np.rint(level / _GRID).astype(int)
    x, y = np.where(major[row], other, main), np.where(major[row], main, other)
    # A 45-degree transform maps the half-pixel diamond to a square.
    rotation = np.array([[1, 1], [1, -1]])
    start = (first[row] - np.column_stack((x, y)) * _GRID) @ rotation
    move = side[row] @ rotation
    stationary = move == 0
    divisor = np.where(stationary, 1, move)
    a, b = (-_GRID / 2 - start) / divisor, (_GRID / 2 - start) / divisor
    lo = np.maximum(np.where(stationary, 0, np.minimum(a, b)).max(axis=1), 0)
    hi = np.minimum(np.where(stationary, 1, np.maximum(a, b)).min(axis=1), 1)
    hit = (hi > lo) & (~stationary | (abs(start) <= _GRID / 2)).all(axis=1)
    mask = np.zeros(shape, dtype=bool)
    mask[y[hit], x[hit]] = True
    return mask


def _equations(xy, line, center, radius):
    sides = np.roll(xy, -1, axis=1) - xy
    require(np.prod(np.ptp(xy, axis=1) + 6, axis=1).sum() <= 8_000_000, "Excessive projected footprint")
    rows = []
    total = 0
    for i, (face, edges) in enumerate(zip(xy, sides, strict=True)):
        for j, (start, side) in enumerate(zip(face, edges, strict=True)):
            length = np.linalg.norm(side)
            if length <= 6:
                continue
            low = np.minimum(start, start + side)
            high = np.maximum(start, start + side)
            left, top = np.maximum(np.floor(low).astype(int) - 2, 0)
            right, bottom = np.ceil(high).astype(int) + 3
            y, x = np.where(line[top:bottom, left:right])
            points = np.column_stack((x + left, y + top))
            tangent = side / length
            normal = tangent[::-1] * [-1.0, 1.0]
            along, distance = (points - start) @ tangent, (points - start) @ normal
            keep = (along >= 3) & (along <= length - 3) & (abs(distance) <= 1.5)
            count = int(keep.sum())
            if count:
                total += count
                require(total <= 150_000, "Excessive projected stroke observations")
                row = [(start - center) @ normal / radius, *normal, i, j]
                rows.append(np.column_stack((np.broadcast_to(row, (count, 5)), points[keep], distance[keep])))
    require(total >= 3, "Insufficient mesh strokes")
    return np.vstack(rows)


def _poses(rows):
    # A continuous edge can differ from its snapped endpoints by at most
    # half a subpixel on each axis. This only prunes the parameter search.
    matrix, rhs = rows[:, :3], rows[:, -1]
    require(np.linalg.matrix_rank(matrix) == 3, "Ambiguous projected registration")
    normals = abs(matrix[:, 1:])
    bound = normals.max(axis=1) / 2 + normals.sum(axis=1) / (2 * _GRID)
    norm = abs(matrix).sum(axis=1)
    boxes = [(np.zeros(3), np.arange(len(matrix)))]
    budget = 4_000_000
    for depth in range(1, 14):
        h = 0.5 ** depth
        children = []
        for point, idx in boxes:
            budget -= len(idx)
            require(budget >= 0, "Excessive projection search")
            trial = point + h * _OCTANTS
            gap = abs(trial @ matrix[idx].T - rhs[idx]) - bound[idx]
            reach = h * norm[idx] + 1e-12
            for k in np.flatnonzero((gap <= reach).all(axis=1)):
                children.append((trial[k], idx[gap[k] >= -reach]))
            require(len(children) <= 9000, "Underdetermined projected mesh strokes")
        require(children, "Inconsistent projected mesh strokes")
        boxes = children
        if depth >= 9:
            region = np.stack([point for point, idx in boxes])
            pivot = region.mean(axis=0)
            extent = abs(region - pivot).max() + h
            near = bound - normals.sum(axis=1) / _GRID - extent * norm - 1e-4
            picks = rows[abs(matrix @ pivot - rhs) > near]
            require(len(region) * len(picks) <= 6_000_000, "Excessive projection probes")
            yield region, picks


def _shortlist(xy, center, radius, region, picks):
    face, edge = picks[:, 3:5].astype(int).T
    points = picks[:, 5:7].astype(int) * _GRID
    start = xy[face, edge]
    end = xy[face, (edge + 1) % 4]
    for scale, dx, dy in region:
        fraction = scale / radius
        shift = [dx, dy]
        a = np.rint((start + (start - center) * fraction + shift) * _GRID)
        b = np.rint((end + (end - center) * fraction + shift) * _GRID)
        distance = abs(((points - a) * (b - a)[:, ::-1] * [1, -1]).sum(axis=1))
        if (2 * distance <= _GRID * abs(b - a).max(axis=1)).all():
            yield fraction, shift


def register(xy, line):
    center = (xy.min(axis=(0, 1)) + xy.max(axis=(0, 1))) / 2
    radius = abs(xy - center).max()
    require(np.isfinite(radius) and radius > 0, "Invalid projection bounds")
    rows = _equations(xy, line, center, radius)
    attempts = 0
    for region, picks in _poses(rows):
        for scale, shift in _shortlist(xy, center, radius, region, picks):
            attempts += 1
            require(attempts <= 64, "Ambiguous subpixel registration")
            snapped = np.rint((xy + (xy - center) * scale + shift) * _GRID).astype(np.int64)
            adjusted = snapped / _GRID
            if scale <= -1 or abs(adjusted - xy).max() > 1:
                continue
            if (adjusted < 1).any() or (adjusted > np.array(line.shape[::-1]) - 2).any():
                continue
            if np.array_equal(raster(snapped, line.shape), line):
                return adjusted
    require(False, "Exact mesh stroke mask not reproduced")
