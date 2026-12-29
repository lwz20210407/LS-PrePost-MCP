"""P08.4 one interior shell on a nine-shell grid. All live checks are opt-in."""

import asyncio
import hashlib
import json
import os
import re
import subprocess
from collections import Counter
from pathlib import Path

import pytest

from examples.workflows.engineering_request import call, connect
from ls_prepost_mcp.automation.recipes import load_recipe, render_cfile, validate_parameters
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.native.versions import profile as version_profile
from ls_prepost_mcp.service import Service

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "examples/native/detach_shell"
EVIDENCE = ROOT / "docs/decisions/evidence/p08-detach-gui/evidence.json"
PARAMS = {"shell_id": 105, "first_node": 17}


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def lf(path):
    return path.read_bytes().replace(b"\r\n", b"\n")


def evidence():
    raw = lf(EVIDENCE)
    assert sha(raw) == "82f0cc88df3f0c775642b0b2ab087303afcc4c43f178d15361259686abccc5bf"
    return json.loads(raw)


def stage(work):
    work.mkdir()
    for name, checksum in evidence()["artifacts"].items():
        raw = lf(SAMPLE / name)
        assert sha(raw) == checksum
        with (work / name).open("xb") as stream:
            stream.write(raw)


def free_edges(shells):
    seen = Counter(tuple(sorted(pair)) for face in shells.values() for pair in zip(face, face[1:] + face[:1]))
    assert set(seen.values()) == {1, 2}
    return sum(count == 1 for count in seen.values())


def check_grid(before, after):
    assert before["parts"] == after["parts"] == [1]
    assert before["counts"] == [1, 16, 9, 9] and after["counts"] == [1, 20, 9, 9]
    nodes = {str(1 + x + 4*y): [10*x, 10*y, 0] for y in range(4) for x in range(4)}
    shells = {
        str(101 + x + 3*y): [n, n+1, n+5, n+4]
        for y in range(3) for x in range(3) for n in [1 + x + 4*y]
    }
    assert before["nodes"] == nodes and before["shells"] == shells
    new = {"17": nodes["6"], "18": nodes["7"], "19": nodes["10"], "20": nodes["11"]}
    assert after["nodes"] == {**nodes, **new}
    assert after["shells"] == {**shells, "105": [17, 18, 20, 19]}
    assert (free_edges(shells), free_edges(after["shells"])) == (12, 20)


def check_exit(run):
    assert run["exit"] == 0 and run["timed_out"] is False and run["diagnostics"] == 0
    assert run["graphics"] is False and run["launch_mode"] == "c" and run["process_isolation"] == "windows_job"
    assert run["file_version"] == "4.13.0.1" and run["inputs_unchanged"]


def recorded_commands():
    spec, template, _, _ = load_recipe(SAMPLE / "recipe.yaml")
    assert spec.id == "detach_one_shell" and spec.task_id == "P08"
    assert spec.channel == "cfile" and spec.contexts == ["batch"] and spec.input_kind == "keyword"
    assert spec.requires_model and not spec.versions_verified and not spec.l2_case and not spec.dependencies
    assert {v["status"] for v in spec.execution_modes.values()} == {"unverified"}
    source = render_cfile(template.replace("\r\n", "\n"), validate_parameters(spec.parameters, PARAMS))
    steps = source.splitlines()
    assert steps == [
        "detach select shell element", "genselect clear", "genselect target shell", "genselect shell add shell 105",
        "detach apply 17", "detach accept", 'save keyword "detached.k"',
    ]
    # Opening the tool emits a selection target. Apply emits a clear.
    expected = [steps[0], "genselect target shell", *steps[1:5], "genselect clear", steps[5]]
    assert sha(("\n".join(expected) + "\n").encode()) == evidence()["gui"]["commands"]
    return source, [*expected, steps[-1]]


