"""A09. Exercise a complete host K-file sweep, including interruption and immutable input boundaries."""

import csv
import hashlib
import json
import math
import os
import subprocess
import sys
from pathlib import Path
from xml.etree import ElementTree

import pytest

from ls_prepost_mcp.automation import sweeps
from ls_prepost_mcp.compact_server import CompactTools
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.jobs import atomic_json
from ls_prepost_mcp.server import build_server
from ls_prepost_mcp.service import Service

ROOT = Path(__file__).resolve().parents[1]
KEY = "*INITIAL_VELOCITY_GENERATION"
PART = "*PART\r\nProjectile\r\n         7         0         0\r\n"


def card(*, pid=7, styp=2, omega=0, vx=0, vy=0, vz="-10.0", icid=0):
    first = (pid, styp, omega, vx, vy, vz, 0, icid)
    return (KEY + "\r\n$ original velocity\r\n" + "".join(f"{x:>10}" for x in first)
            + "\r\n" + "         0" * 8 + "\r\n")


def model(tmp_path, *, velocity=None, include="mesh.k", nested=False):
    folder = tmp_path / "source"
    folder.mkdir()
    main = folder / "main.k"
    body = card() if velocity is None else velocity
    other = ""
    if include:
        other = f"*INCLUDE\r\n{include}\r\n"
        target = folder / include
        target.parent.mkdir(exist_ok=True)
        target.write_bytes((body if nested else PART).encode())
    text = "*KEYWORD\r\n$ 外壳\r\n" + (PART if nested or not include else "") + other
    main.write_bytes((text + ("" if nested else body) + "*END\r\n").encode())
    return Service(Settings(tmp_path / "work", allowed_roots=(tmp_path,))), main


def args(path, velocities):
    return dict(model=str(path), recipe="part_velocity_z", backend="keyword",
                cases=[dict(id=f"shot_{i}", parameters=dict(part_id=7, vz=v)) for i, v in enumerate(velocities)])


def identity(path):
    return path.stat().st_mtime_ns, hashlib.sha256(path.read_bytes()).hexdigest()


def no_dispatch(*args, **kwargs):
    pytest.fail("A completed or uncertain edit must never run again")


@pytest.mark.parametrize("include,nested", [(None, False), ("mesh.k", False), ("cards/impact.k", True)])
def test_nine_signed_variants_real_edits_across_full_and_compact(tmp_path, monkeypatch, include, nested):
    pytest.importorskip("ansys.dyna.core")
    service, source = model(tmp_path, include=include, nested=nested)
    inputs = {p: identity(p) for p in source.parent.rglob("*.k")}
    request = args(source, [-600 - 50 * i for i in range(9)])
    tool = build_server(service.settings, "full")._tool_manager.get_tool("run_sweep")
    assert tool.parameters["properties"]["recipe"]["enum"] == ["node_distance", "part_velocity_z"]
    first = tool.fn(**request, max_cases=2)
    assert first["data"]["counts"] == {"succeeded": 2, "pending": 7}
    base = Path(first["data"]["directory"])
    saved = {p: identity(p) for p in base.glob("c??/jobs/*/deck/**/*.k")}
    assert len(saved) == 2 * len(inputs)
    compact = CompactTools(service)
    resume = dict(request, resume_job_id=base.name, workers=3)
    result = compact.lspp_run_operation("run_sweep", resume, "direct")
    typed = JobResult.model_validate(result)
    assert typed.status == "succeeded" and typed.backend == "keyword"
    assert "model units" in typed.scope and "No solver" in typed.scope
    assert {Path(a.path).name for a in typed.artifacts if a.verification == "verified"} == {
        "summary.csv", "velocity.svg"}
    assert saved == {p: identity(p) for p in saved}
    with (base / "summary.csv").open(encoding="utf8", newline="") as stream:
        rows = list(csv.DictReader(stream, strict=True))
    assert len(rows) == len({row["job_id"] for row in rows}) == 9
    for i, (case, row) in enumerate(zip(typed.data["cases"], rows, strict=True)):
        expected = -600 - 50 * i
        assert row["id"] == case["id"] == f"shot_{i}" and int(row["part_id"]) == 7
        assert int(row["vz"]) == float(row["written_vz"]) == expected
        assert row["plan_sha256"] == typed.data["plan_sha256"]
        main = base / row["artifact"]
        assert identity(main)[1] == case["sha256"] == row["sha256"]
        assert identity(main.parent.parent / "job.json")[1] == case["job_sha256"]
        edited = base / row["edited_file"]
        assert identity(edited)[1] == case["edited_sha256"] == row["edited_sha256"]
        for path in inputs:
            original = path.read_bytes()
            output = main.parent / path.relative_to(source.parent)
            if output == edited:
                assert output.read_bytes() == original.replace(b"     -10.0", f"{float(expected):>10}".encode(), 1)
            else:
                assert output.read_bytes() == original
    svg = ElementTree.parse(base / "velocity.svg")
    points = svg.findall(".//{*}circle")
    assert len(points) == 9 and float(points[0].attrib["cy"]) < float(points[-1].attrib["cy"])
    assert all("distance" not in text for text in svg.getroot().itertext())
    monkeypatch.setattr(Service, "edit_keywords", no_dispatch)
    assert service.run_sweep(**resume) == result
    assert inputs == {p: identity(p) for p in inputs}


