"""Bind the contact selector diagnoses and D93 product runs to the earlier failures."""

import hashlib
import json
import re
import subprocess
from pathlib import Path

from tests.native_xy_evidence import checked_d93_source

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / "docs/decisions/evidence/q06-native-binout-refresh"


def load(name="rcforc-xy-d93.json", checksum="dce7c71a924c3619906965372d9bd2f680c85b90f000f2afd34e80e96ff3d596"):
    raw = (FOLDER / name).read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == checksum
    return json.loads(raw)


def test_contact_evidence_keeps_the_original_selector_mistakes_and_source():
    proof = load()
    assert proof["source"] == {
        "head": "3c0f23f734e02362c47e6c15b6b65d5889f37034",
        "tree": "7aac5d1fedb3d7fefd055aa31457ef2cd85eccf2",
        "snapshot": "51f316c432172443a5c86374cae6f79b4a8907047ebea280612dd954d1d229ee",
        "count": 1472,
    }
    assert proof["plan"] == "5b2e37341c03917660cccb107fef619cd0d9eb4704a40deb2201b4a1a702be4f"
    assert proof["audit"] == "bc24d70c8276f93adb703b7ab1a8fa6f4495052549e572b7427881362bc2b102"
    assert set(proof["modules"]) == {
        "native_binout_database.py", "native_binout_xy.py", "native_rcforc_xy.py", "native_binout_scl.py",
        "native_numbers.py", "domain/results/mpp_shards.py", "results_target_tools.py",
    }
    for name, digest in proof["modules"].items():
        relative = "src/ls_prepost_mcp/" + name
        original = subprocess.check_output(["git", "show", proof["source"]["head"] + ":" + relative], cwd=ROOT)
        assert hashlib.sha256(original).hexdigest() == digest
        assert original == checked_d93_source(ROOT / relative)
    assert proof["dialog"]["selectors"] == ["S-2: Contact Force Between Sheets", "M-2: Contact Force Between Sheets"]
    assert proof["dialog"]["files"]["visible.json"] == (
        "edb05e0b9eb3e8d53c52c26d8222d40082fa4f8dc9895f7dac51fa556efdd426"
    )
    controls = proof["controls"]
    assert len(controls) == 14
    assert controls["rca413f"]["header"] == ["Time", "y_force @ Slave-0", ""]
    assert controls["rcb413f"]["header"] == ["Time", "y_force @ Slave-0", "y_force @ Master-0", ""]
    for slot, n in (("rca413f", 1), ("rcb413f", 2)):
        assert not controls[slot]["has_both_side_labels_and_values"]
        assert controls[slot]["matches"] == [[1000, 36]] * n


def test_original_refusals_link_to_fresh_mcp_calls_and_reversed_diagnostics():
    proof = load()
    old = load("binary-56.json", "6eb2d52afbed0432aca11510d9597ba775794d83c917b4701de1a3e031c11140")
    assert proof["inputs"] == old["sources"]["bolt"]
    refused = {
        item["call_id"]: (run, item) for run in old["runs"] for item in run["observations"]
        if item["database"] == "rcforc" and item["status"] == "refused"
    }
    calls = proof["measurements"]
    assert set(calls) == {v + k for v in ("410", "411", "412", "413") for k in "fm"}
    assert {rec["prior"] for rec in calls.values()} == set(refused) and len(refused) == 8
    ids = {item[key] for item in calls.values() for key in ("host", "native")}
    assert ids.isdisjoint(refused) and len(ids) == 16 and all(re.fullmatch("[a-f0-9]{32}", uid) for uid in ids)
    assert {r["engine"] for r in calls.values()}.isdisjoint(r["engine"] for r in proof["controls"].values())
    for slot, rec in calls.items():
        run, prior = refused[rec["prior"]]
        v = slot[:3]
        profile = proof["profiles"][v]
        assert rec["profile"] == profile["profile"] == ("compact" if v == "411" else "full")
        assert rec["file_version"] == profile["version"] == run["file_version"] == f"4.{v[1:]}.0.1"
        assert run["exe_sha256"] == profile["exe_sha256"]
        assert prior["configuration_sha256"] == profile["config_sha256"]
        assert prior["reader_sha256"] == rec["reader"] and prior["reason"] == "idtype_not_reset"
        field = "y_force" if slot[-1] == "f" else "x_moment"
        assert field == prior["component"] == rec["field"]
        prefix = "rcd" if v == "413" else "rce"
        diagnostic = proof["controls"][prefix + slot]
        stats = proof["stats"][field]
        assert rec["command"] == diagnostic["command"] and rec["xy"] == diagnostic["csv"] == stats["xy"]
        assert diagnostic["header"] == ["Time", field + " @ Slave-2", field + " @ Master-2", ""]
        assert diagnostic["has_both_side_labels_and_values"] and diagnostic["matches"] == [[1000, 36], [36, 1000]]
        assert (stats["samples"], stats["nonzero"], stats["states"], stats["series"]) == (2000, 1928, 1000, 2)
        assert stats["max_time_error"] < 4.979e-11
        assert stats["max_abs_error"] < (5.001e-10 if field == "y_force" else 4.923e-11)
        reverse = proof["controls"][prefix + v + "r"]
        assert reverse["header"] == ["Time", "y_force @ Master-2", "y_force @ Slave-2", ""]
        assert reverse["has_both_side_labels_and_values"] and reverse["matches"] == [[36, 1000], [1000, 36]]
        assert reverse["csv"] != rec["xy"]
