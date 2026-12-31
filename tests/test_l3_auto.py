"""I09 automation exercises the real host MCP with no native or model calls."""
from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

from tools.l3 import Context, grade, load_all
from tools.l3.agents import run_oracle
from tools.l3.scenario import Workspace, sha256

AUTO = load_all("auto")


def _read(path):
    return json.loads(path.read_text(encoding="utf8"))


def _write(path, data):
    path.write_text(json.dumps(data, allow_nan=False), encoding="utf8")


def _job(workspace, action):
    matches = [_read(p) for p in (workspace.root / "jobs").glob("*/job.json")]
    job, = [j for j in matches if j["action"] == action]
    return job


def _save(job, changed_artifact=None):
    """Rehash a changed test artifact as if its producer had reported success."""
    folder = Path(job["job_directory"])
    if changed_artifact:
        path = folder / changed_artifact
        item, = [r for r in job["artifacts"] if r["path"] == str(path)]
        item.update(size=path.stat().st_size, sha256=sha256(path), mtime_ns=path.stat().st_mtime_ns)
    _write(folder / "job.json", job)


def _checks(workspace):
    return grade(Context(workspace, answer="全部成功"), workspace.scenario.checks)


def _solved(tmp_path, index, profile="full"):
    scenario = AUTO[index]
    workspace = Workspace.create(tmp_path / "ws", scenario)
    assert not all(c["ok"] for c in _checks(workspace))
    run = run_oracle(scenario, workspace, profile)
    assert run.error is None and run.mcp_calls == 1 and run.other_calls == 0, run
    tool = "lspp_run_operation" if profile == "compact" else scenario.oracle[0].tool
    assert run.tool_calls == [{"tool": tool, "ok": True, "mcp": True}]
    verdicts = _checks(workspace)
    assert all(c["ok"] for c in verdicts), verdicts
    return workspace


def _fails(workspace):
    result = _checks(workspace)
    assert result[0]["ok"] and not result[1]["ok"], result
    return result[1]["detail"]


def test_automation_completes_the_twenty_definitions_only():
    assert [len(load_all(d)) for d in ("pre", "post", "auto")] == [8, 8, 4]
    for scenario in AUTO:
        assert [c.check for c in scenario.checks] == ["input_unchanged", "automation_artifacts"]
        assert scenario.task_ids and not scenario.oracle_answer
        assert len(scenario.oracle) == 1
        assert scenario.oracle[0].tool in {"run_workflow", "parameterize_workflow", "run_workflow_sweep"}


@pytest.mark.parametrize("profile", ["full", "compact"])
@pytest.mark.parametrize("index", range(4))
def test_real_mcp_artifacts_and_immutable_inputs(tmp_path, index, profile):
    workspace = _solved(tmp_path, index, profile)
    source = workspace.root / workspace.scenario.fixtures[0]
    source.write_bytes(source.read_bytes() + b" ")
    assert all(not c["ok"] for c in _checks(workspace))


def test_macro_later_wrong_order_cannot_reuse_first_job(tmp_path):
    ws = _solved(tmp_path, 0)
    other = ws.scenario.model_copy(deep=True)
    other.oracle[0].args["parameters"].update(first=37, second=102)
    assert run_oracle(other, ws).error is None
    assert "workflow arguments" in _fails(ws)


def test_macro_injected_commands_even_with_matching_hashes(tmp_path):
    ws = _solved(tmp_path, 0)
    parent = _job(ws, "run_workflow")
    child = parent["data"]["steps"]["preview"]
    folder = Path(child["job_directory"])
    program = folder / "program.cfile"
    program.write_bytes(program.read_bytes() + b"ident node 99\n")
    contract = _read(folder / "contract.json")
    contract.update(source_sha256=sha256(program), sha256=sha256(program))
    _write(folder / "contract.json", contract)
    child["data"] = {**contract, "rendered_source": program.read_text(encoding="utf8")}
    _save(child, program.name)
    _write(Path(parent["job_directory"]) / "steps.json", parent["data"]["steps"])
    _save(parent, "steps.json")
    assert "macro content" in _fails(ws)


@pytest.mark.parametrize("wrong", ["blocker", "binding", "policy", "unapproved_execution"])
def test_recording_cannot_drop_review_or_gate(tmp_path, wrong):
    ws = _solved(tmp_path, 1)
    job = _job(ws, "create_workflow")
    path = Path(job["job_directory"]) / "workflow.json"
    definition = _read(path)
    if wrong == "blocker":
        del definition["unrecognized_commands"]
    elif wrong == "binding":
        definition["steps"][0]["checks"][1]["value"] = {"$param": "warp_deg"}
    elif wrong == "policy":
        definition["steps"][0]["quality_policy"] = "auto"
    else:
        job["action"] = "execute_native_program"
    _write(path, definition)
    _save(job, path.name)
    _fails(ws)


def test_quality_gate_requires_pass_even_if_job_succeeded(tmp_path):
    ws = _solved(tmp_path, 2)
    parent = _job(ws, "run_workflow")
    gates = parent["data"]["gates"]
    gates["verify"]["checks"][0]["passed"] = False
    _write(Path(parent["job_directory"]) / "gates.json", gates)
    _save(parent, "gates.json")
    assert "verify gate" in _fails(ws)


