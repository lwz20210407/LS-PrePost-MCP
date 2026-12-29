"""Reopen fails with zero nodes even though the initial input was nonempty."""

import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/decisions/evidence"
SOURCE = "2c9e3274ed16836a9d3efd2cbe1ab8a24e91477ba0bff7e66791bc9f710be33e"
EMPTY = "6644b32b48c95facd2082e680ee61b61f012e6c670f1bbd29852fa391f046f04"


def _sha(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def test_actual_empty_reopen_preserves_the_failed_native_read_and_the_zero_node_difference():
    source = EVIDENCE / "p11-reopen-drift/empty.json"
    assert _sha(source) == "adbe42fe20dcc46c433ca7bf474fd960e2cf8d3db702c0550901f405c1871cb5"
    data = json.loads(source.read_bytes())
    assert data["task"] == "P11"
    assert data["head"] == "0cb08753efaad7974a77e3a3b772368bedbc1cd1"
    assert data["tree"] == "22bce6fa0e039c3379ee552765bdc0af98d3c9aa"
    assert data["snapshot"] == "ac88d28efc42f910c90263a8b2a994227367c6316b9c85f6f3fd186af8913715"
    files = data["files_lf"]
    assert len(files) == 12
    assert {
        "tests/test_save_reopen_empty_native.py",
        "src/ls_prepost_mcp/embedded.py",
        "src/ls_prepost_mcp/model_save.py",
        "src/ls_prepost_mcp/compact_server.py",
    } <= files.keys()
    for path, expected in files.items():
        assert _sha(ROOT / path) == expected, path

    prior = json.loads((source.parent / "drift.json").read_bytes())
    old_jobs = set()
    for group in prior["runs"]:
        for row in group["cases"]:
            old_jobs.add(row["job"])
            old_jobs.update(o["job"] for o in row["observations"].values())
    assert len(old_jobs) == 90
    ids, hashes = set(), set()
    groups = data["runs"]
    assert [g["version"] for g in groups] == [f"4.{v}.0.1" for v in range(10, 15)]
    for group, previous in zip(groups, prior["runs"], strict=True):
        for k in ("version", "binary_sha256", "config_sha256"):
            assert group[k] == previous[k]
        assert [row["profile"] for row in group["cases"]] == ["full", "compact"]
        for row in group["cases"]:
            assert row["status"] == "failed" and row["artifacts"] == 0
            assert row["source_sha256"] == row["restored_sha256"] == SOURCE
            assert row["empty_sha256"] == EMPTY
            assert row["differences"] == [dict(phase="after_reopen", field="nodes", expected=2, actual=0)]
            ids.add(row["job"])
            hashes.add(row["reply_sha256"])
            observations = row["observations"]
            assert set(observations) == {"before_save", "after_reopen"}
            for phase, obs in observations.items():
                ids.add(obs["job"])
                hashes.update((obs["reply_sha256"], obs["engine_sha256"]))
                assert obs["pid"] > 0 and obs["engine"] == "unverified"
                if phase == "before_save":
                    assert obs["status"] == "succeeded" and obs["raw_reopen"] is False
                    assert obs["counts"] == dict(nodes=2, elements=0, states=1) and obs["parts"] == []
                else:
                    assert obs["status"] == "failed" and obs["raw_reopen"] is True
                    assert obs["counts"] == dict(nodes=0) and obs["parts"] is None
    assert len(ids) == 30 and ids.isdisjoint(old_jobs)
    assert all(re.fullmatch("[a-f0-9]{32}", x) for x in ids)
    assert len(hashes) == 50 and all(re.fullmatch("[a-f0-9]{64}", x) for x in hashes)