def test_private_gui_and_two_real_mcp_replays_match_all_nodes_and_shells():
    proof = evidence()
    assert proof["task"] == "P08.4" and proof["scope"] == "one_interior_shell"
    assert not any(proof[k] for k in ("accepted", "solver", "native_version_claim"))
    assert proof["status"] == "partial" and proof["file_version"] == "4.13.0.1"
    assert {p.name for p in SAMPLE.iterdir()} == set(proof["artifacts"]) == {"initial.k", "recipe.yaml", "template.cfile"}
    for path, token in proof["artifacts"].items():
        assert sha(lf(SAMPLE / path)) == token
    gui = proof["gui"]
    assert gui["menu"] == 30307 and gui["button_ids"] == [10089, 10090, 10092]
    assert gui["protocol"] == "private_desktop" and gui["exit_control"] == "decline_second_save"
    assert gui["exit"] == 0 and gui["guards_equal"] and gui["topology"] and gui["host_match"]
    assert gui["input"] == proof["artifacts"]["initial.k"]
    phases = ["detach", "selected", "pending", "accepted", "closed"]
    rows = [gui["dialogs"][name] for name in phases]
    assert [r["visible"] for r in rows] == [True, True, True, True, False]
    assert [r["selected"] for r in rows] == [0, 1, 0, 0, None]
    assert [r["accept"] for r in rows] == [False, False, True, False, None]
    check_grid(proof["before"], proof["after"])
    assert proof["host"]["native"] is False and proof["host"]["proof"] == gui["delta"]
    assert gui["delta"] == {
        "free_before": 12, "free_after": 20, "unchanged_nodes": 16, "unchanged_shells": 8,
        "new_ids": {"6": 17, "7": 18, "10": 19, "11": 20},
    }
    program, _ = recorded_commands()
    assert set(proof["batch"]) == {"full", "compact"}
    assert len({r["job_sha256"] for r in proof["batch"].values()}) == 2
    for run in proof["batch"].values():
        check_exit(run)
        assert run["source"] == "user_definition_unverified"
        assert run["program"] == sha(program.encode()) and run["recipe"] == proof["artifacts"]["recipe.yaml"]
        assert run["gui_body"] == gui["gui_body"]
    assert set(proof["failures"]) == {
        "launcher_parent_pid", "absolute_export_path", "second_save_timeout",
        "message_timeout", "second_save_dialog", "duplicated_selection_echo",
    }
    for failure in proof["failures"].values():
        assert not failure["accepted"] and failure["guards_equal"]


def test_measured_production_and_transport_sources_are_available_in_git():
    def git(*args):
        return subprocess.check_output(["git", "--no-optional-locks", *args], cwd=ROOT, timeout=30)

    src = evidence()["source"]
    assert src["head"] == "95f7e356d56f1896468b786e1fdaf83bcbaf603b"
    assert src["source_files"] == 1444
    assert src["snapshot"] == "b61f3dfbb2c0321bacc78f42577568bffd13661bd5d1119ccbca2e2c19f3bb2d"
    if git("rev-parse", "--is-shallow-repository").strip() == b"true":
        pytest.skip("The original full Git history is required")
    assert git("rev-parse", src["head"] + "^{tree}").strip().decode() == src["tree"]
    assert len(src["bindings"]) == 12
    for name, checksum in src["bindings"].items():
        assert sha(git("show", src["head"] + ":" + name).replace(b"\r\n", b"\n")) == checksum


@pytest.mark.parametrize("changes", [
    {"exit": 1}, {"timed_out": True}, {"diagnostics": 1}, {"graphics": True},
    {"inputs_unchanged": False}, {"file_version": "4.14.0.1"}, {"launch_mode": "runc"},
])
def test_an_output_alone_does_not_certify_a_replay(changes):
    with pytest.raises(AssertionError):
        check_exit(dict(evidence()["batch"]["full"], **changes))


@pytest.mark.parametrize("invalid", [
    {}, dict(PARAMS, shell_id=True), dict(PARAMS, shell_id=[105]), dict(PARAMS, shell_id="105\nexit"),
    dict(PARAMS, first_node=0), dict(PARAMS, first_node=100_000_000), dict(PARAMS, other=7),
])
def test_external_recipe_rejects_invalid_parameters_before_launch(tmp_path, monkeypatch, invalid):
    work = tmp_path / "work"
    stage(work)
    service = Service(Settings(work))
    monkeypatch.setattr(service, "run_script", lambda *args, **kwargs: pytest.fail("unvalidated native execution"))
    with pytest.raises(ValueError):
        service.run_recipe(str(work / "recipe.yaml"), parameters=invalid, model=str(work / "initial.k"))
    assert not list((work / "jobs").glob("*"))
    assert sha((work / "initial.k").read_bytes()) == evidence()["gui"]["input"]