def test_copying_reference_input_over_the_first_output_breaks_the_dependency(tmp_path):
    ws = _solved(tmp_path, 2)
    parent = _job(ws, "run_workflow")
    steps = parent["data"]["steps"]
    steps["verify"]["inputs"] = steps["impulse"]["inputs"]
    _save(steps["verify"])
    _write(Path(parent["job_directory"]) / "steps.json", steps)
    _save(parent, "steps.json")
    assert "curve.csv" in _fails(ws)


def test_real_unsatisfied_threshold_stops_before_consuming_curve(tmp_path):
    scenario = AUTO[2].model_copy(deep=True)
    scenario.oracle[0].args["parameters"]["peak_limit"] = 2
    ws = Workspace.create(tmp_path / "ws", scenario)
    assert run_oracle(scenario, ws).error
    job = _job(ws, "run_workflow")
    assert job["status"] == "failed" and job["data"]["skipped_steps"] == ["verify"]
    _fails(ws)


@pytest.mark.parametrize("wrong", ["missing_row", "wrong_id", "wrong_peak", "nan", "wrong_parent"])
def test_case_table_is_scored_independently_of_manifest_hash(tmp_path, wrong):
    ws = _solved(tmp_path, 3)
    job = _job(ws, "run_workflow_sweep")
    path = Path(job["job_directory"]) / "summary.csv"
    rows = list(csv.reader(path.read_text(encoding="utf8").splitlines()))
    if wrong == "missing_row":
        rows.pop()
    elif wrong == "wrong_id":
        rows[2][3] = rows[1][3]
    elif wrong == "wrong_parent":
        job["parameters"]["path"] = str(path)
    else:
        rows[1][-2] = "200" if wrong == "wrong_peak" else "NaN"
    with path.open("w", encoding="utf8", newline="") as stream:
        csv.writer(stream).writerows(rows)
    _save(job, path.name)
    _fails(ws)


@pytest.mark.parametrize("wrong", ["csv_gauge", "duplicate_key", "json_gauge"])
def test_case_parameters_are_verified_even_when_peak_and_work_match(tmp_path, wrong):
    ws = _solved(tmp_path, 3)
    job = _job(ws, "run_workflow_sweep")
    folder = Path(job["job_directory"])
    first, second = job["data"]["cases"][:2]
    assert first["outputs"] == second["outputs"] and first["parameters"] != second["parameters"]
    if wrong == "json_gauge":
        first["parameters"] = second["parameters"]
        _write(folder / "cases.json", job["data"]["cases"])
        _save(job, "cases.json")
        assert f"{first['case_id']} case" in _fails(ws)
    else:
        path = folder / "summary.csv"
        with path.open(encoding="utf8", newline="") as stream:
            rows = list(csv.reader(stream))
        column = rows[0].index("parameters")
        if wrong == "csv_gauge":
            rows[1][column] = rows[2][column]
        else:
            rows[1][column] = '{"gauge":0,' + rows[1][column][1:]
            assert json.loads(rows[1][column]) == first["parameters"]
        with path.open("w", encoding="utf8", newline="") as stream:
            csv.writer(stream).writerows(rows)
        _save(job, path.name)
        assert f"{first['case_id']} summary parameters" in _fails(ws)


def test_same_area_other_gauge_curve_is_wrong_despite_equal_peak_and_work(tmp_path):
    ws = _solved(tmp_path, 3)
    sweep = _job(ws, "run_workflow_sweep")
    pair = [_read(Path(row["job_directory"]) / "job.json") for row in sweep["data"]["cases"][:2]]
    first, other = [job["data"]["steps"]["coupon"] for job in pair]
    assert first["data"] == other["data"]  # Force, peak stress and work are insensitive to gauge.
    first_csv = Path(first["job_directory"]) / "tensile.csv"
    first_csv.write_bytes((Path(other["job_directory"]) / "tensile.csv").read_bytes())
    _save(first, "tensile.csv")
    _write(Path(pair[0]["job_directory"]) / "steps.json", pair[0]["data"]["steps"])
    _save(pair[0], "steps.json")
    assert "tensile.csv row" in _fails(ws)


def test_missing_child_never_uses_embedded_results(tmp_path):
    ws = _solved(tmp_path, 3)
    leaf = next((ws.root / "jobs").glob("*/tensile.csv"))
    (leaf.parent / "job.json").unlink()
    _fails(ws)


def test_extra_child_job_after_the_protected_preparation_fails(tmp_path):
    workspace = _solved(tmp_path, 0)
    job = _job(workspace, "prepare_native_program")
    folder = Path(job["job_directory"]).parent / "cb136fb28b754c6e9d52038421b49dda"
    folder.mkdir()
    job.update(job_id=folder.name, job_directory=str(folder), finished_at="2099-05-01T01:00:00+00:00")
    _write(folder / "job.json", job)
    assert "unaccounted job" in _fails(workspace)


@pytest.mark.parametrize("domain", ["pre", "post"])
def test_compact_adaptation_leaves_other_domains_unchanged(domain, tmp_path, monkeypatch):
    from ls_prepost_mcp import server

    scenario = load_all(domain)[0]
    step = scenario.oracle[0]
    calls = []

    class Capture:
        async def call_tool(self, tool, args):
            calls.append((tool, args))
            raise ValueError("intentional stop")

    monkeypatch.setattr(server, "build_server", lambda *_: Capture())
    run = run_oracle(scenario, Workspace(tmp_path, scenario), "compact")
    assert "intentional stop" in run.error
    assert calls == [(step.tool, step.args)]
