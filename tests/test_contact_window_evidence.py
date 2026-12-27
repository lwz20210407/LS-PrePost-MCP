"""Local contact estimates do not turn missing whole-model checks into a pass."""

import json
import re
from pathlib import Path

import pytest


def test_contact_window_public_observations():
    path = (
        Path(__file__).resolve().parents[1] / "docs/decisions/evidence/p06-contact-window/observations.json"
    )
    raw = path.read_text(encoding="utf8")
    assert not re.search(r"(?<!\w)[a-zA-Z]:[\\/]|/Users/|/home/|\\\\", raw)
    proof = json.loads(raw)
    assert proof["task"] == "P06" and proof["level"] == "L1" and proof["units"] == "model_coordinates"
    assert proof["native_verified"] is proof["solver_run"] is False
    assert proof["source"]["server_dirty"] is False and proof["source"]["client_external"] is True
    assert proof["source"]["server_revision"] == "c2c26ff3e1dbb299c0ad536a7e4790727daa1249"
    projectile, ball = proof["cases"]
    assert (projectile["id"], projectile["profile"], projectile["segment_count"]) == (
        "projectile",
        "full",
        16,
    )
    assert (ball["id"], ball["profile"], ball["segment_count"]) == ("ball", "compact", 4)
    assert projectile["source_sha256"] == "ca690bbcad78c67f006a64a2887da31a1756604d715997ef81e5774e0bdb90ee"
    assert ball["source_sha256"] == "8026b1db9aab4fbb8a890337e6aa64d9fce977346d428451d0ac4f57a6a8da63"
    assert "max_slave_nodes" in projectile["source_contacts"]["missing"][0]["reason"]
    assert ball["source_contacts"]["missing"][0]["keyword"].endswith("_ID")
    jobs = set()
    for case in proof["cases"]:
        source = case["source_contacts"]
        assert source["status"] == "missing" and source["complete"] is False
        assert source["candidate_count"] is None and source["evaluated"] == 0 and source["total"] == 1
        assert case["whole_copy_contact_coverage"] == dict(
            total=2, evaluated=1, status="missing", candidate_count=None
        )
        assert len(case["frames"]) == 4 and case["frames"][0]["translation"] == [0, 0, 0]
        assert case["frames"][0]["candidates"] == []
        for frame in case["frames"]:
            job = frame["job"]
            assert job["job_id"] not in jobs and re.fullmatch("[0-9a-f]{32}", job["job_id"])
            jobs.add(job["job_id"])
            assert all(re.fullmatch("[0-9a-f]{64}", job[k]) for k in ("sha256", "receipt_sha256"))
            assert 0 <= frame["max_coordinate_error"] < 1e-9
            nodes = [c["node"] for c in frame["candidates"]]
            assert len(nodes) == len(set(nodes)) and set(nodes) <= set(case["selected_nodes"])
            assert all(
                len(c["master_face"]) == 4 and c["depth"] > case["tolerance"] for c in frame["candidates"]
            )

    def hits(frame):
        return {v["node"]: v["depth"] for v in frame["candidates"]}

    _, edge, interior, away = projectile["frames"]
    assert edge["translation"] == [0, 0, -0.03] and edge["excluded_negative_y"] == [10, 19]
    assert hits(edge) == pytest.approx({13: 0.03 - 0.02943277}, abs=1e-10)
    assert interior["translation"] == [0, 0.1, -0.03]
    assert hits(interior) == pytest.approx(
        {10: 0.03 - 0.003280908, 19: 0.03 - 0.01306745, 13: 0.03 - 0.02943277}, abs=1e-10
    )
    assert away["translation"] == [0, 0.1, 0.03] and not hits(away)
    _, above, below, ring = ball["frames"]
    for frame, dz in ((above, -4.98), (below, -5.03)):
        assert frame["translation"] == [0, 0, dz]
        assert hits(frame) == pytest.approx({14281: 0.05 - abs(5 + dz)}, abs=1e-10)
    assert ring["translation"] == [0, 0, -5.29129]
    assert hits(ring) == pytest.approx({n: 0.05 for n in (14268, 14280, 14282, 16889)}, abs=1e-10)

    rejected = proof["far_field_control"]
    assert rejected["exit"] == 1 and rejected["report_created"] is False and rejected["job_id"] not in jobs
    assert rejected["translation"] == [0, 0, 100]
    row = rejected["repeated_check"]
    assert row["checked"] is False and row["line"] == projectile["site"]["line"]
    assert row["coverage"] == dict(slave_nodes=27, nearest_feature_evaluated=0, unsearched_slave_nodes=27)
