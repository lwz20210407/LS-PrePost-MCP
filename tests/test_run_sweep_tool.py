"""A09. Real keyword geometry and receipt validation. Never start a native process here."""
import csv
import hashlib
import json
import shutil
import threading
from pathlib import Path
from xml.etree import ElementTree

import pytest

from ls_prepost_mcp.automation import sweeps
from ls_prepost_mcp.compact_server import CompactTools
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.jobs import atomic_json
from ls_prepost_mcp.runner import record_batch_result
from ls_prepost_mcp.server import build_server
from ls_prepost_mcp.service import Service

DATA = Path(__file__).parents[1] / "examples/native/part_sets"


def request(n=3):
    cases = [dict(id=f"pair_{i}", parameters=dict(start_id=11, end_id=(23, 37, 53)[i % 3])) for i in range(n)]
    return dict(model=str(DATA / "panels.k"), backend="keyword", cases=cases)


@pytest.fixture
def service(tmp_path):
    return Service(Settings(tmp_path, allowed_roots=(DATA,)))


def test_fifty_real_keyword_cases_with_partial_failure_and_resume(service, monkeypatch):
    monkeypatch.setattr(Service, "run_recipe", lambda *a, **kw: pytest.fail("unexpected native call"))
    args = request(50)
    args["cases"][2]["parameters"]["end_id"] = 999
    first = service.run_sweep(**args, workers=4, max_cases=7)
    assert first["status"] == "partial"
    assert first["data"]["counts"] == {"succeeded": 6, "failed": 1, "pending": 43}
    root = Path(first["data"]["directory"])
    receipts = {p: p.stat().st_mtime_ns for p in root.glob("c*/case.json")}
    assert len(receipts) == 7
    second = service.run_sweep(**args, workers=3, resume_job_id=first["job_id"])
    result = JobResult.model_validate(second)
    assert result.status == "partial" and result.backend == "keyword"
    assert result.data["counts"] == {"succeeded": 49, "failed": 1}
    assert result.data["cases"][2]["error"]
    assert result.data["cases"][1]["values"]["distance"] == pytest.approx(2**0.5)
    assert all(p.stat().st_mtime_ns == mtime for p, mtime in receipts.items())
    assert not list(root.rglob("recipe-result.json"))
    with (root / "summary.csv").open(newline="") as stream:
        rows = list(csv.DictReader(stream, strict=True))
    assert len(rows) == 50 and rows[2]["status"] == "failed" and not rows[2]["distance"]
    assert [row["id"] for row in rows] == [case["id"] for case in args["cases"]]
    for row in rows:
        assert row["plan_sha256"] == first["data"]["plan_sha256"]
        if row["status"] == "succeeded":
            assert row["sha256"] == hashlib.sha256((root / row["artifact"]).read_bytes()).hexdigest()
    svg = ElementTree.parse(root / "distance.svg")
    assert len(svg.findall(".//{*}circle")) == 49
    assert len([p for p in svg.findall(".//{*}path") if "L" in p.attrib["d"]]) == 47
    assert service.run_sweep(**args, resume_job_id=first["job_id"]) == second
    assert all(a.verification == "verified" for a in result.artifacts)


def test_unexpected_shutdown_reuses_finished_measurements_and_refuses_uncertain_replay(service, monkeypatch):
    original = sweeps.atomic_json
    with monkeypatch.context() as patch:
        def interrupted(path, value):
            if path.name == "case.json":
                raise OSError("Interrupted after measurement")
            original(path, value)
        patch.setattr(sweeps, "atomic_json", interrupted)
        with pytest.raises(OSError, match="Interrupted"):
            service.run_sweep(**request(), max_cases=1)
    directory, = service.jobs.root.iterdir()
    measurement = directory / "c00/distance.csv"
    initial = measurement.stat().st_mtime_ns
    (directory / "c01").mkdir()  # second dispatch has no reliable completion
    completed = service.run_sweep(**request(), resume_job_id=directory.name)
    assert [row["status"] for row in completed["data"]["cases"]] == ["succeeded", "failed", "succeeded"]
    assert "Uncertain dispatch" in completed["data"]["cases"][1]["error"]
    assert initial == measurement.stat().st_mtime_ns
    assert not (directory / "c01/distance.csv").exists()


