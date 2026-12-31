"""Replay a digest-pinned six-category case set through both MCP profiles.

Run from a trusted checkout. Emit only opaque ranking commitments and aggregate
scores. Keep internal manifests, logs and identifiers local. Starts Python MCP
workers in fresh workspaces; no LS-PrePost installation is required.
"""

import argparse
import asyncio
import hashlib
import json
import math
import os
import re
import sqlite3
import sys
from collections import Counter
from contextlib import closing
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from ls_prepost_mcp.knowledge_index import API_TOKENIZATION, CATEGORIES
from tools.evaluate_knowledge import expected_match

ROOT = Path(__file__).resolve().parents[1]
PROFILES = ("full", "compact")
SELECTORS = frozenset(("title", "locator", "field", "text", "source_id"))


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def commitment(data):
    payload = json.dumps(data, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf8")).hexdigest()


def _unique(pairs):
    require(len(pairs) == len(dict(pairs)), "Duplicate JSON keys")
    return dict(pairs)


def cases_from(data, expected_sha):
    require(
        0 < len(data) <= 4 * 1024**2 and hashlib.sha256(data).hexdigest() == expected_sha,
        "Case file digest or size mismatch",
    )
    cases = json.loads(data, object_pairs_hook=_unique)
    require(type(cases) is list and 6 <= len(cases) <= 500, "Expected a bounded six-category case array")
    seen = set()
    for case in cases:
        required = {"id", "query", "category"}
        require(
            type(case) is dict
            and (
                required < case.keys() <= required | SELECTORS
                or case.keys() == required | {"basis", "expected"}
            )
            and all(type(v) is str and v.strip() and len(v) <= 1000 for v in case.values()),
            "Each case needs a query, category, ID and nonempty reference selectors",
        )
        require(
            re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,79}", case["id"])
            and case["id"].casefold() not in seen,
            "Expected unique portable case IDs",
        )
        if case["category"] == "scripting_api":
            case["category"] = "api"
        if "expected" in case:
            require(identifier_format(case["category"], case["expected"]), "Invalid reference identifier")
        seen.add(case["id"].casefold())
    require({c["category"] for c in cases} == CATEGORIES, "Exactly six categories are required")
    return cases


def identifier_format(category, expected):
    patterns = {
        "command": r"[a-zA-Z][a-zA-Z_0-9-]*(?: [a-zA-Z_0-9-]+)*",
        "api": r"[a-zA-Z_][a-zA-Z_0-9]*(?:\.[a-zA-Z_][a-zA-Z_0-9]*)*",
        "keyword": r"\*[A-Za-z0-9_/-]+\.[A-Za-z_][A-Za-z_0-9]*",
        "user_guide": r"[0-9]+(?:\.[0-9]+)+ [^\r\n]+",
        "recipe": r"(?:model:)?[A-Za-z0-9_-]+",
        "known_issue": r"KI-[0-9]+",
    }
    return category in patterns and re.fullmatch(patterns[category], expected)


def identifier_match(category, expected, row):
    """Score only the returned reference. Never search other pages to rescue a miss."""
    if category == "keyword":
        card, field = expected.split(".")
        shape = row.get("keyword_field", {})
        return (shape.get("entity_key", "").upper(), shape.get("field", "").upper()) == (
            card.upper(),
            field.upper(),
        )
    if category == "recipe":
        url = row["locator"]
        return (
            url == "repo://src/ls_prepost_mcp/data/model_recipes.json#" + expected
            if expected.startswith("model:")
            else url == f"repo://src/ls_prepost_mcp/native/recipes/{expected}/recipe.yaml"
        )
    if category == "known_issue":
        return bool(re.match(re.escape(expected) + r"(?![A-Za-z0-9_-])", row["title"]))
    displayed = row["title"] + "\n" + row["snippet"]
    if category == "api":
        return bool(re.search(r"(?<![A-Za-z0-9_])" + re.escape(expected) + r"(?![A-Za-z0-9_])", displayed))
    if category == "command":
        prefix = r"[ \t]+".join(map(re.escape, expected.split()))
        return bool(re.search(r"^[ \t]*" + prefix + r"(?=[ \t\r\n]|$)", displayed, re.I | re.M | re.ASCII))
    number, name = expected.split(" ", 1)
    heading = re.escape(number) + r"\.?[ \t]+" + r"[ \t]+".join(map(re.escape, name.split()))
    return bool(re.search(r"(?<![0-9.])" + heading + r"(?![A-Za-z0-9_])", displayed, re.I | re.ASCII))


