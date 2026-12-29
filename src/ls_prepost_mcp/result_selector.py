"""Resolve G03 geometry once against the same d3plot family as a field or history."""

from __future__ import annotations

import hashlib
import json

import numpy as np

from .core.contracts import Selector
from .domain.results import invariants as inv
from .domain.results import lasso_backend as lb
from .domain.results.family import reading_family
from .post_backend import ids, selected_database
from .result_entities import result_geometry, select_result


def for_domain(value, domain):
    chosen = Selector.model_validate(value)
    if chosen.entity_type != domain:
        raise ValueError(f"Selector entity_type must be {domain}")
    if chosen.validity != "all" and domain not in lb.FAMILIES:
        raise ValueError("Physical validity requires an element domain with saved deletion flags")
    return chosen


def _resolve(source, chosen, *, field=None):
    """Apply both the geometry predicate and any requested validity at one public state."""
    domain = chosen.entity_type
    state = chosen.state if field is None else int(field["state"]) + 1
    if chosen.state is not None and chosen.state != state:
        raise ValueError("Selector deformed state and field state must agree")
    if state is None:
        if chosen.validity != "all":
            raise ValueError("History validity selection needs an explicit deformed selector state")
        with reading_family(source) as reader:
            db = reader.open(state_array_filter=["timesteps"], buffered_reading=True)
        time = None
    else:
        keys = ["node_displacement"] if chosen.configuration == "deformed" else []
        if chosen.validity != "all":
            keys.append(lb.FAMILIES[domain][1])
        db, _ = selected_database(source, [state], keys)
        time = float(db.arrays["timesteps"][0])
        if field is not None and field["time"] != time:
            raise ValueError("Selector and field times differ")
    arrays, nodes, xyz, parts, _, tables = result_geometry(db, chosen.configuration)
    selected = select_result(chosen, nodes, xyz, tables, parts)
    universe = nodes if domain == "node" else parts if domain == "part" else tables[domain][0]
    if field is not None and not np.array_equal(universe, field["ids"]):
        raise ValueError("Geometry and field user IDs are not aligned")
    if chosen.validity != "all":
        flags = np.asarray(arrays.get(lb.FAMILIES[domain][1]))
        if flags.shape != (1, universe.size) or flags.dtype.kind not in "biuf" or not np.isfinite(flags).all():
            raise ValueError("Selector needs finite stored deletion flags aligned with all element IDs")
        alive = flags[0] != 0
        if field is not None and (not field["deletion_data"] or not np.array_equal(alive, field["alive"])):
            raise ValueError("Selector and field deletion flags differ")
        where = lb._index(universe, selected.tolist(), domain).astype(np.intp)
        selected = selected[inv.masked(alive[where], chosen.validity)]
    if not selected.size:
        raise ValueError(f"Selector is empty for {domain} entities")
    selected_ids = ids(selected.tolist(), "selector IDs", 100 if field is None else 1_000_000)
    digest = hashlib.sha256(json.dumps(selected_ids, separators=(",", ":")).encode()).hexdigest()
    return selected_ids, dict(selector=chosen.model_dump(mode="json"), state=state, time=time,
                              count=len(selected_ids), ids_sha256=digest, order="ascending_user_id")


def history_ids(source, chosen):
    """Keep a single membership across the entire curve, including deleted samples."""
    return _resolve(source, chosen)


def subset_field(source, chosen, raw):
    """Limit rows before the field mask, previews, exports, extrema and native comparisons."""
    if chosen.validity != "all" and raw["alive"] is None:
        raise ValueError(f"Selector validity={chosen.validity} requires stored element deletion data")
    selected, info = _resolve(source, chosen, field=raw)
    where = lb._index(np.asarray(raw["ids"]), selected, raw["family"]).astype(np.intp)
    result = dict(raw, selection=info)
    for key in ("ids", "alive", "values"):
        result[key] = None if raw[key] is None else np.asarray(raw[key])[where]
    if raw["quantity"] != "stress":
        keep = lb.field_mask(result["ids"], result["alive"], raw["mask"])
        result["extrema"] = inv.extrema(result["values"], result["ids"], keep)
    return result
