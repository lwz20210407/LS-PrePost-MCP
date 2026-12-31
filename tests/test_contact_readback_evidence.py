"""Check the retained Contact Check runs without replaying native commands."""

import json
from pathlib import Path

from examples.workflows import contact_readback as contact


def test_owned_contact_runs_keep_direction_and_rejected_probes():
    root = Path(__file__).parents[1] / "docs/decisions/evidence/p06-contact-readback"
    data = json.loads((root / "observations.json").read_bytes())
    assert data["checks"] == contact.CHECKS and data["host_tolerance"] == contact.TOLERANCE
    observations = {(x["label"], x["count"]) for x in data["panels"]}
    assert observations == {("surface-overlap", 10), ("surface-gap", 0), ("nodes-gap", 0)}
    assert all(x["pid_matched"] and x["exit"] == 0 and x["preferences_unchanged"] for x in data["panels"])
    assert len(data["gui_probe_rejections"]) == 3
    assert all(x["status"] == "rejected" for x in data["gui_probe_rejections"])
    timeout = data["absolute_dump_batch_probe"]
    assert timeout["timed_out"] and timeout["returncode"] == 0 and timeout["status"] == "failed"
    assert len(data["runs"]) == 2
    reports = {}
    for n, run in enumerate(data["runs"]):
        assert run["profile"] == ["full", "compact"][n] and run["file_version"] == ["4.13.0.1", "4.14.0.1"][n]
        assert set(run["cases"]) == set(contact.PINS) and len(run["host_jobs"]) == 4
        for label, case in run["cases"].items():
            overlap = label.endswith("overlap")
            extra = label == "surface-overlap"
            assert case["exit"] == 0 and not case["graphics"] and not case["timed_out"]
            assert not case["config_modified"] and case["pid_matched"] and case["engine_status"] == "unverified"
            assert case["input_sha256"] == contact.PINS[label]
            jid = case["transform_job"] if overlap else case["create_job"]
            assert run["host_jobs"][jid]["edited_sha256"] == case["input_sha256"]
            proof = case["native"]
            assert proof["file_version"] == run["file_version"]
            assert proof["matched_a_to_b"] == (contact.NODES if overlap else [])
            assert proof["additional_plate_nodes"] == ([38] if extra else [])
            assert proof["exact_node_set_agreement"] is not extra
            assert proof["native_count"] == len(proof["vectors_mm"]) == (9 * overlap + extra)
            assert sorted(map(int, case["host_a_to_b_mm"])) == proof["matched_a_to_b"]
            assert (proof["report_sha256"] is not None) == overlap
            assert proof["max_depth_mm"] == (.399997 if overlap else 0.)
            for uid, (x, y, z) in proof["vectors_mm"].items():
                assert x == y == 0.
                goal = .4 if uid == "38" else -case["host_a_to_b_mm"][uid]
                assert abs(z - goal) <= data["vector_tolerance"]
            reports.setdefault(label, set()).add(proof["report_sha256"])
    assert all(len(groups) == 1 for groups in reports.values())
