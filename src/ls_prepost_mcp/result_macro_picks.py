"""Verify a d3plot reference family and any explicit keyword sets used for macro picks."""

import hashlib
import json
import re
from pathlib import Path

from .domain.results import lasso_backend as lb
from .domain.results.family import reading_family
from .entity_query import _describe
from .paired_sets import bind_sets, has_sets
from .result_entities import missing_links, result_geometry, select_result


def result_identity(record, result, selector):
    """G04 lacks keyword material links. Recheck the complete geometric part of the receipt."""
    inputs = record["inputs"]
    source = record["parameters"]["path"]
    data = result.data
    checks = [("input_bytes_unchanged", "passed", True), ("requested_properties", "missing", True)]
    paired = has_sets(selector.predicate)
    if paired:
        checks.append(("paired_reference_mesh", "passed", True))
    elif "paired_keyword" in data or "keyword_model" in record["parameters"]:
        raise ValueError("Unexpected keyword companion for a d3plot macro pick")
    if not (
        isinstance(inputs, list)
        and inputs
        and isinstance(source, str)
        and source
        and result.status == "partial"
        and result.stage == "execution"
        and result.backend == lb.backend()
        and result.warnings
        and [(c.name, c.status, c.required) for c in result.checks] == checks
        and data.get("predicate") == selector.predicate.model_dump(mode="json")
        and data.get("state_time") is None
        and data.get("stored_point") is None
        and data.get("material_scope") == "unknown keyword user IDs"
    ):
        raise ValueError("Expected a checked reference d3plot query_entities job")
    model = dict(source_kind="d3plot", path=source)
    if paired:
        companion = data["paired_keyword"]
        count = companion["files"]
        if type(count) is not int or not 0 < count < len(inputs):
            raise ValueError("Incomplete companion files for a d3plot macro pick")
        inputs, paired_inputs = inputs[:-count], inputs[-count:]
        if not (
            record["parameters"]["keyword_model"] == companion["path"] == paired_inputs[0]["path"]
            and companion["sha256"] == paired_inputs[0]["sha256"]
            and all(isinstance(item["path"], str) and item["path"] and set(item) == {"path", "sha256"}
                    and isinstance(item["sha256"], str) and re.fullmatch("[a-f0-9]{64}", item["sha256"])
                    for item in paired_inputs)
        ):
            raise ValueError("Inconsistent d3plot macro pick companion identity")
        model["paired_inputs"] = paired_inputs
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
    return dict(model, family=family)


def _checked_sources(service, path, model, staged):
    from .domain.model import KeywordDeck

    if not staged and str(path) != model["path"]:
        raise ValueError("Macro picks require the same d3plot source path used by query_entities")
    plan = service._result_plan(str(path))
    expected = [(str(path) + item["suffix"], item["sha256"]) for item in model["family"]]
    with service._guard():
        snapshot = plan.capture()
    if [(r["path"], r["sha256"]) for r in snapshot.records] != expected:
        label = "Staged macro pick" if staged else "Macro pick"
        raise ValueError(f"{label} d3plot family changed")
    deck = None
    if "paired_inputs" in model:
        # The companion supplies set membership only. Do not stage it as a native input.
        pinned = model["paired_inputs"]
        source = service.settings.input_path(pinned[0]["path"])
        with service._guard():
            service.settings.native_keyword_report(source)
            deck = KeywordDeck.load(source)
        actual = [dict(path=str(f.path), sha256=hashlib.sha256(f.original).hexdigest()) for f in deck.files.values()]
        if pinned != actual or {file.path for file in deck.files.values()}.intersection(Path(p) for p, _ in expected):
            raise ValueError("Paired keyword macro pick input changed or overlaps the d3plot family")
    return snapshot, deck


def check_family(service, path, model, *, staged=False):
    return _checked_sources(service, path, model, staged)[0]


def _canonical(value):
    return json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":"))


def recheck(service, model, selectors, picks, receipts):
    path = service._result_source(model["path"])
    snapshot, deck = _checked_sources(service, path, model, False)
    with service._guard(), reading_family(path, snapshot=snapshot) as reader:
        db = reader.open(state_array_filter=["timesteps"], buffered_reading=True)
        arrays, node_ids, xyz, parts, scope, tables = result_geometry(db, "reference")
        for name, selector in selectors.items():
            result = receipts[name]
            effective = selector
            if deck is None:
                warnings = missing_links(parts)
            else:
                effective, paired = bind_sets(selector, deck, arrays, node_ids, parts, tables)
                inputs = model["paired_inputs"]
                paired.update(inputs[0], files=len(inputs))
                if _canonical(paired) != _canonical(result.data.get("paired_keyword")):
                    raise ValueError("Macro pick paired mesh or set membership changed: " + name)
                warnings = {"Paired keyword supplies sets only; material/section links remain unconfirmed"}
            selected = select_result(effective, node_ids, xyz, tables, parts)
            if selected.tolist() != [picks[name]["entity_id"]]:
                raise ValueError("Macro pick Selector no longer identifies the recorded entity: " + name)
            rows = _describe(selector.entity_type, selected, node_ids, xyz, tables, parts, {}, warnings)
            if (
                _canonical(result.data["entities"]) != _canonical(rows)
                or result.data.get("part_id_scope") != scope
                or tuple(sorted(warnings)) != result.warnings
            ):
                raise ValueError("Macro pick d3plot geometry or metadata warnings changed: " + name)
            picks[name].update(query_status=result.status, warnings=list(result.warnings))
    return dict(model=model, picks=picks)
