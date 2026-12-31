"""D88. Nonzero SPCFORC moments through full and compact extract_database."""

import hashlib
import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / "docs/decisions/evidence/q06-native-binout-refresh"


def load():
    payload = (FOLDER / "nonzero-moment-d88.json").read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(payload).hexdigest() == "760d443648c551274749f6be043835c4486c4237b85592d91beb1f28a4dd160c"
    return json.loads(payload)


def test_qd_moments_bind_the_original_database_and_recorded_native_build():
    proof = load()
    assert proof["source"] == {
        "head": "8d347529ab5bb0f3a8c945791396e19cd263d5f5",
        "tree": "95ef8a989160443b20a71636855f0183eb29a328",
        "count": 1450,
        "snapshot": "08ddb644e0b6aed8bb87dd572a314b05c06cb6b8d3d66959ebff0dbdf84b7164",
    }
    assert proof["plan"] == "eac90ed611e6f4d7c3374403d36c5735585c45b85408e6aaec5a715c36e3cb68"
    assert proof["audit"] == "293a82a86a72c77e3ad7c798c569b071df08aee799d91a9ff042fe7e189b5c3d"
    assert set(proof["modules"]) == {
        "native_binout_database.py", "native_binout_scl.py", "native_numbers.py",
        "domain/results/mpp_shards.py", "results_target_tools.py",
    }
    for name, digest in proof["modules"].items():
        source = proof["source"]["head"] + ":src/ls_prepost_mcp/" + name
        raw = subprocess.check_output(["git", "show", source], cwd=ROOT)
        assert hashlib.sha256(raw).hexdigest() == digest
    earlier = json.loads((FOLDER / "binary-56.json").read_bytes())
    old = [r for r in earlier["runs"] if r["file_version"] == proof["version"] == "4.14.0.1"]
    assert {r["exe_sha256"] for r in old} == {proof["exe_sha256"]}
    assert {x["configuration_sha256"] for r in old for x in r["observations"]} == {proof["configuration_sha256"]}
    assert set(proof["inputs"]) == {"binout", "binout0001"}
    for name, original in proof["inputs"].items():
        assert original["commit"] == "805e19645c2acaf8725194a0803e2e86fda7201d"
        assert original["repo"] == "qd-cae/qd-cae-python"
        assert original["path"] == "qd/cae/dyna_cpp/dyna/binout/lsda/" + name
        assert re.fullmatch("[0-9a-f]{40}", original["blob"]) and original["size"] > 0
    assert proof["inputs"]["binout"]["sha256"] == "fe94935c05b605b50eed8f12b432d1fe5c2540fc9278945cf58702482dd12643"


def test_four_requested_nodes_preserve_user_order_and_match_the_full_moment_registry():
    proof = load()
    selected, all_nodes = proof["runs"]
    ids = proof["raw"]["ids"]
    assert len(ids) == len(set(ids)) == 114 and all(type(i) is int and i > 0 for i in ids)
    assert selected["profile"] == "full" and selected["user_ids"] == [34635, 32040, 34054, 32044]
    assert selected["stored_columns"] == [113, 0, 80, 2] and selected["nonzero"] == 12679
    assert all_nodes["profile"] == "compact" and all_nodes["user_ids"] == ids
    assert all_nodes["stored_columns"] == list(range(114)) and all_nodes["nonzero"] == 361373
    assert proof["raw"]["peak"] == dict(id=34054, state=2624, time=26.230188645790285, value=-1.325509465875094)
    assert len({job[key] for job in proof["runs"] for key in ("host", "child")}) == 4
    for job in proof["runs"]:
        assert job["selected_reference_native_time_sha256"] == (
            "f4f74713fb4f0ecb352bf07ddac2e0dc6cbce1519f42595d2c016704aaca636e"
        )
        assert job["states"] == 3200 and job["samples"] == 3200 * len(job["user_ids"])
        assert [ids[i] for i in job["stored_columns"]] == job["user_ids"]
        assert job["at_peak"] == -1.3255094289779663
        assert 0 < abs(proof["raw"]["peak"]["value"] - job["at_peak"]) <= job["max_abs_error"] < 5.96e-8
        assert job["max_time_error"] == 9.53114895452245e-7
        for field in ("native_csv", "host_csv", "host_manifest", "native_manifest", "engine", "request"):
            assert re.fullmatch("[0-9a-f]{64}", job[field])
