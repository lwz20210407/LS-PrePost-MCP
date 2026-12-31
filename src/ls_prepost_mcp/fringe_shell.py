"""Verify visible four-node shell sheets against independently projected color samples."""
import hashlib
import itertools
import math
from collections import Counter, defaultdict

import numpy as np
from PIL import Image

from .fringe_presentation import averaged_shell_zoom, result_name
from .fringe_validation import make_program
from .native import commands as nc
from .native.fringe_layouts import fringe_layout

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


def averaging_program(s, time, bounds, quantity, layer, point, mode, *, avg_opt=0, part_id=None, zoom=None):
    require(type(avg_opt) is int and avg_opt in (0, 1), "Unknown SCL averaging option")
    require(mode in (*MODES, "default"), "Unknown averaging mode")
    zoom = averaged_shell_zoom(part_id, zoom)
    scl, commands = make_program(s, time, part_id, *bounds, "isometric", family="shell",
                                 quantity=quantity, stored_point=point, layer=layer, zoom=zoom)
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
    else:
        lines[index] = nc.averaging(mode)
    return scl, "\n".join(lines)


def geometry(a, state, *, selected_ids=None):
    ids = a["element_shell_ids"]
    nodes, conn = a["node_ids"], a["element_shell_node_indexes"]
    require(nodes.ndim == 1 and len(nodes) == len(np.unique(nodes)) and conn.shape == (len(ids), 4)
            and np.issubdtype(conn.dtype, np.integer) and conn.min() >= 0 and conn.max() < len(nodes),
            "Missing or ambiguous shell connectivity")
    if selected_ids is not None:
        # Keep the model's ordering, even when the reader CSV uses a different row order.
        keep = np.isin(ids, list(selected_ids))
        ids, conn = ids[keep], conn[keep]
        require(len(ids) > 0 and len(ids) == len(selected_ids) and set(ids) == set(selected_ids),
                "Invalid shell selection for projected averaging")
    coord = a["node_displacement"][state-1]
    require(coord.shape == (len(nodes), 3), "Invalid deformed coordinates")
    quads, connectivity = coord[conn].astype(float), nodes[conn]
    return ids, quads, connectivity


def inspect_display(png, image, version, mode, mesh, live, native):
    ids, quads, connectivity = mesh
    stored = align(ids, live, native)
    with Image.open(png) as raw:
        rgb = np.asarray(raw)[:, :, :3]
    xy, count, _, _ = register(rgb, quads)
    mesh_centers(rgb, xy, count, boundary_only=fringe_layout(version).boundary_only)
    values = vertex_values(connectivity, stored)
    pixels, expected = candidate_pixels(xy, values)
    palette = rgb[169:889:72, 3193] if image["time_digits"] == 6 else rgb[145:745:60, 3193]
    observed = measure(rgb, pixels, palette)
    result = classify(expected, observed, mode)
    details = np.column_stack((pixels, expected, observed)).astype("<i4")
    result.update(elements=len(ids), nodes=len(np.unique(connectivity)),
                  samples_sha256=hashlib.sha256(details).hexdigest())
    return result