def matched(case, row):
    if "expected" in case:
        return identifier_match(case["category"], case["expected"], row)
    if "source_id" in case and case["source_id"] != row["source_id"]:
        return False
    return not (case.keys() & (SELECTORS - {"source_id"})) or expected_match(case, row)


def check_reference(db, row, category, include_private):
    source = db.execute("SELECT * FROM documents WHERE id=?", (row["id"],)).fetchone()
    require(
        source
        and row["category"] == category
        and all(
            source[k] == row[k]
            for k in (
                "source_id",
                "category",
                "version",
                "title",
                "locator",
                "license",
                "visibility",
                "sha256",
            )
        )
        and hashlib.sha256(source["text"].encode()).hexdigest() == row["sha256"]
        and row["snippet"] in source["text"],
        "Reference does not match the pinned index",
    )
    require(
        row["evidence_level"] in ("source_example", "documented", "native_verified")
        and row["status"] == "reference_unverified"
        and row["executable"] is False,
        "Unexpected execution or evidence attribution",
    )
    private = source["visibility"] == "private"
    require(row["private"] is private and (include_private or not private), "Unexpected private reference")
    field = db.execute(
        "SELECT field,entity_key FROM keyword_fields WHERE document_id=?", (row["id"],)
    ).fetchone()
    if field:
        require(
            all(row["keyword_field"][k] == field[k] for k in ("field", "entity_key")),
            "Field identity mismatch",
        )
    else:
        require(
            "keyword_field" not in row
            and source["line_start"] == row["line_start"]
            and source["line_end"] == row["line_end"],
            "Reference location mismatch",
        )


def score(case, payload, db, include_private):
    diagnostics, rows = payload["diagnostics"], payload["result"]
    require(
        (
            diagnostics["schema_version"] == 2
            and diagnostics["index_tokenization"] == API_TOKENIZATION
            and diagnostics["search_executed"] is True
        )
        or (
            diagnostics["search_executed"] is False
            and diagnostics.get("reason") == "no_searchable_terms"
            and rows == []
        ),
        "No verified v2 index search",
    )
    require(
        type(rows) is list and len(rows) <= 3 and len({r["id"] for r in rows}) == len(rows),
        "Expected at most three distinct references",
    )
    ranking = []
    for n, row in enumerate(rows, 1):
        check_reference(db, row, case["category"], include_private)
        require(type(row["rank"]) in (int, float) and math.isfinite(row["rank"]), "Missing finite score")
        ranking.append(
            dict(
                position=n,
                match=matched(case, row),
                private=row["private"],
                reference_sha256=commitment(row),
                document_id=row["id"],
                score=row["rank"],
            )
        )
    first = next((item["position"] for item in ranking if item["match"]), None)
    return dict(
        id=case["id"],
        category=case["category"],
        first_correct_rank=first,
        ranking=ranking,
        search_executed=diagnostics["search_executed"],
        diagnostics_sha256=commitment(diagnostics),
    )


def summarize(cases, rows):
    require(
        len(rows) == len(cases)
        and [(r["id"], r["category"]) for r in rows] == [(c["id"], c["category"]) for c in cases],
        "Case IDs, categories or order changed",
    )
    for row in rows:
        items = row["ranking"]
        require(
            len(items) <= 3
            and len({item["document_id"] for item in items}) == len(items)
            and len({item["reference_sha256"] for item in items}) == len(items)
            and all(
                item["position"] == n
                and type(item["match"]) is bool
                and type(item["score"]) in (int, float)
                and math.isfinite(item["score"])
                and re.fullmatch(r"[0-9a-f]{64}", item["document_id"])
                and type(item["private"]) is bool
                and re.fullmatch(r"[0-9a-f]{64}", item["reference_sha256"])
                for n, item in enumerate(items, 1)
            ),
            "Invalid ranking",
        )
        correct = next((item["position"] for item in items if item["match"]), None)
        require(row["first_correct_rank"] == correct, "Hit is inconsistent with ranked results")

    def group(group_rows):
        ranks = Counter(r["first_correct_rank"] for r in group_rows)
        return dict(
            queries=len(group_rows),
            hits_at_3=len(group_rows) - ranks[None],
            hits_at_1=ranks[1],
            first_at_2=ranks[2],
            first_at_3=ranks[3],
            no_results=sum(not r["ranking"] for r in group_rows),
            unsearched=sum(not r["search_executed"] for r in group_rows),
            references=sum(len(r["ranking"]) for r in group_rows),
            private_references=sum(item["private"] for r in group_rows for item in r["ranking"]),
        )

    return dict(
        **group(rows),
        categories={cat: group([r for r in rows if r["category"] == cat]) for cat in sorted(CATEGORIES)},
        ordered_results_sha256=commitment(rows),
    )


