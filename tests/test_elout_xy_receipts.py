"""Cross-reference each originally rejected D56 call, retaining every historical status."""

import hashlib
import json
import re
import subprocess
from pathlib import Path

from tests.native_xy_evidence import checked_d94_source

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / "docs/decisions/evidence/q06-native-binout-refresh"


def load(name="elout-xy-d94.json", digest="7a9c5bbbd98cc6f40cfee22175bf3fd0459d755b0a652899d61328635b04f274"):
    raw = (FOLDER / name).read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == digest
    return json.loads(raw)


def test_beam_evidence_separates_unusable_dialog_recordings_from_replayed_commands():
    proof = load()
    assert proof["source"] == {
        "head": "00c2391e4b2ce3ef3d72e3106aa9ded392ade36f",
        "tree": "76cb1c14258e7721e52a2b685f21e9e4ac0384b9",
        "snapshot": "3a6275efe72f2cb80d7b6f09b17504497ffff42263ef203148dc7d1c2c585df1",
        "count": 1477,
    }
    assert proof["plan"] == "22a6290008c9c897e17e56518d0ea9e52b6b18767db21c4febc726c0e8735a11"
    assert proof["audit"] == "3f27bdd4cc4d8df7a8157c7c4e2a03953d8b9159fdcc05c1df19297ea5fad4a8"
    assert set(proof["modules"]) == {
        "native_binout_database.py", "native_binout_xy.py", "native_elout_xy.py", "native_binout_scl.py",
        "native_numbers.py", "domain/results/mpp_shards.py", "results_target_tools.py", "native/versions.py",
    }
    for name, digest in proof["modules"].items():
        relative = "src/ls_prepost_mcp/" + name
        original = subprocess.check_output(["git", "show", proof["source"]["head"] + ":" + relative], cwd=ROOT)
        assert hashlib.sha256(original).hexdigest() == digest
        assert original == checked_d94_source(ROOT / relative)
    dialog = proof["dialog"]
    assert dialog["ela"]["result"] == "private_dialog_only" and dialog["ela"]["member"] == ["1000000"]
    assert dialog["elb"]["after"] == dialog["elb"]["before"] == ["sigma_11", "sigma_12", "sigma_31"]
    assert dialog["elb"]["result"] == "component_list_did_not_change"
    assert dialog["elc"]["result"] == "null_branch_no_plot"
    assert dialog["elc"]["recorded"] == 'binaski plot "binout0004" elout/(null) 1 1 1000000 axial ;'
    assert dialog["elc"]["after"] == ["axial", "moment_s", "moment_t", "shear_s", "shear_t", "torsion"]
    assert set(proof["measurements"]) == set(proof["controls"]) == {
        v + k for v in ("410", "411", "412", "413") for k in "am"
    }
    engines = {v["files"]["engine-result.json"] for v in dialog.values()}
    engines.update(v["engine"] for v in proof["controls"].values())
    engines.update(v["engine"] for v in proof["measurements"].values())
    assert len(engines) == 19
    for slot, item in proof["measurements"].items():
        pilot = proof["controls"][slot]
        field = item["field"]
        assert pilot["component"] == field == ("axial" if slot.endswith("a") else "moment_s")
        stats = proof["stats"][field]
        assert pilot["command"] == item["command"] and pilot["csv"] == item["xy"] == stats["xy"]
        assert stats["ids_sha256"] == hashlib.sha256((1000000).to_bytes(8, "little") * 1000).hexdigest()
        assert (stats["states"], stats["series"], stats["samples"], stats["nonzero"]) == (1000, 1, 1000, 999)
        assert stats["max_time_error"] == pilot["max_dt"] < 4.979e-11
        assert stats["max_abs_error"] == pilot["max_dv"] < (4.991e-10 if field == "axial" else 4.981e-11)


def test_three_disjoint_rechecks_map_to_all_twenty_four_original_idtype_refusals():
    old = load("binary-56.json", "6eb2d52afbed0432aca11510d9597ba775794d83c917b4701de1a3e031c11140")
    spc = load("spcforc-xy-d90.json", "f6d6ab8553bcb0a3011d78b741a67212cc84b37aa8d60b3bdc751caabaf2ffe1")
    rc = load("rcforc-xy-d93.json", "dce7c71a924c3619906965372d9bd2f680c85b90f000f2afd34e80e96ff3d596")
    beam = load()
    assert spc["inputs"]["bolt"] == rc["inputs"] == beam["inputs"] == old["sources"]["bolt"]
    original = [(run, job) for run in old["runs"] for job in run["observations"]]
    failures = {job["call_id"]: (run, job) for run, job in original if job["status"] == "refused"}
    assert len(original) == 75 and len(failures) == 24
    assert sum(job["status"] == "verified" for _, job in original) == 51
    assert {job["database"] for _, job in original} == {
        "glstat", "matsum", "nodout", "sleout", "spcforc", "rcforc", "elout",
    }
    jobs = {job[k] for _, job in original for k in ("native_id", "call_id")}
    assert len(jobs) == 150
    seen = set()
    for category, receipt, cases, points in [
        ("spcforc", spc, {"f": "x_force", "m": "x_moment"}, 188000),
        ("rcforc", rc, {"f": "y_force", "m": "x_moment"}, 16000),
        ("elout", beam, {"a": "axial", "m": "moment_s"}, 8000),
    ]:
        count = 0
        for v in ("410", "411", "412", "413"):
            profile = receipt["profiles"][v]
            for key, component in cases.items():
                item = receipt["measurements"][v + key]
                prior_id = item["prior_host" if category == "spcforc" else "prior"]
                assert prior_id not in seen
                seen.add(prior_id)
                run, archived = failures[prior_id]
                assert archived["database"] == category and archived["component"] == component
                assert archived["case"] == "bolt" and archived["reason"] == "idtype_not_reset"
                assert run["file_version"] == item["file_version"] == profile["version"] == f"4.{v[1:]}.0.1"
                assert run["profile"] == profile["profile"] == item["profile"]
                assert run["exe_sha256"] == profile["exe_sha256"]
                assert archived["configuration_sha256"] == profile["config_sha256"]
                assert archived["reader_sha256"] == item["reader"]
                stats = receipt["stats"][key if category == "spcforc" else component]
                assert archived["reader_samples"] == stats["samples"] and archived["states"] == stats["states"]
                count += stats["samples"]
                for name in ("host", "native"):
                    assert re.fullmatch("[0-9a-f]{32}", item[name]) and item[name] not in jobs
                    jobs.add(item[name])
        assert count == points
    assert seen == set(failures) and len(jobs) == 198
    assert sum(record["reader_samples"] for _, record in failures.values()) == 212000
