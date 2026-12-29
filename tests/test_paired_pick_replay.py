"""Cross-check A05 previews prepared through both MCP profiles against prior shell selections."""

import hashlib
import json
import re
from pathlib import Path

import pytest

from tests.result_macro_pick_evidence import ORIGINAL, RESULT_PICKS, check_result_macro_source

ROOT = Path(__file__).resolve().parents[1]
PROOF = ROOT / "docs/decisions/evidence"
OBSERVED = PROOF / "a05-paired-picks/observations.json"
SOURCES = PROOF / "g03-feature-angle-states/observations.json"
ORIGINAL_SELECTIONS = PROOF / "g03-feature-angle-edit-endpoints/observations.json"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def lf(path):
    return sha(path.read_bytes().replace(b"\r\n", b"\n"))


def test_unpaired_previews_and_an_explicit_companion_resolve_the_same_shell():
    assert lf(OBSERVED) == "ce39a71f3c43d04fd1349e12322ffe10a8a7e85675aa8459385494834e9b1643"
    measured = json.loads(OBSERVED.read_bytes())
    assert not measured["native"] and not measured["solver"]
    assert measured["file_count"] == 77
    assert measured["pin"] == {
        "name": "cont27-captureD80",
        "head": "3b497c6068c2c70b976ac9592892546dedab384b",
        "tree": "b24aa2a8a5b1b4373bc6ec1ecfc644e084ff6417",
        "count": 1407,
        "snapshot": "3e04c8da4e7e6fe5f10268387ee2007a600004e847fa8d65664a8868dc4dacf1",
    }
    assert lf(ORIGINAL_SELECTIONS) == measured["original"]
    assert lf(SOURCES) == measured["sources"]
    assert measured["reader"] == lf(ROOT / RESULT_PICKS)
    check_result_macro_source(RESULT_PICKS, ORIGINAL)
    with pytest.raises(AssertionError):
        check_result_macro_source(RESULT_PICKS, measured["reader"])
    with pytest.raises(AssertionError):
        check_result_macro_source("src/ls_prepost_mcp/macro_picks.py", ORIGINAL)
    prior = json.loads(ORIGINAL_SELECTIONS.read_bytes())
    assert prior["modules_sha256_lf"][RESULT_PICKS] == ORIGINAL
    models = json.loads(SOURCES.read_bytes())["sources"]
    assert {k: v["result_files"] for k, v in models.items()} == {"Bolt_B_Explicit": 103, "PILLARS": 2, "HAT": 2}
    before = models["Bolt_B_Explicit"]["keyword_sha256"]
    variant = measured["variant"]
    assert before.keys() == variant.keys() and len(variant) == 4
    assert [name for name in variant if variant[name] != before[name]] == ["mainboltbexpl.k"]
    expected = {r["tag"]: r for r in prior["cases"] if r["tag"] != "empty"}
    previous = {j for r in expected.values() for run in r["runs"].values() for j in run["jobs"].values()}
    assert len(previous) == 40
    expected["paired"] = expected["bolt"]
    assert measured["profiles"].keys() == {"full", "compact"}
    jobs, contracts, entities = set(), set(), {}
    for rows in measured["profiles"].values():
        assert [row["tag"] for row in rows] == ["bolt", "tight", "tri", "air", "hat", "paired"]
        for row in rows:
            source = expected[row["tag"]]
            uid = row["uid"]
            assert uid == source["pick_shell"] and uid in source["shell_ids"]
            assert entities.setdefault((source["case"], uid), row["entity"]) == row["entity"]
            code = f"parameter E1 {uid}\ngenselect clear\ngenselect target shell\ngenselect shell add shell {uid}\n"
            assert sha(code.encode()) == row["compiled"] == source["compiled_sha256"]
            for key in ("query_job", "preview_job"):
                assert re.fullmatch("[0-9a-f]{32}", row[key]) and row[key] not in previous | jobs
                jobs.add(row[key])
            for key in ("query_source", "preview_receipt", "entity", "prepared"):
                assert re.fullmatch("[0-9a-f]{64}", row[key])
            contracts.add(row["prepared"])
    assert len(jobs) == 24 and len(entities) == 4 and len(contracts) == 12
