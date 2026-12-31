"""Real A05 ordered-copy measurements stay separate from both failed raw-order controls."""

import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "docs/decisions/evidence"


def identity(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def test_unchanged_macro_and_two_historical_failures():
    path = BASE / "a05-public-replay/replays.json"
    old = json.loads(path.read_bytes())
    evidence = json.loads((BASE / "a05-ordered-history/verified.json").read_bytes())
    assert evidence["historical_evidence_sha256_lf"] == identity(path)
    for prefix, name in (("client", "ordered_macro_history"), ("history_client", "macro_history")):
        assert evidence[prefix + "_sha256_lf"] == identity(ROOT / f"examples/workflows/{name}.py")
    raw, = [r for r in old["records"] if r["group"] == "history"]
    assert raw["file_version"] == "4.13.0.1" and evidence["source_files"] == raw["fixtures_sha256"]
    assert evidence["source_sha256"] == raw["staged_sha256"]["postnodeid"]
    assert evidence["compiled_sha256"] == raw["compiled_sha256"]["postnodeid"]
    assert not evidence["user_model_modified"] and not evidence["new_raw_order_execution"]
    assert not evidence["native_macro_exec_verified"] and not evidence["solver_run"]
    failed = evidence["raw_order_historical_failures"]
    assert len(failed) == 2 and {r["case"] for r in failed} == {"replay", "compiled"}
    for observed in failed:
        prior, = [c for c in raw["cases"] if c["job_id"] == observed["case"]]
        assert observed["passed"] is prior["passed"] is False
        assert observed["csv"] == prior["csv"] == 6 and observed["samples"] == prior["samples"] == 24
        assert observed["missing_ids"] == prior["missing_ids"] and len(observed["missing_ids"]) == 5
        assert observed["manifest_sha256"] == prior["csv_manifest_sha256"]


def test_ordered_replays_share_all_reference_curves_without_reusing_a_job():
    raw = json.loads((BASE / "a05-public-replay/replays.json").read_bytes())
    controls = {r["file_version"]: r for r in raw["records"] if r["group"] == "sorted"}
    data = json.loads((BASE / "a05-ordered-history/verified.json").read_bytes())
    runs = data["ordered_copy_replays"]
    assert data["ordered_files"] != data["source_files"]
    assert len(runs) == data["non_overlapping_runs"] == 5
    assert {(r["file_version"], r["profile"]) for r in runs} == {
        ("4.10.0.1", "full"), ("4.11.0.1", "compact"), ("4.12.0.1", "full"),
        ("4.13.0.1", "compact"), ("4.13.0.1", "full"),
    }
    jobs = [r[k] for r in runs for k in ("job_id", "preview_job_id")]
    assert len(set(jobs)) == 10 and all(re.fullmatch("[0-9a-f]{32}", uid) for uid in jobs)
    assert len({r["coordinates_sha256"] for r in runs}) == 1
    for r in runs:
        control = controls[r["file_version"]]
        assert data["ordered_files"] == control["fixtures_sha256"]
        assert r["exe_sha256"] == control["exe_sha256"]
        assert r["config_sha256"] == control["config_template_sha256"]
        assert r["csv"] == 21 and r["samples"] == 84 and r["max_abs_error"] == 0
        assert r["process_status"] == "unverified" and r["script_status"] == "succeeded"
        assert r["identification_status"] == "partial" and r["echoed_macro_lines"] == 78
        for c in control["cases"]:
            if c["job_id"] != "load":
                assert c["passed"] and r["manifest_sha256"] == c["csv_manifest_sha256"]
