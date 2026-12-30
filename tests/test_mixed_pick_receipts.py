"""Rebuild the four A05 arguments and audit the two original mixed-deck counterexamples."""

import hashlib
import json
import re
import subprocess
from pathlib import Path

import pytest

from tests.mixed_pick_evidence import CHANGES, before_mixed_picks

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / "docs/decisions/evidence"
RAW = (FOLDER / "a05-mixed-picks/observations.json").read_bytes().replace(b"\r\n", b"\n")
PROOF = json.loads(RAW)
FAMILIES = {
    "node": ("N1", "n", 200004),
    "shell": ("E1", "e", 200000),
    "solid": ("E2", "e", 100000),
    "part": ("P1", "p", 20),
}
SOURCES = ("keyword", "result", "pair")
STAGES = ("before", "after")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def test_mixed_picks_bind_bolt_and_checked_versions():
    assert sha(RAW) == "4d0291bf83a9e5b69643f934c95b31e0b736290a7797013ab4291d46522244db"
    assert not PROOF["native"] and not PROOF["solver"]
    assert PROOF["source"].endswith(".Bolt_B_Explicit")
    origin = json.loads((FOLDER / "i01-result-family/evidence.json").read_bytes())
    cases = [c for r in origin["title_runs"] for c in r["cases"] if c["source_id"] == PROOF["source"]]
    assert len(cases) == 2
    for case in cases:
        results = case["result_family_sha256"]
        assert len(results) == 103 and len(case["keyword_input_sha256"]) == 4
        assert sha(json.dumps(results, sort_keys=True).encode()) == PROOF["origins"]["result_family"]
        assert sorted(case["keyword_input_sha256"]) == sorted(PROOF["origins"]["keyword"])
    fixture = PROOF["fixtures"]
    assert fixture["sets"] == dict(node=8701, shell=8702, solid=8703, part=8704)
    assert fixture["shell"] == [20, 200004, 200002, 200003, 200006]
    assert fixture["solid"] == [10, 100024, 100029, 100012, 100011, 100888, 100532, 101129, 100859]
    assert fixture["location"] == [4.369087, 4.08902e-07, -7.277787]
    changed = {k for k, value in fixture["keys"].items() if value not in PROOF["origins"]["keyword"]}
    assert len(fixture["keys"]) == 5 and changed == {"flat.k", "paired/mainboltbexpl.k"}
    old, new = (PROOF[stage]["modules"] for stage in STAGES)
    assert set(old) == set(new) and len(new) == 7
    assert {ROOT / n: (old[n], h) for n, h in new.items() if old[n] != h} == CHANGES
    for name, token in new.items():
        assert sha((ROOT / name).read_bytes().replace(b"\r\n", b"\n")) == token
        assert sha(before_mixed_picks(ROOT / name)) == old[name]


def test_two_captures_match_their_git_trees():
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=ROOT, timeout=30).strip()

    if git("rev-parse", "--is-shallow-repository") == b"true":
        pytest.skip("Historical sources require the two measured commits")
    for stage, head in zip(STAGES, (
        "6cbe9745386fc71ff5f40dfc85f983bf87920988",
        "5701631a1d66aebdd7980012a422eeebccc0dfe4",
    ), strict=True):
        capture = PROOF[stage]
        assert capture["pin"]["head"] == head
        assert git("rev-parse", head + "^{tree}").decode() == capture["pin"]["tree"]
        for path, measured in capture["modules"].items():
            blob = subprocess.check_output(["git", "show", head + ":" + path], cwd=ROOT, timeout=30)
            assert sha(blob.replace(b"\r\n", b"\n")) == measured


def test_queries_and_previews_remain_distinct_on_both_profiles():
    questions = {s + "-query-" + k for s in SOURCES for k in FAMILIES}
    assert PROOF["queries"].keys() == questions
    assert not PROOF["warnings"]["keyword"]
    assert all(len(PROOF["warnings"][s]) == 2 for s in ("result", "pair"))
    for tag, row in PROOF["queries"].items():
        assert row["status"] == ("succeeded" if tag.startswith("keyword-") else "partial")
        assert re.fullmatch("[a-f0-9]{64}", row["row_sha256"])
        if tag in {"keyword-query-shell", "keyword-query-solid"}:
            assert row["old_omitted"] == "*ELEMENT_BEAM"
            assert row["old_warning"] == "Ownership/bounds omit unsupported element connectivity"
        else:
            assert "old_omitted" not in row
    programs = {"all", "swapped"} | {"only-" + family for family in FAMILIES}
    all_calls = questions | {"multiple"} | {s + "-" + op for s in SOURCES for op in programs}
    all_calls.update(s + "-mismatch-" + kind for s in SOURCES for kind in ("part", "node", "shell"))
    all_calls.update({"mix-keyword", "mix-pair", "reject-multiple", "reject-extra", "reject-stale", "reject-literal"})
    assert len(all_calls) == 46
    assert PROOF["programs"].keys() == programs
    seen = set()
    errors = PROOF["errors"]
    for index, stage in enumerate(STAGES):
        rejected = {k for k, pair in errors.items() if not isinstance(pair, list) or pair[index]}
        assert len(rejected) == (19 if stage == "before" else 18)
        assert PROOF[stage]["profiles"].keys() == {"full", "compact"}
        for profile in PROOF[stage]["profiles"].values():
            jobs = profile["jobs"]
            assert jobs.keys() == all_calls - rejected
            assert questions | {"multiple"} <= jobs.keys()
            assert len(jobs) == len(set(jobs.values())) and seen.isdisjoint(jobs.values())
            assert all(re.fullmatch("[a-f0-9]{32}", job) for job in jobs.values())
            seen.update(jobs.values())
    assert len(seen) == 110
    for action in ("only-shell", "only-solid", "all"):
        old, new = errors["keyword-" + action]
        assert "Expected a query_entities job" in old and new is None
    for source in SOURCES:
        old, new = errors[source + "-swapped"]
        assert bool(old) == (source == "keyword")
        assert new == "line 5: genselect requires shell, but macro pick E1 identifies solid"


@pytest.mark.parametrize("operation", sorted(PROOF["programs"]))
def test_derive_source_bound_macro_and_cfile_bytes_independently(operation):
    planned = list(FAMILIES)
    if operation == "swapped":
        planned = ["shell", "solid"]
    elif operation != "all":
        planned = [operation.removeprefix("only-")]
    lines = ["*lsprepost macro command file", "*macro begin inspect"]
    parameters, rendered = [], []
    for family in planned:
        name, suffix, uid = FAMILIES[family]
        if operation == "swapped":
            uid = {"shell": 100000, "solid": 200000}[family]
        target = "shell" if family == "part" else family
        parameters.append(f"parameter {name} {uid}")
        command = f"genselect {target} add {family} "
        reset = ["genselect clear", "genselect target " + target]
        lines.extend([*reset, command + f"&{{{name}}}({suffix})"])
        rendered.extend([*reset, command + str(uid)])
    lines.extend(["*macro end", ""])
    bound = lines[:2] + sorted(parameters) + lines[2:]
    expected = dict(macro=sha("\n".join(lines).encode()), bound=sha("\r\n".join(bound).encode()),
                    compiled=sha("\n".join([*sorted(parameters), *rendered, ""]).encode()))
    assert PROOF["programs"][operation] == expected
