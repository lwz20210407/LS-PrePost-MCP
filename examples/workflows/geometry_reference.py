"""Independent A08 checks for ordered node geometry in stored keyword length units."""

import csv
import math
from pathlib import Path

import numpy as np

from examples.workflows.engineering_request import require
from ls_prepost_mcp.domain.model import KeywordDeck, geometry
from ls_prepost_mcp.domain.model.access import confined, root_guard

ABC = ("a_id", "b_id", "c_id")
INPUTS = {"node_angle": ABC, "triangle_normal": ABC,
          "point_plane_distance": ABC + ("point_id",), "tetra_signed_volume": ABC + ("d_id",)}
VALUES = {"node_angle": ("ba_length", "bc_length", "angle_deg"),
          "triangle_normal": ("nx", "ny", "nz", "area"),
          "point_plane_distance": ("signed_distance", "foot_x", "foot_y", "foot_z"),
          "tetra_signed_volume": ("signed_volume",)}
UNITS = {"node_angle": ("length", "length", "degrees"),
         "triangle_normal": ("dimensionless", "dimensionless", "dimensionless", "length^2"),
         "point_plane_distance": ("length",) * 4,
         "tetra_signed_volume": ("length^3",)}


def measure(recipe, points):
    """Evaluate in float64 after applying the known single-precision DataCenter coordinate format."""
    require(recipe in INPUTS, "Unknown ordered measurement")
    p = np.asarray(points, dtype=np.float32).astype(float)
    require(p.shape == (len(INPUTS[recipe]), 3) and np.isfinite(p).all(), "Invalid coordinates")
    a, b, c = p[:3]
    u, v = (a-b, c-b) if recipe == "node_angle" else (b-a, c-a)
    lu, lv = math.hypot(*u), math.hypot(*v)
    require(0 < lu < 1e30 and 0 < lv < 1e30, "Coincident or invalid points")
    normal = np.cross(u, v)
    magnitude = math.hypot(*normal)
    if recipe == "node_angle":
        return (lu, lv, math.degrees(math.atan2(magnitude, float(u @ v))))
    require(magnitude / (lu*lv) > 1e-6, "Degenerate plane")
    unit = normal / magnitude
    if recipe == "triangle_normal":
        return (*unit.tolist(), magnitude/2)
    w = p[3]-a
    if recipe == "point_plane_distance":
        signed = float(unit @ w)
        return (signed, *(p[3]-signed*unit).tolist())
    det = float(np.linalg.det(np.stack((u, v, w))))
    lw = math.hypot(*w)
    require(0 < lw < 1e30 and abs(det)/(lu*lv*lw) > 1e-6, "Degenerate tetrahedron")
    return (det/6,)


def reference(model: Path, recipe: str, params: dict):
    require(recipe in INPUTS and set(params) == set(INPUTS[recipe]), "Unexpected measurement parameters")
    keys = [params[k] for k in INPUTS[recipe]]
    require(all(type(k) is int and 1 <= k <= 2_000_000_000 for k in keys)
            and len(keys) == len(set(keys)), "Expected distinct positive node user IDs")
    with confined(root_guard((model.parent,))):
        deck = KeywordDeck.load(model, max_references=0)
        blocks = deck.blocks("*NODE*")
        require(not deck.includes and not deck.warnings and len(deck.files) == 1
                and all(b.name == "*NODE" for b in blocks) and not deck.blocks("*PART_MOVE"),
                "Expected a flat keyword with ordinary untransformed nodes")
        count = sum(bool(line.strip()) for block in blocks for _, line in block.data())
        require(len(keys) <= count <= 1_000_000, "Invalid node count")
        ids, coords = geometry.nodes(deck)
    require(not deck.warnings and count == len(ids) == len(np.unique(ids))
            and np.all(ids > 0) and np.isfinite(coords).all() and set(keys) <= set(ids.tolist()),
            "Missing, duplicate or invalid nodes")
    points = [coords[ids == uid][0].tolist() for uid in keys]
    numbers = measure(recipe, points)
    require(all(math.isfinite(v) and abs(v) < 1e30 for v in numbers), "Invalid geometry measurement")
    return dict(ids=keys, points=points, expected=dict(zip(VALUES[recipe], numbers, strict=True)),
                units=dict(zip(VALUES[recipe], UNITS[recipe], strict=True)), model_sha256=deck.main.original_sha256)


def validate(model: Path, recipe: str, params: dict, files: dict[str, Path]):
    ref = reference(model, recipe, params)
    file = recipe + ".csv"
    require(set(files) == {file}, "Unexpected geometry files")
    with files[file].open(encoding="ascii", newline="") as stream:
        header, row = csv.reader(stream, strict=True)
    columns = INPUTS[recipe] + VALUES[recipe]
    n = len(INPUTS[recipe])
    require(header == list(columns) and len(row) == len(columns)
            and row[:n] == list(map(str, ref["ids"])), "CSV columns or ordered IDs differ")
    actual = dict(zip(VALUES[recipe], map(float, row[n:]), strict=True))
    atol = dict(angle_deg=3e-5, nx=1e-6, ny=1e-6, nz=1e-6)
    if recipe == "point_plane_distance":
        # Error in the projection scales with point-to-anchor separation, not with the model origin.
        tol = 1e-6 * math.dist(ref["points"][0], ref["points"][3])
        atol.update(dict.fromkeys(VALUES[recipe], tol))
    for name, value in actual.items():
        target = ref["expected"][name]
        require(math.isfinite(value) and math.isclose(value, target, rel_tol=2e-6, abs_tol=atol.get(name, 0.0)),
                f"Incorrect ordered geometry value {name}")
    return {file: dict(row_count=1, **ref, measured=actual)}
