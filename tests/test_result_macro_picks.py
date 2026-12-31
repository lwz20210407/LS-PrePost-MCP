"""A05 and G03 use geometry-only picks without accepting incomplete field results."""

import hashlib
import json
import shutil
from pathlib import Path

import pytest

from ls_prepost_mcp import programs
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.service import Service

MACRO = "*macro begin select\ngenselect target node\ngenselect node add node &point(n)\n*macro end"


@pytest.fixture
def result_case(tmp_path):
    pytest.importorskip("lasso.dyna")
    from tests.test_field_metrics import write_synthetic

    root = tmp_path / "input"
    root.mkdir()
    path = write_synthetic(root / "sim")
    service = Service(Settings(tmp_path / "work", allowed_roots=(root,)))
    return service, path


def pick(case, kind="node", uid=1, **fields):
    service, path = case
    selector = dict(entity_type=kind, predicate=dict(kind="ids", ids=[uid]))
    job = service.query_entities(str(path), selector, source_kind="d3plot", **fields)
    assert job["status"] == "partial", job.get("error")
    return job


def prepare(case, job, code=MACRO, **kw):
    return case[0].prepare_native_program("macro", code=code, macro_pick_jobs={"point": job["job_id"]}, **kw)


def execute(case, preview, **kw):
    service, path = case
    return service.execute_native_program(
        preview["job_id"], preview["data"]["sha256"], **({"file_type": "d3plot", "model": str(path)} | kw)
    )


@pytest.mark.parametrize("kind,uid,domain", [("node", 1, "n"), ("solid", 20, "e"), ("shell", 101, "e"), ("part", 300, "p")])
def test_pick_retains_partial_metadata_and_pins_all_user_ids(result_case, kind, uid, domain):
    service, path = result_case
    job = pick(result_case, kind, uid)
    code = MACRO.replace("(n)", f"({domain})")
    if kind != "node":
        with pytest.raises(ValueError, match=f"line 3: genselect requires node, but macro pick point identifies {kind}"):
            prepare(result_case, job, code)
    preview = prepare(result_case, job, code.replace("node", kind))
    data = preview["data"]
    binding = data["macro_pick_binding"]
    assert data["sha256"] != data["source_sha256"]
    assert data["native_macro"]["parameters"] == {"point": uid}
    assert binding["model"] == {
        "path": str(path),
        "source_kind": "d3plot",
        "family": [
            {"suffix": suffix, "sha256": hashlib.sha256(Path(str(path) + suffix).read_bytes()).hexdigest()}
            for suffix in ("", "01")
        ],
    }
    assert binding["picks"]["point"] == dict(
        job_id=job["job_id"], entity_type=kind, entity_id=uid, query_status="partial", warnings=job["warnings"]
    )
    assert service.jobs.get(job["job_id"])["status"] == "partial"


def test_multiple_selectors_share_one_reader_and_no_keyword_companion(result_case, monkeypatch):
    from ls_prepost_mcp.domain.results.family import FamilyReader

    service, path = result_case
    path.with_name("sim.k").write_text("*KEYWORD\n*END\n")
    a = pick(result_case)
    b = service.query_entities(
        str(path),
        dict(entity_type="node", predicate=dict(kind="parts", ids=[400])),
        source_kind="d3plot",
    )
    assert b["status"] == "partial" and b["data"]["count"] == 1
    calls = []
    original = FamilyReader.open

    def spy(self, **opts):
        calls.append(opts)
        return original(self, **opts)

    monkeypatch.setattr(FamilyReader, "open", spy)
    service.prepare_native_program(
        "macro", code=MACRO.replace("*macro end", "genselect node add node &second(n)\n*macro end"),
        macro_pick_jobs={"point": a["job_id"], "second": b["job_id"]},
    )
    assert calls == [dict(state_array_filter=["timesteps"], buffered_reading=True)]


