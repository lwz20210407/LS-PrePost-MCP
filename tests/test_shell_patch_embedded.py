"""Offline P08 checks for the standalone native template. Nothing here launches LS-PrePost."""
import json
import runpy
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from ls_prepost_mcp.automation.recipes import ROOT, load_recipe, validate_parameters
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.native import commands as nc
from ls_prepost_mcp.service import Service
from tests.shell_patch_cases import CASES, REFUSED, compare, expected, grid, inputs, model

FOLDER = ROOT / "shell_patch"
TEMPLATE = FOLDER / "template.py"


@pytest.mark.parametrize("newline", [b"\n", b"\r\n"])
def test_preparation_preserves_the_byte_contract_and_python_syntax(tmp_path, newline):
    from tests.test_shell_patch_native import check_program

    source = tmp_path / "template.py"
    source.write_bytes(TEMPLATE.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", newline))
    service = Service(Settings(tmp_path))
    prepared = service.prepare_native_program("python", code=source.read_bytes().decode("utf8"),
                                              script_parameters=inputs("detach_shells"))
    assert prepared["status"] == "prepared"
    program = tmp_path / "jobs" / prepared["job_id"] / "program.py"
    check_program(program, source)
    program.write_bytes(program.read_bytes() + b"\n")
    with pytest.raises(AssertionError):
        check_program(program, source)


def test_discovery_separates_python_recipe_from_keyword_candidates(tmp_path):
    service = Service(Settings(tmp_path))
    recipe, source, _, _ = load_recipe(FOLDER / "recipe.yaml")
    assert recipe.channel == "python" and recipe.input_kind == "keyword" and recipe.contexts == ["batch"]
    assert recipe.requires_model and recipe.task_id == "P08" and not recipe.dependencies
    assert source == TEMPLATE.read_bytes().decode()
    assert recipe.l2_case == "tests/test_shell_patch_native.py::test_native_shell_patch"
    assert [(item.name, item.kind) for item in recipe.outputs] == [("edited.k", "keyword"), ("mesh-check.json", "json")]
    for query in ("偏置", "阵列", "Detach", "Smooth", "分离", "平滑", "shell_patch"):
        rows = service.find_recipe(query, task_id="P08", channel="python", include_candidates=True)
        assert [r["reference"] for r in rows] == ["shell_patch"]
    assert {row["id"] for row in service.find_recipe(task_id="P08", channel="keyword", include_candidates=True)} == {
        "mesh:"+op for op in CASES}
    assert not service.jobs.root.exists()


@pytest.mark.parametrize("op,bad", [
    ("offset_shells", dict(ids=[True])), ("offset_shells", dict(ids=[101, 101])),
    ("offset_shells", dict(distance=0)), ("offset_shells", dict(distance=1e9)),
    ("offset_shells", dict(distance=float("nan"))), ("offset_shells", dict(distance=True)),
    ("offset_shells", dict(copy=False)), ("offset_shells", dict(copy=1)),
    ("offset_shells", dict(part_id=2)), ("array_elements", dict(translate=[0., 0., 0.])),
    ("array_elements", dict(translate=[1, 2, False])), ("array_elements", dict(translate=[1, 2])),
    ("array_elements", dict(count=True)), ("array_elements", dict(count=1001)),
    ("array_elements", dict(keyword="*ELEMENT_SOLID")), ("array_elements", dict(translate=[1, 2, "3;exit"])),
    ("detach_shells", dict(ids=[0])), ("detach_shells", dict(ids=[100000000])),
    ("detach_shells", dict(ids=[])), ("detach_shells", dict(units=" ")),
    ("detach_shells", dict(units="mm\nexit")), ("detach_shells", dict(selector={})),
    ("detach_shells", dict(op="detach_shells; exit")), ("detach_shells", dict(copy=True)),
    ("smooth_shells", dict(iterations=101)), ("smooth_shells", dict(relaxation=0)),
    ("smooth_shells", dict(fixed_nodes=[1, 1])), ("smooth_shells", dict(fixed_nodes=[False])),
    ("smooth_shells", dict(relaxation=1.01)), ("smooth_shells", dict(count=2)),
])
def test_reject_nonliteral_or_unsupported_arguments_before_dispatch(tmp_path, monkeypatch, op, bad):
    service = Service(Settings(tmp_path))
    monkeypatch.setattr(service, "run_script", lambda *a, **kw: pytest.fail("unexpected dispatch"))
    with pytest.raises(ValueError, match="Recipe parameters"):
        service.run_recipe("shell_patch", dict(inputs(op), **bad), model="sheet.k")
    assert not service.jobs.root.exists()


def test_input_permissions_and_context_are_preserved(tmp_path, monkeypatch):
    work = tmp_path / "work"
    work.mkdir()
    outside = tmp_path / "outside.k"
    outside.write_bytes(model())
    service = Service(Settings(work))
    monkeypatch.setattr(Settings, "native_executable", lambda self: pytest.fail("unexpected native access"))
    for kwargs in (dict(model=None), dict(session_id="not-a-session"), dict(model=str(outside), file_type="d3plot")):
        with pytest.raises(ValueError, match="supported context|model kind"):
            service.run_recipe("shell_patch", inputs("detach_shells"), **kwargs)
    with pytest.raises(ValueError, match="allowed roots"):
        service.run_recipe("shell_patch", inputs("detach_shells"), model=str(outside))
    assert outside.read_bytes() == model()


def runtime(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "input_data").write_bytes(model())
    commands = []
    state = list(grid())

    def get(key, **kw):
        points, faces, owners = state
        if key in ("node_x", "node_y", "node_z"):
            return [v["xyz".index(key[-1])] for v in points.values()]
        if key == "element_connectivity":
            return list(faces[kw["id"]])
        if key == "elemofpart_ids":
            return [eid for eid in owners if owners[eid] == kw["id"]]
        return {"num_nodes": len(points), "num_elements": len(faces), "node_ids": list(points),
                "validpart_ids": sorted(set(owners.values())), "num_validparts": len(set(owners.values())),
                "element_ids": list(faces)}[key]

    dc = SimpleNamespace(get_data=get, Type=SimpleNamespace(SHELL="shell", NODE="node"))
    lp = SimpleNamespace(execute_command=commands.append)
    monkeypatch.setitem(sys.modules, "DataCenter", dc)
    monkeypatch.setitem(sys.modules, "LsPrePost", lp)
    return runpy.run_path(str(TEMPLATE)), commands, state, lp


@pytest.mark.parametrize("op", CASES)
def test_runtime_refusal_writes_no_artifacts(tmp_path, monkeypatch, op):
    module, commands, _, _ = runtime(tmp_path, monkeypatch)
    with pytest.raises(ValueError, match=REFUSED[op][1]):
        module["run"](inputs(op, True))
    assert not commands and list(tmp_path.iterdir()) == [tmp_path / "input_data"]
    assert (tmp_path / "input_data").read_bytes() == model()


@pytest.mark.parametrize("fault,reason", [
    ("triangle", "distinct positive"), ("unknown", "Unknown node"), ("repeated", "Repeated shell"),
    ("fold", "folded"), ("sense", "inconsistently oriented"), ("fan", "Disconnected shell fans"),
    ("foreign", "Only plain QUAD4"), ("blocked", "unused output names"), ("large", "Result exceeds"),
    ("part", "No movable interior"), ("unselected", "Fixed nodes must belong"),
])
def test_reject_unsupported_mesh_and_preserve_local_inputs(tmp_path, monkeypatch, fault, reason):
    module, commands, (points, faces, parts), _ = runtime(tmp_path, monkeypatch)
    values = inputs("smooth_shells")
    if fault == "triangle":
        faces[101] = (1, 2, 6, 6)
    elif fault == "unknown":
        faces[101] = (1, 2, 6, 9000)
    elif fault == "repeated":
        faces[102] = tuple(reversed(faces[101]))
    elif fault == "fold":
        points[6] = points[5]
    elif fault == "sense":
        faces[102] = tuple(reversed(faces[102]))
    elif fault == "fan":
        values["ids"] = [101, 105]
    elif fault == "foreign":
        Path("input_data").write_bytes(model().replace(b"*ELEMENT_SHELL", b"*ELEMENT_SOLID"))
    elif fault == "blocked":
        Path("edited.k").write_bytes(b"unrelated")
    elif fault == "large":
        points[99999999] = (40., 0., 1.)
        values = inputs("array_elements")
    elif fault == "part":
        parts[102] = 73
    elif fault == "unselected":
        values["fixed_nodes"] = [16]
    before = {p: p.read_bytes() for p in tmp_path.iterdir()}
    with pytest.raises(ValueError, match=reason):
        module["run"](values)
    assert not commands and before == {p: p.read_bytes() for p in tmp_path.iterdir()}


@pytest.mark.parametrize("fault", ["point", "owner", "connectivity", "precision", "staged"])
def test_bad_native_state_is_not_certified(tmp_path, monkeypatch, fault):
    module, commands, state, lp = runtime(tmp_path, monkeypatch)

    def apply(command):
        commands.append(command)
        if command == nc.import_keyword("layer.k"):
            state[:] = expected("offset_shells")
            if fault == "point":
                state[0][4] = (0.01, 0., 0.)
            elif fault == "owner":
                state[2][103] = 1
            elif fault == "connectivity":
                state[1][110] = tuple(reversed(state[1][110]))
            elif fault == "precision":
                state[0][17] = state[0][10]
        if command == nc.save_keyword("edited.k"):
            assert fault == "staged"
            Path("edited.k").write_bytes(model() + b"\n")
            Path("input_data").write_bytes(model() + b"\n")

    lp.execute_command = apply
    with pytest.raises(ValueError):
        module["run"](inputs("offset_shells"))
    assert not Path("mesh-check.json").exists()
    assert Path("edited.k").exists() == (fault == "staged")


@pytest.mark.parametrize("op", CASES)
def test_runtime_rejects_silent_noop_before_save(tmp_path, monkeypatch, op):
    module, commands, _, _ = runtime(tmp_path, monkeypatch)
    with pytest.raises(ValueError, match="Unexpected native|differs from expected"):
        module["run"](inputs(op))
    assert commands and nc.save_keyword("edited.k") not in commands
    assert not Path("edited.k").exists() and not Path("mesh-check.json").exists()


@pytest.mark.parametrize("op", CASES)
def test_planned_geometry_and_commands_against_independent_answer(tmp_path, monkeypatch, op):
    # The simulated API only exposes the independently specified final state.
    # Read the planned import separately so an incorrect layer cannot hide in the simulation.
    module, commands, state, lp = runtime(tmp_path, monkeypatch)
    values = inputs(op)
    spec = load_recipe(FOLDER / "recipe.yaml")[0]
    assert validate_parameters(spec.parameters, values) == values

    def apply(command):
        commands.append(command)
        if command in (nc.import_keyword("layer.k"), "detach accept", "translate_model accept"):
            state[:] = expected(op)
        if command == nc.save_keyword("edited.k"):
            # File identity only. Actual keyword contents are checked by the native L2 tests.
            Path("edited.k").write_bytes(model() + b"\n")

    lp.execute_command = apply
    module["run"](values)
    raw = Path("mesh-check.json").read_bytes()
    assert b"input_data" not in raw and str(tmp_path).encode() not in raw
    result = json.loads(raw)
    compare(result["before"], grid())
    compare(result["after"], expected(op))
    assert result["moved"] == ([6] if op == "smooth_shells" else [])
    assert commands.pop() == nc.save_keyword("edited.k")
    clear = nc.selection("clear")
    if op == "detach_shells":
        assert commands == ["detach select shell element", clear, nc.selection_target("shell"),
                            nc.selection_add("shell", 105), "detach apply 17", "detach accept", clear]
    elif op == "smooth_shells":
        assert commands == [clear, nc.selection_target("node"), nc.selection_add("node", 6),
                            "translate_model -0.5 0.5 -0.375", "translate_model accept", clear]
    else:
        assert commands == [nc.import_keyword("layer.k")]
        rows = Path("layer.k").read_text(encoding="ascii").splitlines()
        points, faces, parts = expected(op)
        new_points = {n: points[n] for n in points if n >= 17}
        new_faces = {e: (parts[e], *faces[e]) for e in faces if e >= 110}
        cut = rows.index("*ELEMENT_SHELL")
        assert rows[:2] == ["*KEYWORD", "*NODE"] and rows[-1] == "*END"
        assert [tuple(map(float, s.split(","))) for s in rows[2:cut]] == [(n, *p) for n, p in new_points.items()]
        assert [tuple(map(int, s.split(","))) for s in rows[cut+1:-1]] == [(e, *c) for e, c in new_faces.items()]
