"""Direct CP936 command-file reopen of a private named keyword copy, with pinned native reference data."""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import re
import stat
import uuid
from pathlib import Path

from ls_prepost_mcp.core.contracts import CheckResult, JobResult
from ls_prepost_mcp.engine.batch import BatchEngine
from ls_prepost_mcp.engine.jobs import BatchJob
from ls_prepost_mcp.native import commands as nc
from ls_prepost_mcp.native.bundle import stage_bridge
from ls_prepost_mcp.native.versions import profile
from ls_prepost_mcp.native_transform import GEOMETRY_KEYS, verify_transform_log

if __package__:
    from . import save_named_tree as tree
else:
    import save_named_tree as tree


def _read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _require(valid, reason):
    if not valid:
        raise ValueError(reason)


def _inventory(value, transformed):
    counts = value["counts"]
    parts = value["part_ids"]
    _require(set(counts) == {"nodes", "elements", "states"} and all(
        type(n) is int and n >= 0 for n in counts.values()) and counts["nodes"] > 0, "Invalid entity counts")
    _require(isinstance(parts, list) and all(type(n) is int and n > 0 for n in parts)
             and len(parts) == len(set(parts)), "Invalid Part IDs")
    result = {"counts": counts, "part_ids": parts}
    if transformed:
        digests = value["mesh_digest"]
        _require(set(digests) == set(GEOMETRY_KEYS) and all(
            isinstance(v, str) and re.fullmatch("[a-f0-9]{64}", v) for v in digests.values()),
            "Incomplete transformed mesh fingerprints")
        result["mesh_digest"] = digests
    return result


def _payload(name):
    tree.check_name(name)
    _require(not name.isascii(), "Use the ordinary save workflow for ASCII filenames")
    command = nc.open_model(name)
    raw = command.encode("cp936")
    _require(raw.decode("cp936") == command, "Lossy Windows filename encoding")
    return raw


def _scripts(directory, main, transformed):
    """Only the child LS-PrePost process enters the private tree. The host never changes cwd."""
    _require(str(directory).isascii(), "Use an ASCII workspace outside the input tree")
    bridge = stage_bridge(directory)
    request = directory / "request.json"
    tree.write(request, {"job_id": directory.name, "action": "inspect_model",
                         "parameters": {"verify_transformed_mesh": True} if transformed else {},
                         "job_directory": str(directory)})

    def note(which):
        return ("import json, os\nwith open(" + ascii(str(directory / which)) + ", 'x') as f:\n"
                "    json.dump({'cwd': os.getcwd(), 'path': os.path.abspath(" + ascii(main.name) + ")}, f)\n")

    enter = directory / "enter.py"
    enter.write_text("import os\nos.chdir(" + ascii(str(main.parent)) + ")\n" + note("before.json"), encoding="ascii")
    boot = directory / "bootstrap.py"
    boot.write_text(note("after.json") + "import runpy\nos.chdir(" + ascii(str(directory)) + ")\n"
                    "bridge = runpy.run_path(" + ascii(str(bridge)) + ")\n"
                    "bridge['run'](" + ascii(str(request)) + ", " + ascii(str(directory / "response.json")) + ")\n",
                    encoding="ascii")
    commands = [b"new", nc.run_script(enter.name).encode("ascii"), _payload(main.name),
                nc.run_script(boot).encode("ascii"), b"exit"]
    cfile = directory / "commands.cfile"
    cfile.write_bytes(b"\n".join(commands) + b"\n")
    return cfile



_BANNERS = {
    "4.10.0.1": b"V4.10.11-27Mar2024",
    "4.11.0.1": b"2024/R2(4.11.3)-19Apr2024",
    "4.12.0.1": b"2025 R1 (v4.12.0) - 13Sep2024",
    "4.13.0.1": b"2026 R1 (v4.13.4) - 17Dec2025",
}


def _read_events(directory, history, payload, file_version):
    """Bind each observed native log layout to the tested executable resource and replay banner."""
    _require(file_version in _BANNERS, "Unrecognized native file version")
    banner = b"$# LS-PrePost command file created by LS-PrePost(R) " + _BANNERS[file_version] + b" -64bit-Window"
    replay = (directory / "lspost.cfile").read_bytes().splitlines()
    _require(replay and replay[0] == banner, "Native replay header and file version disagree")
    lines = history.splitlines()
    boot = nc.run_script(directory / "bootstrap.py").encode("ascii")
    start = lines.index(payload)
    _require(start >= 2 and lines[start - 2:start] == [b"new", b'runpython "enter.py"']
             and lines.count(boot) == lines.count(b"Finished reading model") == 1
             and b"cannot open" not in history.lower(), "Missing native read boundary")
    events = lines[start + 1:lines.index(boot)]
    _require(events and events[-1] == b"Finished reading model", "Incomplete native model read")
    if file_version == "4.13.0.1":
        quoted = payload.removeprefix(b"open keyword ")
        begin = history.find(b"start of reading file " + quoted)
        end = history.find(b"end of read file " + quoted)
        _require(history.index(payload) < begin < end < history.find(b"Finished reading model"),
                 "The native log did not confirm the named file")
    else:
        _require(len(events) == 3 and re.fullmatch(rb" Time to read keyword file =  \d+\.\d{3} seconds", events[0])
                 and re.fullmatch(rb" Time to process element data =  \d+\.\d{3} seconds", events[1]),
                 "Missing legacy read or element processing evidence")


