"""Verify geometric macro picks against a single reference d3plot family."""

import json
import re

from .domain.results import lasso_backend as lb
from .domain.results.family import reading_family
from .entity_query import _describe
from .result_entities import missing_links, result_geometry, select_result


def result_identity(record, result, selector):
    """G04 lacks keyword material links. Recheck the complete geometric part of the receipt."""
    inputs = record["inputs"]
    source = record["parameters"]["path"]
    data = result.data
    if not (
        isinstance(inputs, list)
        and inputs
        and isinstance(source, str)
        and source
        and result.status == "partial"
        and result.stage == "execution"
        and result.backend == lb.backend()
        and result.warnings
        and [(c.name, c.status, c.required) for c in result.checks]
        == [("input_bytes_unchanged", "passed", True), ("requested_properties", "missing", True)]
        and data.get("predicate") == selector.predicate.model_dump(mode="json")
        and data.get("state_time") is None
        and data.get("stored_point") is None
        and data.get("material_scope") == "unknown keyword user IDs"
    ):
        raise ValueError("Expected a checked reference d3plot query_entities job")
    family = []
    for index, item in enumerate(inputs):
        path = item["path"]
        digest = item["sha256"]
        if not (
            isinstance(path, str)
            and path.startswith(source)
            and (path == source if index == 0 else re.fullmatch("[0-9]+", path[len(source):]))
            and isinstance(digest, str)
            and re.fullmatch("[a-f0-9]{64}", digest)
        ):
            raise ValueError("Invalid d3plot macro pick family member")
        family.append(dict(suffix=path[len(source):], sha256=digest))
    return dict(source_kind="d3plot", path=source, family=family)


def check_family(service, path, model, *, staged=False):
    if not staged and str(path) != model["path"]:
        raise ValueError("Macro picks require the same d3plot source path used by query_entities")
    plan = service._result_plan(str(path))
    expected = [(str(path) + item["suffix"], item["sha256"]) for item in model["family"]]
    with service._guard():
        snapshot = plan.capture()
    if [(r["path"], r["sha256"]) for r in snapshot.records] != expected:
        label = "Staged macro pick" if staged else "Macro pick"
        raise ValueError(f"{label} d3plot family changed")
    return snapshot


def _canonical(value):
    return json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":"))


def recheck(service, model, selectors, picks, receipts):
    path = service._result_source(model["path"])
    snapshot = check_family(service, path, model)
    with service._guard(), reading_family(path, snapshot=snapshot) as reader:
        db = reader.open(state_array_filter=["timesteps"], buffered_reading=True)
        _, node_ids, xyz, parts, scope, tables = result_geometry(db, "reference")
        for name, selector in selectors.items():
            result = receipts[name]
            selected = select_result(selector, node_ids, xyz, tables, parts)
            if selected.tolist() != [picks[name]["entity_id"]]:
                raise ValueError("Macro pick Selector no longer identifies the recorded entity: " + name)
            warnings = missing_links(parts)
            rows = _describe(selector.entity_type, selected, node_ids, xyz, tables, parts, {}, warnings)
            if (
                _canonical(result.data["entities"]) != _canonical(rows)
                or result.data.get("part_id_scope") != scope
                or tuple(sorted(warnings)) != result.warnings
            ):
                raise ValueError("Macro pick d3plot geometry or metadata warnings changed: " + name)
            picks[name].update(query_status=result.status, warnings=list(result.warnings))
    return dict(model=model, picks=picks)
