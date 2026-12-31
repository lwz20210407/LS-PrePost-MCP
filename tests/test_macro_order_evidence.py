"""Reconstruct the paired Windows replay contracts and readbacks from public identifiers."""

import hashlib
import json
import re
from pathlib import Path

from examples.workflows import macro_order as order
from examples.workflows.engineering_request import ROOT
from ls_prepost_mcp.program_bundle import identity

CLIENT = Path(order.__file__)
PATH = CLIENT.parents[2] / "docs/decisions/evidence/a05-macro-order/runs.json"
MATRIX = json.loads(PATH.read_bytes())


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def test_public_input_and_paired_replay_identities():
    assert sha(PATH.read_bytes().replace(b"\r\n", b"\n")) == (
        "1c8e4402a205dd7eb27f1e4c7821a8935c3b529cb2a5bd54eedc6c5f6a714eae"
    )
    assert MATRIX["base_commit"] == "b017fa74d917a125c60bd52605eeee14b0807165"
    assert MATRIX["client_sha256_lf"] == sha(CLIENT.read_bytes().replace(b"\r\n", b"\n"))
    table = json.loads((ROOT / "docs/decisions/evidence/a08-part-sets/models.json").read_bytes())
    (model,) = [r for r in table["cases"] if r["case"] == "spotweld-iii"]
    assert MATRIX["model"] == model["case"] and MATRIX["model_sha256"] == model["sha256"]
    sources, requests = order.design(101, 2, 102)
    assert MATRIX["source_sha256"] == {k: sha(text.encode()) for k, text in sources.items()}
    assert len(set(MATRIX["source_sha256"].values())) == 2
    for source in sources.values():
        for name, overrides, uid, target in requests:
            row = MATRIX["selections"][target]
            spec, picked, outputs, _, bound, meta = order.replay.plan(source, name, overrides)
            assert row["parameters"] == meta["parameters"] == dict(probe=uid, target=target)
            assert row["macro"] == name and row["overrides"] == overrides and picked == uid
            assert spec["kind"] == row["selection_kind"]
            raw = bound.replace("\n", "\r\n").encode()
            assert sha(raw) == row["replay_sha256"]
            deps = [
                dict(name=k, size=len(v), sha256=sha(v))
                for k, v in (("ready.scl", order.replay.gate.READY.encode()), ("replay.mac", raw))
            ]
            contract = dict(
                language="cfile",
                dependencies=deps,
                outputs=outputs,
                expected_counts={"nodes": model["node_count"]},
            )
            assert identity(order.replay.gate.ENTRY.encode(), contract) == row["bundle_sha256"]


def test_four_versions_match_native_selections_in_both_orders():
    ids = {"joint.k": [101], "panel.k": list(range(201, 225)), "alternate.k": [102]}
    cases = {(key, target) for key in ("AB", "BA") for target in ids}
    versions = {f"4.{minor}.0.1": "full" if minor < 12 else "compact" for minor in range(10, 14)}
    jobs, executables = set(), set()
    assert set(MATRIX["selections"]) == ids.keys()
    for batch in MATRIX["batches"]:
        assert versions.pop(batch["file_version"]) == batch["profile"]
        executables.add(batch["executable_sha256"])
        missing = cases.copy()
        for row in batch["runs"]:
            key, target = row["order"], row["export_name"]
            missing.remove((key, target))
            request = MATRIX["selections"][target]
            assert row["status"] == "succeeded" and request["selected_ids"] == ids[target]
            assert row["position"] == order.ORDERS[key].index(request["macro"]) + 1
            assert row["ready_sha256"] == sha(b"70 0\r\n")
            values = [len(ids[target]), *ids[target]]
            assert row["selection_sha256"] == sha("".join(f"{n}\r\n" for n in values).encode())
            for field in ("export_sha256", "trace_sha256"):
                assert re.fullmatch("[a-f0-9]{64}", row[field])
            jobs.update(row[k] for k in ("macro_job_id", "prepared_job_id", "native_job_id"))
        assert not missing
    assert not versions and len(executables) == 4
    assert len(jobs) == 72 and all(re.fullmatch("[a-f0-9]{32}", k) for k in jobs)
