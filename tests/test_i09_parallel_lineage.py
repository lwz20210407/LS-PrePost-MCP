"""Keep both offline runs from the two branches, without inventing a linear ancestry."""

import hashlib
import json

from tests.test_l3_post_evidence import regular


def test_parallel_joint_and_model_audit_replays_have_one_common_predecessor():
    index = json.loads(regular("docs/decisions/evidence/i09-current.json").read_bytes())
    main = [*index["history"], index["current"]]
    folder = "docs/decisions/evidence/"
    sibling = folder + "i09-joint-and-merge-checks/"
    raw = regular(sibling + "evidence.json").read_bytes().replace(b"\r\n", b"\n")
    report = regular(sibling + "report.md").read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == "f29f0ee84c86ed328f84490cbdd735debb4c926bd6bd29e30451894af07476d4"
    assert hashlib.sha256(report).hexdigest() == "9e67eec1aea2d9fc46c6e9038b202da22a998af24829c775706115b8669f50f8"
    other = json.loads(raw)
    assert other["current_capture"]["actual_git_revision"] == "e2d2d955d80acf9cccbd96d9871aa30ef209c9cc"
    assert other["report_sha256_lf"] == hashlib.sha256(report).hexdigest()
    assert len(other["cases"]) == 8 and all(row["success"] is True for row in other["cases"])
    audit, = (item for item in main if item["path"] == folder + "i09-model-audit-mesh/evidence.json")
    parent, = other["historical_evidence"]
    assert parent["path"] == folder + "i09-named-view-policy/evidence.json"
    assert parent["sha256_lf"] == main[main.index(audit) - 1]["evidence_sha256_lf"]
    assert json.loads(regular(audit["path"]).read_bytes())["historical_evidence"] == [parent]
    assert other["acceptance_changed"] is False and other["release_changed"] is False
