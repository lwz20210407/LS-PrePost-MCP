"""Element quality and node checks computed from the keyword deck (no LS-PrePost).

Metric definitions are the engine's own (Verdict-style), stated in every result; they are
not LS-PrePost's quality panel numbers. Only objective defects (inverted or zero-measure
elements, undefined nodes) are errors; every other metric is reported as a distribution
with worst elements and judged only against thresholds the caller provides.
"""
from __future__ import annotations

import math
from itertools import combinations, islice
from numbers import Real
from typing import TYPE_CHECKING

import numpy as np

from ._identity import exact_integer
from .fields import FieldError
from .geometry import _index, _shell_corners, elements, nodes
from .layouts import Unsupported

if TYPE_CHECKING:
    from .deck import KeywordDeck

# Hexahedron corner -> its three edge neighbours, right-handed (Verdict ordering = LS-DYNA numbering).
HEX_CORNERS = ((1, 3, 4), (2, 0, 5), (3, 1, 6), (0, 2, 7), (7, 5, 0), (4, 6, 1), (5, 7, 2), (6, 4, 3))
HEX_EDGES = ((0, 1), (1, 2), (2, 3), (3, 0), (4, 5), (5, 6), (6, 7), (7, 4), (0, 4), (1, 5), (2, 6), (3, 7))
HEX_TETS = ((0, 1, 2, 6), (0, 2, 3, 6), (0, 3, 7, 6), (0, 7, 4, 6), (0, 4, 5, 6), (0, 5, 1, 6))
TET_EDGES = ((0, 1), (1, 2), (2, 0), (0, 3), (1, 3), (2, 3))
DEFINITIONS = {
    "min_scaled_jacobian": "min over the 8 corners of det(e1,e2,e3)/(|e1||e2||e3|); 1 ideal, <= 0 inverted",
    "aspect_ratio": "longest edge / shortest edge",
    "volume": "signed volume (hexahedron: 6 tetrahedra around diagonal n1-n7); <= 0 inverted or degenerate",
    "warpage_deg": "quad: angle between the two triangle normals, worse of the two diagonals",
    "min_angle_deg": "smallest interior corner angle", "max_angle_deg": "largest interior corner angle",
    "area": "quad: half the norm of the diagonal cross product; triangle: half the edge cross product",
}
WORST = 20
PAIR_SAMPLE = 200
PROXIMITY_PAIR_BUDGET = 2_000_000


_THRESHOLD_BOUNDS: dict[str, tuple[float | None, float | None]] = {
    "aspect_ratio": (1.0, None),
    "min_scaled_jacobian": (-1.0, 1.0),
    "volume": (None, None),
    "area": (0.0, None),
    "length": (0.0, None),
    "min_angle_deg": (0.0, 180.0),
    "max_angle_deg": (0.0, 180.0),
    "warpage_deg": (0.0, 180.0),
}


def validate_thresholds(thresholds: dict | None) -> dict[str, float]:
    """Validate every supplied metric before relying on a particular element family."""
    if thresholds is None:
        return {}
    if not isinstance(thresholds, dict):
        raise ValueError("thresholds must be an object or None")
    unknown = sorted(map(str, thresholds.keys() - _THRESHOLD_BOUNDS.keys()))
    if unknown:
        raise ValueError(f"Unknown quality thresholds: {unknown}")
    validated: dict[str, float] = {}
    for name, raw in thresholds.items():
        try:
            valid = not isinstance(raw, bool) and isinstance(raw, Real) and math.isfinite(float(raw))
        except (OverflowError, TypeError, ValueError):
            valid = False
        if not valid:
            raise ValueError(f"Quality {name} threshold must be a finite number")
        value = float(raw)
        low, high = _THRESHOLD_BOUNDS[name]
        if (low is not None and value < low) or (high is not None and value > high):
            raise ValueError(f"Quality {name} threshold is out of range")
        validated[name] = value
    if validated.get("min_angle_deg", 0.0) > validated.get("max_angle_deg", 180.0):
        raise ValueError("Quality thresholds require min_angle_deg <= max_angle_deg")
    return validated


