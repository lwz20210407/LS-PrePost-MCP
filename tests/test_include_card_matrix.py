"""Compare five clean captures with earlier public Bolt A byte checks."""

import json
import re
from datetime import datetime
from pathlib import Path

PROOFS = Path(__file__).resolve().parents[1] / "docs/decisions/evidence"


def test_include_edit_five_builds():
    raw = (PROOFS / "p02-five-builds/evidence.json").read_text(encoding="utf8")
    assert not re.search(r"(?<!\w)[a-zA-Z]:[\\/]|/Users/|/home/|\\\\", raw)
    proof = json.loads(raw)
    prior = json.loads((PROOFS / "p02-include-cards/observations.json").read_bytes())
    assert proof["working_tree_dirty"] is False and prior["source"]["working_tree_dirty"] is True
    assert proof["commit"] == "5dc6dfc0af9c0a57d125990c25d2ab9b83e2082b"
    assert proof["snapshot"] == "eed759cc13b0261e2d522091858df55c576ecc39222fec73ebcad1bde849e381"
    assert proof["source"] == prior["input_files"] and len(proof["source"]) == 4
    assert [(p["token"], p["source"], p["value"]) for p in proof["params"]] == [
        ("&tEnd", "5.0", 5.0), ("&dtPlot", "TEnd/100.0", 0.05)]
    for ref in prior["runs"]:
        assert [e["target_sha256"] for e in ref["edits"]] == [proof["field"], proof["insert"], proof["field"]]
        assert [e["tree_sha256"] for e in ref["saves"]] == proof["save_trees"]
    assert len(set(proof["save_trees"])) == 2
    runs = proof["runs"]
    assert [(r["version"], r["profile"]) for r in runs] == [
        ("4.13.0.1", "full"), ("4.10.0.1", "full"), ("4.11.0.1", "compact"),
        ("4.12.0.1", "full"), ("4.14.0.1", "compact")]
    assert len({r["exe_sha256"] for r in runs}) == 5
    ids, processes, manifests = [], [], []
    for run in runs:
        assert all(re.fullmatch(r"[0-9a-f]{64}", run[k]) for k in ("exe_sha256", "config_sha256", "raw_report"))
        assert len(run["edits"]) == 3
        bad = run["rejected"]
        assert bad["status"] == "failed" and bad["dangling"] == prior["runs"][0]["rejected"]["dangling"]
        ids.extend([*run["edits"], bad["job_id"]])
        checks = run["check"]
        assert [item["raw_reopen"] for item in checks] == [False, True, False, True]
        assert [item["source"] for item in checks] == [proof["insert"]] * 2 + [proof["field"]] * 2
        for before, after in (checks[:2], checks[2:]):
            assert before["save"] == after["save"]
            ids.append(after["save"])
        for item in checks:
            assert item["inventory"] == dict(nodes=1946, elements=1341, states=1)
            assert item["parts"] == [10, 20, 100] and item["engine"] == "unverified"
            assert item["pid"] > 0 and re.fullmatch(r"[0-9a-f]{64}", item["manifest"])
            processes.append((datetime.fromisoformat(item["started"]), datetime.fromisoformat(item["ended"])))
            manifests.append(item["manifest"])
            ids.append(item["job"])
    assert len(ids) == len(set(ids)) == 50 and all(re.fullmatch(r"[0-9a-f]{32}", v) for v in ids)
    assert len(processes) == len(set(manifests)) == 20
    assert all(a < b for a, b in processes)
    assert all(a[1] <= b[0] for a, b in zip(processes, processes[1:]))
