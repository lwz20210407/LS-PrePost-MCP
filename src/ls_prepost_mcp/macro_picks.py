"""Bind a single checked reference entity per A05 pick, never a GUI or result index."""

import hashlib
import re

from .core.contracts import JobResult, Selector
from .native_macros import NAME


def check_model(path, model, *, staged=False):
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
        model, = record["inputs"]
        source = model["path"]
        digest = model["sha256"]
        selector = Selector.model_validate(params["selector"])
    except (KeyError, OSError, TypeError, ValueError) as exc:
        raise ValueError("Expected a query_entities job on one flat keyword model") from exc
    if not (record.get("action") == result.operation == "query_entities"
            and record.get("job_id") == result.job_id == job_id
            and record.get("status") == result.status == "succeeded"
            and result.backend == "keyword-engine" and not result.warnings and result.error is None
            and params.get("path") == source and isinstance(source, str)
            and isinstance(digest, str) and re.fullmatch("[a-f0-9]{64}", digest)
            and {c.name for c in result.checks if c.status == "passed"} >=
            {"input_bytes_unchanged", "requested_properties"}):
        raise ValueError("Macro picks require a successful checked keyword query_entities job")
    data = result.data
    if not (params.get("source_kind") == data.get("source_kind") == "keyword"
            and data.get("configuration") == selector.configuration == "reference"
            and data.get("validity") == selector.validity == "all"
            and params.get("state") is data.get("state") is selector.state is None
            and params.get("quantity") is None and data.get("read_only") is True):
        raise ValueError("Macro picks require reference keyword entities")
    rows = data.get("entities")
    if not (type(data.get("count")) is int and data["count"] == 1 and isinstance(rows, list)
            and len(rows) == 1 and isinstance(rows[0], dict)):
        raise ValueError("Each macro pick requires exactly one entity; refine the Selector")
    uid = rows[0].get("entity_id")
    kind = selector.entity_type
    if not (kind in {"node", "part", "shell", "solid"} and data.get("entity_type") == rows[0].get("entity_type") == kind
            and type(uid) is int and 1 <= uid <= 2_000_000_000):
        raise ValueError("Invalid macro pick entity identity")
    return dict(path=source, sha256=digest), selector, dict(job_id=job_id, entity_type=kind, entity_id=uid)


def bind_jobs(service, jobs, parameters):
    """Re-evaluate each recorded selector once against the same immutable input identity."""
    from .domain.model.deck import KeywordDeck
    from .domain.model.selectors import resolve

    if not isinstance(jobs, dict) or not 1 <= len(jobs) <= 100:
        raise ValueError("Expected 1 to 100 named macro pick jobs")
    model, picks, selectors = None, {}, {}
    for name, job_id in jobs.items():
        if not isinstance(name, str) or not re.fullmatch(NAME, name) or name in parameters:
            raise ValueError("Macro pick names must be valid and separate from literal parameters")
        identity, selectors[name], picks[name] = _receipt(service.jobs, job_id)
        if model is not None and model != identity:
            raise ValueError("All macro picks must use the same keyword model and revision")
        model = identity
    path = service.settings.input_path(model["path"])
    check_model(path, model)
    service.settings.check_keyword_includes(path)
    deck = KeywordDeck.load(path)
    if deck.includes or len(deck.files) != 1 or hashlib.sha256(deck.main.original).hexdigest() != model["sha256"]:
        raise ValueError("Macro picks require one unchanged flattened keyword model")
    for name, selector in selectors.items():
        if resolve(deck, selector).tolist() != [picks[name]["entity_id"]]:
            raise ValueError("Macro pick Selector no longer identifies the recorded entity: " + name)
    check_model(path, model)
    return dict(model=model, picks=picks)


def verify_domains(binding, macro):
    domains = {"node": "node", "shell": "element", "solid": "element", "part": "part"}
    for name, pick in binding["picks"].items():
        if macro["pick_domains"].get(name) != domains[pick["entity_type"]]:
            raise ValueError("Macro pick must match its declared (n/e/p) domain: " + name)
