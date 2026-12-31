"""P08.4. Each opt-in case uses two recipe jobs and one independent native readback."""
import ast
import asyncio
import hashlib
import json
import os
import re
from pathlib import Path

import pytest

from examples.workflows.engineering_request import call, connect
from ls_prepost_mcp.automation.recipes import ROOT, load_recipe
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.native.versions import profile
from ls_prepost_mcp.service import Service
from tests.shell_patch_cases import CASES, REFUSED, compare, expected, grid, inputs, model
from tools.verify_p08_mesh_roundtrip import compare_typed

FOLDER = ROOT / "shell_patch"
TERMS = dict(offset_shells="偏置", array_elements="阵列", detach_shells="Detach", smooth_shells="Smooth")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check_program(program, template):
    # The loader decodes bytes without newline conversion. The preparer
    # uses Path.write_text with the platform text-mode newline.
    source = template.read_bytes().decode("utf-8-sig")
    raw = program.read_bytes()
    assert raw == source.replace("\n", os.linesep).encode("utf8")
    assert ast.dump(ast.parse(raw)) == ast.dump(ast.parse(source))
    compile(raw, "program.py", "exec")


def check_file(path, target):
    from ls_prepost_mcp.domain.model import KeywordDeck, geometry

    deck = KeywordDeck.load(path)
    nodes, xyz = geometry.nodes(deck)
    eids, parts, faces = geometry.elements(deck, "*ELEMENT_SHELL", 4)
    refs = deck.references()
    assert not deck.warnings and not refs.dangling_count and not refs.unchecked
    assert len(set(nodes)) == len(nodes) and len(set(eids)) == len(eids)
    compare((dict(zip(nodes, xyz, strict=True)), dict(zip(eids, faces, strict=True)),
             dict(zip(eids, parts, strict=True))), target)


def verify_report(folder, source, op):
    proof = json.loads((folder / "mesh-check.json").read_bytes())
    assert proof["input_sha256"] == digest(source) == digest(folder / "input_data")
    assert proof["output_sha256"] == digest(folder / "edited.k")
    assert proof["op"] == op and proof["units"] == "mm" and proof["selected"] == inputs(op)["ids"]
    assert proof["moved"] == ([6] if op == "smooth_shells" else [])
    compare(proof["before"], grid())
    compare(proof["after"], expected(op))
    check_file(folder / "edited.k", expected(op))


def typed_case(op):
    points, faces, parts = expected(op)
    target = dict(nodes=[[uid, *xyz] for uid, xyz in points.items()],
                  elements=[dict(id=eid, pid=parts[eid], nodes=face, kind="shell") for eid, face in faces.items()],
                  parts=[dict(id=pid) for pid in sorted(set(parts.values()))])
    return dict(expected=target, coordinate_atol_node_ids=[], coordinate_atol=0)


def check_recipe(work, source, result, op, negative):
    assert result["operation"] == "run_recipe" and re.fullmatch("[a-f0-9]{32}", result["job_id"])
    job = work / "jobs" / result["job_id"]
    assert result == json.loads((job / "recipe-result.json").read_bytes())
    assert digest(source) == digest(job / "input_data")
    recipe = result["data"]["recipe"]
    assert recipe["id"] == "shell_patch" and recipe["origin"] == "bundled"
    assert recipe["parameters"] == inputs(op, negative)
    assert recipe["source"]["sha256"] == digest(FOLDER / "recipe.yaml")
    assert recipe["template_sha256"] == digest(FOLDER / "template.py")
    check_program(job / "program.py", FOLDER / "template.py")
    python = json.loads((job / "python-result.json").read_bytes())
    if negative:
        assert result["status"] == "failed" and python["ok"] is False
        assert REFUSED[op][1] in python["error"] and REFUSED[op][1] in result["error"]["message"]
        assert all(a["kind"] not in ("keyword", "json") for a in result["artifacts"])
        assert all(not (job / name).exists() for name in ("edited.k", "layer.k", "mesh-check.json"))
    else:
        assert result["status"] == "succeeded" and python["ok"] and not result["warnings"]
        for kind, file in (("keyword", "edited.k"), ("json", "mesh-check.json")):
            item, = (a for a in result["artifacts"] if a["kind"] == kind)
            assert item["verification"] == "verified" and Path(item["path"]) == job / file
            assert digest(job / file) == item["sha256"]
        verify_report(job, source, op)
    return job