@pytest.mark.native
@pytest.mark.parametrize("tool_profile", ["full", "compact"])
def test_opt_in_external_detach_on_413(tmp_path, pytestconfig, tool_profile, monkeypatch):
    """Only the recorded cfile is replayed. No UI input, GUI session or solver."""
    if not pytestconfig.getoption("--run-native"):
        pytest.skip("Supply --run-native to opt in to an isolated batch run")
    exe = pytestconfig.getoption("--native-executable")
    conf = os.environ.get("LSPP_CONFIG_SOURCE")
    if not exe or not conf or os.name != "nt":
        if pytestconfig.getoption("--native-strict"):
            pytest.fail("This replay requires Windows, --native-executable and a private LSPP_CONFIG_SOURCE")
        pytest.skip("Configure the Windows native executable and a private lsppconf copy")
    executable = Path(exe).resolve(strict=True)
    if version_profile(executable)["file_version"] != "4.13.0.1":
        pytest.skip("Only file version 4.13.0.1 is covered by this fixture")
    import psutil

    def idle():
        assert not any((p.info.get("name") or "").lower().startswith(
            ("lsprepost", "ls-prepost", "lspost", "lspp", "ls-dyna", "lsdyna")
        ) for p in psutil.process_iter(["name"])), "Wait for other LS-PrePost or solver jobs to finish"

    idle()
    config = Path(conf).resolve(strict=True)
    original = config.read_bytes()
    work = tmp_path / "work"
    stage(work)
    private = tmp_path / "lsppconf"
    temp = tmp_path / "tmp"
    temp.mkdir()
    candidate = re.sub(
        rb"(?m)^[ \t]*tempfile_path[ \t]*=[^\r\n]*",
        lambda _: b"tempfile_path = " + temp.as_posix().encode(), original,
    )
    with private.open("xb") as stream:
        stream.write(candidate)
    for key in ("LSTC_FILE", "LSPP_ALLOW_GUI", "LSPP_EXECUTABLES"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("LSPP_CONFIG_SOURCE", str(private))
    for key in ("APPDATA", "LOCALAPPDATA", "USERPROFILE"):
        directory = tmp_path / key
        directory.mkdir()
        monkeypatch.setenv(key, str(directory))
    monkeypatch.setenv("HOME", str(tmp_path / "USERPROFILE"))
    for key in ("TEMP", "TMP"):
        monkeypatch.setenv(key, str(temp))

    async def trial():
        async with connect(work, tool_profile, executable) as session:
            return await call(session, tool_profile, "run_recipe", recipe=str(work / "recipe.yaml"),
                              model=str(work / "initial.k"), file_type="keyword", parameters=PARAMS)

    try:
        result = asyncio.run(trial())
    finally:
        assert config.read_bytes() == original and private.read_bytes() == candidate
        for name, checksum in evidence()["artifacts"].items():
            assert sha((work / name).read_bytes()) == checksum
        idle()
    check_native_result(work, result, private, candidate)


def check_native_result(work, result, private, candidate):
    from ls_prepost_mcp.domain.model import KeywordDeck, geometry

    assert result["status"] == "succeeded" and result["operation"] == "run_recipe"
    assert re.fullmatch("[0-9a-f]{32}", result["job_id"])
    job = work / "jobs" / result["job_id"]
    assert json.loads((job / "recipe-result.json").read_bytes()) == result
    recipe = result["data"]["recipe"]
    assert recipe["id"] == "detach_one_shell" and recipe["parameters"] == PARAMS
    assert recipe["origin"] == "user_definition_unverified" and not recipe["versions_verified"]
    assert recipe["source"]["sha256"] == sha((work / "recipe.yaml").read_bytes())
    assert recipe["template_sha256"] == sha((work / "template.cfile").read_bytes())
    engine = json.loads((job / "engine-result.json").read_bytes())["data"]
    assert Path(engine["cwd"]) == job
    cfg = engine["configuration"]
    assert Path(cfg["source"]) == private and not cfg["source_modified"] and cfg["source_sha256"] == sha(candidate)
    assert Path(cfg["directory"]) == job / "native-config"
    check_exit(dict(engine, exit=engine["returncode"], diagnostics=len(engine["diagnostics"]),
                    file_version=engine["capabilities"]["file_version"], inputs_unchanged=True))
    source, expected = recorded_commands()
    assert (job / "program.cfile").read_text(encoding="utf8") == source
    assert source in (job / "commands.cfile").read_text(encoding="utf8")
    for name in ("lspost.cfile", "native-echo.log"):
        rows = (job / name).read_text(encoding="utf8").splitlines()
        assert [r.strip() for r in rows if r.startswith(("detach ", "genselect ", "save keyword "))] == expected
    target = job / "detached.k"
    item, = result["artifacts"]
    assert Path(item["path"]) == target and target.resolve(strict=True) == target
    assert item["kind"] == "keyword" and item["verification"] == "verified"
    raw = target.read_bytes()
    assert sha(raw) == item["sha256"] and len(raw) == item["size_bytes"]
    assert sha(raw[raw.index(b"*KEYWORD"):]) == evidence()["gui"]["gui_body"]
    model = KeywordDeck.load(target)
    n, xyz = geometry.nodes(model)
    e, parts, conn = geometry.elements(model, "*ELEMENT_SHELL", 4)
    assert not model.warnings and set(parts) == {1}
    checked = dict(parts=[1], counts=[1, len(n), len(e), len(e)],
                   nodes=dict(zip(map(str, n), xyz.tolist(), strict=True)),
                   shells=dict(zip(map(str, e), conn.tolist(), strict=True)))
    check_grid(evidence()["before"], checked)