async def replay(profile, source, index, directory, cases):
    directory.mkdir()
    env = {key: v for key, v in os.environ.items() if not key.startswith("LSPP_")}
    env.update(
        PYTHONPATH=os.pathsep.join(map(str, [source / "src", source])),
        LSPP_TOOL_PROFILE=profile,
        LSPP_WORKSPACE=str(directory),
        LSPP_KNOWLEDGE_INDEX=str(index),
    )
    server = StdioServerParameters(
        command=sys.executable, args=["-B", "-m", "ls_prepost_mcp.server"], env=env, cwd=str(source)
    )
    results = {}
    with (
        (directory / "server.log").open("x", encoding="utf8") as log,
        closing(sqlite3.connect(index.as_uri() + "?mode=ro", uri=True)) as db,
    ):
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        async with (
            stdio_client(server, errlog=log) as (reader, writer),
            ClientSession(reader, writer) as session,
        ):
            await session.initialize()
            for include_private in (False, True):
                key = "with_external" if include_private else "public"
                rows = []
                for case in cases:
                    op = "search_docs"
                    args = dict(query=case["query"], category=case["category"], limit=3)
                    if include_private:
                        args["include_private"] = True
                    if profile == "compact":
                        op, args = (
                            "lspp_run_operation",
                            dict(operation=op, arguments=args, execution="direct"),
                        )
                    response = await asyncio.wait_for(session.call_tool(op, args), timeout=60)
                    require(
                        not response.isError and response.structuredContent is not None,
                        "MCP search failed for " + case["id"],
                    )
                    require(index.name not in response.model_dump_json(), "Internal path leaked into search")
                    rows.append(score(case, response.structuredContent, db, include_private))
                results[key] = rows
    require(not list(directory.rglob("job.json")), "Unexpected native job during search")
    return results


async def run(source, index, cases_file, directory, index_sha, cases_sha):
    source, index, cases_file = (p.resolve(strict=True) for p in (source, index, cases_file))
    require((source / "src/ls_prepost_mcp/server.py").is_file(), "Expected a trusted source checkout")
    require(digest(index) == index_sha, "Index digest mismatch")
    cases = cases_from(cases_file.read_bytes(), cases_sha)
    directory = directory.absolute()
    directory.mkdir(parents=True)
    results = {}
    for profile in PROFILES:
        result = await replay(profile, source, index, directory / profile, cases)
        (directory / f"{profile}.json").write_text(
            json.dumps(result, indent=2) + "\n", encoding="utf8", newline="\n"
        )
        results[profile] = result
    require(results["full"] == results["compact"], "MCP profiles returned different rankings or diagnostics")
    require(
        digest(index) == index_sha and digest(cases_file) == cases_sha, "Inputs changed during evaluation"
    )
    summary = dict(
        index_sha256=index_sha,
        cases_sha256=cases_sha,
        evaluator_sha256=digest(Path(__file__)),
        matcher_sha256=digest(Path(sys.modules[expected_match.__module__].__file__)),
        profiles=list(PROFILES),
        calls_per_profile=2 * len(cases),
        method="search_docs",
        limit=3,
        profiles_agree=True,
        modes={key: summarize(cases, rows) for key, rows in results["full"].items()},
    )
    require(summary["modes"]["public"]["private_references"] == 0, "External sources exposed by default")
    (directory / "summary.json").write_text(
        json.dumps(summary, indent=2) + "\n", encoding="utf8", newline="\n"
    )
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=ROOT)
    parser.add_argument("--index", type=Path, required=True)
    parser.add_argument("--cases", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True, help="Fresh local directory")
    parser.add_argument("--index-sha256", required=True)
    parser.add_argument("--cases-sha256", required=True)
    args = parser.parse_args()
    result = asyncio.run(
        run(args.source, args.index, args.cases, args.output, args.index_sha256, args.cases_sha256)
    )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