def test_missing_checkpoint_receipt_and_directory_never_redispatch_a_completed_case(service, tmp_path):
    first = service.run_sweep(**request(), max_cases=1)
    original = Path(first["data"]["directory"])
    # Simulate an incomplete restore of the study while preserving every original artifact.
    restored = Service(Settings(tmp_path / "restored", allowed_roots=(DATA,)))
    copy = restored.jobs.root / first["job_id"]
    shutil.copytree(original, copy, ignore=shutil.ignore_patterns("c00"))
    checkpoint = json.loads((copy / "job.json").read_bytes())
    assert checkpoint["data"]["cases"][0]["status"] == "succeeded"
    checkpoint["data"]["directory"] = str(copy)
    del checkpoint["receipts"]["0"]
    atomic_json(copy / "job.json", checkpoint)
    with pytest.raises(ValueError, match="checkpoint"):
        restored.run_sweep(**request(), resume_job_id=copy.name)
    assert not list(copy.glob("c??"))


@pytest.mark.parametrize("change", ["missing", "extra", "count", "values", "status", "truncated"])
def test_corrupt_published_checkpoint_refused_before_resume(service, change):
    first = service.run_sweep(**request(), max_cases=1)
    root = Path(first["data"]["directory"])
    checkpoint = json.loads((root / "job.json").read_bytes())
    if change == "missing":
        del checkpoint["receipts"]
    elif change == "extra":
        checkpoint["receipts"]["5"] = checkpoint["receipts"]["0"]
    elif change == "count":
        checkpoint["data"]["counts"]["succeeded"] = 2
    elif change == "values":
        checkpoint["data"]["cases"][0]["values"]["distance"] = 12.5
    elif change == "status":
        checkpoint["status"] = "succeeded"
    else:
        checkpoint["data"]["cases"].pop()
    atomic_json(root / "job.json", checkpoint)
    with pytest.raises(ValueError, match="checkpoint"):
        service.run_sweep(**request(), resume_job_id=root.name)
    assert not (root / "c01").exists() and not (root / "c02").exists()


def test_interruption_during_second_publication_accepts_newer_case_receipts(service, monkeypatch):
    first = service.run_sweep(**request(), max_cases=1)
    root = Path(first["data"]["directory"])
    checkpoint = (root / "job.json").read_bytes()

    def interrupt(path, value):
        if path == root / "job.json":
            raise OSError("interrupted after a new receipt")
        atomic_json(path, value)

    with monkeypatch.context() as patch:
        patch.setattr(sweeps, "atomic_json", interrupt)
        with pytest.raises(OSError, match="after a new receipt"):
            service.run_sweep(**request(), resume_job_id=root.name, max_cases=1)
    assert (root / "job.json").read_bytes() == checkpoint
    saved = {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in root.glob("c??/case.json")}
    assert len(saved) == 2
    result = service.run_sweep(**request(), resume_job_id=root.name)
    assert result["data"]["counts"] == {"succeeded": 3}
    assert all((p.stat().st_mtime_ns, p.read_bytes()) == identity for p, identity in saved.items())


@pytest.mark.parametrize("change", ["duplicate", "nested_duplicate", "operation", "backend", "directory",
                                     "model_sha256", "engine", "recipe", "invalid_number"])
def test_ambiguous_or_unrelated_checkpoint_never_starts_pending_cases(service, change):
    first = service.run_sweep(**request(), max_cases=1)
    root = Path(first["data"]["directory"])
    path = root / "job.json"
    saved = json.loads(path.read_bytes())
    if change in ("duplicate", "nested_duplicate", "invalid_number"):
        raw = json.dumps(saved)
        if change == "duplicate":
            raw = '{"status":"failed",' + raw[1:]
        elif change == "nested_duplicate":
            raw = raw.replace('"start_id":', '"start_id": 99, "start_id":', 1)
        else:
            raw = raw.replace('"warnings":', '"bad":NaN,"warnings":', 1)
        path.write_bytes(raw.encode())
    else:
        (saved if change in ("operation", "backend") else saved["data"])[change] = "unrelated"
        atomic_json(path, saved)
    damaged = path.read_bytes()
    with pytest.raises(ValueError, match="checkpoint|receipt"):
        service.run_sweep(**request(), resume_job_id=root.name)
    assert path.read_bytes() == damaged and not (root / "c01").exists() and not (root / "c02").exists()


