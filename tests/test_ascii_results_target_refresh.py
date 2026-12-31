"""The grouped force and motion reader left all three older default ASCII readers intact."""
import json
from pathlib import Path

from tools.current_ascii_evidence import read_current_ascii_evidence, read_historical_ascii_evidence

ROOT = Path(__file__).resolve().parents[1]


def test_default_ascii_wrappers_replayed_with_all_five_expected_refusals():
    ctx = json.loads((ROOT / "docs/decisions/evidence/q06-current.json").read_bytes())
    seen, prior_ids = set(), set()
    for role in ("sleout", "nodout", "spcforc"):
        body = read_current_ascii_evidence(ROOT, role)
        archive = role + "_before_8efc07c"
        prior = read_historical_ascii_evidence(ROOT, archive)
        assert body["actual_git_revision"] == "8efc07c5290709cfabffbe11b0b29e7fccf75ac0"
        assert body["source_snapshot_sha256"] == "1669a0fcb2cbe0920f6168fcc19581925b271e0d70bd0d6f9d7e634be4d6423a"
        assert body["full_source_file_count"] == 1143 and body["working_tree_dirty"] is False
        assert prior["actual_git_revision"] == "96193f8e751803798e18cda395880a4608af084b"
        assert body["historical_context"]["sha256_lf"]["evidence.json"] == ctx["history"][archive]["evidence_sha256_lf"]
        assert body["raw_capture_proof_sha256"] != prior["raw_capture_proof_sha256"]
        for field, changed in (("product_source_identity", {"src/ls_prepost_mcp/results_target_tools.py"}),
                               ("test_source_identity", set())):
            src = {r["path"]: r for r in prior[field]}
            dst = {r["path"]: r for r in body[field]}
            assert src.keys() == dst.keys()
            for key in ("git_blob_id", "sha256_lf"):
                assert {p for p in src if src[p][key] != dst[p][key]} == changed
        assert body["native_executed"] is False and body["native_entry_guard"]["attempts"] == 0
        assert body["global_positive_host_jobs"] == 69 and body["global_expected_failed_host_jobs"] == 5
        for record, selected in ((body, seen), (prior, prior_ids)):
            for item in record["positive_host_jobs"] + record["negative_limits"]:
                assert item["job_id"] not in selected
                selected.add(item["job_id"])
        def artifacts(capture):
            return {(r["input_sha256"], r["component"]): r["artifact_sha256"] for r in capture["positive_host_jobs"]}
        assert len(artifacts(body)) == len(body["positive_host_jobs"])
        assert artifacts(body) == artifacts(prior)
    assert len(seen) == len(prior_ids) == 74 and seen.isdisjoint(prior_ids)
