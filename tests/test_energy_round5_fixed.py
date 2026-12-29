"""Repeat all fifth-review observations on the committed energy fixes, without native execution."""

import hashlib
import json
import re
import subprocess
from collections import Counter
from pathlib import Path

from tests.test_energy_round5_receipts import PROOF as PRIOR

ROOT = Path(__file__).resolve().parents[1]
FILE = ROOT / "docs/decisions/evidence/q12-review-round5/host-d72.json"
DATA = json.loads(FILE.read_bytes())
CASES = DATA["cases"]


def test_five_review_categories_repeated_through_both_host_profiles():
    raw = FILE.read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == "d53d53d249baca6df408978587b36b4a78dbf134049e803a4d63240dfd6b1fdc"
    assert DATA["candidate"] is DATA["native_executed"] is DATA["solver_executed"] is False
    source = DATA["source"]
    assert source["head"] == "2d5d432e0bab94fb94d7b771a25aef5d08738874"
    assert source["tree"] == "256242729c50f184b4c1bdc64b631ebfb2a61b85" and not source["changed"]
    assert source["snapshot"] == "d80d00a2951fc179ad88442faa4878a2594b1b4d1c5c97dd47a239badc6c11d5"
    before = PRIOR["source"]["modules"]
    assert before.keys() == source["modules"].keys()
    assert {k for k, v in source["modules"].items() if before[k] != v} == {
        "src/ls_prepost_mcp/domain/results/energy.py",
        "src/ls_prepost_mcp/domain/results/energy_readers.py",
        "src/ls_prepost_mcp/energy_tools.py",
    }
    for name, digest in source["modules"].items():
        archived = subprocess.check_output(["git", "show", source["head"] + ":" + name], cwd=ROOT)
        assert hashlib.sha256(archived.replace(b"\r\n", b"\n")).hexdigest() == digest
    assert CASES.keys() == PRIOR["cases"].keys() and DATA["calls"] == 56
    assert Counter(r["status"] for r in CASES.values()) == {"succeeded": 18, "failed": 2, "partial": 8}
    jobs = [row[profile] for record in (PRIOR, DATA) for row in record["cases"].values()
            for profile in ("full", "compact")]
    assert len(jobs) == len({r["job"] for r in jobs}) == len({r["receipt_sha256"] for r in jobs}) == 112
    assert all(re.fullmatch("[a-f0-9]{32}", r["job"]) for r in jobs)


def test_repair_changes_only_expected_results_and_retains_archived_counterexamples():
    changed = {
        "reverse-global": {"residual"}, "eroded-conflict": {"conflict_reported"}, "mixed-checks": {"status"},
        "alias": {"reported_unmapped"}, "plate-envelope": {"reported_unmapped"},
        "crimp-envelope": {"reported_unmapped"},
    }
    for key, current in CASES.items():
        prior = PRIOR["cases"][key]
        assert current.keys() == prior.keys() and current["files"].keys() == prior["files"].keys()
        differences = {k for k in current if current[k] != prior[k]} - {"full", "compact", "files"}
        assert differences == changed.get(key, set()), key
        # The absolute paths and timestamps of the generated inputs change between runs.
        # All input bytes are bound by the inputs field. The public originals remain in place.
        files = {name for name, stamp in current["files"].items() if stamp != prior["files"][name]}
        if key.startswith(("qd-", "al-")) or key in ("bolt-auto", "bolt-explicit"):
            assert not files
        elif key == "reverse-global":
            assert files == {"summary.json", "energy_balance.csv"}
        else:
            assert files <= {"summary.json"}
    assert CASES["reverse-global"]["residual"] == ["", ""]
    assert CASES["eroded-conflict"]["conflict_reported"] and CASES["eroded-conflict"]["erosion"] == [None, 15]
    assert CASES["mixed-checks"]["status"] == "partial"
    assert CASES["mixed-checks"]["verdict"] == "exceeded" and CASES["mixed-checks"]["passed"] is False
    for key in ("alias", "plate-envelope", "crimp-envelope"):
        assert CASES[key]["reported_unmapped"] is True
    assert CASES["bad-explicit"]["status"] == CASES["bolt-bad-explicit"]["status"] == "failed"
    for key in ("bad-auto", "bolt-bad-auto", "disjoint", "duplicate", "backward", "bolt-shifted"):
        assert CASES[key]["status"] == "partial"