def test_invalid_later_receipt_does_not_finalize_an_earlier_uncertain_case(service, monkeypatch):
    def interrupt(path, value):
        if path.name == "case.json":
            raise OSError("interrupted after measurement")
        atomic_json(path, value)

    with monkeypatch.context() as patch:
        patch.setattr(sweeps, "atomic_json", interrupt)
        with pytest.raises(OSError, match="after measurement"):
            service.run_sweep(**request(), max_cases=1)
    root, = service.jobs.root.iterdir()
    (root / "c01").mkdir()
    atomic_json(root / "c01/case.json", {"status": "failed", "error": "missing case information"})
    with pytest.raises(ValueError, match="Invalid terminal case"):
        service.run_sweep(**request(), resume_job_id=root.name)
    assert not (root / "c00/case.json").exists() and not (root / "c02").exists()


@pytest.mark.parametrize("tamper", ["model", "args", "case", "measurement", "outside"])
def test_changed_inputs_or_receipts_refused_before_new_work(tmp_path, service, tamper):
    model = tmp_path / "study.k"
    model.write_bytes((DATA / "panels.k").read_bytes())
    args = dict(request(), model=str(model))
    first = service.run_sweep(**args, max_cases=1)
    root = Path(first["data"]["directory"])
    job = root.name
    if tamper == "model":
        model.write_bytes(model.read_bytes() + b"\n")
    elif tamper == "args":
        args["cases"][1]["parameters"]["end_id"] = 23
    elif tamper == "case":
        (root / "c00/case.json").write_text("{}", encoding="utf8")
    elif tamper == "measurement":
        (root / "c00/distance.csv").write_bytes(b"start_id,end_id,dx,dy,dz,distance\n11,23,1,0,0,0\n")
    else:
        job = "../" + job
    with pytest.raises(ValueError):
        service.run_sweep(**args, resume_job_id=job)
    assert not (root / "c01").exists()


@pytest.mark.parametrize("bad", [dict(cases=[]), dict(cases=request(51)["cases"]), dict(workers=True),
                                 dict(workers=9), dict(backend="auto"), dict(recipe="../node_distance"),
                                 dict(launch_mode="runc"), dict(max_cases=0)])
def test_bounds_reject_before_creation(service, bad):
    with pytest.raises(ValueError):
        service.run_sweep(**dict(request(), **bad))
    assert not service.jobs.root.exists()


def test_strict_case_identifiers_parameters_and_inputs(service, tmp_path):
    args = request()
    for params in (dict(start_id=True, end_id=37), dict(start_id="11", end_id=23),
                   dict(start_id=11, end_id=23, arbitrary=True)):
        args["cases"][0]["parameters"] = params
        with pytest.raises(ValueError, match="Recipe parameters"):
            service.run_sweep(**args)
    for name in ("=formula", "pair_1", "PAIR_1", "a\nb", "../outside"):
        args = request()
        args["cases"][0]["id"] = name
        with pytest.raises(ValueError, match="unique"):
            service.run_sweep(**args)
    model = tmp_path / "nested.k"
    model.write_text("*KEYWORD\n*INCLUDE\nchild.k\n*END\n")
    with pytest.raises(ValueError):
        service.run_sweep(**dict(request(), model=str(model)))
    with service._native_context.using(object()), pytest.raises(ValueError, match="outside sessions"):
        service.run_sweep(**request())
    assert not service.jobs.root.exists()


def test_concurrent_owner_refused(service):
    first = service.run_sweep(**request(), max_cases=1)
    with sweeps._exclusive(Path(first["data"]["directory"])), pytest.raises(ValueError, match="owns"):
        service.run_sweep(**request(), resume_job_id=first["job_id"])