def limit_coverage(report: dict, limits: dict[str, float]) -> tuple[int, list[str], bool]:
    """Count exceeded limits separately from unread or inapplicable metrics."""
    groups = [*report.get("solids", {}).values(), report.get("shells", {}), report.get("beams", {})]
    graded = set()
    violations = 0
    complete = (report.get("quality_coverage", {}).get("complete", True)
                and not (report["unchecked_mesh_blocks"] or report["not_graded"]
                         or report.get("solids", {}).get("other_degenerate_solids")))
    for group in groups:
        for name, metric in group.items():
            if not isinstance(metric, dict) or "non_finite" not in metric:
                continue
            if metric["non_finite"]:
                complete = False
            if "threshold" in metric:
                violations += metric["failing"]
                if metric["min"] is not None:
                    graded.add(name)
    absent = sorted(limits.keys() - graded)
    return violations, absent, complete and not absent


def validate_coincident_tolerance(tolerance: object) -> float | None:
    """Validate coincident_tolerance: None (exact coordinate equality) or positive finite float."""
    if tolerance is None:
        return None
    try:
        valid = (
            not isinstance(tolerance, bool)
            and isinstance(tolerance, Real)
            and math.isfinite(float(tolerance))
            and float(tolerance) > 0.0
        )
    except (OverflowError, TypeError, ValueError):
        valid = False
    if not valid:
        raise ValueError("coincident_tolerance must be a positive finite number or None")
    return float(tolerance)