def trial(work, route, op, executable, guard, emit):
    work.mkdir()
    source = work / "bent.k"
    source.write_bytes(model())
    check_file(source, grid())
    spec = load_recipe(FOLDER / "recipe.yaml")[0]

    async def drive():
        async with connect(work, route, executable) as session:
            rows = await call(session, route, "find_recipe", query=TERMS[op], task_id="P08", channel="python",
                              include_candidates=not bool(spec.versions_verified))
            emit("found", rows)
            found, = [item for item in rows if item["id"] == "shell_patch"]
            assert found["reference"] == "shell_patch"
            assert found["tier"] == ("T2" if spec.versions_verified else "candidate")
            jobs = []
            for label, negative in (("edit", False), ("reject", True)):
                req = dict(model=str(source), recipe=found["reference"], parameters=inputs(op, negative))
                emit(label+"-request", req)
                guard()
                result = await call(session, route, "run_recipe", **req)
                emit(label, result)
                guard()
                assert source.read_bytes() == model()
                jobs.append(check_recipe(work, source, result, op, negative))
            return jobs

    edit, reject = asyncio.run(drive())
    edited = edit / "edited.k"
    token = digest(edited)
    service = Service(Settings(work, executable))
    guard()
    # Same headless typed reader used by verify_p08_mesh_roundtrip. No session.
    typed = service._native("gui_mesh_state", {}, model=str(edited), graphics=False)
    emit("reopen", typed)
    guard()
    assert typed["status"] == "succeeded" and not compare_typed(typed["data"], typed_case(op))
    assert re.fullmatch("[a-f0-9]{32}", typed["job_id"])
    reopened = work / "jobs" / typed["job_id"]
    assert token == digest(edited) == digest(reopened / "input_data")
    assert source.read_bytes() == model() and len({reopened, edit, reject}) == 3
    return edit, reject, reopened


@pytest.mark.native
@pytest.mark.parametrize("route", ["full", "compact"])
@pytest.mark.parametrize("op", CASES)
def test_native_shell_patch(tmp_path, pytestconfig, route, op):
    if not pytestconfig.getoption("--run-native"):
        pytest.skip("Opt in to the isolated native batch")
    exe = pytestconfig.getoption("--native-executable")
    conf = os.environ.get("LSPP_CONFIG_SOURCE")
    if not exe or not conf or os.name != "nt":
        unavailable = pytest.fail if pytestconfig.getoption("--native-strict") else pytest.skip
        unavailable("Supply a Windows executable and private read-only LSPP_CONFIG_SOURCE")
    executable = Path(exe).resolve(strict=True)
    if profile(executable)["file_version"] != "4.13.0.1":
        pytest.skip("This fixture targets file version 4.13.0.1 only")
    pytest.importorskip("ansys.dyna.core")
    from tools.probe_node_set_ids_native import native_processes

    private = Path(conf).resolve(strict=True)
    original = digest(private)

    def guard():
        assert not native_processes() and digest(private) == original

    def emit(label, data):
        with (tmp_path / (label+".json")).open("x", encoding="utf8") as stream:
            json.dump(data, stream, allow_nan=False)

    try:
        jobs = trial(tmp_path / "work", route, op, executable, guard, emit)
        for folder in jobs:
            manifest = json.loads((folder / "job.json").read_bytes())
            process = manifest["engine_result"]["data"]
            assert Path(process["argv"][0]).resolve() == executable
            assert process["process_isolation"] == "windows_job" and process["launch_mode"] == "c"
            assert not process["graphics"] and not process["timed_out"] and process["returncode"] == 0
            assert process["configuration"]["source_sha256"] == original
    finally:
        guard()