def test_strict_full_and_compact_tools_preserve_legacy_contract(service):
    compact = CompactTools(service)
    info = compact.lspp_describe_operation("automation.run_sweep")
    assert info["migration_target_registered"] and info["legacy_until"] is None
    assert compact.lspp_describe_operation("run_workflow_sweep")["migration_target"] == "run_sweep"
    result = compact.lspp_run_operation("run_sweep", request(), "direct")
    assert JobResult.model_validate(result).status == "succeeded"
    tool = build_server(service.settings, "full")._tool_manager.get_tool("run_sweep")
    assert tool.parameters["additionalProperties"] is False
    for kwargs in (dict(workers=True), dict(session_id="existing"), dict(native_executable="elsewhere")):
        with pytest.raises(ValueError):
            tool.fn_metadata.arg_model.model_validate(dict(request(), **kwargs))


def _synthetic_native(monkeypatch, tmp_path, workers):
    binary = tmp_path / "placeholder"
    binary.write_bytes(b"test-only")
    service = Service(Settings(tmp_path, binary, allowed_roots=(DATA,)))
    monkeypatch.setattr(Settings, "native_executable", lambda self: self.executable)
    monkeypatch.setattr(sweeps, "require_capability", lambda *args: {})
    calls = []
    barrier = threading.Barrier(workers, timeout=15)

    def fake_run(child, name, parameters, model, launch_mode):
        calls.append(child.settings.workspace)
        barrier.wait()
        directory, job = child.jobs.create("execute_native_program", {})
        _, template, _, source = sweeps.load_recipe(sweeps.RECIPE)
        program = sweeps.render(template, parameters)
        prepared = child.prepare_native_program("scl", code=program, outputs=[dict(name="distance.csv", kind="csv")])
        for filename in ("program.scl", "contract.json"):
            shutil.copyfile(Path(prepared["job_directory"]) / filename, directory / filename)
        digest = sweeps._digest(directory / "program.scl")
        (directory / "input_data").write_bytes(Path(model).read_bytes())
        process = dict(argv=[str(binary)], launch_mode=launch_mode, returncode=0, graphics=False,
                       timed_out=False, diagnostics=[], capabilities={}, pid=100)
        engine = JobResult(operation=job["action"], job_id=directory.name, backend="lsprepost",
                           status="unverified", data=process)
        record_batch_result(engine, job, directory)
        job.update(status="succeeded", native_channel="scl",
                   parameters=dict(sha256=digest, prepared_job_id=prepared["job_id"], language="scl"),
                   inputs=[dict(path=model, sha256=sweeps._digest(Path(model)))])
        atomic_json(directory / "job.json", job)
        end = parameters["end_id"]
        measurement = {23: [1, 0, 0, 1], 37: [1, 1, 0, 2**0.5], 53: [2, 0, 0, 2]}[end]
        path = directory / "distance.csv"
        path.write_bytes(sweeps._csv([[*sweeps.IDS, *sweeps.COLUMNS], [11, end, *measurement]]))
        artifact = dict(path=str(path), kind="csv", verification="verified", size_bytes=path.stat().st_size,
                        sha256=sweeps._digest(path))
        recipe = dict(id=name, parameters=parameters, origin="bundled", source=source["definition"],
                      template_sha256=source["template"]["sha256"], installed_profile={})
        response = JobResult(operation="run_recipe", status="succeeded", backend="lsprepost",
            artifacts=[artifact], job_id=directory.name, data=dict(context="batch", language="scl",
            diagnostics=[], native_echo=dict(errors=[], decoding_lossy=False),
            recipe=recipe, counts=dict(nodes=6), declared_contract_verified=True, requested_source=program,
            bundle_sha256=digest)).model_dump(mode="json")
        script_data = {k: v for k, v in response["data"].items() if k != "recipe"}
        atomic_json(directory / "script-result.json", dict(response, operation="run_script", data=script_data))
        atomic_json(directory / "recipe-result.json", response)
        return response

    monkeypatch.setattr(Service, "run_recipe", fake_run)
    return service, calls


