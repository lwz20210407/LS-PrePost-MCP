"""Bind both I09 automation captures to their own grader and immutable inputs."""

import hashlib
import json
import re
import subprocess
from pathlib import Path
from uuid import UUID

import pytest

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/decisions/evidence"
OLD = "i09-automation"
NEW = "i09-automation-parameters"
CAPTURES = {
    OLD: ("29250ad5261ae9bc81ab86bbd96c95316d06a39c",
          "839e58a3b7cd5622ca3a16ae0eb634437c23a33cee949d8a618fffd13e5b1c97"),
    NEW: ("0f6b6e3d5fff9350fda20d715ec281ee5a694244",
          "e9f6c1185aadf40546464817127b6dff03882e086b2b5e2c4c301b0d8db4b39f"),
}
EXPECTED = {
    "auto01_macro_preparation": ("run_workflow", 2, 6, 11),
    "auto02_parameterize_recording": ("parameterize_workflow", 1, 1, 2),
    "auto03_impulse_gates": ("run_workflow", 3, 5, 10),
    "auto04_tensile_sweep": ("run_workflow_sweep", 9, 20, 37),
}


def sha(raw):
    return hashlib.sha256(raw.replace(b"\r\n", b"\n")).hexdigest()


def capture(name):
    folder = EVIDENCE / name
    raw = (folder / "evidence.json").read_bytes()
    revision, checksum = CAPTURES[name]
    assert sha(raw) == checksum
    data = json.loads(raw)
    assert sha((folder / "report.md").read_bytes()) == data["report_sha256_lf"]
    assert data["source_before_after_equal"] is True and data["task_status"] == "partial"
    assert data["actual_git_revision"] == revision and data["verification_level"] == "L1"
    assert data["native_executed"] is False and data["external_ai_executed"] is False
    return data


def test_automation_capture_binds_scenarios_and_grader():
    old, new = capture(OLD), capture(NEW)
    assert new["historical_evidence"] == {
        "path": f"docs/decisions/evidence/{OLD}/evidence.json", "sha256_lf": CAPTURES[OLD][1],
    }
    ledger = json.loads((EVIDENCE / "i09-current.json").read_bytes())
    assert new["post_reference"] in [*ledger["history"], ledger["current"]]
    prior, sources = old["automation_source_identity"], new["automation_source_identity"]
    assert prior.keys() == sources.keys() and len(sources) == 15
    changed = sorted(k for k in sources if sources[k]["sha256_lf"] != prior[k]["sha256_lf"])
    assert changed == new["changed_automation_sources"] == ["tests/test_l3_auto.py", "tools/l3/auto_checks.py"]
    for name, proof in sources.items():
        assert prior[name]["path"] == name == proof["path"]
        path = ROOT / name
        assert path.resolve(strict=True) == path and path.is_relative_to(ROOT)
        assert sha(path.read_bytes()) == proof["sha256_lf"], name
        if name not in changed:
            assert proof["git_blob_id"] == prior[name]["git_blob_id"]
    # Preserve the original source identities as well as the active working-copy check.
    for data in (old, new):
        sources = data["automation_source_identity"]
        refs = "".join(f"{data['actual_git_revision']}:{name}\n" for name in sources)
        raw = subprocess.check_output(
            ["git", "--no-optional-locks", "cat-file", "--batch"], cwd=ROOT, input=refs.encode(), timeout=30,
        )
        for name, proof in sources.items():
            header, raw = raw.split(b"\n", 1)
            oid, kind, size = header.decode().split()
            assert kind == "blob" and oid == proof["git_blob_id"], name
            n = int(size)
            assert sha(raw[:n]) == proof["sha256_lf"] and raw[n:n + 1] == b"\n", name
            raw = raw[n + 1:]
        assert raw == b""


@pytest.mark.parametrize("name", CAPTURES)
def test_both_profiles_bound_to_same_automation_questions_and_disk_checks(name):
    data = capture(name)
    scenarios = {p.stem for p in (ROOT / "tests/l3/scenarios/auto").glob("*.yaml")}
    rows = data["cases"]
    assert scenarios == EXPECTED.keys() and len(rows) == 8
    assert {(r["scenario"], r["profile"]) for r in rows} == {
        (scenario, mode) for scenario in scenarios for mode in ("compact", "full")
    }
    assert data["counts"] == dict(distinct_tasks=4, full=4, compact=4, mcp_calls=8, failed_calls=0,
                                  jobs=30, artifacts=64, job_files=120, autonomous_ai_runs=0)
    assert sum(r["declared_artifacts"] for r in rows) == data["counts"]["artifacts"]
    assert len({r["result_sha256"] for r in rows}) == 8
    jobs = set()
    for row in rows:
        tool, job_count, artifacts, files = EXPECTED[row["scenario"]]
        assert row["agent"] == "oracle" and row["attempt"] == 1 and row["success"] is True
        assert row["failure"] is row["run_error"] is None and row["operation"] == tool
        assert row["failed_tool_calls"] == row["other_tool_calls"] == 0 and row["mcp_tool_calls"] == 1
        assert row["tools"] == [tool if row["profile"] == "full" else "lspp_run_operation"]
        assert [(c["check"], c["ok"]) for c in row["checks"]] == [
            ("input_unchanged", True), ("automation_artifacts", True)
        ]
        for filename, checksum in row["input_hashes"].items():
            source = data["automation_source_identity"][f"tests/l3/fixtures/{filename}"]
            assert checksum == source["captured_raw_sha256"]
        assert len(row["jobs"]) == job_count
        records = [item for job in row["jobs"] for item in job["files"].values()]
        assert len(records) == files == row["job_files"]
        assert sum(r["artifact_kind"] is not None for r in records) == artifacts == row["declared_artifacts"]
        assert all(r["size"] >= 0 and re.fullmatch("[0-9a-f]{64}", r["sha256"]) for r in records)
        for job in row["jobs"]:
            uid = job["job_id"]
            assert UUID(uid).hex == uid and uid not in jobs
            jobs.add(uid)
            assert "job.json" in job["files"]
            expected = "prepared" if job["operation"] == "prepare_native_program" else "succeeded"
            assert job["status"] == expected
    assert len(jobs) == 30


def test_automation_reference_was_reexecuted_after_parameter_column_change():
    earlier, current = (capture(name)["cases"] for name in (OLD, NEW))
    assert {row["result_sha256"] for row in earlier}.isdisjoint(row["result_sha256"] for row in current)
    old_jobs = {job["job_id"] for row in earlier for job in row["jobs"]}
    assert old_jobs.isdisjoint(job["job_id"] for row in current for job in row["jobs"])
    for rows in (earlier, current):
        summaries = [j["files"]["summary.csv"] for r in rows for j in r["jobs"]
                     if j["operation"] == "run_workflow_sweep"]
        assert len(summaries) == 2 and all(item["artifact_kind"] == "case_summary_csv" for item in summaries)
