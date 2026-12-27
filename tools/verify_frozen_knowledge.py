"""Verify stored A10 rankings locally without exporting source text, identifiers or answers."""

import argparse
import hashlib
import json
import os
import re
import sqlite3
import sys
from collections import Counter
from contextlib import closing
from pathlib import Path


def load(path):
    return json.loads(path.read_bytes())


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def require(condition, description):
    if not condition:
        raise ValueError(description)


def compare(options):
    scorer = options.scorer.resolve(strict=True)
    source = options.source.resolve(strict=True)
    rankings = options.rankings.resolve(strict=True)
    folder = scorer / "docs/decisions/evidence"
    archive = folder / "a10-frozen-20"
    audit = load(archive / "audit.json")
    summary = load(archive / "summary.json")
    expected = load(folder / "a10-contact-endpoints-refresh/evidence.json")["product_source_identity"]
    require(len(expected) == 15 and len({x["path"] for x in expected}) == 15, "Missing source checks")
    for item in expected:
        raw = (source / item["path"]).read_bytes().replace(b"\r\n", b"\n")
        require(hashlib.sha256(raw).hexdigest() == item["sha256_lf"], "Retrieval source mismatch")
    for name, field in (
        ("evaluate_knowledge_profiles.py", "evaluator_sha256"),
        ("evaluate_knowledge.py", "matcher_sha256"),
    ):
        require(digest(scorer / "tools" / name) == summary[field], "Scoring script mismatch")
    index = options.index.resolve(strict=True)
    checks = {index: summary["index_sha256"], options.cases: summary["cases_sha256"]}
    for profile in ("full", "compact"):
        checks[rankings / (profile + ".json")] = audit["rankings_sha256"][profile]
    require(all(digest(p) == sha for p, sha in checks.items()), "Frozen input mismatch")
    original = load(rankings / "full.json")
    require(original == load(rankings / "compact.json"), "Profile mismatch")
    require(set(original) == {"public", "with_external"}, "Scope mismatch")
    sys.path[:0] = [str(source / "src"), str(scorer)]
    from ls_prepost_mcp.knowledge import search_docs
    from tools.evaluate_knowledge_profiles import cases_from, commitment, matched, score, summarize

    cases = cases_from(options.cases.read_bytes(), summary["cases_sha256"])
    require(len(cases) == 20 and all("expected" in c for c in cases), "Expected frozen identifiers")
    for mode, rows in original.items():
        require(summarize(cases, rows) == summary["modes"][mode], "Original score mismatch")
    os.environ["LSPP_KNOWLEDGE_INDEX"] = str(index)
    public = []
    by_category = {}
    with closing(sqlite3.connect(index.as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA query_only=ON")
        for ordinal, case in enumerate(cases):
            category = case["category"]
            pair = dict(category=category, language="zh" if re.search("[\u3400-\u9fff]", case["query"]) else "en")
            for mode in ("public", "with_external"):
                include = mode == "with_external"
                before = original[mode][ordinal]
                items = search_docs(case["query"], category=category, limit=3, include_private=include)
                now = score(case, {"diagnostics": items.diagnostics, "result": list(items)}, db, include)
                require(before == now, "Independent retrieval or citation mismatch")
                block = []
                for entry, hit in zip(items, now["ranking"], strict=True):
                    text = db.execute("SELECT text FROM documents WHERE id=?", (entry["id"],)).fetchone()[0]
                    complete = dict(entry, snippet=text)
                    extra = dict(private=hit["private"], match=hit["match"], full_match=matched(case, complete))
                    if category == "command":
                        prefix = r"[ \t]+".join(map(re.escape, case["expected"].split()))
                        pattern = r"(?<![a-z0-9_])" + prefix + r"(?![a-z0-9_-])"
                        extra["phrase_in_text"] = bool(
                            re.search(pattern, entry["title"] + "\n" + text, re.I | re.ASCII)
                        )
                    block.append(extra)
                pair[mode] = dict(
                    ranking=block,
                    searched=now["search_executed"],
                    first=now["first_correct_rank"],
                    receipt_sha256=commitment(before),
                )
            prior = original["public"][ordinal]["ranking"]
            after = original["with_external"][ordinal]["ranking"]
            pair["retained_public"] = sum(
                entry["document_id"] in {v["document_id"] for v in after} for entry in prior
            )
            state = ("retained" if pair["with_external"]["first"] else "lost") if pair["public"]["first"] else (
                "gained" if pair["with_external"]["first"] else "missed"
            )
            by_category.setdefault(category, Counter())[state] += 1
            if state == "lost":
                broad = search_docs(case["query"], category=category, limit=10, include_private=True)
                require(list(broad[:3]) == list(items), "Nonmonotone top-3 in expanded inspection")
                original_hits = {h["document_id"] for h in prior if h["match"]}
                pair["public_hit_positions_with_external_at_10"] = [
                    n for n, item in enumerate(broad, 1) if item["id"] in original_hits
                ]
            public.append(pair)
    for mode, groups in audit["language"].items():
        for lang, expected_score in groups.items():
            group = [p[mode] for p in public if p["language"] == lang]
            observed = dict(hits=sum(bool(v["first"]) for v in group), queries=len(group))
            require(observed == expected_score, "Language totals inconsistent")
    require(all(digest(p) == sha for p, sha in checks.items()), "Frozen files changed during check")
    return dict(
        verifier_sha256=digest(Path(__file__)),
        software=audit["software"],
        summary_sha256=digest(archive / "summary.json"),
        ranking_digests=audit["rankings_sha256"],
        cases_sha256=summary["cases_sha256"],
        index_sha256=summary["index_sha256"],
        category_transitions=by_category,
        pairs=public,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "scorer", "index", "cases", "rankings", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    require(sys.flags.isolated and sys.dont_write_bytecode, "Use python -I -B")
    result = compare(args)
    with args.output.open("x", encoding="utf8", newline="\n") as stream:
        json.dump(result, stream, sort_keys=True, indent=2)
        stream.write("\n")
    print("A10", digest(args.output), result["category_transitions"])


if __name__ == "__main__":
    main()
