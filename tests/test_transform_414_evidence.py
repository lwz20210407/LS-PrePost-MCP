"""Audit the two isolated SDK probes and the subsequent, separate P11 native run."""

import hashlib
import json
import re
from collections import Counter
from pathlib import Path

import pytest

from tests.test_transform_roundtrip_native import expected_topology

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/decisions/evidence"
SUMMARY = EVIDENCE / "i04-414-include/observations.json"
BASE = EVIDENCE / "i03-414-baseline/observations.json"


def sha(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def test_414_execution_source_and_redacted_summary():
    assert sha(SUMMARY) == "9b93834e51667976355bec10c5d73cac6558a72373a2be20a234440bce512407"
    d = json.loads(SUMMARY.read_bytes())
    before = json.loads(BASE.read_bytes())
    assert d["baseline_sha256"] == sha(BASE)
    source = d["source"]
    assert source["actual_git_head"] == "99be7d8c3f0c8c6f92f9a45b98e92de5b81505f9"
    assert source["working_tree_dirty"] is True
    assert source["git_tree"] == "7308f90d98ce896372fedea9bc563ecadc53b2ee"
    assert source["git_diff_sha256"] == "864283af5bb09415e71b0aacf2f67890516fe012859eedb94fe54bcf724db3f5"
    assert source["source_files"] == 917
    assert d["registry_probe"]["checkout"] == before["source"]["actual_git_head"]
    assert d["installation"]["runtime"] == before["installation"]["runtime"]
    assert d["installation"]["executable_sha256"] == before["installation"]["executable_sha256"]
    assert d["installation"]["source_config_modified"] is False
    assert d["installation"]["launch"] == "c= -nographics"
    assert d["installation"]["runtime"]["file_version"] == "4.14.0.1"
    prior = before["tree"]["cases"]
    cases = d["rerun"]["cases"]
    assert len(cases) == 9 and cases.keys() == prior.keys()
    assert sum(c["status"] == "failed" for c in prior.values()) == 7
    assert all(cases[k]["test"] == entry["test"] for k, entry in prior.items())
    assert not re.search(r"[A-Za-z]:[\\/]|DESKTOP-|/Users/|/home/", json.dumps(d))


def check_probes(probes):
    assert probes.keys() == {"shell", "solid"}
    for family, ids in (("shell", [201, 401]), ("solid", [911])):
        run = probes[family]
        assert run["engine_status"] == "unverified"
        answer = run["answer"]
        assert answer["nodes"] == 8 and answer["elements"] == len(ids)
        assert answer[family] == {"count": len(ids), "observed": ids}
        for empty in {"shell", "solid", "beam"} - {family}:
            assert answer[empty] == {
                "count": 0,
                "error": {
                    "type": "SystemError",
                    "message": "<built-in function get_data> returned NULL without setting an exception",
                },
            }


def check_rerun(run):
    assert run["exit_status"] == 0
    assert expected_topology().items() <= run["reference_mesh"].items()
    observed, actions = set(), Counter()
    for name, case in run["cases"].items():
        assert case["status"] == "passed"
        jobs = {j["job_id"]: j for j in case["jobs"]}
        assert len(jobs) == len(case["jobs"]) and not observed.intersection(jobs)
        observed.update(jobs)
        actions.update(job["action"] for job in jobs.values())
        saves = [j for j in jobs.values() if j["action"] == "save_model"]
        assert len(saves) == (2 if name.startswith("stdio-") else 1)
        for job in jobs.values():
            assert re.fullmatch("[0-9a-f]{32}", job["job_id"])
            assert re.fullmatch("[0-9a-f]{64}", job["manifest_sha256"])
            if job["action"] == "list_nodes":
                assert job["status"] == "succeeded" and job["max_abs_coordinate_delta"] <= 1e-6
                assert job["nodes"] == (4 if name == "owned-ordinary" else 8)
            elif job["action"] == "public_include_reference":
                assert name == "owned-transform" and job["nodes"] == 8 and job["status"] == "succeeded"
        for index, save in enumerate(saves):
            phases = save["phases"]
            before = jobs[phases["before_save"]]
            assert before["action"] == "inspect_model"
            assert save["verified_files"] == (2 if save["status"] == "succeeded" else 0)
            if name == "duplicate-section":
                assert save["status"] == before["status"] == "failed" and len(phases) == 1
                assert "Duplicate keyword: SECTION" in before["error"] and not before["mesh_changes"]
                continue
            assert before["status"] == "succeeded"
            if name != "owned-ordinary":
                assert before["mesh_changes"] == {}
            if index:
                assert save["status"] == "failed" and len(phases) == 1
                assert save["differences"] == [
                    dict(phase="before_save", field="part_ids", expected=[301, 600], actual=[301, 601])
                ]
                continue
            assert save["raw_reopen"] and phases["before_save"] != phases["after_reopen"]
            after = jobs[phases["after_reopen"]]
            assert after["action"] == "inspect_model" and after["status"] == "succeeded"
            assert before["counts"] == after["counts"] and before["part_ids"] == after["part_ids"]
            if name == "owned-ordinary":
                assert before["counts"] == dict(nodes=4, elements=1, states=1) and before["part_ids"] == [1]
            else:
                assert before["counts"] == dict(nodes=8, elements=2, states=1)
                assert before["part_ids"] == [301, 601]
            if name in ("coordinates", "connectivity"):
                assert save["status"] == "failed" and after["mesh_changes"].keys() == {name}
                a, b = run["reference_mesh"][name], after["mesh_changes"][name]
                assert a != b and save["differences"] == [
                    dict(phase="after_reopen", field=name, expected=a, actual=b)
                ]
            else:
                assert save["status"] == "succeeded" and not save["differences"]
                if name != "owned-ordinary":
                    assert not after["mesh_changes"]
    assert actions == run["action_counts"] == dict(
        inspect_model=21, list_nodes=10, public_include_reference=1, save_model=11
    )


def test_registry_probes_and_save_outcomes():
    data = json.loads(SUMMARY.read_bytes())
    check_probes(data["registry_probe"]["runs"])
    check_rerun(data["rerun"])


def test_probe_cannot_lose_a_positive_registry():
    probes = json.loads(SUMMARY.read_bytes())["registry_probe"]["runs"]
    probes["shell"]["answer"]["shell"]["observed"].pop()
    with pytest.raises(AssertionError):
        check_probes(probes)


@pytest.mark.parametrize("fault", ["coordinates", "connectivity"])
def test_native_count_equality_cannot_certify_an_injected_fault(fault):
    run = json.loads(SUMMARY.read_bytes())["rerun"]
    save = next(j for j in run["cases"][fault]["jobs"] if j["action"] == "save_model")
    save.update(status="succeeded", verified_files=2, differences=[])
    with pytest.raises(AssertionError):
        check_rerun(run)
