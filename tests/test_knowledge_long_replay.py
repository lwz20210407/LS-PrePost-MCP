"""Verify both exposed regression rounds against the distinct sealed first measurement."""

import hashlib
import json
from pathlib import Path

from tools.evaluate_knowledge_profiles import cases_from, summarize

ROOT = Path(__file__).resolve().parents[1]
DIR = ROOT / "docs/decisions/evidence/a10-prose-commands"
FIRST = DIR.parent / "a10-six-categories"


def sha(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def test_preserve_both_regressions_and_visibility():
    data = DIR / "observations.json"
    assert sha(data) == "2a9f0c6c8f1db1af134be3fb2347a202c528864a194e6a7a0d264545473a5bfc"
    record = json.loads(data.read_bytes())
    assert record["first_trial_sha256"] == sha(FIRST / "summary.json")
    first = json.loads((FIRST / "summary.json").read_bytes())
    rankings = json.loads((FIRST / "rankings.json").read_bytes())
    cases = cases_from((ROOT / "tests/data/a10_holdout_24.json").read_bytes(), first["cases_sha256"])
    for n, run in enumerate(record["runs"], 1):
        path = DIR / f"rankings-{n}.json"
        assert sha(path) == run["rankings_sha256"]
        summary = run["summary"]
        assert summary["profiles_agree"] and summary["calls_per_profile"] == 48
        for key in ("profiles", "evaluator_sha256", "cases_sha256", "matcher_sha256", "limit", "method"):
            assert summary[key] == first[key]
        assert run["smoke"] == dict(queries=20, hits=18 + n, calls_per_profile=37, profiles_equal=True)
        assert run["documents"] == sum(run["categories"].values()) == {1: 68602, 2: 68572}[n]
        for mode, rows in json.loads(path.read_bytes()).items():
            stats = summarize(cases, rows)
            assert stats == summary["modes"][mode]
            assert stats["hits_at_3"] == {"public": 8, "with_external": 10}[mode]
            assert mode == "with_external" or stats["private_references"] == 0
            correct = {r["id"] for r in rows if r["first_correct_rank"]}
            before = {r["id"] for r in rankings[mode] if r["first_correct_rank"]}
            assert sorted(correct - before) == run["changes_from_first"][mode]["gained"]
            assert sorted(before - correct) == run["changes_from_first"][mode]["lost"] == []
        history = run["history"]
        assert sum(row["queries"] for row in history.values()) == 98
        assert sum(row["before"] for row in history.values()) == 63
        assert sum(row["after"] for row in history.values()) == {1: 61, 2: 63}[n]
        assert sum(len(row["lost"]) for row in history.values()) == {1: 2, 2: 0}[n]