def test_failure_isolated_and_signed_values_do_not_turn_into_distance(tmp_path):
    pytest.importorskip("ansys.dyna.core")
    service, source = model(tmp_path)
    request = args(source, [-4.5, 2, 0, -12345.678901234, 4.5])
    request["cases"][1]["parameters"]["part_id"] = 199
    result = service.run_sweep(**request, workers=2)
    assert result["status"] == "partial" and result["data"]["counts"] == {"succeeded": 3, "failed": 2}
    root = Path(result["data"]["directory"])
    rows = result["data"]["cases"]
    assert [rows[i]["values"]["written_vz"] for i in (0, 2, 4)] == [-4.5, 0, 4.5]
    for i, reason in ((1, "matching part"), (3, "rounded")):
        assert reason in rows[i]["error"] and "artifact" not in rows[i] and not (root / f"c{i:02}/jobs").exists()
    svg = ElementTree.parse(root / "velocity.svg")
    assert [float(p.attrib["cy"]) for p in svg.findall(".//{*}circle")] == [286, 170, 54]
    assert not [p for p in svg.findall(".//{*}path") if "L" in p.attrib["d"]]
    assert service.run_sweep(**request, resume_job_id=root.name) == result


@pytest.mark.parametrize("bad", [dict(vz=math.nan), dict(vz=math.inf), dict(vz=True), dict(vz="600"),
                                 dict(vz=2**53 + 1), dict(part_id=False), dict(part_id=0), dict(extra=1)])
def test_bad_parameters_never_create_a_study(tmp_path, bad):
    service, source = model(tmp_path)
    request = args(source, [5])
    request["cases"][0]["parameters"].update(bad)
    with pytest.raises(ValueError):
        service.run_sweep(**request)
    assert not service.jobs.root.exists()


@pytest.mark.parametrize("bad", [dict(backend="lsprepost"), dict(launch_mode="runc")])
def test_velocity_never_starts_native_or_solver(tmp_path, monkeypatch, bad):
    service, source = model(tmp_path)
    monkeypatch.setattr(Settings, "native_executable", no_dispatch)
    with pytest.raises(ValueError):
        service.run_sweep(**dict(args(source, [5]), **bad))
    assert not service.jobs.root.exists()


@pytest.mark.parametrize("velocity", [card(styp=1), card(icid=2), card(omega=1), card(vx=5), card(vy=-2),
                                       card(vz="&speed"), card() + card(), KEY + "\n7,2,0,0,0,1,0,0\n",
                                       "*INITIAL_VELOCITY\n1,0,0,0,0,0,0,0\n"])
def test_wrong_target_or_ambiguous_field_fails_before_creation(tmp_path, velocity):
    pytest.importorskip("ansys.dyna.core")
    service, source = model(tmp_path, velocity=velocity)
    with pytest.raises(ValueError):
        service.run_sweep(**args(source, [1]))
    assert not service.jobs.root.exists()


@pytest.mark.parametrize("change", ["escape", "absolute", "transform", "cycle"])
def test_unportable_include_never_becomes_a_frozen_input(tmp_path, change):
    service, source = model(tmp_path)
    if change == "escape":
        (tmp_path / "outside.k").write_text(PART)
        data = source.read_bytes().replace(b"mesh.k", b"../outside.k")
    elif change == "absolute":
        data = source.read_bytes().replace(b"mesh.k", str(source.parent / "mesh.k").encode())
    elif change == "transform":
        data = source.read_bytes().replace(b"*INCLUDE", b"*INCLUDE_TRANSFORM")
    else:
        data = source.read_bytes().replace(b"mesh.k", b"main.k")
    source.write_bytes(data)
    with pytest.raises((ValueError, PermissionError)):
        service.run_sweep(**args(source, [1]))
    assert source.read_bytes() == data and not service.jobs.root.exists()


@pytest.mark.parametrize("change", ["model", "source", "frozen", "output", "mesh", "receipt", "parameters"])
def test_changed_inputs_and_outputs_block_pending_edits(tmp_path, monkeypatch, change):
    pytest.importorskip("ansys.dyna.core")
    service, source = model(tmp_path)
    request = args(source, [6.5, -2.75])
    first = service.run_sweep(**request, max_cases=1)
    root = Path(first["data"]["directory"])
    main = root / first["data"]["cases"][0]["artifact"]
    if change == "parameters":
        request["cases"][1]["parameters"]["vz"] = -2.5
    elif change == "receipt":
        path = main.parent.parent / "job.json"
        child = json.loads(path.read_bytes())
        child["parameters"]["edits"][0]["value"] = 7.0
        atomic_json(path, child)
    else:
        path = {"source": source.parent / "mesh.k", "model": source, "frozen": root / "inputs/mesh.k",
                "output": main, "mesh": main.parent / "mesh.k"}[change]
        path.write_bytes(path.read_bytes() + b"$ changed\r\n")
    monkeypatch.setattr(Service, "edit_keywords", no_dispatch)
    with pytest.raises(ValueError):
        service.run_sweep(**request, resume_job_id=root.name)
    assert not (root / "c01").exists()