def _exact_coincident_nodes(ids: np.ndarray, xyz: np.ndarray, sample_limit: int = PAIR_SAMPLE) -> dict:
    """Check exact coordinate equality with linear pair sampling in dense groups."""
    if len(ids) < 2:
        return {"mode": "exact", "tolerance": None, "count": 0, "pairs": [], "truncated": False}
    coords = np.where(xyz == 0.0, 0.0, xyz)
    _, inverse, sizes = np.unique(coords, axis=0, return_inverse=True, return_counts=True)
    order = np.argsort(inverse.ravel(), kind="stable")
    starts = np.cumsum(sizes) - sizes
    pairs = []
    for index in np.flatnonzero(sizes > 1):
        group = sorted(ids[order[starts[index]:starts[index] + sizes[index]]].tolist())
        for a, b in islice(combinations(group, 2), sample_limit - len(pairs)):
            pairs.append({"a": int(a), "b": int(b), "distance": 0.0})
        if len(pairs) == sample_limit:
            break
    count = sum(int(n) * (int(n) - 1) // 2 for n in sizes if n > 1)
    return {"mode": "exact", "tolerance": None, "count": count, "pairs": pairs, "truncated": count > len(pairs)}


class _ProximityLimit(FieldError):
    """A complete candidate search cannot be made within the proximity limits."""


def _check_coincident_nodes(
    node_ids: np.ndarray,
    xyz: np.ndarray,
    tolerance: float | None,
    node_gaps: bool,
    sample_limit: int = PAIR_SAMPLE,
) -> dict:
    """Exact or within-tolerance coincident-node check; never claims zero on unread/unbounded inputs."""
    if node_gaps or not np.isfinite(xyz).all() or len(np.unique(node_ids)) != len(node_ids):
        return {
            "mode": "unchecked",
            "tolerance": tolerance,
            "count": None,
            "pairs": [],
            "truncated": False,
            "reason": "Node coordinates or node IDs are incomplete, ambiguous or non-finite",
        }
    if tolerance is None:
        return _exact_coincident_nodes(node_ids, xyz, sample_limit=sample_limit)
    try:
        pairs = coincident_nodes(node_ids, xyz, tolerance)
    except _ProximityLimit as exc:
        return {
            "mode": "unchecked",
            "tolerance": tolerance,
            "count": None,
            "pairs": [],
            "truncated": False,
            "reason": str(exc),
        }
    sampled = [{"a": a, "b": b, "distance": d} for a, b, d in pairs[:sample_limit]]
    return {
        "mode": "within_tolerance",
        "tolerance": tolerance,
        "count": len(pairs),
        "pairs": sampled,
        "truncated": len(pairs) > len(sampled),
    }


def _edges_ratio(points: np.ndarray, edges: tuple) -> np.ndarray:
    lengths = np.stack([np.linalg.norm(points[:, b] - points[:, a], axis=1) for a, b in edges], axis=1)
    shortest = lengths.min(axis=1)
    return np.divide(lengths.max(axis=1), shortest, out=np.full(len(points), np.inf), where=shortest > 0)


def _triple(p: np.ndarray, a: int, b: int, c: int, d: int) -> np.ndarray:
    return np.einsum("ij,ij->i", np.cross(p[:, b] - p[:, a], p[:, c] - p[:, a]), p[:, d] - p[:, a])


def _hex_metrics(p: np.ndarray) -> dict[str, np.ndarray]:
    jac = []
    for corner, (a, b, c) in enumerate(HEX_CORNERS):
        e1, e2, e3 = p[:, a] - p[:, corner], p[:, b] - p[:, corner], p[:, c] - p[:, corner]
        det = np.einsum("ij,ij->i", np.cross(e1, e2), e3)
        norm = np.linalg.norm(e1, axis=1) * np.linalg.norm(e2, axis=1) * np.linalg.norm(e3, axis=1)
        jac.append(np.divide(det, norm, out=np.zeros_like(det), where=norm > 0))
    volume = sum(_triple(p, *tet) for tet in HEX_TETS) / 6.0
    return {"min_scaled_jacobian": np.min(jac, axis=0), "aspect_ratio": _edges_ratio(p, HEX_EDGES), "volume": volume}


def _tet_metrics(p: np.ndarray) -> dict[str, np.ndarray]:
    return {"aspect_ratio": _edges_ratio(p, TET_EDGES), "volume": _triple(p, 0, 1, 2, 3) / 6.0}


def _angles(p: np.ndarray, count: int) -> np.ndarray:
    result = []
    for i in range(count):
        a, b = p[:, (i - 1) % count] - p[:, i], p[:, (i + 1) % count] - p[:, i]
        norm = np.maximum(np.linalg.norm(a, axis=1) * np.linalg.norm(b, axis=1), 1e-300)
        result.append(np.degrees(np.arccos(np.clip(np.einsum("ij,ij->i", a, b) / norm, -1.0, 1.0))))
    return np.stack(result, axis=1)


def _shell_metrics(p: np.ndarray, triangle: np.ndarray) -> dict[str, np.ndarray]:
    out = {k: np.zeros(len(p)) for k in ("warpage_deg", "min_angle_deg", "max_angle_deg", "aspect_ratio", "area")}
    quads = ~triangle
    if quads.any():
        q = p[quads]
        angles = _angles(q, 4)
        warp = []
        for a, b, c, d in ((0, 1, 2, 3), (1, 2, 3, 0)):
            n1, n2 = np.cross(q[:, b] - q[:, a], q[:, c] - q[:, a]), np.cross(q[:, c] - q[:, a], q[:, d] - q[:, a])
            norm = np.maximum(np.linalg.norm(n1, axis=1) * np.linalg.norm(n2, axis=1), 1e-300)
            warp.append(np.degrees(np.arccos(np.clip(np.einsum("ij,ij->i", n1, n2) / norm, -1.0, 1.0))))
        out["warpage_deg"][quads] = np.max(warp, axis=0)
        out["min_angle_deg"][quads], out["max_angle_deg"][quads] = angles.min(axis=1), angles.max(axis=1)
        out["aspect_ratio"][quads] = _edges_ratio(q, ((0, 1), (1, 2), (2, 3), (3, 0)))
        out["area"][quads] = 0.5 * np.linalg.norm(np.cross(q[:, 2] - q[:, 0], q[:, 3] - q[:, 1]), axis=1)
    if triangle.any():
        t = p[triangle][:, :3]
        angles = _angles(t, 3)
        out["min_angle_deg"][triangle], out["max_angle_deg"][triangle] = angles.min(axis=1), angles.max(axis=1)
        out["aspect_ratio"][triangle] = _edges_ratio(t, ((0, 1), (1, 2), (2, 0)))
        out["area"][triangle] = 0.5 * np.linalg.norm(np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]), axis=1)
    return out


