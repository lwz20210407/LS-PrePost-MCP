"""Bind a single checked reference entity per A05 pick, never a GUI or result index."""

import hashlib
import json
import re

from .core.contracts import JobResult, Selector
from .native_macros import NAME, REFERENCE, syntax_error


def check_model(service, path, model, *, staged=False):
    if model.get("source_kind") == "d3plot":
        from .result_macro_picks import check_family

        check_family(service, path, model, staged=staged)
        return
    if not staged and str(path) != model["path"]:
        raise ValueError("Macro picks require the same keyword model path used by query_entities")
    with path.open("rb") as source:
        actual = hashlib.file_digest(source, "sha256").hexdigest()
    if actual != model["sha256"]:
        raise ValueError("Staged macro pick model changed" if staged else "Macro pick model changed")


def _receipt(jobs, job_id):
    if not isinstance(job_id, str) or not re.fullmatch("[0-9a-f]{32}", job_id):
        raise ValueError("Macro picks require query_entities job IDs")
    try:
        record = jobs.get(job_id)
        result = JobResult.model_validate(record["result"])
        params = record["parameters"]
        source = params["path"]
        source_kind = params["source_kind"]
        selector = Selector.model_validate(params["selector"])
        if source_kind == "d3plot":
            from .result_macro_picks import result_identity

            model = result_identity(record, result, selector)
        else:
            entry, = record["inputs"]
            digest = entry["sha256"]
            if not (source_kind == "keyword" and entry["path"] == source and isinstance(source, str)
                    and isinstance(digest, str) and re.fullmatch("[a-f0-9]{64}", digest)
                    and result.status == "succeeded" and result.backend == "keyword-engine"
                    and result.stage == "execution" and not result.warnings
                    and [(c.name, c.status, c.required) for c in result.checks] ==
                    [("input_bytes_unchanged", "passed", True), ("requested_properties", "passed", True)]):
                raise ValueError("Macro picks require a successful checked keyword query_entities job")
            model = dict(path=source, sha256=digest)
    except (KeyError, OSError, TypeError, ValueError) as exc:
        raise ValueError("Expected a query_entities job on one flat keyword model or d3plot family") from exc
    if not (record.get("action") == result.operation == "query_entities"
            and record.get("job_id") == result.job_id == job_id
            and record.get("status") == result.status and result.error is None):
        raise ValueError("Macro picks require a checked query_entities job")
    data = result.data
    if not (source_kind == data.get("source_kind")
            and data.get("configuration") == selector.configuration == "reference"
            and data.get("validity") == selector.validity == "all"
            and params.get("state") is data.get("state") is selector.state is None
            and params.get("quantity") is params.get("stored_point") is None and data.get("read_only") is True):
        raise ValueError("Macro picks require reference geometry with no state or field")
    rows = data.get("entities")
    if not (type(data.get("count")) is int and data["count"] == 1 and isinstance(rows, list)
            and len(rows) == 1 and isinstance(rows[0], dict)):
        raise ValueError("Each macro pick requires exactly one entity; refine the Selector")
    uid = rows[0].get("entity_id")
    kind = selector.entity_type
    if not (kind in {"node", "part", "shell", "solid"} and data.get("entity_type") == rows[0].get("entity_type") == kind
            and type(uid) is int and 1 <= uid <= 2_000_000_000):
        raise ValueError("Invalid macro pick entity identity")
    return model, selector, dict(job_id=job_id, entity_type=kind, entity_id=uid), result


def bind_jobs(service, jobs, parameters):
    """Re-evaluate each recorded selector once against the same immutable input identity."""
    from .domain.model.deck import KeywordDeck

    if not isinstance(jobs, dict) or not 1 <= len(jobs) <= 100:
        raise ValueError("Expected 1 to 100 named macro pick jobs")
    model, picks, selectors, receipts = None, {}, {}, {}
    for name, job_id in jobs.items():
        if not isinstance(name, str) or not re.fullmatch(NAME, name) or name in parameters:
            raise ValueError("Macro pick names must be valid and separate from literal parameters")
        identity, selectors[name], picks[name], receipts[name] = _receipt(service.jobs, job_id)
        if model is not None and model != identity:
            raise ValueError("All macro picks must use the same keyword model or d3plot family and revision")
        model = identity
    if model.get("source_kind") == "d3plot":
        from .result_macro_picks import recheck

        return recheck(service, model, selectors, picks, receipts)
    path = service.settings.input_path(model["path"])
    check_model(service, path, model)
    service.settings.check_keyword_includes(path)
    deck = KeywordDeck.load(path)
    if deck.includes or len(deck.files) != 1 or hashlib.sha256(deck.main.original).hexdigest() != model["sha256"]:
        raise ValueError("Macro picks require one unchanged flattened keyword model")
    _recheck_keyword(deck, selectors, picks, receipts)
    check_model(service, path, model)
    return dict(model=model, picks=picks)


def _recheck_keyword(deck, selectors, picks, receipts):
    from .entity_query import _describe, _keyword_geometry, _keyword_selection, _mark_triangles

    def canonical(rows):
        return json.dumps(rows, sort_keys=True, allow_nan=False, separators=(",", ":"))

    cache = {}
    warnings = set()
    for name, selector in selectors.items():
        kind = selector.entity_type
        if kind not in cache:
            cache[kind] = _keyword_geometry(deck, kind, warnings)
        node_ids, xyz, tables, parts, definitions, triangles, omitted = cache[kind]
        selected = _keyword_selection(deck, selector, tables, definitions, omitted, warnings)
        if selected.tolist() != [picks[name]["entity_id"]]:
            raise ValueError("Macro pick Selector no longer identifies the recorded entity: " + name)
        rows = _describe(kind, selected, node_ids, xyz, tables, parts, definitions, warnings)
        if kind == "shell":
            _mark_triangles(rows, tables["shell"][0], triangles)
        if warnings or canonical(rows) != canonical(receipts[name].data["entities"]):
            raise ValueError("Macro pick keyword geometry or ownership changed: " + name)


def verify_domains(binding, macro, code):
    domains = {"node": "node", "shell": "element", "solid": "element", "part": "part"}
    for name, pick in binding["picks"].items():
        if macro["pick_domains"].get(name) != domains[pick["entity_type"]]:
            raise ValueError("Macro pick must match its declared (n/e/p) domain: " + name)

    # The (e) suffix denotes any supported element. A typed genselect command
    # also fixes the source family. Its target may differ (e.g. shell add part).
    # compile_macro has checked line breaks and selected exactly one block.
    first, last = macro["first_line"], macro["last_line"]
    for number, line in enumerate(code.splitlines()[first:last - 1], first + 1):
        words = line.split(None, 4)
        if len(words) != 5 or words[0].lower() != "genselect" or words[2].lower() not in {"add", "delete", "remove"}:
            continue
        source = words[3].lower()
        if source not in {"node", "part", "shell", "solid", "beam", "tshell"}:
            continue
        for reference in REFERENCE.finditer(words[4]):
            name = reference[1] or reference[2]
            pick = binding["picks"].get(name)
            if pick is not None and pick["entity_type"] != source:
                raise syntax_error(
                    number, f"{words[0].lower()} requires {source}, but macro pick {name} identifies {pick['entity_type']}"
                )