CHILD = """
import json, os, sys
from pathlib import Path
from ls_prepost_mcp.automation import sweeps
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.service import Service

request = json.load(sys.stdin)
service = Service(Settings(Path(sys.argv[1]), allowed_roots=(Path(request["model"]).parent,)))
write = sweeps.atomic_json
def interrupt(path, data):
    if path.name == "case.json" and path.parent.name == "c02":
        if data["status"] == "succeeded" and (path.parent.parent / data["artifact"]).is_file():
            os._exit(77)
        raise RuntimeError(str(data))
    write(path, data)

sweeps.atomic_json = interrupt
service.run_sweep(**request)
"""


def test_host_exit_after_writing_third_deck_and_fifty_row_resume(tmp_path, monkeypatch):
    pytest.importorskip("ansys.dyna.core")
    service, source = model(tmp_path)
    request = args(source, [-(600 + i) for i in range(50)])
    request["cases"][24]["parameters"]["part_id"] = 8
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(map(str, (ROOT / "src", ROOT))), PYTHONIOENCODING="utf8")
    proc = subprocess.run([sys.executable, "-B", "-c", CHILD, str(service.settings.workspace)],
                          env=env, cwd=tmp_path, input=json.dumps(request), capture_output=True,
                          encoding="utf8", timeout=90)
    assert proc.returncode == 77, proc.stderr
    root, = service.jobs.root.iterdir()
    assert len(list(root.glob("c??/case.json"))) == 2 and not (root / "c02/case.json").exists()
    saved = {p: identity(p) for p in root.glob("c??/**/*") if p.is_file()}
    assert len([p for p in saved if p.name == "main.k"]) == 3
    edits = []
    run = Service.edit_keywords

    def trace(child, *a, **kw):
        edits.append(child.settings.workspace.name)
        return run(child, *a, **kw)
    monkeypatch.setattr(Service, "edit_keywords", trace)
    resumed = service.run_sweep(**request, resume_job_id=root.name)
    assert resumed["status"] == "partial" and resumed["data"]["counts"] == {"succeeded": 49, "failed": 1}
    assert edits == [f"c{i:02}" for i in range(3, 50) if i != 24]
    assert all(identity(p) == before for p, before in saved.items())
    monkeypatch.setattr(Service, "edit_keywords", no_dispatch)
    assert service.run_sweep(**request, resume_job_id=root.name) == resumed


def test_no_replay_when_interrupted_edit_output_was_changed(tmp_path, monkeypatch):
    pytest.importorskip("ansys.dyna.core")
    service, source = model(tmp_path)
    request = args(source, [-600])
    with monkeypatch.context() as patch:
        def stop(path, value):
            if path.name == "case.json":
                raise OSError("before checkpoint")
            atomic_json(path, value)
        patch.setattr(sweeps, "atomic_json", stop)
        with pytest.raises(OSError, match="before checkpoint"):
            service.run_sweep(**request)
    root, = service.jobs.root.iterdir()
    main, = root.glob("c00/jobs/*/deck/main.k")
    # Change a comment and update the child's own artifact hash. A matching quantity alone is insufficient.
    main.write_bytes(main.read_bytes().replace(b"original", b"modified"))
    job = main.parent.parent / "job.json"
    record = json.loads(job.read_bytes())
    for artifact in record["result"]["artifacts"]:
        if Path(artifact["path"]) == main:
            artifact["sha256"] = identity(main)[1]
    atomic_json(job, record)
    monkeypatch.setattr(Service, "edit_keywords", no_dispatch)
    result = service.run_sweep(**request, resume_job_id=root.name)
    assert result["status"] == "failed"
    assert "Uncertain dispatch" in result["data"]["cases"][0]["error"]
    assert "Bytes outside" in result["data"]["cases"][0]["error"]


def test_missing_velocity_schema_is_explicit_before_dispatch_and_keeps_distance_available(tmp_path, monkeypatch):
    service, source = model(tmp_path)
    monkeypatch.setitem(sys.modules, "ansys.dyna.core", None)
    monkeypatch.setattr(Service, "edit_keywords", no_dispatch)
    with pytest.raises(ValueError, match="part_velocity_z requires the pydyna extra"):
        service.run_sweep(**args(source, [-600]))
    assert not service.jobs.root.exists()
    mesh = source.parent / "nodes.k"
    mesh.write_bytes(b"*KEYWORD\n*NODE\n1,0,0,0\n2,3,4,0\n*END\n")
    result = service.run_sweep(str(mesh), [dict(id="pair", parameters=dict(start_id=1, end_id=2))], "keyword")
    assert result["status"] == "succeeded" and result["data"]["cases"][0]["values"]["distance"] == 5
