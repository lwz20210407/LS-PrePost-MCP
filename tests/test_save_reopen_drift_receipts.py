"""Offline validation of actual save_model mismatches observed only on the second native read."""

import hashlib
import json
import re
from itertools import product
from pathlib import Path

from tests.compact_policy_evidence import assert_compact_direct_extension
from tests.embedded_registry_evidence import before_registry_guards
from tests.export_notice_evidence import SERVICE_NAME, check_nonexport_service

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/decisions/evidence"
ORIGINAL = {
    "main.k": "579ec9657fb46c58ece116006a6643fe1270d143b71da9936135d570b1aaa4e1",
    "mesh.k": "fd8058530755d60a0f005c2df7bfc161b8ac2a7509a3a95eb47d6a35bb9a3598",
    "nodes.k": "0cf172f6f874a0bc874f21bce062d4da505e73c33a877caca7d8ffbe9065ec5a",
}
CHANGES = {
    "nodes": ("nodes.k", "3f3faaa144099ec7de08f62eea83e81b20a939929ce20e3b2aa18af7c9f13a16"),
    "elements": ("mesh.k", "8888a421c60328298d1dd526a6842af5c2fa784d59af33c860d5b61c770486d8"),
    "part_ids": ("mesh.k", "465f82989a11f5c4ea9efd6db9b9efb4c419a946fa64b52cc4c9194ec0261318"),
}


def _digest(path):
    return hashlib.sha256(before_registry_guards(path)).hexdigest()


def _record():
    path = EVIDENCE / "p11-reopen-drift/drift.json"
    assert _digest(path) == "5c6a6c3a02294fc7260ae35f65fbaef3b5264473165a253a74a889a815569c71"
    return json.loads(path.read_bytes())


def test_reopen_capture_identifies_both_tools_and_the_measured_product():
    data = _record()
    assert data["head"] == "7a122b236ef696d2961eec6e8f7085b7fb62327a"
    assert data["tree"] == "9d93d56d5d7662297934ed7c8c9e0a6db5ea0363"
    assert data["snapshot"] == "856599aa22b5036df0ad357394baf28545f90a9dc3da5dc3b06458ea7fa8dfdf"
    assert data["task"] == "P11" and len(data["files_lf"]) == 13
    assert {
        "tests/test_save_reopen_drift_native.py",
        "src/ls_prepost_mcp/model_save.py",
        "src/ls_prepost_mcp/domain/model/persist.py",
        "src/ls_prepost_mcp/compact_server.py",
    } <= data["files_lf"].keys()
    _exclusive(data)


def _exclusive(data):
    source = EVIDENCE / "p11-reopen-drift/drift-75.json"
    assert _digest(source) == "3d221ec6de3336314f129f8e75c7e8039168834dcd717073228eda258aa9836b"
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
    compact = "src/ls_prepost_mcp/compact_server.py"
    assert {p for p in after if before[p] != after[p]} == {persist, compact}
    assert_compact_direct_extension(ROOT / compact, before[compact])
    for path, expected in after.items():
        if path == SERVICE_NAME:
            check_nonexport_service(ROOT / path, expected)
        else:
            assert _digest(ROOT / path) == expected, path
    for old, new in zip(data["runs"], current["runs"], strict=True):
        for key in ("binary_sha256", "config_sha256", "version"):
            assert old[key] == new[key]
    return current


def test_five_versions_report_the_exact_after_reopen_difference_without_artifacts():
    data = _record()
    first_jobs, first_hashes = _validate_drift(data)
    next_jobs, next_hashes = _validate_drift(_exclusive(data))
    assert first_jobs.isdisjoint(next_jobs)
    assert first_hashes.isdisjoint(next_hashes)


def _validate_drift(data):
    baseline = json.loads((EVIDENCE / "p11-save-stdio/reopen-guard.json").read_bytes())
    apps = {(g["version"], g["profile"]): g["executable_sha256"] for g in baseline["groups"]}
    groups = data["runs"]
    assert [g["version"] for g in groups] == [f"4.{v}.0.1" for v in range(10, 15)]
    ids, hashes = set(), set()
    for group in groups:
        cases = group["cases"]
        assert len(cases) == 6
        assert {(x["profile"], x["change"]) for x in cases} == set(product(("compact", "full"), CHANGES))
        for row in cases:
            assert apps[group["version"], row["profile"]] == group["binary_sha256"]
            assert row["status"] == "failed" and row["artifacts"] == 0
            ids.add(row["job"])
            hashes.add(row["reply_sha256"])
            change = row["change"]
            name, during = CHANGES[change]
            assert row["originals"] == ORIGINAL
            assert row["mutation"] == dict(
                file=name, before=ORIGINAL[name], during=during, restored=ORIGINAL[name]
            )
            initial = dict(counts=dict(nodes=4, elements=1), part_ids=[1])
            final = dict(
                counts=dict(nodes=4 + (change == "nodes"), elements=1 + (change == "elements")),
                part_ids=[7 if change == "part_ids" else 1],
            )
            field = "part_ids" if change == "part_ids" else "counts"
            assert row["differences"] == [
                dict(phase="after_reopen", field=field, expected=initial[field], actual=final[field])
            ]
            assert set(row["observations"]) == {"before_save", "after_reopen"}
            for phase, expected in (("before_save", initial), ("after_reopen", final)):
                obs = row["observations"][phase]
                assert obs["pid"] > 0 and obs["engine"] == "unverified" and obs["status"] == "succeeded"
                assert obs["raw_reopen"] is (phase == "after_reopen")
                assert obs["counts"] == dict(expected["counts"], states=1)
                assert obs["parts"] == expected["part_ids"]
                ids.add(obs["job"])
                hashes.update((obs["engine_sha256"], obs["reply_sha256"]))
    assert len(ids) == 90 and all(re.fullmatch("[a-f0-9]{32}", uid) for uid in ids)
    assert len(hashes) == 150 and all(re.fullmatch("[a-f0-9]{64}", h) for h in hashes)
    return ids, hashes