def _summary(eids: np.ndarray, metrics: dict[str, np.ndarray], thresholds: dict, low_is_bad: set[str]) -> dict:
    result = {}
    for name, values in metrics.items():
        finite = np.isfinite(values)
        entry = {"min": float(values[finite].min()) if finite.any() else None,
                 "max": float(values[finite].max()) if finite.any() else None,
                 "mean": float(values[finite].mean()) if finite.any() else None,
                 "non_finite": int((~finite).sum())}
        order = np.argsort(values) if name in low_is_bad else np.argsort(-np.where(finite, values, np.inf))
        entry["worst"] = [{"id": int(eids[i]), "value": float(values[i])} for i in order[:WORST]]
        limit = thresholds.get(name)
        if limit is not None:
            failing = values < limit if name in low_is_bad else values > limit
            entry.update(threshold=limit, failing=int(failing.sum()), failing_ids=eids[failing][:200].tolist())
        result[name] = entry
    return result


# Offsets to the cell itself and to 13 of its 26 neighbours: every neighbouring pair once.
_FORWARD = np.array([(dx, dy, dz) for dx in (-1, 0, 1) for dy in (-1, 0, 1) for dz in (-1, 0, 1)
                     if (dx, dy, dz) >= (0, 0, 0)], dtype=np.int64)


def _cell_hash(keys: np.ndarray) -> np.ndarray:
    """splitmix64-style mix of the three cell indices (lookups still compare the keys exactly)."""
    value = np.zeros(len(keys), dtype=np.uint64)
    with np.errstate(over="ignore"):
        for column in range(3):
            value = (value ^ keys[:, column].astype(np.uint64)) + np.uint64(0x9E3779B97F4A7C15)
            value = (value ^ (value >> np.uint64(30))) * np.uint64(0xBF58476D1CE4E5B9)
            value = (value ^ (value >> np.uint64(27))) * np.uint64(0x94D049BB133111EB)
            value ^= value >> np.uint64(31)
    return value


