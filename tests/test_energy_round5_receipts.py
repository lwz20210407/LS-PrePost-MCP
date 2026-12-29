"""Q12 historical D69r host measurements, including the fifth review counterexamples."""

import hashlib
import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/decisions/evidence"
PATH = EVIDENCE / "q12-review-round5/host-d69r.json"
PROOF = json.loads(PATH.read_bytes())
CASES = PROOF["cases"]


def test_frozen_host_uses_two_distinct_jobs_for_each_case():
    raw = PATH.read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == "d34ac4d47d975e1384e270de9959388c652ad24c1f0102d14c5685a0f65d6604"
    assert PROOF["candidate"] is PROOF["native_executed"] is PROOF["solver_executed"] is False
    source = PROOF["source"]
    assert source["head"] == "b4574709761d16d133ba3e86a6c622023f97fef5"
    assert source["tree"] == "a65b482710788d1c2250d84d62d5384235b52ff0" and not source["changed"]
    for name, expected in source["modules"].items():
        data = subprocess.check_output(["git", "show", source["head"] + ":" + name], cwd=ROOT)
        assert hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest() == expected, name
    profiles = [r[p] for r in CASES.values() for p in ("full", "compact")]
    assert len(CASES) == 28 and len({p["job"] for p in profiles}) == len(profiles) == PROOF["calls"] == 56
    assert len({p["receipt_sha256"] for p in profiles}) == 56
    for run in profiles:
        assert re.fullmatch("[a-f0-9]{32}", run["job"])
        assert re.fullmatch("[a-f0-9]{64}", run["receipt_sha256"])


def test_public_glstat_and_qd_corpus_reproduce_previous_yields_and_boundary_conditions():
    corpus = json.loads((EVIDENCE / "q12-sliding-ratio/erosion-d68.json").read_bytes())
    aluminium = [r for k, r in CASES.items() if k.startswith("al-")]
    assert len(aluminium) == 5 and sum(r["nonzero"] for r in aluminium) == 3903
    for row in aluminium:
        prior, = [r for r in corpus["cases"] if r["source"] == row["inputs"]["glstat"]]
        assert row["files"]["energy_balance.csv"] == prior["csv"]
        assert row["nonzero"] == prior["nonzero"] and row["raw_scalars"] == 11 * row["states"] == 11011
        assert row["passed"] is None and row["verdict"] == "metrics_only_no_thresholds"
    previous = json.loads((EVIDENCE / "q12-partition/observations.json").read_bytes())
    identities = {k: v["sha256"] for k, v in previous["qd_origins"].items()}
    variants = previous["threshold_runs"]
    assert [r["id"] for r in variants] == ["raw", "equal", "lower", "partition"]
    for item in variants:
        row = CASES["qd-" + item["id"]]
        assert row["inputs"] == identities
        assert row["states"] == 3201 and row["parts"] == 9 and row["part_rows"] == 28809
        assert row["files"]["part_energy.csv"] == item["parts_sha256"]
        assert row["restored_sha256"] == item["energy_sha256"]
        for field in ("verdict", "passed", "checks", "status"):
            assert row[field] == item[field]
    assert len({CASES["qd-" + r["id"]]["files"]["energy_balance.csv"] for r in variants}) == 1


def test_part_rows_keep_the_recorded_ids_and_times_on_both_entry_points():
    auto, explicit, shifted = (CASES["bolt-" + key] for key in ("auto", "explicit", "shifted"))
    assert auto["files"] == explicit["files"] and auto["inputs"] == explicit["inputs"]
    assert explicit["inputs"]["matsum"] != shifted["inputs"]["matsum"]
    assert explicit["files"]["energy_balance.csv"] == shifted["files"]["energy_balance.csv"]
    assert explicit["files"]["part_energy.csv"] != shifted["files"]["part_energy.csv"]
    for row in (auto, explicit, shifted):
        assert row["part_ids"] == [10, 20, 100, 101, 110, 120, 310]
        assert row["part_rows"] == 7007 and row["compared_values"] == 35035
    assert auto["part_status"] == "read" and shifted["part_status"] == "incomplete"
    assert shifted["status"] == "partial" and shifted["passed"] is None
    for prefix in ("bolt-", ""):
        bad, omitted = (CASES[prefix + "bad-" + v] for v in ("explicit", "auto"))
        assert bad["status"] == "failed" and not bad["files"]
        assert omitted["status"] == "partial" and "part_energy.csv" not in omitted["files"]
        assert omitted["error"] == "Malformed MATSUM part identifier"
    assert CASES["independent"]["times"] == [.1, .8] and CASES["independent"]["status"] == "succeeded"
    assert CASES["disjoint"]["times"] == [100, 200] and not CASES["disjoint"]["overlap"]
    for name in ("duplicate", "backward"):
        assert CASES[name]["status"] == "partial" and not CASES[name]["monotonic"]


def test_counterexamples_are_observations_on_the_archived_revision_only():
    assert CASES["reverse-global"]["residual"] == ["0.0", "-50.0"]
    assert CASES["eroded-components"]["erosion"] == [None, 12]
    assert CASES["eroded-missing"]["erosion"] == [None, None]
    conflict = CASES["eroded-conflict"]
    assert conflict["erosion"] == [None, 15] and not conflict["conflict_reported"]
    mixed = CASES["mixed-checks"]
    assert mixed["status"] == "succeeded" and mixed["verdict"] == "exceeded"
    assert mixed["checks"]["kinetic_energy"]["status"] == "failed"
    assert mixed["checks"]["energy_balance"]["status"] == "not_applicable"
    for name, count in (("plate", 3), ("crimp", 2882)):
        probe = CASES[name + "-envelope"]
        assert probe["synthetic_glstat"] is True and not probe["reported_unmapped"]
        assert probe["unmapped_eroded_he"] == probe["part_rows"] == count
