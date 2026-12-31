"""Reconcile every archived automatic point and desktop job with the D68 reader."""

import hashlib
import json
import subprocess
from pathlib import Path

from tests.fringe_archive_evidence import assert_archive_module

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/decisions/evidence"


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def verify_layers(sources):
    host = EVIDENCE / "q02-auto-point/host-d68.json"
    assert digest(host) == "236968a5409921ff3f066c29f15ade2ac5a785688d3c57d9904538363f251f6d"
    current = json.loads(host.read_bytes())
    assert current["head"] == "ee5d35c810e1eec60c47a9795940f082dfe33741"
    assert current["tree"] == "887b47436ef1bd6127a2e9150dc469e8d9575bd4"
    assert current["task"] == "Q02" and current["native_executed"] is current["solver_executed"] is False
    history = host.with_name("observations-d14.json")
    window = EVIDENCE / "q02-window-fringe/observations-d14.json"
    assert digest(history) == current["auto_sha256_lf"] and digest(window) == current["window_sha256_lf"]
    auto, gui = (json.loads(p.read_bytes()) for p in (history, window))
    assert gui["actual_git_revision"] == auto["actual_git_revision"]
    before = gui["module_sha256_lf"]
    assert sources.items() <= before.items() and auto["module_sha256_lf"].items() <= before.items()
    after = current["source"]
    assert before.keys() == after.keys() and len(after) == 14
    module = "src/ls_prepost_mcp/fringe_sampling.py"
    assert {k for k in before if before[k] != after[k]} == {module}
    old = subprocess.check_output(["git", "show", auto["actual_git_revision"] + ":" + module], cwd=ROOT)
    assert hashlib.sha256(old.replace(b"\r\n", b"\n")).hexdigest() == before[module]
    for name, token in after.items():
        assert_archive_module(ROOT / name, token)

    jobs = {row["job_id"]: (row, row["tensor_job"]) for row in auto["rows"]}
    for row in gui["cases"].values():
        for run in row["runs"].values():
            jobs[run["job"]] = (row, run.get("tensor"))
    assert len(jobs) == len(current["records"]) == 44
    tensors = set()
    total = ambiguous = 0
    for record in current["records"]:
        row, tensor = jobs.pop(record["host"])
        if tensor is None:
            assert row["name"] == "solid" and record["tensor"] is None
            continue
        assert record["tensor"] == tensor and tensor not in tensors
        tensors.add(tensor)
        assert record["units"] == row["request"]["units"] == "as_stored"
        assert record["rows"] == row["active"]
        assert record["sha256"] == row.get("tensor_csv", row.get("tensor_sha256"))
        matches = row.get("matches", row.get("exact_matches"))
        if row["status"] == "failed":
            assert matches == [1, 2, 3, 4, 5] and row["name"] == "s-zero" and record["point"] is None
            ambiguous += 1
        else:
            assert matches == [record["point"]] and row["status"] == "succeeded"
        total += record["rows"]
    assert not jobs and len(tensors) == 42 and total == 2346 and ambiguous == 6