def test_parallel_isolated_native_contract_with_synthetic_receipts(monkeypatch, tmp_path):
    """Exercise the native dispatch boundary, including reread. This is not an L2 execution."""
    service, calls = _synthetic_native(monkeypatch, tmp_path, 3)
    args = dict(request(), backend="lsprepost", workers=3)
    first = service.run_sweep(**args)
    assert first["status"] == "succeeded", first
    assert len(calls) == len(set(calls)) == 3
    assert service.run_sweep(**args, resume_job_id=first["job_id"]) == first
    assert len(calls) == 3
    receipt = next(calls[0].glob("jobs/*/recipe-result.json")).parent / "job.json"
    record = json.loads(receipt.read_bytes())
    record["process"]["graphics"] = True
    atomic_json(receipt, record)
    with pytest.raises(ValueError, match="process"):
        service.run_sweep(**args, resume_job_id=first["job_id"])
    assert len(calls) == 3


@pytest.mark.parametrize("change", ["clean", "engine_copy", "engine_error", "process", "pid", "returncode",
                                     "script", "echo", "lossy", "duplicate", "second_dispatch", "wrong_preparation",
                                     "different_program", "contract"])
def test_interrupted_native_reconciliation_never_trusts_a_contradictory_completion(monkeypatch, tmp_path, change):
    service, calls = _synthetic_native(monkeypatch, tmp_path, 1)
    args = dict(request(1), backend="lsprepost")
    with monkeypatch.context() as patch:
        def interrupt(path, value):
            if path.name == "case.json":
                raise OSError("Interrupted before terminal receipt")
            atomic_json(path, value)
        patch.setattr(sweeps, "atomic_json", interrupt)
        with pytest.raises(OSError, match="Interrupted"):
            service.run_sweep(**args)
    case, = calls
    job = next(case.glob("jobs/*/recipe-result.json")).parent
    record = json.loads((job / "job.json").read_bytes())
    prepared = job.parent / record["parameters"]["prepared_job_id"]
    engine = record["engine_result"]
    if change == "engine_copy":
        atomic_json(job / "engine-result.json", dict(engine, job_id="0" * 32))
    if change in ("engine_error", "pid", "returncode"):
        if change == "engine_error":
            engine["status"] = record["process"]["engine_status"] = "failed"
            engine["error"] = record["process"]["engine_error"] = {"message": "Timeout"}
        else:
            engine["data"][change] = record["process"][change] = change == "pid"
        atomic_json(job / "engine-result.json", engine)
        atomic_json(job / "job.json", record)
    if change == "process":
        record["process"]["pid"] += 1
        atomic_json(job / "job.json", record)
    if change in ("script", "echo", "lossy"):
        for filename in ("script-result.json", "recipe-result.json"):
            receipt = json.loads((job / filename).read_bytes())
            if change == "script":
                receipt.update(status="failed", error={"message": "Rejected"})
            elif change == "echo":
                receipt["data"]["native_echo"]["errors"] = ["Invalid command"]
            else:
                receipt["data"]["native_echo"]["decoding_lossy"] = True
            atomic_json(job / filename, receipt)
            if change == "script":
                break
    if change == "duplicate":
        path = job / "recipe-result.json"
        path.write_bytes(b'{"status":"failed",' + path.read_bytes()[1:])
    if change == "second_dispatch":
        (job.parent / ("a" * 32)).mkdir()
    if change == "wrong_preparation":
        record["parameters"]["prepared_job_id"] = "0" * 32
        atomic_json(job / "job.json", record)
    if change == "different_program":
        (prepared / "program.scl").write_bytes(b"different input")
    if change == "contract":
        atomic_json(job / "contract.json", dict(outputs=[]))
    before = {p.name: p.read_bytes() for p in job.iterdir()}
    resumed = service.run_sweep(**args, resume_job_id=case.parent.name)
    row, = resumed["data"]["cases"]
    assert resumed["status"] == row["status"] == ("succeeded" if change == "clean" else "failed")
    if change != "clean":
        assert "Uncertain dispatch" in row["error"] and "artifact" not in row
    assert service.run_sweep(**args, resume_job_id=case.parent.name) == resumed
    assert calls == [case] and before == {p.name: p.read_bytes() for p in job.iterdir()}
