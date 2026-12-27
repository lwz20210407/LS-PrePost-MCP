"""Literal LS-DYNA ASCII nodal force groups and rigid body motion in the R6.1 layout.

NODFOR can print the same node in several sets. Preserve (node, set) as the
curve key. Printed group totals are separate data, never sums of rounded rows.
RBDOUT global and local directions are distinct and are never transformed.
"""
from __future__ import annotations

import math
import re
from pathlib import Path

from .ascii_records import ByteBudgetExceeded, RecordTooLong, bounded_lines
from .lasso_backend import ResultsError

MAX_BYTES = 64 * 1024 * 1024
MAX_ROWS = 1_000_000
MAX_KEYS = 10_000
NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eEdD][+-]?[0-9]+)?")
NODE = ("x_force", "y_force", "z_force", "energy")
TOTAL = ("x_total", "y_total", "z_total", "energy_total")
NODE_FIELDS = ("xforce=", "yforce=", "zforce=", "energy=")
TOTAL_FIELDS = ("xtotal=", "ytotal=", "ztotal=", "etotal=")
LEGEND = re.compile(r"([0-9]+) Group from set ([0-9]+) \(number ([0-9]+) in input order\)")
FORCE_CLOCK = "n o d a l f o r c e g r o u p o u t p u t t="
BODY_CLOCK = re.compile(r"r i g i d b o d y m o t i o n a t cycle= ([0-9]+) time= (\S+)")
FIELDS = ("displacements:", "velocities:", "accelerations:")
MOTION = {f"{axis}_coordinate": ("global", "coordinates:", i) for i, axis in enumerate("xyz")}
for frame, axes in (("global", "xyz"), ("local", "abc")):
    for label, quantity in zip(FIELDS, ("displacement", "velocity", "acceleration"), strict=True):
        for index, axis in enumerate(axes):
            MOTION[f"{axis}_{quantity}"] = (frame, label, index)
            MOTION[f"{axis}_rotation_{quantity}"] = (frame, label, index + 3)


def validate_size(path):
    if Path(path).stat().st_size > MAX_BYTES:
        raise ResultsError("ASCII force or motion input exceeds 64 MiB")


def _number(token):
    if len(token) > 64 or not NUMBER.fullmatch(token):
        raise ResultsError("Invalid numeric field in ASCII force or motion record")
    value = float(token.replace("D", "E").replace("d", "e"))
    if not math.isfinite(value) or (value == 0 and re.search("[1-9]", re.split("[eEdD]", token)[0])):
        raise ResultsError("Nonfinite or underflowed force or motion value")
    return value


def _id(token):
    if not re.fullmatch("[0-9]{1,10}", token) or int(token) == 0:
        raise ResultsError("Expected a positive printed identifier")
    return int(token)


def _records(lines):
    # The model title is opaque and can contain legacy single-byte text.
    title = next(lines, None)
    if title is None or "\x00" in title:
        raise ResultsError("Missing or invalid LS-DYNA title")
    for line in lines:
        if not line.isascii() or "\x00" in line:
            raise ResultsError("Non-ASCII or NUL in force or motion data")
        if line.strip():
            yield " ".join(line.split())


def _take(lines, expected=None):
    line = next(lines, None)
    if line is None or (expected is not None and line != expected):
        raise ResultsError(f"Truncated or unexpected record, expected {expected or 'another data row'}")
    return line


def _append(times, values, keys, time, current):
    if not current or (times and time <= times[-1]):
        raise ResultsError("Empty state or non-increasing ASCII time")
    if len(current) > MAX_KEYS or (len(times) + 1) * len(current) > MAX_ROWS:
        raise ResultsError("ASCII force or motion table exceeds the key or row limit")
    if not keys:
        keys.extend(current)
    if len(keys) != len(current) or any(k not in current for k in keys):
        raise ResultsError("Changed entity membership across states")
    times.append(time)
    values.append([current[k] for k in keys])


def _forces(lines, component):
    total = component in TOTAL
    if component not in NODE + TOTAL:
        raise ResultsError(f"NODFOR component must be one of {NODE + TOTAL}")
    index = (TOTAL if total else NODE).index(component)
    _take(lines, "{BEGIN LEGEND}")
    _take(lines, "Entity # Title")
    groups = {}
    sets = set()
    while (line := _take(lines)) != "{END LEGEND}":
        match = LEGEND.fullmatch(line)
        if not match:
            raise ResultsError("Invalid NODFOR set legend")
        entity, set_id, group = map(_id, match.groups())
        if entity != set_id or group in groups or set_id in sets or len(groups) >= MAX_KEYS:
            raise ResultsError("Duplicate, inconsistent or excessive NODFOR groups")
        groups[group] = set_id
        sets.add(set_id)
    if not groups or set(groups) != set(range(1, len(groups) + 1)):
        raise ResultsError("Missing NODFOR group in legend")
    keys, times, values = [], [], []
    reference = None
    rows = 0
    for line in lines:
        prefix, _, token = line.rpartition(" ")
        if prefix != FORCE_CLOCK:
            raise ResultsError("Expected a NODFOR clock")
        time = _number(token)
        members, totals = {}, {}
        for _ in groups:
            prefix, _, raw = _take(lines).rpartition(" ")
            if prefix != "nodal group output number" or (ordinal := _id(raw)) not in groups:
                raise ResultsError("Unknown NODFOR group")
            set_id = groups[ordinal]
            if set_id in totals:
                raise ResultsError("Duplicate NODFOR group within a state")
            count = 0
            while (line := _take(lines)).startswith("nd# "):
                fields = line.split()
                if (len(fields) != 13 or tuple(fields[2:10:2]) != NODE_FIELDS or fields[10:12] != ["setid", "="]
                        or _id(fields[12]) != set_id):
                    raise ResultsError("Invalid NODFOR force row or inconsistent setid")
                key = (_id(fields[1]), set_id)
                rows += 1
                count += 1
                if key in members or len(members) >= MAX_KEYS or rows > MAX_ROWS:
                    raise ResultsError("Duplicate (node, set) key or NODFOR row limit exceeded")
                members[key] = [_number(v) for v in fields[3:10:2]][index]
            fields = line.split()
            if not count or len(fields) != 8 or tuple(fields[::2]) != TOTAL_FIELDS:
                raise ResultsError("Missing NODFOR node or group totals")
            totals[set_id] = [_number(v) for v in fields[1::2]][index]
        if reference is None:
            reference = set(members)
        if reference != members.keys():
            raise ResultsError("Changed NODFOR (node, set) membership")
        _append(times, values, keys, time, totals if total else members)
    if not times:
        raise ResultsError("No NODFOR states")
    meta = dict(scope="nodal_force_set_total" if total else "nodal_force_group_member",
                frame="as printed, basis unknown", node_rows=rows, groups_per_state=len(groups),
                sets_in_input_order=[groups[i] for i in sorted(groups)],
                id_source="printed setid" if total else "printed nd# and setid")
    if not total:
        meta["set_ids"] = [k[1] for k in keys]
    ids = keys if total else [k[0] for k in keys]
    source = dict(time=["t="], id=["setid ="] if total else ["nd#", "setid ="],
                  value=[(TOTAL_FIELDS if total else NODE_FIELDS)[index]])
    return times, ids, values, meta, source


