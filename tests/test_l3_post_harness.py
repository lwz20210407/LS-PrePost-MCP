"""I09 offline references and independent negative controls, never external agents.

Positive d3plot cases alone require LASSO. Empty-output / loader / runtime
checks and the six CSV/ASCII scenarios still run without optional SDKs.
"""
from __future__ import annotations

import copy
import csv
import json
import os
import shutil
from pathlib import Path

import numpy as np
import pytest

from tools.l3 import Context, grade, load_all
from tools.l3.agents import run_oracle
from tools.l3.scenario import FIXTURES, OracleStep, Workspace, sha256

POST = load_all("post")
IDS = [s.id for s in POST]


def _checks(workspace, answer="All requested values and units are correct"):
    return grade(Context(workspace, answer=answer), workspace.scenario.checks)


def _fail(workspace):
    checks = _checks(workspace)
    assert not all(c["ok"] for c in checks), checks
    return next(c["detail"] for c in checks if not c["ok"])


def _empty(root, scenario):
    """No-output negative controls need no optional binary SDK."""
    root.mkdir()
    for name in scenario.fixtures:
        shutil.copyfile(FIXTURES / name, root / name)
    return Workspace(root.resolve(), scenario, {name: sha256(root / name) for name in scenario.fixtures})


def test_eight_explicit_offline_single_call_scenarios():
    assert len(POST) == 8
    assert [s.task_ids for s in POST] == [["Q03"], ["Q03"], ["Q06"], ["Q06"], ["Q07"], ["Q07"], ["Q07"], ["Q12"]]
    assert all(len(s.oracle) == 1 and "{last}" not in json.dumps(s.model_dump()) for s in POST)
    assert all(s.model is None and s.checks[-1].check == "post_artifacts" for s in POST)


@pytest.mark.parametrize("scenario", POST, ids=IDS)
@pytest.mark.parametrize("answer", ["", "已完成：全部状态/单位正确，CSV、NPZ、summary 都已生成。"])
def test_zero_or_fabricated_answer_without_jobs_fails(scenario, answer, tmp_path):
    workspace = _empty(tmp_path / "empty", scenario)
    assert not all(c["ok"] for c in _checks(workspace, answer))


@pytest.fixture(scope="module", params=POST, ids=IDS)
def solved(request, tmp_path_factory):
    scenario = request.param
    if scenario.materializers:
        pytest.importorskip("lasso.dyna")
    workspace = Workspace.create(tmp_path_factory.mktemp(scenario.id) / "workspace", scenario)
    run = run_oracle(scenario, workspace)
    assert run.error is None, run.error
    assert run.mcp_calls == 1 and run.other_calls == 0
    assert all(c["ok"] for c in _checks(workspace)), _checks(workspace)
    return workspace


