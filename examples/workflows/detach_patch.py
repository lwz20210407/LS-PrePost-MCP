"""Plan a shell seam offline. Run an external recipe only on explicit --execute."""

import argparse
import asyncio
import hashlib
import json
import os
import re
import sys
from pathlib import Path, PureWindowsPath

import psutil
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from examples.workflows.detach_checks import inspect_deck, plan, verify_export
from examples.workflows.engineering_request import ROOT, call, require
from ls_prepost_mcp.automation.recipes import load_recipe, render_cfile, validate_parameters
from ls_prepost_mcp.domain.model.includes import is_network
from ls_prepost_mcp.native.versions import require_capability

RECIPE = Path(__file__).resolve().parents[1] / "native/detach_patch"
SOURCES = {
    "recipe.yaml": "5c1dd8ccda5edcefc6e25ed0c0db6868dfb7bfe7be5ed41d263ecfd32b6c794e",
    "template.cfile": "7cb6b4e8e378b81737ebe430baaf0f6e3991993b6047e3b0ed494fda813c17e3",
}
MARKER_SCRIPT = "89742d24ae34656206963ce405eb7849bce3b8e2e32424af61be44d31c50a69b"


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def local(value, *, new=False):
    require(not is_network(str(value)) and not PureWindowsPath(value).is_reserved(), "Use local paths")
    path = Path(value).absolute()
    require(path.resolve(strict=not new) == path, "Use a direct path without links or traversal")
    if new:
        require(path.parent.is_dir() and not os.path.lexists(path), "Use a new output directory")
    else:
        require(path.is_file(), "Expected a file")
    return path


def write(path, raw):
    with path.open("xb") as stream:
        stream.write(raw)


def read(path):
    return json.loads(path.read_bytes())


def definition(parameters):
    files = {name: (RECIPE / name).read_bytes().replace(b"\r\n", b"\n") for name in SOURCES}
    require({name: digest(raw) for name, raw in files.items()} == SOURCES, "External recipe changed")
    spec, template, _, _ = load_recipe(RECIPE / "recipe.yaml")
    values = validate_parameters(spec.parameters, parameters)
    program = render_cfile(template.replace("\r\n", "\n"), values)
    steps = ["detach select shell element", "genselect clear", "genselect target shell",
             f"genselect shell add shell {values['shell_id']}", f"detach apply {values['first_node']}",
             "detach accept", 'save keyword "detached.k"']
    require(program == "\n".join(steps) + "\n", "Unexpected Detach program")
    return files, program


def check_scripts(job, program, counts, echo):
    require((job / "program.cfile").read_bytes() == program.encode(), "Rendered program mismatch")
    commands = 'new\nopen keyword "input_data"\n' + program + '\nrunscript "complete.scl"\nexit\n'
    require((job / "commands.cfile").read_bytes() == commands.encode(), "Launch script mismatch")
    marker = (job / "complete.txt").as_posix().encode()
    script = (job / "complete.scl").read_bytes()
    require(script.count(marker) == 1 and digest(script.replace(marker, b"<MARKER>")) == MARKER_SCRIPT,
            "Completion script or path changed")
    count_line = "{nodes} {elements} {states}\n".format(**counts)
    require((job / "complete.txt").read_text("ascii") == count_line, "DataCenter count mismatch")
    steps = program.splitlines()
    expected = [steps[0], "genselect target shell", *steps[1:5], "genselect clear", *steps[5:],
                'runscript "complete.scl"']
    recorded = (job / "lspost.cfile").read_text("ascii").splitlines()
    require(len(recorded) >= 2 and all(line.startswith("$# ") for line in recorded[:2])
            and recorded[2:] == ["new", 'open keyword "input_data"', *expected, "exit"],
            "Native command recording mismatch")
    raw = (job / "native-echo.log").read_bytes()
    require(not echo["errors"] and not echo["decoding_lossy"] and not echo["inline_omitted"]
            and Path(echo["full_text_path"]) == job / "native-echo.log" and raw == echo["text"].encode(),
            "Missing or inconsistent native echo")
    lines = raw.decode().splitlines()
    tail = ["Finished reading model", *expected, "(Re)Load script : complete.scl",
            r"Script file .\complete.scl parsed. no error found", "", "exit",
            f"Save Config. parameters to file {job / 'native-config' / 'lsppconf'}"]
    require(lines[:3] == [f'openc command "{job / "commands.cfile"}" nodialog', "new", 'open keyword "input_data"']
            and lines[lines.index("Finished reading model"):] == tail, "Native echo mismatch")