def _vector(lines, label, count):
    fields = _take(lines).split()
    if len(fields) != count + 1 or fields[0] != label:
        raise ResultsError(f"Expected RBDOUT {label} with {count} components")
    return [_number(v) for v in fields[1:]]


def _body(lines):
    _take(lines, "global x y z x-rot y-rot z-rot")
    result = {("global", "coordinates:"): _vector(lines, "coordinates:", 3)}
    for label in FIELDS:
        result["global", label] = _vector(lines, label, 6)
    _take(lines, "principal or user defined local coordinate direction vectors")
    _take(lines, "a b c")
    for row in (1, 2, 3):
        fields = _take(lines).split()
        if len(fields) != 5 or fields[:2] != ["row", str(row)]:
            raise ResultsError("Invalid RBDOUT direction matrix row")
        for value in fields[2:]:
            _number(value)
    _take(lines, "output in principal or user defined local coordinate directions")
    _take(lines, "a b c a-rot b-rot c-rot")
    for label in FIELDS:
        result["local", label] = _vector(lines, label, 6)
    return result


def _motion(lines, component):
    if component not in MOTION:
        raise ResultsError(f"RBDOUT component must be one of {tuple(MOTION)}")
    frame, label, column = MOTION[component]
    keys, times, values = [], [], []
    marker = _take(lines)
    previous = -1
    while marker is not None:
        if marker != "1" or not (match := BODY_CLOCK.fullmatch(_take(lines))):
            raise ResultsError("Expected RBDOUT page and cycle/time header")
        if len(match[1]) > 16 or int(match[1]) <= previous:
            raise ResultsError("Invalid or non-increasing RBDOUT cycle")
        previous = int(match[1])
        time = _number(match[2])
        current = {}
        marker = next(lines, None)
        while marker is not None and marker.startswith("rigid body "):
            identifier = _id(marker.removeprefix("rigid body "))
            if identifier in current or len(current) >= MAX_KEYS:
                raise ResultsError("Duplicate or excessive rigid bodies")
            current[identifier] = _body(lines)[frame, label][column]
            marker = next(lines, None)
        _append(times, values, keys, time, current)
    axis = ("xyz" if frame == "global" else "abc")[column % 3] + ("-rot" if column >= 3 else "")
    meta = dict(scope="rigid_body", id_source="printed rigid body number", component_axis=axis,
                frame="global" if frame == "global" else "principal or user defined local",
                angular_units="as printed, unknown", coordinate_transform=False)
    return times, keys, values, meta, dict(time=["time="], id=["rigid body"], value=[label, axis])


def read(path: Path, component: str):
    """Read one explicitly requested component, validating complete records and stable entity membership."""
    validate_size(path)
    name = Path(path).name
    if name not in ("nodfor", "rbdout"):
        raise ResultsError("Expected a literal nodfor or rbdout filename")
    try:
        lines = _records(bounded_lines(path, max_record_chars=16384, max_bytes=MAX_BYTES,
                                       encoding="latin-1", errors="strict"))
        if not re.fullmatch(r"ls-dyna \S+ R6\.1\.0 date [0-9]{2}/[0-9]{2}/[0-9]{4}", _take(lines)):
            raise ResultsError(f"Expected the LS-DYNA R6.1.0 ASCII {name.upper()} layout")
        reader = _forces if name == "nodfor" else _motion
        times, ids, values, meta, headings = reader(lines, component)
    except (RecordTooLong, ByteBudgetExceeded) as error:
        raise ResultsError(f"ASCII {name.upper()} record or input exceeds its limit") from error
    meta.update(validity="raw_unmasked", alive_mask_available=False, deletion_validity="unknown")
    return dict(backend="ls-dyna-ascii", source_kind="ascii", source_format=name, time=times,
                ids=ids, values=values, entity_metadata=meta, source_column_names=headings,
                shards=[], repeated_times_dropped=0, merge=f"one ASCII {name.upper()}, explicit keys, no interpolation",
                warnings=[f"ASCII {name.upper()} contains no activity mask, deletion validity is unknown"])