@pytest.mark.parametrize("fault", [
    "id", "coordinates", "selector", "predicate", "part_scope", "backend", "status", "check", "error",
    "warning", "missing_warning", "field", "state", "missing", "hash", "suffix", "order", "extra",
])
def test_missing_or_tampered_result_identity_prevents_preparation(result_case, fault):
    service, path = result_case
    job = pick(result_case)
    record = service.jobs.get(job["job_id"])
    result = record["result"]
    data = result["data"]
    if fault == "id":
        data["entities"][0]["entity_id"] = 2
    elif fault == "coordinates":
        data["entities"][0]["coordinates"][0] = 1.0
    elif fault == "selector":
        record["parameters"]["selector"]["predicate"]["ids"] = [2]
    elif fault == "predicate":
        data["predicate"] = {"kind": "all"}
    elif fault == "part_scope":
        data["part_id_scope"] = "unknown"
    elif fault == "backend":
        result["backend"] = "keyword-engine"
    elif fault == "status":
        result["status"] = record["status"] = "succeeded"
    elif fault == "check":
        result["checks"][0]["status"] = "missing"
    elif fault == "error":
        result["error"] = {"message": "failed"}
    elif fault == "warning":
        result["warnings"].append("incomplete node axis")
    elif fault == "missing_warning":
        result["warnings"].pop(0)
    elif fault == "field":
        record["parameters"]["quantity"] = "sxx"
    elif fault == "state":
        record["parameters"]["state"] = data["state"] = 1
    elif fault == "missing":
        record["inputs"].pop()
    elif fault == "hash":
        record["inputs"][1]["sha256"] = "b" * 64
    elif fault == "suffix":
        record["inputs"][1]["path"] = str(path) + "/../other"
    elif fault == "order":
        record["inputs"].reverse()
    else:
        record["inputs"].append(record["inputs"][-1])
    (service.jobs.root / job["job_id"] / "job.json").write_text(json.dumps(record), encoding="utf8")
    with pytest.raises(ValueError, match="Macro pick|query_entities"):
        prepare(result_case, job)


def test_reject_stateful_field_and_wrong_domain(result_case):
    field = pick(result_case, "solid", 10, state=3, quantity="sxx", units="MPa")
    with pytest.raises(ValueError, match="reference|query_entities"):
        prepare(result_case, field, MACRO.replace("(n)", "(e)"))
    with pytest.raises(ValueError, match="domain"):
        prepare(result_case, pick(result_case, "solid", 10))


@pytest.mark.parametrize("fault", ["replace", "remove", "extra", "copy", "type", "session", "contract", "output"])
def test_before_native_launch_all_files_and_contract_must_match(result_case, fault, monkeypatch):
    _, path = result_case
    options = {}
    outputs = [dict(name="D3PLOT101", kind="text")] if fault == "output" else []
    preview = prepare(result_case, pick(result_case), outputs=outputs)
    second = path.with_name(path.name + "01")
    if fault == "replace":
        second.write_bytes(bytes(second.stat().st_size))
    elif fault == "remove":
        second.unlink()
    elif fault == "extra":
        path.with_name(path.name + "02").write_bytes(b"extra")
    elif fault == "copy":
        other = path.with_name("copy")
        shutil.copyfile(path, other)
        shutil.copyfile(second, other.with_name("copy01"))
        options["model"] = str(other)
    elif fault == "type":
        options["file_type"] = "keyword"
    elif fault == "session":
        options = {"model": None, "session_id": "other"}
    elif fault == "contract":
        contract = Path(preview["job_directory"]) / "contract.json"
        raw = json.loads(contract.read_bytes())
        raw["macro_pick_binding"]["model"]["family"].pop()
        contract.write_text(json.dumps(raw), encoding="utf8")
    monkeypatch.setattr(Settings, "native_executable", lambda self: pytest.fail("Must reject before native launch"))
    with pytest.raises(ValueError, match="d3plot|Macro pick|Source changed"):
        execute(result_case, preview, **options)


@pytest.mark.parametrize("fault", ["staging", "execution", "source_extra", "staged_extra", "clean"])
def test_staged_result_family_verified_on_both_sides_of_execution(result_case, fault, monkeypatch):
    _, path = result_case
    preview = prepare(result_case, pick(result_case), expected_counts=dict(nodes=24))
    actual_stage = programs.stage
    called = []

    def stage(settings, source, directory, family):
        result = actual_stage(settings, source, directory, family)
        assert family
        if fault == "staging":
            (directory / "d3plot01").write_bytes(b"changed")
        return result

    def run(exe, commands, directory, **opts):
        called.append(directory)
        (directory / "complete.txt").write_text("24 8 3")
        if fault == "execution":
            (directory / "d3plot01").write_bytes(b"changed")
        if fault == "source_extra":
            path.with_name(path.name + "02").write_bytes(b"extra")
        if fault == "staged_extra":
            (directory / "d3plot02").write_bytes(b"extra")
        return JobResult(operation=opts["operation"], job_id=directory.name, status="unverified", data={})

    monkeypatch.setattr(Settings, "native_executable", lambda self: path)
    monkeypatch.setattr(programs, "stage", stage)
    monkeypatch.setattr(programs, "run_batch", run)
    result = execute(result_case, preview)
    assert len(called) == int(fault != "staging")
    if fault == "clean":
        assert result["status"] == "succeeded", result.get("error")
        assert result["data"]["macro_pick_binding"] == preview["data"]["macro_pick_binding"]
    else:
        assert result["status"] == "failed" and "d3plot family changed" in result["error"]["message"]