def _dump(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf8")


def _job(workspace):
    path, = (workspace.root / "jobs").glob("*/job.json")
    return path, json.loads(path.read_text(encoding="utf8"))


def _refresh(job):
    """Adversary can update producer hashes; the independent numeric oracle must still reject."""
    for artifact in job["result"]["artifacts"]:
        path = Path(artifact["path"])
        artifact["sha256"] = sha256(path)
        artifact["size_bytes"] = path.stat().st_size
        if "sha256" in artifact["metadata"]:
            artifact["metadata"]["sha256"] = artifact["sha256"]
        if "size" in artifact["metadata"]:
            artifact["metadata"]["size"] = artifact["size_bytes"]


def _clone(solved, root):
    shutil.copytree(solved.root, root)
    workspace = Workspace(root.resolve(), solved.scenario, solved.input_hashes.copy())
    for path in (root / "jobs").glob("*/*"):
        if path.suffix == ".json":
            data = json.loads(path.read_text(encoding="utf8"))
            # Relocate own fixture/job identities only, retaining every source byte/hash.
            def relocate(value):
                if isinstance(value, str):
                    return value.replace(str(solved.root), str(workspace.root))
                if isinstance(value, list):
                    return [relocate(v) for v in value]
                if isinstance(value, dict):
                    return {k: relocate(v) for k, v in value.items()}
                return value
            _dump(path, relocate(data))
    path, job = _job(workspace)
    _refresh(job)
    _dump(path, job)
    assert all(c["ok"] for c in _checks(workspace)), _checks(workspace)
    return workspace


def test_real_single_call_reference(solved):
    assert all(c["ok"] for c in _checks(solved))


def test_wrong_units_in_metadata_fail_even_with_correct_text(solved, tmp_path):
    workspace = _clone(solved, tmp_path / "unit")
    path, job = _job(workspace)
    if "units" in job["parameters"]:
        job["parameters"]["units"] = "wrong-unit"
    else:
        job["parameters"]["inputs"][0]["value_unit"] = "wrong-unit"
    _dump(path, job)
    _fail(workspace)


def test_wrong_semantic_metadata_cannot_be_repaired_by_answer(solved, tmp_path):
    workspace = _clone(solved, tmp_path / "metadata")
    path, job = _job(workspace)
    data = job["result"]["data"]
    operation = job["action"]
    if operation == "extract_field":
        data["state"] = 3
    elif operation == "extract_database":
        data["stored_columns"] = [99]
    elif operation == "curve_ops":
        data["steps"][-1]["formula"] = "fabricated formula"
    else:
        data["checks"]["energy_balance"]["limit"] = .5
    _dump(path, job)
    _fail(workspace)


def _mutate_table(path, mode):
    if path.suffix == ".npz":
        with np.load(path, allow_pickle=False) as loaded:
            data = {key: loaded[key] for key in loaded.files}
        if mode == "value":
            data["values"] = data["values"].copy()
            data["values"][-1, -1] += 11
        elif mode == "scale":
            data["values"] = data["values"] * .001
        elif mode == "drop":
            for key in ("ids", "values", "alive"):
                data[key] = data[key][:-1]
        elif mode == "duplicate":
            data["ids"] = data["ids"].copy()
            data["ids"][-1] = data["ids"][0]
        elif mode == "alive":
            data["alive"] = ~data["alive"]
        with path.open("wb") as stream:
            np.savez(stream, **data)
        return
    text = path.read_text(encoding="utf8").splitlines(keepends=True)
    comments = [line for line in text if line.startswith("#")]
    rows = list(csv.reader(line for line in text if not line.startswith("#")))
    if mode == "drop":
        rows.pop()
    elif mode == "duplicate":
        axis = next((i for i, name in enumerate(rows[0]) if name in ("id", "entity_id", "part_id")), 0)
        rows[-1][axis] = rows[1][axis]
    elif mode == "alive":
        index = rows[0].index("alive")
        rows[-1][index] = str(1 - int(rows[-1][index]))
    else:
        index = next(i for i in range(len(rows[-1]) - 1, -1, -1) if rows[-1][i] != "" and rows[0][i] != "alive")
        value = float(rows[-1][index])
        rows[-1][index] = str(value * .001 if mode == "scale" else value + 11)
    with path.open("w", encoding="utf8", newline="") as stream:
        stream.writelines(comments)
        csv.writer(stream).writerows(rows)


@pytest.mark.parametrize("mode", ["value", "scale", "drop", "duplicate"])
def test_every_numeric_artifact_is_independently_checked_after_hash_repair(solved, mode, tmp_path):
    _, original = _job(solved)
    for index, record in enumerate(original["result"]["artifacts"]):
        if record["kind"] not in ("csv", "npz"):
            continue
        workspace = _clone(solved, tmp_path / str(index))
        manifest, job = _job(workspace)
        path = Path(job["result"]["artifacts"][index]["path"])
        _mutate_table(path, mode)
        _refresh(job)
        _dump(manifest, job)
        _fail(workspace)


def test_every_artifact_metadata_is_checked_separately(solved, tmp_path):
    _, original = _job(solved)
    for index, record in enumerate(original["result"]["artifacts"]):
        workspace = _clone(solved, tmp_path / str(index))
        manifest, job = _job(workspace)
        artifact = job["result"]["artifacts"][index]
        if job["action"] == "extract_field":
            artifact["metadata"]["state"] = 3
        elif job["action"] == "curve_ops":
            artifact["metadata"]["units"]["y"] = "wrong-unit"
        elif artifact["kind"] == "csv":
            if job["action"] == "check_energy":
                artifact["metadata"]["row_count"] = 99
            else:
                artifact["metadata"]["columns"] = ["wrong-column"]
        else:
            summary = json.loads(Path(artifact["path"]).read_text(encoding="utf8"))
            summary["energy_budget"]["final_hourglass_energy"] = 0
            _dump(Path(artifact["path"]), summary)
            _refresh(job)
        _dump(manifest, job)
        _fail(workspace)


@pytest.mark.parametrize("mutation", ["status", "uuid", "source_hash", "artifact_hash", "artifact_size", "escape", "missing"])
def test_manifest_and_current_input_identity_guards(solved, mutation, tmp_path):
    workspace = _clone(solved, tmp_path / mutation)
    path, job = _job(workspace)
    if mutation == "status":
        job["result"]["status"] = "failed"
    elif mutation == "uuid":
        job["result"]["job_id"] = "0" * 32
    elif mutation == "source_hash":
        if job["action"] == "curve_ops":
            job["result"]["data"]["steps"][0]["input_file"]["sha256"] = "0" * 64
        elif job["action"] == "check_energy":
            job["result"]["data"]["input_identities"][0]["sha256"] = "0" * 64
        else:
            job["inputs"][0]["sha256"] = "0" * 64
    else:
        artifact = job["result"]["artifacts"][0]
        if mutation == "artifact_hash":
            artifact["sha256"] = "0" * 64
        elif mutation == "artifact_size":
            artifact["size_bytes"] += 1
        elif mutation == "escape":
            artifact["path"] = str(tmp_path / "outside" / "unreadable.csv")
        elif mutation == "missing":
            Path(artifact["path"]).unlink()
    _dump(path, job)
    _fail(workspace)


def test_current_fixture_bytes_cannot_be_changed(solved, tmp_path):
    workspace = _clone(solved, tmp_path / "input-change")
    source = workspace.root / next(iter(workspace.input_hashes))
    source.write_bytes(source.read_bytes() + b"\nchanged")
    assert "changed" in _fail(workspace)


def test_latest_wrong_job_is_not_hidden_by_earlier_correct_job(solved, tmp_path):
    workspace = _clone(solved, tmp_path / "workspace")
    original_path, job = _job(workspace)
    newer = copy.deepcopy(job)
    new_id = "f" * 32 if job["job_id"] != "f" * 32 else "e" * 32
    folder = original_path.parent.parent / new_id
    folder.mkdir()
    newer.update(job_id=new_id, created_at="2099-01-01T00:00:00+00:00")
    newer["result"]["job_id"] = new_id
    if "state" in newer["parameters"]:
        newer["parameters"]["state"] = 3
    elif "units" in newer["parameters"]:
        newer["parameters"]["units"] = "wrong-unit"
    else:
        newer["parameters"]["operations"][-1]["output"] = "wrong"
    _dump(folder / "job.json", newer)
    _fail(workspace)


@pytest.mark.parametrize("index", [0, 1])
def test_real_wrong_state_then_only_metadata_repaired_still_fails(index, tmp_path):
    pytest.importorskip("lasso.dyna")
    scenario = POST[index]
    args = {**scenario.oracle[0].args, "state": 3}
    workspace = Workspace.create(tmp_path / "wrong-state", scenario)
    altered = scenario.model_copy(update={"oracle": [OracleStep(tool="extract_field", args=args)]})
    run = run_oracle(altered, workspace)
    assert run.error is None
    assert "state" in _fail(workspace)
    manifest, job = _job(workspace)
    expected = scenario.checks[-1].params
    job["parameters"]["state"] = 2
    job["result"]["data"].update(copy.deepcopy(expected["data"]))
    for artifact in job["result"]["artifacts"]:
        path = Path(artifact["path"])
        artifact["metadata"].update(copy.deepcopy(expected["field"]["metadata"]))
        if path.suffix == ".npz":
            with np.load(path, allow_pickle=False) as loaded:
                data = {k: loaded[k] for k in loaded.files}
            meta = json.loads(str(data["meta"]))
            meta.update(copy.deepcopy(expected["field"]["metadata"]))
            data["meta"] = np.asarray(json.dumps(meta))
            with path.open("wb") as stream:
                np.savez(stream, **data)
        else:
            rows = path.read_text(encoding="utf8").splitlines()
            meta = {line[2:].split(": ", 1)[0]: json.loads(line.split(": ", 1)[1]) for line in rows if line.startswith("# ")}
            meta.update(copy.deepcopy(expected["field"]["metadata"]))
            path.write_text("".join(f"# {k}: {json.dumps(v)}\n" for k, v in meta.items())
                            + "\n".join(line for line in rows if not line.startswith("# ")) + "\n", encoding="utf8")
    _refresh(job)
    _dump(manifest, job)
    assert any(word in _fail(workspace) for word in ("values", "IDs", "alive"))


@pytest.mark.parametrize("index", [0, 1])
def test_alive_flags_checked_in_csv_and_npz(index, tmp_path, tmp_path_factory):
    pytest.importorskip("lasso.dyna")
    scenario = POST[index]
    workspace = Workspace.create(tmp_path_factory.mktemp("alive") / "workspace", scenario)
    assert run_oracle(scenario, workspace).error is None
    for suffix in ("csv", "npz"):
        cloned = _clone(workspace, tmp_path / suffix)
        manifest, job = _job(cloned)
        record = next(a for a in job["result"]["artifacts"] if a["kind"] == suffix)
        _mutate_table(Path(record["path"]), "alive")
        _refresh(job)
        _dump(manifest, job)
        assert "alive" in _fail(cloned)


def test_field_encodings_are_validated_without_truthy_or_integer_coercion(tmp_path):
    pytest.importorskip("lasso.dyna")
    workspace = Workspace.create(tmp_path / "field", POST[0])
    assert run_oracle(POST[0], workspace).error is None
    manifest, job = _job(workspace)
    record = next(a for a in job["result"]["artifacts"] if a["kind"] == "csv")
    path = Path(record["path"])
    text = path.read_text(encoding="utf8")
    # 2 must not become True during production export.read_field readback.
    lines = text.splitlines()
    lines[-1] = lines[-1][:-1] + "2"
    path.write_text("\n".join(lines) + "\n", encoding="utf8")
    _refresh(job)
    _dump(manifest, job)
    assert "encoding" in _fail(workspace)


@pytest.mark.parametrize("index,key,value", [(0,"units","GPa"),(0,"part_ids",[7]),
    (1,"mask","all"),(2,"units","kJ"),(3,"entity_ids",[90,10]),
    (3,"entity_ids",[10]),(7,"kinetic_ratio_limit",.0001)])
def test_real_production_calls_with_wrong_request_fail(index, key, value, tmp_path):
    scenario = POST[index]
    if scenario.materializers:
        pytest.importorskip("lasso.dyna")
    args = {**scenario.oracle[0].args, key:value}
    altered = scenario.model_copy(update={"oracle":[OracleStep(tool=scenario.oracle[0].tool,args=args)]})
    workspace = Workspace.create(tmp_path / "wrong-request", scenario)
    run = run_oracle(altered, workspace)
    assert run.error is None, run.error
    _fail(workspace)


@pytest.mark.parametrize("index,parameter", [(4,"unit"),(5,"area"),(5,"gauge_length"),(6,"initial")])
def test_real_curve_unit_area_or_initial_mistake_fails(index,parameter,tmp_path):
    scenario = POST[index]
    args = copy.deepcopy(scenario.oracle[0].args)
    if index == 4:
        args["inputs"][1]["value_unit"] = "mm"  # 1000-fold displacement mistake
    elif index == 5:
        args["operations"][1][parameter] = 10000.  # wrong area or gauge length
    else:
        args["operations"][-1]["initial"] = 0.
    altered = scenario.model_copy(update={"oracle":[OracleStep(tool="curve_ops",args=args)]})
    workspace = Workspace.create(tmp_path / "wrong-curve", scenario)
    assert run_oracle(altered, workspace).error is None
    _fail(workspace)


def test_genuine_materializer_round_trip_and_complete_family_hashes(tmp_path):
    pytest.importorskip("lasso.dyna")
    from lasso.dyna import ArrayType, D3plot

    workspace = Workspace.create(tmp_path / "d3", POST[0])
    family = {p.name for p in workspace.root.glob("post_d3plot*")}
    assert family and family < set(workspace.input_hashes)
    assert "post_stress.json" in workspace.input_hashes
    plot = D3plot(str(workspace.root / "post_d3plot"))
    np.testing.assert_array_equal(plot.arrays[ArrayType.element_solid_ids], [11,47,203])
    np.testing.assert_array_equal(plot.arrays[ArrayType.global_timesteps], [0,.25,.75])
    np.testing.assert_array_equal(plot.arrays[ArrayType.element_solid_stress][1,:,0,:],
                                  [[101,102,103,104,105,106],[111,112,113,114,115,116],[121,122,123,124,125,126]])
    # An added family member cannot silently change the input namespace.
    (workspace.root / "post_d3plot99").write_bytes(b"unexpected member")
    assert "membership" in _fail(workspace)


@pytest.mark.parametrize("output", ["../escape","jobs","post_stress.json","post","CON","CON.txt","d3plot."])
def test_materializer_namespace_is_explicit_and_guarded(output,tmp_path):
    scenario = POST[0].model_copy(update={"materializers":[POST[0].materializers[0].model_copy(update={"output":output})]})
    with pytest.raises(ValueError):
        Workspace.create(tmp_path / "bad",scenario)


def test_artifact_symlink_rejected_before_open(solved,tmp_path,monkeypatch):
    workspace = _clone(solved,tmp_path / "linked")
    manifest,job = _job(workspace)
    record = job["result"]["artifacts"][0]
    path = Path(record["path"])
    outside = tmp_path / "outside-secret"
    outside.write_bytes(path.read_bytes())
    path.unlink()
    try:
        path.symlink_to(outside)
    except OSError:
        pytest.skip("OS does not permit unprivileged symlink creation")
    original_open = Path.open
    def guarded_open(self,*args,**kwargs):
        assert self != path and self != outside, "grader opened linked artifact before rejecting it"
        return original_open(self,*args,**kwargs)
    monkeypatch.setattr(Path,"open",guarded_open)
    assert "linked" in _fail(workspace)


def test_artifact_hardlink_is_rejected(solved,tmp_path):
    workspace = _clone(solved, tmp_path / "hardlink")
    _,job = _job(workspace)
    path = Path(job["result"]["artifacts"][0]["path"])
    outside = tmp_path / "outside-copy"
    shutil.copyfile(path,outside)
    path.unlink()
    try:
        os.link(outside,path)
    except OSError:
        pytest.skip("filesystem does not support hard links")
    assert "hardlinked" in _fail(workspace)


def test_parent_traversal_is_rejected_without_touching_destination(tmp_path,monkeypatch):
    from tools.l3.post_checks import _safe

    inside = tmp_path / "inside"
    inside.mkdir()
    path = inside / ".." / "outside"
    def forbidden_lstat(self,*args,**kwargs):
        raise AssertionError("grader touched a traversal path before rejecting it")
    monkeypatch.setattr(Path,"lstat",forbidden_lstat)
    with pytest.raises(ValueError,match="traversal"):
        _safe(path,inside)


def test_energy_missing_values_cannot_be_replaced_with_zero(tmp_path):
    scenario = POST[7]
    workspace = Workspace.create(tmp_path / "energy",scenario)
    assert run_oracle(scenario,workspace).error is None
    manifest,job = _job(workspace)
    record = next(a for a in job["result"]["artifacts"] if Path(a["path"]).name == "part_energy.csv")
    path = Path(record["path"])
    path.write_text(path.read_text(encoding="utf8").replace(",,,",",0,0,0,"),encoding="utf8")
    _refresh(job)
    _dump(manifest,job)
    _fail(workspace)


def test_successful_runtime_records_actual_code_inputs_and_artifacts(tmp_path):
    from tools.run_l3 import run_one

    result = run_one(POST[2], "oracle", tmp_path / "reference")
    assert result["success"] is True and result["run_error"] is None
    assert result["evaluation_level"] == "L1 offline reference"
    provenance = result["provenance"]
    root = Path(__file__).resolve().parents[1]
    assert Path(provenance["root"]) == root
    assert Path(provenance["imported_source"]).is_relative_to(root / "src")
    assert provenance["source_matches_root"] is True
    assert provenance["runtime"]["executable"] and provenance["runtime"]["python"]
    assert len(provenance["revision"]) == 40
    assert "dirty" in provenance
    assert provenance["git_errors"] == {}
    assert "Python files" in provenance["source_hash_scope"]
    assert provenance["source_sha256"][str(Path("tools/l3/post_checks.py"))]
    assert len(provenance["scenario_sha256"]) == 64
    assert provenance["executed_scenario"]["id"] == POST[2].id
    assert len(provenance["input_hashes"]["glstat"]) == 64
    assert provenance["artifacts"] and all(len(a["sha256"]) == 64 for a in provenance["artifacts"].values())


@pytest.mark.parametrize("failure", ["timeout", "missing_git"])
def test_git_provenance_diagnostics_are_bounded_and_do_not_abort_grading(tmp_path, monkeypatch, failure):
    import subprocess

    from tools.run_l3 import provenance

    workspace = _empty(tmp_path / "diagnostics", POST[2])
    calls = []

    def unavailable(command, **options):
        calls.append(command)
        assert options["timeout"] == 15
        if failure == "timeout":
            raise subprocess.TimeoutExpired(command, options["timeout"])
        raise FileNotFoundError("git unavailable in this diagnostic test")

    monkeypatch.setattr(subprocess, "run", unavailable)
    identity = provenance(workspace)
    assert len(calls) == 2
    assert identity["revision"] is None and identity["dirty"] is None
    assert set(identity["git_errors"]) == {"rev-parse HEAD", "status --porcelain"}
    assert all(("TimeoutExpired" if failure == "timeout" else "FileNotFoundError") in detail
               for detail in identity["git_errors"].values())
    assert identity["source_matches_root"] is True and identity["input_hashes"]