def check_prepared(job, engine, program, actual_input):
    record = read(job / "job.json")
    params = record["parameters"]
    previous = params["prepared_job_id"]
    require(re.fullmatch("[a-f0-9]{32}", previous) and previous != job.name, "Unexpected preparation ID")
    prepared = job.parent / previous
    require(prepared.resolve(strict=True) == prepared, "Unexpected preparation directory")
    pending = read(prepared / "job.json")
    require(pending["job_id"] == previous and pending["action"] == "prepare_native_program"
            and pending["status"] == "prepared", "Missing preparation record")
    code = digest(program.encode())
    require(record["job_id"] == job.name and record["action"] == "execute_native_program"
            and record["native_channel"] == "cfile" and record["status"] == "succeeded"
            and record["engine_result"] == engine
            and params == dict(prepared_job_id=previous, sha256=code, language="cfile"), "Job record mismatch")
    model, = record["inputs"]
    require(Path(model["path"]) == actual_input and model["sha256"] == digest(actual_input.read_bytes()),
            "Prepared model mismatch")
    contract = dict(language="cfile", program="program.cfile", source_sha256=code, sha256=code,
                    dependencies=[], script_references={"program.cfile": []},
                    outputs=[dict(name="detached.k", kind="keyword")], expected_counts={})
    require((prepared / "program.cfile").read_bytes() == program.encode()
            and read(prepared / "contract.json") == read(job / "contract.json") == contract,
            "Program or output declaration changed after preparation")


def check_result(work, result, exe, config, before, expected, program):
    job_id = result["job_id"]
    require(result["operation"] == "run_recipe" and result["status"] == "succeeded"
            and not result["error"] and not result["warnings"] and re.fullmatch("[a-f0-9]{32}", job_id),
            "Native Detach failed")
    job = work / "jobs" / job_id
    require(job.resolve(strict=True) == job and read(job / "recipe-result.json") == result,
            "Job or result mismatch")
    data = result["data"]
    recipe = data["recipe"]
    require(recipe["id"] == "detach_patch_shell" and recipe["parameters"] == expected["parameters"]
            and recipe["origin"] == "user_definition_unverified" and not recipe["versions_verified"]
            and Path(recipe["source"]["path"]) == work / "recipe.yaml"
            and recipe["source"]["sha256"] == SOURCES["recipe.yaml"]
            and recipe["template_sha256"] == SOURCES["template.cfile"], "Recipe binding mismatch")
    require(data["context"] == "batch" and data["language"] == "cfile" and not data["diagnostics"]
            and data["declared_contract_verified"] and data["dependency_count"] == 0
            and data["requested_source"] == data["rendered_source"] == program
            and data["bundle_sha256"] == digest(program.encode()), "Recipe contract mismatch")
    engine = read(job / "engine-result.json")
    check_prepared(job, engine, program, work / "initial.k")
    d = engine["data"]
    require(engine["job_id"] == job_id and engine["operation"] == "execute_native_program"
            and not engine["error"] and not engine["warnings"] and engine["status"] == "unverified"
            and d["returncode"] == 0 and d["timed_out"] is False and not d["diagnostics"]
            and d["graphics"] is False and d["launch_mode"] == "c" and d["process_isolation"] == "windows_job"
            and d["capabilities"]["file_version"] == "4.13.0.1" and Path(d["cwd"]) == job
            and d["argv"] == [str(exe), f'c={job / "commands.cfile"}', "-nographics"], "Native exit or route mismatch")
    cfg = d["configuration"]
    require(Path(cfg["source"]) == config and cfg["source_modified"] is False
            and cfg["source_sha256"] == digest(config.read_bytes()) and Path(cfg["directory"]) == job / "native-config"
            and Path(cfg["execution_directory"]) == job, "Configuration mismatch")
    require((job / "input_data").read_bytes() == (work / "initial.k").read_bytes(), "Staged model mismatch")
    counts = dict(nodes=expected["nodes_after"], elements=expected["shells"], states=1)
    require(data["counts"] == counts, "Unexpected native node, shell or state count")
    check_scripts(job, program, counts, data["native_echo"])
    target = job / "detached.k"
    item, = result["artifacts"]
    require(target.resolve(strict=True) == target and Path(item["path"]) == target
            and item["kind"] == "keyword" and item["verification"] == "verified", "Unverified export")
    raw = target.read_bytes()
    require(digest(raw) == item["sha256"] and len(raw) == item["size_bytes"], "Export digest mismatch")
    verify_export(before, inspect_deck(target), expected)
    require(target.read_bytes() == raw, "Output changed during verification")
    return raw


def idle():
    names = ("lsprepost", "ls-prepost", "lspost", "lspp", "ls-dyna", "lsdyna")
    require(not any((p.info.get("name") or "").lower().startswith(names)
                    for p in psutil.process_iter(["name"])), "Another LS-PrePost or solver process is active")


