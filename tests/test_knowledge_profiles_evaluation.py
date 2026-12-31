"""First independent set, exact matching and anonymous dual-profile replay."""

import asyncio
import hashlib
import json
from collections import Counter
from pathlib import Path

import pytest

from ls_prepost_mcp.keyword_documentation import KeywordField
from ls_prepost_mcp.knowledge_index import Document, build_index
from tools import evaluate_knowledge_profiles as runner

ROOT = Path(__file__).resolve().parents[1]
DIR = ROOT / "docs/decisions/evidence/a10-six-categories"
CASES = ROOT / "tests/data/a10_holdout_24.json"
PIN = "ef1c08d0d99681852e67dedfb19060dca8080a3d1bb891075600a6cb91ebe651"


def sha_lf(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def test_frozen_first_attempt():
    queries = runner.cases_from(CASES.read_bytes(), PIN)
    results = json.loads((DIR / "rankings.json").read_bytes())
    info = json.loads((DIR / "index.json").read_bytes())
    diagnostic = json.loads((DIR / "diagnostics.json").read_bytes())
    summary = json.loads((DIR / "summary.json").read_bytes())
    assert info["source_commit"] == "9ecfe010eb189c69a541de51ebced16958a925e3"
    assert sum(info["counts"].values()) == 68548 and info["private_chunks_checked"] == 219
    assert (
        summary["index_sha256"]
        == info["index_sha256"]
        == "acb7b8e42d9c2b4e6f27643ae6b0206fe43c4f31971c431e145cc0ef113cf33c"
    )
    assert sha_lf(DIR / "summary.json") == "04a2daa157afa5cdf2839a1354964897c106506ed83a5c8ee8b98c63530d5234"
    assert sha_lf(DIR / "rankings.json") == "a88b1ac2d673996906e51a1b9cd18abe875e03b6d1d8de03d5380ec0266fb55e"
    assert (
        sha_lf(DIR / "diagnostics.json") == "6d40d9af4665857dc10ddfa31ea8d75d04f08cbda15e30f436c313086c188d97"
    )
    assert summary["cases_sha256"] == PIN
    assert summary["profiles"] == ["full", "compact"] and summary["profiles_agree"]
    assert len(queries) == 24 and summary["calls_per_profile"] == 48
    assert Counter((r["category"], r["language"]) for r in diagnostic) == {
        (cat, lang): 2 for cat in runner.CATEGORIES for lang in ("zh", "en")
    }
    for mode, hits, private in (("public", 6, 0), ("with_external", 7, 16)):
        rows = results[mode]
        assert runner.summarize(queries, rows) == summary["modes"][mode]
        assert summary["modes"][mode]["hits_at_3"] == hits
        assert summary["modes"][mode]["private_references"] == private
        for note, row in zip(diagnostic, rows, strict=True):
            assert note["id"] == row["id"] and note["category"] == row["category"]
            assert note[mode]["correct_rank"] == row["first_correct_rank"]
            assert note[mode]["references"] == len(row["ranking"])
            assert (note[mode]["outcome"] == "absent") == (note[mode]["available_targets"] == 0)
            assert (note[mode]["outcome"] == "hit") == (row["first_correct_rank"] is not None)
            for item in row["ranking"]:
                assert set(item) == {
                    "position",
                    "private",
                    "match",
                    "score",
                    "reference_sha256",
                    "document_id",
                }
    assert Counter(r["with_external"]["outcome"] for r in diagnostic) == dict(
        hit=7, absent=6, empty=9, other_references=2
    )


@pytest.mark.parametrize(
    ("cat", "expected", "good", "bad"),
    [
        ("command", "anim start", "ANIM start 3", "anim starter"),
        ("api", "SomeAPI", "int SomeAPI(float)", "TrySomeAPI()"),
        ("api", "signal_read", "signal_read()", "signal_read_all"),
        ("user_guide", "10.7 New panel", "10.7. New panel", "110.7 New panel"),
        ("known_issue", "KI-101", "KI-101 TEST", "KI-1010 OTHER"),
    ],
)
def test_exact_reference_identifier(cat, expected, good, bad):
    assert runner.identifier_match(cat, expected, dict(title=good, snippet=""))
    assert not runner.identifier_match(cat, expected, dict(title=bad, snippet=""))


def test_qualified_api_requires_the_whole_name():
    key = "Model.read_part"
    assert runner.identifier_format("api", key)
    assert runner.identifier_match("api", key, dict(title="", snippet="Model.read_part(42)"))
    for bad in ("read_part", "Other.read_part", "ModelXread_part", "Model.read_parts", "OtherModel.read_part"):
        assert not runner.identifier_match("api", key, dict(title=bad, snippet=""))
    for malformed in ("Model.", "Model..read", ".read", "Model.1read", "Model.read()", "Model.*"):
        assert not runner.identifier_format("api", malformed)


def test_field_and_recipe_identity():
    field = {"keyword_field": {"entity_key": "*SECTION_ONE", "field": "slot"}}
    assert runner.identifier_match("keyword", "*SECTION_ONE.SLOT", field)
    assert not runner.identifier_match("keyword", "*SECTION_TWO.SLOT", field)
    for name, locator in [
        ("model:simple", "repo://src/ls_prepost_mcp/data/model_recipes.json#model:simple"),
        ("simple", "repo://src/ls_prepost_mcp/native/recipes/simple/recipe.yaml"),
    ]:
        assert runner.identifier_match("recipe", name, dict(locator=locator))
        assert not runner.identifier_match("recipe", name, dict(locator=locator + "2"))


def test_input_identity_and_order():
    data = CASES.read_bytes()
    with pytest.raises(ValueError, match="digest"):
        runner.cases_from(data + b"\n", PIN)
    for altered in (
        data.replace(b"A10-H02", b"A10-H01"),
        data.replace(b'"query":', b'"query": "x","query":', 1),
    ):
        assert altered != data
        with pytest.raises(ValueError):
            runner.cases_from(altered, hashlib.sha256(altered).hexdigest())
    cases = runner.cases_from(data, PIN)
    rows = json.loads((DIR / "rankings.json").read_bytes())["public"]
    with pytest.raises(ValueError, match="order"):
        runner.summarize(cases, rows[::-1])
    rows[0]["first_correct_rank"] = 1
    with pytest.raises(ValueError, match="inconsistent"):
        runner.summarize(cases, rows)


def test_mcp_searches_both_profiles_and_restricts_export(tmp_path):
    secret = "SyntheticHiddenContents"
    cases = []
    docs = []
    for n, cat in enumerate(sorted(runner.CATEGORIES)):
        token = "lookup" + str(n)
        cases.append(dict(id=f"Q{n}", query=token, category=cat, title=token))
        private = cat == "api"
        docs.append(
            Document(
                "d" + str(n),
                cat,
                token,
                secret if private else token,
                "local://synthetic",
                "private" if private else "MIT",
                "private" if private else "public",
                "fixture",
            )
        )
    db = tmp_path / "test-profile-index.sqlite"
    build_index(db, docs, [KeywordField("*OTHER", None, 1, "aa", 0, 8, "plain", [], None, {}, "MIT", "0.12")])
    data = tmp_path / "cases.json"
    data.write_text(json.dumps(cases))
    output = tmp_path / "out"
    report = asyncio.run(runner.run(ROOT, db, data, output, runner.digest(db), runner.digest(data)))
    assert report["modes"]["public"]["hits_at_3"] == 5
    assert report["modes"]["with_external"]["hits_at_3"] == 6
    assert report["modes"]["with_external"]["private_references"] == 1
    assert (output / "full.json").read_bytes() == (output / "compact.json").read_bytes()
    for path in output.glob("*.json"):
        raw = path.read_text()
        assert all(hidden not in raw for hidden in (secret, "local://", "lookup", "snippet", "private_path"))
    assert not list(output.rglob("job.json"))
