"""Compare two frozen A05 captures after deriving the diagnostic from the command verb."""

import hashlib
import json
import re
import subprocess
from collections import Counter
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DIR = ROOT / "docs/decisions/evidence/a05-mixed-picks"
OLD = (DIR / "observations.json").read_bytes().replace(b"\r\n", b"\n")
NEW = (DIR / "recheck.json").read_bytes().replace(b"\r\n", b"\n")
PRIOR = json.loads(OLD)
RUN = json.loads(NEW)
PICKS = "src/ls_prepost_mcp/macro_picks.py"


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def check_digest(value):
    assert re.fullmatch("[a-f0-9]{64}", value)


def test_rechecked_pairs_reference_the_same_queries_and_programs():
    assert sha(NEW) == "f32146ede9141cd6e885f0af1650ecd4178df5fd7ef7be6864db5c342dc4bdbb"
    assert sha(OLD) == RUN["prior_sha256"] == "4d0291bf83a9e5b69643f934c95b31e0b736290a7797013ab4291d46522244db"
    assert RUN["source"] == PRIOR["source"] and RUN["native"] is RUN["solver"] is False
    assert RUN["query_rows"] == {name: row["row_sha256"] for name, row in PRIOR["queries"].items()}
    assert len(RUN["query_rows"]) == 12
    assert RUN["programs"] == {name: record for name, record in PRIOR["programs"].items() if name != "swapped"}
    assert len(RUN["programs"]) == 5
    errors = {key: pair[1] if isinstance(pair, list) else pair for key, pair in PRIOR["errors"].items()}
    assert RUN["errors"] == {key: value for key, value in errors.items() if value}
    for source in ["keyword", "result", "pair"]:
        error = RUN["errors"][source + "-swapped"]
        assert error == "line 5: genselect requires shell, but macro pick E1 identifies solid"
    for digest in (RUN["audited_capture_sha256"], RUN["normalized_sha256"]):
        check_digest(digest)


def test_each_profile_replayed_exactly_46_cases_without_job_reuse():
    rows = RUN["summary"]
    count = Counter(row["result"] for row in rows.values())
    assert count == dict(succeeded=5, partial=8, prepared=15, rejected=18)
    assert {k for k, r in rows.items() if r["result"] == "rejected"} == RUN["errors"].keys()
    for name, row in rows.items():
        check_digest(row["checksum"])
        if name in RUN["query_rows"]:
            assert row["result"] == PRIOR["queries"][name]["status"]
    seen = {jid for phase in ("before", "after") for profile in PRIOR[phase]["profiles"].values()
            for jid in profile["jobs"].values()}
    assert len(seen) == 110
    assert RUN["profiles"].keys() == {"full", "compact"}
    for key, profile in RUN["profiles"].items():
        old = PRIOR["after"]["profiles"][key]
        for field in ("wire_sha256", "raw_job_sha256"):
            check_digest(profile[field])
            assert profile[field] != old[field]
        jobs = profile["jobs"]
        assert jobs.keys() == old["jobs"].keys() == rows.keys() - RUN["errors"].keys()
        assert len(jobs) == len(set(jobs.values())) == 28 and seen.isdisjoint(jobs.values())
        assert all(re.fullmatch("[a-f0-9]{32}", val) for val in jobs.values())
        seen.update(jobs.values())
    assert len(seen) == 166


def test_recorded_recheck_only_changed_the_validated_verb_in_core_sources():
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=ROOT, timeout=30)

    a = PRIOR["after"]
    b = RUN
    old, new = a["pin"]["head"], b["pin"]["head"]
    assert old == "5701631a1d66aebdd7980012a422eeebccc0dfe4"
    assert new == "ebe8d2dda89c5d49decffb9a145297ce58576d22"
    assert len(a["modules"]) == 7 and b["modules"].keys() == a["modules"].keys()
    assert {k for k, v in b["modules"].items() if v != a["modules"][k]} == {PICKS}
    if git("rev-parse", "--is-shallow-repository").strip() == b"true":
        pytest.skip("Archived source comparison requires historical commits")
    assert git("diff", "--name-only", old, new, "--", "src").decode().splitlines() == [PICKS]
    blobs = []
    for run in (a, b):
        head = run["pin"]["head"]
        assert git("rev-parse", head + "^{tree}").decode().strip() == run["pin"]["tree"]
        raw = git("show", head + ":" + PICKS).replace(b"\r\n", b"\n")
        assert sha(raw) == run["modules"][PICKS]
        blobs.append(raw)
    before, after = blobs
    assert before.count(b'genselect requires {source}') == 1
    assert before.replace(b'genselect requires {source}', b'{words[0].lower()} requires {source}') == after