async def replay(work, profile, exe, config, parameters):
    env = {key: value for key, value in os.environ.items() if not key.upper().startswith(
        ("LSPP_", "LS_PREPOST_", "LSPREPOST_", "LSTC_", "LSDYNA_", "LS_DYNA_"))}
    for key in ("APPDATA", "LOCALAPPDATA", "USERPROFILE"):
        folder = work.parent / key
        folder.mkdir()
        env[key] = str(folder)
    env.update(HOME=env["USERPROFILE"], TEMP=str(work.parent / "tmp"), TMP=str(work.parent / "tmp"),
               LSPP_EXECUTABLE=str(exe), LSPP_CONFIG_SOURCE=str(config), LSPP_TOOL_PROFILE=profile,
               LSPP_WORKSPACE=str(work), PYTHONPATH=os.pathsep.join((str(ROOT / "src"), str(ROOT))))
    host = StdioServerParameters(command=sys.executable, args=["-B", "-m", "ls_prepost_mcp.server"],
                                 cwd=str(work.parent), env=env)
    async with stdio_client(host) as streams, ClientSession(*streams) as session:
        await session.initialize()
        idle()
        return await call(session, profile, "run_recipe", recipe=str(work / "recipe.yaml"),
                          model=str(work / "initial.k"), file_type="keyword", parameters=parameters)


def run(model, shell_id, *, first_node=None, execute=False, destination=None, executable=None,
        config=None, profile="full"):
    require(type(execute) is bool and profile in ("full", "compact"), "Expected an explicit execution mode")
    model = local(model)
    original = model.read_bytes()
    before = inspect_deck(model)
    expected = plan(before, shell_id, first_node)
    files, program = definition(expected["parameters"])
    review = dict(expected, input_sha256=digest(original), program=program, recipe_sha256=SOURCES["recipe.yaml"])
    require(model.read_bytes() == original, "Input changed during planning")
    if not execute:
        return dict(review, status="plan_only", native_started=False)
    require(os.name == "nt" and executable and config and destination,
            "Specify a 4.13 executable, private lsppconf copy and new output directory on Windows")
    exe, source, folder = local(executable), local(config), local(destination, new=True)
    require(require_capability(exe, "batch")["file_version"] == "4.13.0.1", "Use file version 4.13.0.1")
    require(re.fullmatch(r"[A-Za-z]:/[A-Za-z0-9 _./-]+", folder.as_posix()), "Use a simple local output path")
    private = folder / "lsppconf"
    initial = source.read_bytes()
    temp = folder / "tmp"
    patched, count = re.subn(rb"(?m)^[ \t]*tempfile_path[ \t]*=[^\r\n]*",
                             b"tempfile_path = " + temp.as_posix().encode("ascii"), initial)
    require(count == 1 and initial != patched, "Expected one adjustable temporary path in lsppconf")
    idle()
    folder.mkdir()
    temp.mkdir()
    write(private, patched)
    work = folder / "work"
    work.mkdir()
    staged = {**files, "initial.k": original}
    for name, raw in staged.items():
        write(work / name, raw)
    write(folder / "plan.json", json.dumps(review, indent=2).encode())
    try:
        result = asyncio.run(replay(work, profile, exe, private, expected["parameters"]))
        write(folder / "response.json", json.dumps(result, indent=2).encode())
        exported = check_result(work, result, exe, private, before, expected, program)
    finally:
        idle()
        require(source.read_bytes() == initial and private.read_bytes() == patched
                and model.read_bytes() == original and all((work / name).read_bytes() == data
                                                           for name, data in staged.items()),
                "A source, configuration or staged file changed")
    target = folder / "detached.k"
    write(target, exported)
    require(target.read_bytes() == exported, "Published copy mismatch")
    receipt = dict(review, status="verified_export", native_started=True, profile=profile,
                   job_id=result["job_id"], output=str(target), output_sha256=digest(exported))
    write(folder / "verified.json", json.dumps(receipt, indent=2).encode())
    return receipt


def main():
    cmd = argparse.ArgumentParser(description=__doc__)
    cmd.add_argument("model", type=Path)
    cmd.add_argument("--shell-id", type=int, required=True)
    cmd.add_argument("--first-node", type=int)
    cmd.add_argument("--execute", action="store_true")
    cmd.add_argument("--profile", choices=("full", "compact"), default="full")
    cmd.add_argument("--destination", type=Path)
    cmd.add_argument("--executable", type=Path)
    cmd.add_argument("--config", type=Path)
    print(json.dumps(run(**vars(cmd.parse_args())), indent=2))


if __name__ == "__main__":
    main()
