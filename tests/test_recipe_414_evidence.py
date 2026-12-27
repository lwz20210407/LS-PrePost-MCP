"""Offline checks of the A08 entries attempted on the observed 4.14 binary."""

import hashlib
import json
import re
from pathlib import Path

import pytest

from ls_prepost_mcp.automation import recipes
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.service import Service

VERSION = "4.14.0.1"
REPORT = "docs/decisions/evidence/a08-414/report.md"
RAW = (Path(__file__).resolve().parents[1] / REPORT).with_name("observations.json").read_bytes()
DATA = json.loads(RAW)
CASES = DATA["recipes"]
COMPLETE = {"box_mesh", "translate_nodes", "snapshot", "node_coordinates", "model_inventory",
            "mesh_bounds", "node_distance"}


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def test_both_original_failures_and_every_observed_process_are_retained():
    assert digest(RAW.replace(b"\r\n", b"\n")) == "93cb6504b50c8484a1cff8be06548440e4da448ba52b6c8131ebdbf9bb1476d9"
    assert not re.search(rb"[a-zA-Z]:[\\/]|/Users/|/home/|\\\\", RAW)
    assert DATA["task"] == "A08" and DATA["version"] == VERSION
    assert DATA["controller_head"] == "5dc6dfc0af9c0a57d125990c25d2ab9b83e2082b"
    assert DATA["controller_snapshot"] == "eed759cc13b0261e2d522091858df55c576ecc39222fec73ebcad1bde849e381"
    assert DATA["source_files"] == 1067 and DATA["raw_files"] == 2371
    assert DATA["executable_sha256"] == "7d3e6c93b531e439df1514922acadfc4d410831f83faa2c5a4bef1aecc427cd2"
    assert DATA["runs"]["k"]["pytest_statuses"] == {"passed": 7, "failed": 18}
    assert DATA["runs"]["m"]["pytest_statuses"] == {"failed": 5}
    for run in DATA["runs"].values():
        assert run["controller_before_sha256"] == run["controller_after_sha256"]
        assert run["pytest_exit_status"] == 1 and run["controller_error"] == "AssertionError"
        assert run["controller_summary_verified"] is False
        assert run["actual_git_head"] is run["working_tree_dirty"] is run["git_diff_sha256"] is None
    assert len(CASES) == len({row["l2_case"] for row in CASES.values()}) == 30
    assert {name for name, rec in CASES.items() if rec["l2_status"] == "passed"} == COMPLETE
    assert {name for name, rec in CASES.items() if "reopen" in rec} == {"box_mesh", "translate_nodes"}
    jobs = []
    for name, rec in CASES.items():
        ok = rec["positive"]
        assert ok["artifacts"]
        assert len(rec["negative"]) == (2 if name == "node_distance" else int(name not in COMPLETE))
        for item in [ok, *rec["negative"], *([rec["reopen"]] if "reopen" in rec else [])]:
            assert item["mode"] == "c" and item["returncode"] == 0
            jobs.append(item)
        if name in COMPLETE:
            assert "runc" not in rec and "runc_negative" not in rec
            continue
        assert rec["l2_status"] == "failed" and rec["runc_negative"] == "not_reached"
        failed = rec["runc"]
        assert failed["mode"] == "runc" and failed["returncode"] == 0xC0000005
        assert all(failed[key] == ok[key] for key in ("program", "source", "commands_sha256"))
        jobs.append(failed)
    assert len(jobs) == len({row["job"] for row in jobs}) == len({row["manifest_sha256"] for row in jobs}) == 80


class ReachedScript(Exception):
    """Stop immediately before dispatch, including on builds without an observation."""


@pytest.mark.parametrize("name", sorted(CASES))
def test_observed_414_recipe_modes_match_outputs_and_stop_failed_dispatch(name, tmp_path, monkeypatch):
    case = CASES[name]
    path = recipes.ROOT / name / "recipe.yaml"
    spec, _, _, _ = recipes.load_recipe(path)
    assert spec.l2_case == case["l2_case"] and spec.task_id == "A08"
    assert digest((path.parent / spec.template).read_bytes().replace(b"\r\n", b"\n")) == case["template_lf"]
    assert set(case["positive"]["artifacts"]) == {o.name for o in spec.outputs}
    assert (VERSION in spec.versions_verified) == (name in COMPLETE)
    for mode in ("c_nographics", "runc"):
        state = spec.execution_modes[mode]
        tested = mode == "c_nographics" or name not in COMPLETE
        assert state.get("evidence_by_version", {}).get(VERSION) == (REPORT if tested else None)
    installed = {"version_source": "file_version_resource", "file_version": VERSION}
    monkeypatch.setattr(recipes, "profile", lambda _: installed)
    service = Service(Settings(tmp_path, None, (recipes.ROOT,)))

    def stop(channel, code, **kwargs):
        assert channel == spec.channel
        normalized = code.replace("\r\n", "\n")
        # The original Windows checkout supplied CRLF. Python text-mode output translated LF a second time.
        raw = normalized if channel == "scl" else normalized.replace("\n", "\r\n")
        if channel == "python":
            raw = raw.replace("\n", "\r\n")
        assert digest(raw.encode()) == case["positive"]["source"]
        raise ReachedScript(kwargs["launch_mode"])

    monkeypatch.setattr(service, "run_script", stop)
    row, = service.find_recipe(name, task_id="A08", limit=1)
    assert row["reference"] == name
    assert row["installed_launch_modes"] == {
        "file_version": VERSION, "c": "verified", "runc": "unverified" if name in COMPLETE else "failed",
    }
    args = dict(parameters=case["positive"]["parameters"], model="input.k" if spec.requires_model else None,
                file_type="d3plot" if spec.input_kind == "d3plot" else "keyword")
    with pytest.raises(ReachedScript, match="^c$"):
        service.run_recipe(name, **args)
    if name in COMPLETE:
        with pytest.raises(ReachedScript, match="^runc$"):
            service.run_recipe(name, launch_mode="runc", **args)
    else:
        for ref in (name, str(path)):
            with pytest.raises(ValueError, match="recorded failure") as error:
                service.run_recipe(ref, launch_mode="runc", **args)
            message = str(error.value)
            assert VERSION in message and name in message and "launch_mode='runc'" in message
            assert "explicitly selecting launch_mode='c'" in message
        installed["file_version"] = "4.14.0.2"
        with pytest.raises(ReachedScript, match="^runc$"):
            service.run_recipe(name, launch_mode="runc", **args)
    assert not service.jobs.root.exists()
