"""Read the host-only D68 inventory and clock verification against D56 native outputs."""

import hashlib
import json
import re
import subprocess
from pathlib import Path

from tests.embedded_registry_evidence import before_registry_guards
from tests.export_notice_evidence import SERVICE_NAME, check_nonexport_service

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "docs/decisions/evidence"
HOST = EV / "q01-inventory/host-d68.json"


def digest(path):
    return hashlib.sha256(before_registry_guards(path)).hexdigest()


def verify_sources(expected):
    assert digest(HOST) == "c372e320e39e67815c53089cd9eebfb8204cbfa6e56ee1182714c5589c008656"
    host = json.loads(HOST.read_bytes())
    assert host["head"] == "ee5d35c810e1eec60c47a9795940f082dfe33741"
    assert host["tree"] == "887b47436ef1bd6127a2e9150dc469e8d9575bd4"
    assert host["task"] == "Q01" and host["native_executed"] is host["solver_executed"] is False
    inventory = EV / "q01-inventory/current.json"
    clock = EV / "q01-native-comparison/time-d56.json"
    assert digest(inventory) == host["inventory_sha256_lf"] and digest(clock) == host["time_sha256_lf"]
    native = json.loads(inventory.read_bytes())
    times = json.loads(clock.read_bytes())
    previous = native["source_sha256_lf"] | times["source_identity"]
    assert expected.items() <= previous.items()
    pins = host["source_identity"]
    assert len(pins) == 23 and pins.keys() == previous.keys()
    changed = {k for k in pins if pins[k] != previous[k]}
    assert changed == {"src/ls_prepost_mcp/" + f for f in (
        "domain/results/lasso_backend.py", "embedded.py", "post_tools.py", "service.py")}
    for name, token in pins.items():
        if name == SERVICE_NAME:
            check_nonexport_service(ROOT / name, token)
        else:
            assert digest(ROOT / name) == token, name
        if name in changed:
            raw = subprocess.check_output(["git", "show", times["actual_git_revision"] + ":" + name], cwd=ROOT)
            assert hashlib.sha256(raw.replace(b"\r\n", b"\n")).hexdigest() == previous[name]
    known = {}
    values = 0
    for row in native["runs"].values():
        sample = native["samples"][row["case"]]
        values += sample["verified_live_scalars"]
        known[row["reader"]] = (row["case"], row["profile"], sample["states"], sample["part_id_scope"])
    clocks = {}
    for run in times["runs"]:
        for case in run["cases"]:
            uid = case["result_info_job_id"]
            known[uid] = (case["case_id"], "full", case["states"], case["part_id_scope"])
            clocks[uid] = case["reader_times_sha256"]
    assert values == 277950 and len(known) == 50 and len(clocks) == 25
    archived, fresh = set(known), set()
    partial, states = 0, 0
    for row in host["profiles"]:
        uid = row["job"]
        assert re.fullmatch("[a-f0-9]{32}", uid) and uid not in archived | fresh
        fresh.add(uid)
        assert re.fullmatch("[a-f0-9]{64}", row["manifest_sha256"])
        assert re.fullmatch("[a-f0-9]{64}", row["reader_data_sha256"])
        assert row["links"]
        for original in row["links"]:
            assert known.pop(original) == (row["case"], row["profile"], row["states"], row["part_id_scope"])
            if original in clocks:
                assert row["reader_times_sha256"] == clocks.pop(original)
                states += row["states"]
        if row["case"] in {"projectile", "long-unconfirmed"}:
            assert row["status"] == "partial" and row["part_id_scope"] == "unconfirmed_title_ids"
            partial += 1
        else:
            assert row["status"] == "succeeded"
    assert not known and not clocks and len(fresh) == 20 and partial == 7 and states == 20635