def _verify_command(directory, main, transformed, file_version):
    """A successful process or an echoed filename alone does not attest a model read."""
    payload = _payload(main.name)
    for label in ["before.json", "after.json"]:
        _require(_read(directory / label) == {"cwd": str(main.parent), "path": str(main)},
                 "Native directory or resolved model path mismatch")
    for file in ["commands.cfile", "lspost.cfile", "lspost.msg"]:
        lines = (directory / file).read_bytes().splitlines()
        _require([line for line in lines if line.startswith((b"open ", b"openc keyword "))] == [payload],
                 "Recorded native command differs from the exact CP936 filename")
    history = (directory / "lspost.msg").read_bytes()
    _read_events(directory, history, payload, file_version)
    if transformed:
        _require(not verify_transform_log(history.decode("cp936")), "Unresolved model reference")


def _verify_files(directory, source, main, plan):
    # A headless keyword open can create one auxiliary database. Never move a pre-existing asset.
    db = main.parent / "lspost.db"
    if os.path.lexists(db):
        attrs = db.lstat()
        _require(stat.S_ISREG(attrs.st_mode) and not getattr(attrs, "st_file_attributes", 0) & 0x400,
                 "Unexpected native auxiliary entry")
        auxiliary = directory / "native-open-side-effects"
        auxiliary.mkdir()
        db.rename(auxiliary / db.name)
    tree.check_copy(main, plan["graph"])
    _require(tree.inspect(source, main.name) == (plan["graph"], plan["source_tree_sha256"]),
             "Original tree changed during readback")


def _verify_response(directory, main, expected, transformed, file_version):
    response = _read(directory / "response.json")
    _require(response["job_id"] == directory.name and response.get("ok") is True and not response.get("error"),
             "No successful matching bridge response")
    actual = _inventory(response["data"], transformed)
    _require(actual == expected, "Native inventory or transformation fingerprints differ")
    _verify_command(directory, main, transformed, file_version)
    return actual


def _finish(engine):
    _require(engine.status == "succeeded" and engine.stage == "execution" and engine.error is None
             and engine.check_status == "passed", "Native execution was not verified: " + str(engine.error or engine.status))


def run(source, name, output, reference, *, native_executable=None):
    _payload(name)
    source, main, plan = tree.stage(source, name, output)
    root = main.parents[1]
    _require(plan["source_tree_sha256"] == reference["tree_sha256"], "Wrong source tree for this reference")
    transformed = plan["graph"]["transformed"]
    expected = _inventory(reference, transformed)
    tree.write(root / "preview.json", {**plan, "reference": reference, "encoding": "cp936"})
    if native_executable is None:
        return plan
    _require(os.name == "nt" and ctypes.windll.kernel32.GetACP() == 936, "Windows ACP 936 required")
    exe = tree.Settings(root, native_executable).native_executable()
    version = profile(exe)
    _require(version["file_version"] in _BANNERS, "Unsupported installation")
    directory = root / "work" / "jobs" / uuid.uuid4().hex
    directory.mkdir(parents=True)
    cfile = _scripts(directory, main, transformed)
    tree.check_copy(main, plan["graph"])
    _require(not os.path.lexists(main.parent / "lspost.db"), "Existing lspost.db")

    def verify(process):
        _require(process["returncode"] == 0 and process["timed_out"] is False and process["graphics"] is False
                 and process.get("process_isolation") == "windows_job" and "-nographics" in process["argv"]
                 and not process.get("diagnostics") and process["configuration"]["source_modified"] is False,
                 "Unverified headless process")
        _require(process["capabilities"]["file_version"] == version["file_version"], "Wrong executable")
        actual = _verify_response(directory, main, expected, transformed, version["file_version"])
        _verify_files(directory, source, main, plan)
        checks = ["direct_cp936_open", "matching_response", "source_and_copy_unchanged", "counts_and_parts"]
        if transformed:
            checks.append("transformed_mesh")
        return JobResult(operation="inspect_model", job_id=directory.name, status="succeeded", backend="lsprepost",
                         data={**process, "observed": actual, "original_name": main.name},
                         checks=tuple(CheckResult(name=c, status="passed") for c in checks),
                         scope="CP936 headless command file and pinned native reference")

    result = BatchEngine().run(BatchJob(exe, cfile, directory, timeout=180, operation="inspect_model", verify=verify))
    tree.write(directory / "engine-result.json", result.model_dump(mode="json"))
    _finish(result)
    proof = {"status": "verified", "saved": str(main), "job_id": directory.name,
             "version": version["file_version"], "observed": result.model_dump(mode="json")["data"]["observed"], "encoding": "cp936"}
    tree.write(root / "verified.json", proof)
    return proof


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("model", type=Path)
    cli.add_argument("--name", required=True)
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument("--reference", type=Path, required=True, help="Pinned tree hash and native result JSON")
    cli.add_argument("--native-executable", type=Path, help="Run the private Windows CP936 readback")
    args = cli.parse_args()
    report = run(args.model, args.name, args.output, _read(tree.local(args.reference)),
                 native_executable=args.native_executable)
    print(json.dumps(report, ensure_ascii=True))


if __name__ == "__main__":
    main()
