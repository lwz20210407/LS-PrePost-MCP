"""D90 direct MCP checks of the raw binaski axes, including the old rejected cases."""

import hashlib
import json
import re
import subprocess
from pathlib import Path

from tests.nonfield_reader_evidence import checked_d90_binout
from tests.results_help_evidence import checked_source

ROOT = Path(__file__).resolve().parents[1]
DIRECTORY = ROOT / "docs/decisions/evidence/q06-native-binout-refresh"


def load(name="spcforc-xy-d90.json", digest="f6d6ab8553bcb0a3011d78b741a67212cc84b37aa8d60b3bdc751caabaf2ffe1"):
    content = (DIRECTORY / name).read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(content).hexdigest() == digest
    return json.loads(content)


def test_two_failed_header_assumptions_are_distinct_from_the_native_diagnostics():
    proof = load()
    assert proof["source"] == {
        "head": "7fd277db18e96c12f0dc126fcb75edd2b3420b36",
        "tree": "4286ef76b282e1cc84ca25bc4774b75ee8ab4120",
        "snapshot": "be8531ddaadf3848329302e54a9d13321ccef4f9097d6e57372187a9532b24cc",
        "count": 1459,
    }
    assert proof["audit"] == "3af7292b7eef0ffb18e2d7ed520f7b2894f491e46ee13deb09f0d48a727d9795"
    assert proof["plan"] == "c5a78e45a4bdbeb5cf9bd82bcc0ea8911e7093684be4fb909d155d3f746a39d2"
    assert set(proof["modules"]) == {
        "native_binout_database.py", "native_spcforc_xy.py", "native_binout_scl.py", "native_numbers.py",
        "domain/results/mpp_shards.py", "results_target_tools.py",
    }
    d90 = checked_d90_binout()
    for name, digest in proof["modules"].items():
        relative = "src/ls_prepost_mcp/" + name
        original = subprocess.check_output(["git", "show", proof["source"]["head"] + ":" + relative], cwd=ROOT)
        active = (ROOT / relative).read_bytes().replace(b"\r\n", b"\n")
        assert hashlib.sha256(original).hexdigest() == digest
        if name in d90:
            assert original == d90[name]
        elif name == "results_target_tools.py":
            checked_source(ROOT / relative)
        else:
            assert original == active
    controls = proof["original_controls"]
    assert {k: c["group"] for k, c in controls.items()} == {"xya": "413f", "xyb": "413m"}
    for item in controls.values():
        pilot = proof["diagnostics"][item["group"]]
        assert item["original_status"] == "header_rejected" and item["engine"] != pilot["engine"]
        assert item["command"] != pilot["command"] and item["csv"] == pilot["csv"]
        assert item["checked_after_failure"] == proof["stats"][item["group"][-1]]


def test_four_builds_repeat_exact_ids_and_the_same_xy_payloads():
    proof = load()
    old = load("binary-56.json", "6eb2d52afbed0432aca11510d9597ba775794d83c917b4701de1a3e031c11140")
    qd = load("nonzero-moment-d88.json", "760d443648c551274749f6be043835c4486c4237b85592d91beb1f28a4dd160c")
    assert proof["inputs"]["bolt"] == old["sources"]["bolt"]
    assert proof["inputs"]["qd"] == {k: v["sha256"] for k, v in qd["inputs"].items()}
    groups = proof["measurements"]
    assert set(proof["profiles"]) == {"410", "411", "412", "413"}
    assert groups.keys() == proof["diagnostics"].keys() == {v + k for v in proof["profiles"] for k in "fmq"}
    jobs = {r[key] for r in groups.values() for key in ("host", "native")}
    assert len(jobs) == 24 and all(re.fullmatch("[a-f0-9]{32}", job) for job in jobs)
    assert {r["engine"] for r in groups.values()}.isdisjoint(r["engine"] for r in proof["diagnostics"].values())
    refused = {
        r["call_id"]: (run, r) for run in old["runs"] for r in run["observations"] if r["status"] == "refused"
    }
    assert len(refused) == 24 and jobs.isdisjoint(refused)
    identities = {"f": (45, 1000, 43470), "m": (2, 1000, 0), "q": (4, 3200, 12679)}
    prior = set()
    for slot, rec in groups.items():
        profile = proof["profiles"][slot[:3]]
        assert rec["file_version"] == profile["version"] == f"4.{slot[1:3]}.0.1"
        assert rec["profile"] == profile["profile"] == ("compact" if slot.startswith("411") else "full")
        pilot = proof["diagnostics"][slot]
        stats = proof["stats"][slot[-1]]
        assert rec["command"] == pilot["command"] and rec["xy"] == pilot["csv"] == stats["xy"]
        n, length, nonzero = identities[slot[-1]]
        assert (stats["series"], stats["states"], stats["nonzero"]) == (n, length, nonzero)
        assert stats["samples"] == n * length and stats["max_time_error"] < 9.53e-7
        assert stats["max_abs_error"] <= {"f": 5.001e-12, "m": 0.0, "q": 5.945e-8}[slot[-1]]
        if slot.endswith("q"):
            assert rec["prior_host"] == qd["runs"][0]["host"] and rec["reader"] == qd["runs"][0]["host_csv"]
            continue
        run, old_record = refused[rec["prior_host"]]
        prior.add(rec["prior_host"])
        assert run["file_version"] == rec["file_version"] and run["exe_sha256"] == profile["exe_sha256"]
        assert old_record["configuration_sha256"] == profile["config_sha256"]
        assert old_record["database"] == "spcforc" and old_record["component"] == (
            "x_force" if slot.endswith("f") else "x_moment"
        )
        assert old_record["reader_sha256"] == rec["reader"] and old_record["reader_samples"] == n * length
    assert len(prior) == 8
    assert {refused[uid][1]["database"] for uid in refused.keys() - prior} == {"elout", "rcforc"}
    assert sum(proof["stats"][key[-1]]["samples"] for key in groups) == 239200
