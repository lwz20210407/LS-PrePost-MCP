"""LASSO checks for A08 d3plot motion CSVs. No resampling, inferred units or deletion filtering."""

import csv
import hashlib
import math
from pathlib import Path

import numpy as np

from examples.workflows.engineering_request import require
from ls_prepost_mcp.domain.model.access import root_guard
from ls_prepost_mcp.domain.results import lasso_backend as lb
from ls_prepost_mcp.domain.results.family import plan_family, reading_family
from ls_prepost_mcp.domain.results.time_validation import validate_d3plot_times
from ls_prepost_mcp.result_validity import reject_adaptive_family

RANGE = ("start_state", "end_state")
INPUTS = {
    "node_motion": ("node_id",) + RANGE, "node_speed_peak": ("node_id",) + RANGE,
    "node_travel": ("node_id",) + RANGE, "gauge_strain": ("a_id", "b_id") + RANGE,
    "joint_angle_change": ("a_id", "b_id", "c_id") + RANGE,
}
VALUES = {
    "node_motion": ("dx", "dy", "dz", "magnitude"),
    "node_speed_peak": ("peak_state", "peak_time", "vx", "vy", "vz", "speed"),
    "node_travel": ("path_length", "step_end_state", "step_end_time", "max_step"),
    "gauge_strain": ("start_length", "end_length", "extension", "engineering_strain"),
    "joint_angle_change": ("start_deg", "end_deg", "change_deg"),
}


def family_hash(snapshot):
    files = {Path(f["path"]).name: f["sha256"] for f in snapshot.records}
    manifest = "".join(f"{name}\t{files[name]}\n" for name in sorted(files))
    return hashlib.sha256(manifest.encode()).hexdigest()


def angle(a, b, c):
    u, v = a-b, c-b
    require(math.hypot(*u) > 0 and math.hypot(*v) > 0, "Collapsed joint arm")
    return math.degrees(math.atan2(math.hypot(*np.cross(u, v)), float(u @ v)))


def measure(arrays, recipe, params):
    require(recipe in INPUTS and set(params) == set(INPUTS[recipe]), "Unexpected motion parameters")
    numbers = [params[k] for k in INPUTS[recipe]]
    ids, lo, hi = numbers[:-2], numbers[-2], numbers[-1]
    times = validate_d3plot_times(lb._times(arrays))
    require(all(type(i) is int and 1 <= i <= 2_000_000_000 for i in numbers)
            and len(ids) == len(set(ids)) and lo < hi <= len(times) <= 1_000_000,
            "Use distinct positive user IDs and an increasing 1-based state interval")
    nodes = arrays["node_ids"]
    indices = lb._index(nodes, ids, "node")
    key = "node_velocity" if recipe == "node_speed_peak" else "node_displacement"
    require(key in arrays, f"Missing stored {key}")
    field = np.asarray(arrays[key])
    require(len(nodes) <= 1_000_000 and field.shape == (len(times), len(nodes), 3),
            "Node/state axes do not match")
    # Despite its reader name, node_displacement stores current coordinates.
    block = field[lo-1:hi, indices].astype(float)
    require(np.isfinite(block).all(), "Invalid nodal values")
    start, end = block[0], block[-1]
    if recipe == "node_motion":
        values = (*((end-start)[0].tolist()), math.dist(start[0], end[0]))
    elif recipe == "gauge_strain":
        initial, final = math.dist(*start), math.dist(*end)
        require(initial > 0, "Initial gauge length is zero")
        values = (initial, final, final-initial, (final-initial)/initial)
    elif recipe == "joint_angle_change":
        initial, final = angle(*start), angle(*end)
        values = (initial, final, final-initial)
    elif recipe == "node_speed_peak":
        require(any(np.any(np.isfinite(row).all(axis=1) & (row != 0).any(axis=1))
                    for row in field[lo-1:hi]), "All-zero velocity field is ambiguous in LS-PrePost")
        speeds = [math.hypot(*v) for v in block[:, 0]]
        peak = speeds.index(max(speeds))
        values = (lo+peak, float(times[lo+peak-1]), *block[peak, 0].tolist(), speeds[peak])
    else:
        steps = [math.dist(a, b) for a, b in zip(block[:-1, 0], block[1:, 0], strict=True)]
        peak = steps.index(max(steps))
        values = (math.fsum(steps), lo+peak+1, float(times[lo+peak]), steps[peak])
    require(all(math.isfinite(v) for v in values), "Nonfinite motion result")
    return dict(zip(INPUTS[recipe] + ("start_time", "end_time") + VALUES[recipe],
                    (*numbers, float(times[lo-1]), float(times[hi-1]), *values), strict=True))


def reference(model: Path, recipe: str, params: dict):
    model = model.absolute()
    guard = root_guard((model.parent,))
    snapshot = plan_family(model, guard).capture()
    reject_adaptive_family(model)
    quantity = "node_velocity" if recipe == "node_speed_peak" else "node_displacement"
    with reading_family(model, snapshot=snapshot):
        arrays = lb._arrays(model, ["timesteps", quantity])
        expected = measure(arrays, recipe, params)
    return dict(family_sha256=family_hash(snapshot), family_files=len(snapshot.records),
                units="as_stored", expected=expected, source=quantity)


def validate(model: Path, recipe: str, params: dict, files: dict[str, Path]):
    ref = reference(model, recipe, params)
    expected = ref["expected"]
    name = recipe + ".csv"
    require(set(files) == {name}, "Unexpected motion files")
    with files[name].open(encoding="ascii", newline="") as stream:
        header, row = csv.reader(stream, strict=True)
    require(header == list(expected) and len(row) == len(header), "Unexpected motion columns")
    measured = {}
    for column, token in zip(header, row, strict=True):
        target = expected[column]
        if type(target) is int:
            require(token == str(target), f"Incorrect user ID or state {column}")
            measured[column] = target
        else:
            value = float(token)
            absolute = 3e-5 if column.endswith("_deg") else 0.0
            require(math.isfinite(value) and math.isclose(value, target, rel_tol=2e-6, abs_tol=absolute),
                    f"Incorrect {column}")
            measured[column] = value
    return {name: dict(row_count=1, **ref, measured=measured)}
