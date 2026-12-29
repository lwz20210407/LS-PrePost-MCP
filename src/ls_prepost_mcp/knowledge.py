"""Curated source and capability records, never treated as executable code."""
import csv
import hashlib
import json
import os
from functools import lru_cache
from pathlib import Path


def _catalog_entry(row):
    """Version a legacy reference by its own content, never by a guessed build."""
    digest = hashlib.sha256(json.dumps(row, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    return dict(row, source_id=row["id"], locator=row["url"], version="sha256:" + digest,
                version_scope="Indexed record only. Software version not asserted.",
                evidence_level="documented", evidence_scope="Curated reference only.")


@lru_cache(maxsize=1)
def _command_examples():
    """A catalog heading alone cannot establish the presence of a code example."""
    from .knowledge_commands import documents
    from .knowledge_index import Document

    try:
        return frozenset((doc.source_id, doc.title, doc.locator, doc.version, doc.line_start, doc.line_end,
                          hashlib.sha256(doc.text.encode()).hexdigest())
                         for doc in documents(Path(__file__).resolve().parents[2], Document))
    except (OSError, TypeError):
        # Source can be absent in installed distributions.
        return frozenset()


def records() -> list[dict]:
    return json.loads(Path(__file__).with_name("data").joinpath("sources.json").read_text(encoding="utf-8"))


def search_knowledge(query: str, limit: int = 10, include_private: bool = False, category: str | None = None) -> list[dict]:
    """Search LSPP_KNOWLEDGE_INDEX when configured; private records require explicit opt-in. Configured-index queries preserve separate diagnostics even when no reference matches."""
    if not query.strip() or not 1 <= limit <= 50:
        raise ValueError("Provide a query and limit 1..50")
    configured = os.environ.get("LSPP_KNOWLEDGE_INDEX")
    if configured:
        from .knowledge_index import search_index
        rows = search_index(configured, query, limit=limit, include_private=include_private, category=category)
        return _reference_evidence(rows)
    if include_private or category is not None:
        raise ValueError("Configure LSPP_KNOWLEDGE_INDEX for categorized/private document search")
    words = query.casefold().split()
    ranked = []
    for record in records():
        haystack = json.dumps(record, ensure_ascii=False).casefold()
        score = sum(word in haystack for word in words)
        if score:
            ranked.append((score, record))
    return [_catalog_entry(r) for _, r in sorted(ranked, key=lambda row: row[0], reverse=True)[:limit]]


def list_capabilities() -> dict:
    return json.loads(Path(__file__).with_name("data").joinpath("capabilities.json").read_text(encoding="utf-8"))


def search_commands(query: str, limit: int = 20) -> list[dict]:
    """Search the attributed Apache-2.0 command catalog; rows are not executable validation."""
    if not query.strip() or not 1 <= limit <= 100:
        raise ValueError("Provide a query and limit 1..100")
    path = Path(__file__).with_name("data") / "commands.tsv"
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    tokens = query.casefold().split()
    scored = []
    for number, row in enumerate(rows, 2):
        score = sum(t in " ".join(str(v) for v in row.values()).casefold() for t in tokens)
        if score:
            reference = _catalog_entry(dict(row, id="library-cfile-support",
                                           url="repo://src/ls_prepost_mcp/data/commands.tsv"))
            reference.update(line_start=number, line_end=number,
                             status="reference_unverified", source="library-cfile-support")
            scored.append((score, reference))
    return [row for _, row in sorted(scored, key=lambda pair: pair[0], reverse=True)[:limit]]


def search_workflows(query: str, limit: int = 10) -> list[dict]:
    """Find a Chinese or English workflow plan for macro node picks, contact/section forces, peak solid triaxiality or Block Mesher, followed by matching tutorials. Plans describe repository examples. No execution or automatic parameter binding."""
    from .automation.workflow_plans import workflow_plan

    if not query.strip() or not 1 <= limit <= 50:
        raise ValueError("Provide a query and limit 1..50")
    items = json.loads(Path(__file__).with_name("data").joinpath("workflows.json").read_text(encoding="utf-8"))
    tokens = query.casefold().split()
    ranked = [(sum(t in json.dumps(r, ensure_ascii=False).casefold() for t in tokens), r) for r in items]
    plan = workflow_plan(query)
    results = [plan] if plan else []
    results.extend(_catalog_entry(r) for score, r in sorted(ranked, key=lambda p: p[0], reverse=True) if score)
    return results[:limit]


def search_docs(query: str, category: str | None = None, limit: int = 10, include_private: bool = False) -> list[dict]:
    """Search command/API/keyword/guide/recipe/known-issue references in LSPP_KNOWLEDGE_INDEX; return source, version and scoped evidence level. Query/index diagnostics are separate from hit rows and survive empty results. Private text requires explicit opt-in."""
    from .knowledge_index import search_index

    configured=os.environ.get("LSPP_KNOWLEDGE_INDEX")
    if not configured:
        raise ValueError("Set LSPP_KNOWLEDGE_INDEX to an external schema-v2 reference index")
    if not isinstance(query,str) or not query.strip():
        raise ValueError("Provide a nonempty document query")
    results=search_index(configured,query,category=category,limit=limit,include_private=include_private)
    return _reference_evidence(results)


def _reference_evidence(results):
    """Use the same attribution rules for text search and structured field lookup."""
    from .knowledge_api import source_example

    for row in results:
        row.setdefault("query_expansion",[])
        if row["version"] in {"catalog", "unspecified"}:
            row["version"] = "sha256:" + row["sha256"]
            row["version_scope"] = "Indexed text only. Software version not asserted."
        if row["source_id"] == "model-recipe-registry" or row["locator"].startswith("keyword_docs://"):
            # Structured records are located by registry ID or card, not a file line.
            row.pop("line_start", None)
            row.pop("line_end", None)
        if row["source_id"] == "library-cfile-support" and "Who even knows?" in row["snippet"]:
            row["snippet"] = row["snippet"].replace("Who even knows?", "").strip()
            row["evidence_scope"] = "Command catalog entry without an explanation or local execution evidence."
        # A private text manifest supplies a category, not an authenticated execution record.
        # Structured provider fields have their own scoped attribution below.
        if row["visibility"] == "private" and "keyword_field" not in row:
            row.pop("recipe_verification", None)
            row["evidence_level"] = "documented"
            row["evidence_scope"] = "External reference only. No project source or native run was verified."
            continue
        row["evidence_level"]="source_example" if row["category"] == "recipe" else "documented"
        row.setdefault("evidence_scope", "Reference content without an execution result.")
        if row["category"] == "command" and row["license"] == "MIT":
            key = tuple(row[name] for name in ("source_id", "title", "locator", "version",
                                               "line_start", "line_end", "sha256"))
            if key in _command_examples():
                row["evidence_level"] = "source_example"
                row["evidence_scope"] = "Repository command builder or example. No execution claimed."
        if row["category"] == "api" and source_example(row):
            row["evidence_level"] = "source_example"
            row["evidence_scope"] = "Repository call site only. Source hash identifies code, not an LS-PrePost build."
        recipe=row.get("recipe_verification",{})
        verified=recipe.get("versions_verified",[])
        modes=recipe.get("execution_modes",{})
        if verified and recipe.get("l2_case") and any(
                state=="verified" and version in verified for values in modes.values()
                for version,state in values.items()):
            row["evidence_level"]="native_verified"
            row["evidence_scope"]="Recipe-reported verification only for listed versions and modes; not a current run"
            row["verification_attribution"]=row["source_id"]
        proof=row.get("keyword_field",{}).get("solver_status",{})
        if proof.get("evidence")=="verified":
            # Solver acceptance is distinct from LS-PrePost execution. Older
            # indices also inherited checks from unrelated cards by prefix.
            if proof.get("attribution") == "Claude keyword_docs provider":
                from .domain.model.keyword_docs import VERIFIED_R11

                exact = VERIFIED_R11.get(row["keyword_field"]["entity_key"])
                if not exact or proof.get("detail") != exact:
                    proof.update(evidence="documented", detail=None)
                    row["evidence_scope"] = "No exact solver record for this keyword. Rebuild the index."
                    continue
            row["evidence_scope"] = "Provider-reported solver acceptance only, not verification of every field or LS-PrePost."
            row["verification_attribution"] = proof.get("attribution")
    return results


def keyword_fields(keyword: str, field: str | None = None, limit: int = 20, include_private: bool = False) -> list[dict]:
    """Find indexed provider fields by literal keyword prefix and exact field/alias before limiting; exact keyword first, then stable card/column order. Includes source/version/evidence."""
    from .knowledge_index import search_index

    if not isinstance(keyword, str):
        raise ValueError("Provide a keyword name or prefix")
    key=keyword.strip().upper()
    if not key.startswith("*"):
        key="*"+key
    if not key[1:] or any(c not in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-/" for c in key[1:]):
        raise ValueError("Provide a keyword name or prefix")
    if isinstance(field, str):
        field = field.strip()
    if field is not None and (not isinstance(field, str) or not field.strip() or not all(c.isalnum() or c=="_" for c in field)):
        raise ValueError("Provide a field name")
    configured = os.environ.get("LSPP_KNOWLEDGE_INDEX")
    if not configured:
        raise ValueError("Set LSPP_KNOWLEDGE_INDEX to an external schema-v2 reference index")
    results = search_index(configured, key + (" " + field if field else ""), category="keyword",
                           limit=limit, include_private=include_private, keyword_filter=(key, field))
    return _reference_evidence(results)


def command_help(command: str, limit: int = 5, include_private: bool = False) -> list[dict]:
    """Retrieve attributed command syntax/examples; documentation alone does not certify a native version."""
    return search_docs(command,category="command",limit=limit,include_private=include_private)
