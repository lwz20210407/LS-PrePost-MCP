"""Reopen fails with zero nodes even though the initial input was nonempty."""

import hashlib
import json
import re
from pathlib import Path

from tests.embedded_registry_evidence import before_registry_guards
from tests.export_notice_evidence import SERVICE_NAME, check_nonexport_service

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/decisions/evidence"
SOURCE = "2c9e3274ed16836a9d3efd2cbe1ab8a24e91477ba0bff7e66791bc9f710be33e"
EMPTY = "6644b32b48c95facd2082e680ee61b61f012e6c670f1bbd29852fa391f046f04"


def _sha(path):
    return hashlib.sha256(before_registry_guards(path)).hexdigest()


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

    source = EVIDENCE / "p11-reopen-drift/empty-75.json"
    assert _sha(source) == "76225cdac1150066ad3f5f60729a74003898e576d46e65ca1c74c1f67709d0a0"
    current = json.loads(source.read_bytes())
    assert [g["version"] for g in current["runs"]] == [f"4.{v}.0.1" for v in (13, 10, 11, 12, 14)]
    current["runs"].sort(key=lambda g: g["version"])
    assert current["task"] == "P11"
    assert current["head"] == "a6dde2a55e0040b92b77af25596cbc47468134ff"
    assert current["tree"] == "be2ab9229f102e3fc7f9c220a7ad6f9c835c8a5b"
    assert current["snapshot"] == "29726996091591bd0f262cab244e1126d9ae3facea7c022f40c761a635c75734"
    before, after = data["files_lf"], current["files_lf"]
    assert before.keys() == after.keys()
    persist = "src/ls_prepost_mcp/domain/model/persist.py"
    assert before[persist] == "6cff650411a689c48f1d9b041dbb93cb195143f276e560ba5e206ff865b02fc1"
    assert {p for p in after if before[p] != after[p]} == {persist}
    for path, expected in after.items():
        if path == SERVICE_NAME:
            check_nonexport_service(ROOT / path, expected)
        else:
            assert _sha(ROOT / path) == expected, path
    for old, new in zip(data["runs"], current["runs"], strict=True):
        for key in ("binary_sha256", "config_sha256", "version"):
            assert old[key] == new[key]
    first_jobs, first_hashes = _validate_empty(data, "drift.json")
    next_jobs, next_hashes = _validate_empty(current, "drift-75.json")
    assert first_jobs.isdisjoint(next_jobs)
    assert first_hashes.isdisjoint(next_hashes)


def _validate_empty(data, paired):
    prior = json.loads((EVIDENCE / "p11-reopen-drift" / paired).read_bytes())
    if paired == "drift-75.json":
        prior["runs"].sort(key=lambda g: g["version"])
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
    return ids, hashes