def _expand(lengths: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """``(owner, rank)`` for ``lengths[k]`` items per owner: owner index and position in its run."""
    owner = np.repeat(np.arange(len(lengths)), lengths)
    return owner, np.arange(int(lengths.sum())) - np.repeat(np.cumsum(lengths) - lengths, lengths)


def coincident_nodes(ids: np.ndarray, xyz: np.ndarray, tolerance: float) -> list[tuple[int, int, float]]:
    """Return all pairs at most ``tolerance`` apart, or reject an incomplete search."""
    try:
        limit = validate_coincident_tolerance(tolerance)
    except ValueError as exc:
        raise FieldError("Proximity tolerance must be a positive finite number") from exc
    if limit is None:
        raise FieldError("Proximity tolerance must be a positive finite number")
    if len(ids) < 2:
        return []
    xyz = np.asarray(xyz, dtype=float)
    with np.errstate(over="ignore", invalid="ignore", under="ignore"):
        grid = np.floor(xyz / limit)
    if not np.isfinite(grid).all() or (np.abs(grid) >= 2.0**63).any():
        raise _ProximityLimit("Coordinates exceed the proximity grid range for this tolerance")
    keys = grid.astype(np.int64)
    cells, inverse, counts = np.unique(keys, axis=0, return_inverse=True, return_counts=True)
    inverse = inverse.ravel()
    members = np.argsort(inverse, kind="stable")  # point indices grouped by cell
    starts = np.concatenate([[0], np.cumsum(counts)[:-1]])
    codes = _cell_hash(cells)
    order = np.argsort(codes)
    sorted_codes = codes[order]
    found_a, found_b = [], []
    remaining = PROXIMITY_PAIR_BUDGET
    for offset in _FORWARD:
        target = cells + offset
        hashes = _cell_hash(target)
        low = np.searchsorted(sorted_codes, hashes, "left")
        matches = np.searchsorted(sorted_codes, hashes, "right") - low
        if int(matches.sum()) > PROXIMITY_PAIR_BUDGET:
            raise _ProximityLimit("Dense proximity grid exceeds the candidate budget")
        source, rank = _expand(matches)
        candidate = order[low[source] + rank]  # every cell sharing the hash; exact match below
        match = (cells[candidate] == target[source]).all(axis=1)
        first, second = source[match], candidate[match]
        sizes = counts[first] * counts[second]
        if not sizes.size:
            continue
        remaining -= int(sizes.sum())
        if remaining < 0:
            raise _ProximityLimit("Dense proximity grid exceeds the candidate budget")
        pair, local = _expand(sizes)
        width = counts[second][pair]
        a = members[starts[first][pair] + local // width]
        b = members[starts[second][pair] + local % width]
        if not offset.any():
            keep = a < b
            a, b = a[keep], b[keep]
        found_a.append(a)
        found_b.append(b)
    if not found_a:
        return []
    a, b = np.concatenate(found_a), np.concatenate(found_b)
    # Squaring first loses tiny distances and overflows for finite large coordinates.
    with np.errstate(over="ignore", under="ignore"):
        distance = np.hypot.reduce(xyz[a] - xyz[b], axis=1)
    close = distance <= limit
    pairs = {}
    for i, j, d in zip(a[close], b[close], distance[close]):
        low, high = sorted((int(ids[i]), int(ids[j])))
        pairs[(low, high)] = float(d)
    return sorted((low, high, d) for (low, high), d in pairs.items())


def _defined(conn: np.ndarray, lookup: np.ndarray) -> np.ndarray:
    """Rows whose node IDs all exist."""
    inside = (conn >= 0) & (conn < lookup.size)
    found = np.zeros_like(inside)
    found[inside] = lookup[conn[inside]] >= 0
    return found.all(axis=1)


ORDINARY_BEAM_FORMS = frozenset((1, 2, 4, 5, 11, 12, 13, 14))


def _beam_formulation(deck, pid):
    """Explicit shared-AST field only; a blank/default/missing section is unknown."""
    try:
        parts = deck.find("*PART", pid=int(pid))
        if len(parts) != 1:
            return None
        part, row = parts[0]
        secid = exact_integer(deck.get(part, "secid", row=row).value, "beam section ID")
        sections = deck.find("*SECTION_BEAM*", secid=secid)
        if len(sections) != 1:
            return None
        section, row = sections[0]
        value = deck.get(section, "elform", row=row)
        return exact_integer(value.value, "beam ELFORM") if value.raw.strip() else None
    except (FieldError, Unsupported, KeyError, ValueError, OverflowError):
        return None


def _beam_quality(deck, xyz, lookup, report, skipped, thresholds, keep_defined):
    """Plain BEAM endpoint geometry through the shared AST; no section/orientation physics."""
    blocks = [block for block in deck.iter_blocks() if block.name.startswith("*ELEMENT_")
              and not any(block.name == name or block.name.startswith(name + "_")
                          for name in ("*ELEMENT_SOLID", "*ELEMENT_SHELL"))]
    if not blocks:
        return
    coverage = dict(complete=True, scope="declared host metrics by element family",
                    beam_scope="endpoint_length_only", beam_lengths_checked=0, not_evaluated=[])
    report["quality_coverage"] = coverage
    report["unsupported_quality"] = []
    tables = []
    for block in blocks:
        if block.name != "*ELEMENT_BEAM":
            item = dict(keyword=block.name, reason="element variant/family quality is not evaluated")
            report["unsupported_quality"].append(item)
            coverage["not_evaluated"].append(item)
            coverage["complete"] = False
            continue
        try:
            rows = []
            for key in deck.layout(block).rows:
                values = [deck.get(block, field, row=key).value for field in ("eid", "pid", "n1", "n2")]
                eid, pid, first, second = [exact_integer(0 if value is None else value, field)
                                          for field, value in zip(("eid", "pid", "n1", "n2"), values)]
                if eid <= 0 or any(abs(value) > np.iinfo(np.int64).max for value in (eid, pid, first, second)):
                    raise FieldError("BEAM identities must fit positive EID / signed64 endpoint IDs")
                rows.append((eid, pid, first, second))
            if not rows:
                coverage["complete"] = False
                coverage["not_evaluated"].append(dict(keyword=block.name, reason="no readable BEAM rows"))
            tables.extend(rows)
        except (FieldError, Unsupported, KeyError, ValueError, OverflowError) as error:
            skipped.append(f"{block.name} ({block.file.path.name}:{block.line_number}): {error}")
            coverage["complete"] = False
    if not tables:
        return
    table = np.asarray(tables, dtype=np.int64)
    eids, pids, conn = table[:, 0], table[:, 1], table[:, 2:]
    total = len(eids)
    original_ids = eids.copy()
    defined = _defined(conn, lookup)
    pids = pids[defined]
    eids, conn = keep_defined("beams", eids, conn)
    if len(eids) != total:
        coverage["complete"] = False
        coverage["not_evaluated"].append(dict(keyword="*ELEMENT_BEAM", reason="undefined endpoint or unread node block",
                                              ids=original_ids[~defined][:200].tolist()))
    unique_eids, eid_counts = np.unique(original_ids, return_counts=True)
    duplicates = unique_eids[eid_counts > 1]
    # The shared _index already refuses duplicate/nonpositive node IDs.
    ambiguous = np.isin(eids, duplicates)
    if ambiguous.any():
        report["errors"].append(dict(kind="beams_with_ambiguous_ids", count=int(ambiguous.sum()), ids=eids[ambiguous][:200].tolist()))
        report["not_graded"].append(dict(kind="beams_with_ambiguous_ids", reason="duplicate BEAM element ID"))
        coverage["not_evaluated"].append(dict(keyword="*ELEMENT_BEAM", reason="duplicate BEAM element ID",
                                              ids=eids[ambiguous][:200].tolist()))
        eids, pids, conn = eids[~ambiguous], pids[~ambiguous], conn[~ambiguous]
        coverage["complete"] = False
    if len(eids):
        endpoints = xyz[lookup[conn]]
        finite = np.isfinite(endpoints).all(axis=(1, 2))
        with np.errstate(over="ignore", invalid="ignore"):
            lengths = np.hypot.reduce(endpoints[:, 1] - endpoints[:, 0], axis=1)
        measurable = finite & np.isfinite(lengths)
        if not measurable.all():
            report["not_graded"].append(dict(kind="beams_with_unmeasurable_length", count=int((~measurable).sum()),
                ids=eids[~measurable][:200].tolist(), reason="non-finite coordinates or unrepresentable endpoint difference"))
            coverage["not_evaluated"].append(dict(keyword="*ELEMENT_BEAM", reason="endpoint length is not finite/representable"))
            coverage["complete"] = False
            if not finite.all():
                report["errors"].append(dict(kind="beams_with_non_finite_coordinates", count=int((~finite).sum()), ids=eids[~finite][:200].tolist()))
        eids, pids, lengths = eids[measurable], pids[measurable], lengths[measurable]
    else:
        lengths = np.zeros(0)
    forms = {int(pid): _beam_formulation(deck, pid) for pid in np.unique(pids)}
    ordinary = np.asarray([forms[int(pid)] in ORDINARY_BEAM_FORMS for pid in pids], dtype=bool)
    if not ordinary.all():
        item = dict(keyword="*ELEMENT_BEAM", ids=eids[~ordinary][:200].tolist(),
                    reason="zero-length defect classification not assessed for special/unknown/blank section ELFORM")
        coverage["not_evaluated"].append(item)
        report["unsupported_quality"].append(item)
        coverage["complete"] = False
    with np.errstate(over="ignore", invalid="ignore"):
        summary = _summary(eids, {"length": lengths}, thresholds, {"length"}) if len(eids) else {}
    if len(eids):
        largest = float(lengths.max())
        summary["length"]["mean"] = float(np.mean(lengths / largest) * largest) if largest else 0.0
    report["beams"] = dict(scope="endpoint_length_only", total_read=total, count=len(eids),
        assumptions=["reference/model-coordinate N1-N2 distance only; explicit ELFORM admits zero-length error rules, not section/orientation mechanics"],
        ordinary_zero_error_elforms=sorted(ORDINARY_BEAM_FORMS), zero_length_ids=eids[lengths == 0][:200].tolist(), **summary)
    coverage["beam_lengths_checked"] = len(eids)
    report["definitions"] = {**report["definitions"], "length": "BEAM N1-N2 Euclidean distance in model coordinates; basic geometry only"}
    zero = (lengths == 0) & ordinary
    if zero.any():
        report["errors"].append(dict(kind="zero_length_beams", count=int(zero.sum()), ids=eids[zero][:200].tolist()))


def check_quality(deck: KeywordDeck, thresholds: dict | None = None, coincident_tol: float | None = None) -> dict:
    """Element quality distributions, objective errors and exact or within-tolerance coincident-node pairs."""
    tolerance = validate_coincident_tolerance(coincident_tol)
    thresholds = validate_thresholds(thresholds)
    skipped: list[str] = []
    node_ids, xyz = nodes(deck, skipped)
    node_gaps = bool(skipped)  # unread *NODE blocks: missing nodes are not proof of an error
    lookup = _index(node_ids)
    report: dict = {"definitions": DEFINITIONS, "errors": [], "not_graded": [], "nodes": int(node_ids.size)}
    used: set[int] = set()
    excluded = []
    incomplete_limits: set[str] = set()
    family_metrics = {
        "shells": {"warpage_deg", "min_angle_deg", "max_angle_deg", "aspect_ratio", "area"},
        "solids": {"min_scaled_jacobian", "aspect_ratio", "volume"},
        "beams": {"length"},
    }

    def keep_defined(kind: str, eids: np.ndarray, conn: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        ok = _defined(conn, lookup)
        if not ok.all():
            entry = {"kind": f"{kind}_with_undefined_nodes", "count": int((~ok).sum()), "ids": eids[~ok][:200].tolist()}
            if node_gaps:
                report["not_graded"].append({**entry, "reason": "some *NODE blocks were not read"})
            else:
                report["errors"].append(entry)
            # Keep the objective defect and the separate gap in the metric population.
            # Beam endpoints are already recorded by _beam_quality.
            if kind != "beams":
                keyword = "*ELEMENT_SHELL" if kind == "shells" else "*ELEMENT_SOLID"
                excluded.append(dict(keyword=keyword, count=entry["count"], ids=entry["ids"],
                                     ids_truncated=entry["count"] > len(entry["ids"]),
                                     reason="unread node blocks" if node_gaps else "undefined node references"))
            incomplete_limits.update(thresholds.keys() & family_metrics[kind])
        return eids[ok], conn[ok]

    def read_cells(kind: str, keyword: str, width: int):
        previous = len(skipped)
        eids, _, conn = elements(deck, keyword, width, skipped)
        if len(skipped) != previous:
            incomplete_limits.update(thresholds.keys() & family_metrics[kind])
        return eids, conn

    eids, conn = read_cells("solids", "*ELEMENT_SOLID", 8)
    used.update(np.unique(conn).tolist())
    eids, conn = keep_defined("solids", eids, conn)
    if eids.size:
        distinct = (np.diff(np.sort(conn, axis=1), axis=1) != 0).sum(axis=1) + 1
        hexa, tet = distinct == 8, (distinct == 4) & (conn[:, 4:] == conn[:, [3]]).all(axis=1)
        solids: dict = {}
        for name, mask, metrics, low in (("hexahedra", hexa, _hex_metrics, {"min_scaled_jacobian", "volume"}),
                                         ("tetrahedra", tet, _tet_metrics, {"volume"})):
            if not mask.any():
                continue
            points = xyz[lookup[conn[mask] if name == "hexahedra" else conn[mask][:, :4]]]
            values = metrics(points)
            solids[name] = {"count": int(mask.sum()), **_summary(eids[mask], values, thresholds, low)}
            bad = values["volume"] <= 0
            if name == "hexahedra":
                bad |= values["min_scaled_jacobian"] <= 0
            if bad.any():
                report["errors"].append({"kind": f"inverted_or_degenerate_{name}", "count": int(bad.sum()),
                                         "ids": eids[mask][bad][:200].tolist()})
        other = ~hexa & ~tet
        if other.any():
            incomplete_limits.update(thresholds.keys() & family_metrics["solids"])
            insufficient = distinct < 4
            if insufficient.any():
                report["errors"].append(dict(kind="insufficient_solid_nodes", count=int(insufficient.sum()),
                                             ids=eids[insufficient][:200].tolist()))
            count = int(other.sum())
            ids = eids[other][:200].tolist()
            sample = dict(count=count, ids=ids, ids_truncated=count > len(ids))
            solids["other_degenerate_solids"] = dict(**sample, note="pentahedra/pyramids not graded")
            excluded.append(dict(keyword="*ELEMENT_SOLID", reason="unsupported solid connectivity", **sample))
        report["solids"] = solids
    eids, conn = read_cells("shells", "*ELEMENT_SHELL", 4)
    # Only the optional fourth corner may use zero for a padded triangle.
    conn, _ = _shell_corners(conn)
    used.update(np.unique(conn).tolist())
    eids, conn = keep_defined("shells", eids, conn)
    triangle = conn[:, 3] == conn[:, 2]
    if eids.size:
        values = _shell_metrics(xyz[lookup[conn]], triangle)
        report["shells"] = {"count": int(eids.size), "triangles": int(triangle.sum()),
                            **_summary(eids, values, thresholds, {"min_angle_deg", "area"})}
        bad = values["area"] <= 0
        if bad.any():
            report["errors"].append({"kind": "zero_area_shells", "count": int(bad.sum()), "ids": eids[bad][:200].tolist()})
    previous = len(skipped)
    _beam_quality(deck, xyz, lookup, report, skipped, thresholds, keep_defined)
    beams = report.get("beams", {})
    if len(skipped) != previous or beams.get("total_read") != beams.get("count"):
        incomplete_limits.update(thresholds.keys() & family_metrics["beams"])
    for group in [*report.get("solids", {}).values(), report.get("shells", {}), beams]:
        for name in thresholds:
            if group.get(name, {}).get("non_finite"):
                incomplete_limits.add(name)
    if excluded or incomplete_limits:
        coverage = report.setdefault("quality_coverage", {})
        coverage["complete"] = False
        coverage.setdefault("not_evaluated", []).extend(excluded)
        if incomplete_limits:
            coverage["thresholds_incomplete"] = sorted(incomplete_limits)
    unused = np.setdiff1d(node_ids, np.asarray(sorted(used), dtype=np.int64))
    note = "may be used by beams, masses, constraints or sets"
    if skipped:
        note += "; incomplete because some mesh blocks were not read (see unchecked_mesh_blocks)"
    report["unchecked_mesh_blocks"] = skipped
    report["nodes_not_in_solid_or_shell_elements"] = {"count": int(unused.size), "sample": unused[:50].tolist(),
                                                      "note": note}
    report["coincident_nodes"] = _check_coincident_nodes(node_ids, xyz, tolerance, node_gaps)
    report["ok"] = not report["errors"]
    return report
