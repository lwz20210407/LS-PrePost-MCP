"""Prepare and verify workflow-owned, fixed CFiles for flat keyword inputs over MCP."""

from __future__ import annotations

import hashlib
import json
import re

from examples.workflows.engineering_request import call, require
from examples.workflows.include_impact import _sha
from ls_prepost_mcp.jobs import fingerprint
from ls_prepost_mcp.native import commands as nc


def read_local(path, maximum=64 * 1024**2):
    require(path.resolve(strict=True) == path and path.is_file() and path.stat().st_nlink == 1
            and 0 < path.stat().st_size <= maximum, f"Expected a bounded, unique local file: {path.name}")
    return path.read_bytes()


def _job(work, reply, action, status):
    require(reply.get("action") == action and reply.get("status") == status
            and re.fullmatch("[a-f0-9]{32}", reply.get("job_id", "")), f"Expected {action} {status}")
    path = work / "jobs" / reply["job_id"]
    require(reply["job_directory"] == str(path) and json.loads(read_local(path / "job.json")) == reply,
            "Different local and returned jobs")
    return path


async def prepare(session, profile, work, code, outputs, counts):
    """Only the fixed programs assembled by the calling workflows are intended for execution."""
    reply = await call(session, profile, "prepare_native_program", language="cfile", code=code,
                       outputs=outputs, expected_counts=counts)
    path = _job(work, reply, "prepare_native_program", "prepared")
    token = hashlib.sha256(code.encode()).hexdigest()
    contract = dict(language="cfile", program="program.cfile", source_sha256=token, dependencies=[],
                    script_references={"program.cfile": []}, outputs=outputs, expected_counts=counts, sha256=token)
    require(reply["data"] == dict(contract, rendered_source=code)
            and read_local(path / "program.cfile") == code.encode()
            and json.loads(read_local(path / "contract.json")) == contract, "Unexpected prepared program")
    return dict(job_id=path.name, code=code, contract=contract)


def verify_execution(model, source_sha, plan, reply, executable, version):
    """Check the staged bytes, program, engine process, output bindings and completion counts."""
    path = _job(model.parent, reply, "execute_native_program", "succeeded")
    contract, code = plan["contract"], plan["code"]
    token = hashlib.sha256(code.encode()).hexdigest()
    proc = reply["process"]
    alias = proc.get("workspace_alias")
    if alias:
        require(alias["path"] == proc["cwd"] and alias["target"] == str(path), "Unbound execution alias")
    else:
        require(proc["cwd"] == str(path), "Unexpected execution directory")
    require(proc["pid"] > 0 and proc["graphics"] is proc["timed_out"] is False and proc["returncode"] == 0
            and proc["configuration"]["source_modified"] is False and proc["launch_mode"] == "c"
            and proc["capabilities"]["file_version"] == version and not proc["diagnostics"]
            and proc["engine_status"] == "unverified" and proc["engine_error"] is None
            and "-nographics" in proc["argv"] and reply["executable"] == fingerprint(executable)
            and reply["backend"] == "lsprepost" and reply["native_channel"] == "cfile" and not reply["warnings"],
            "Unexpected batch process or native diagnostics")
    require(reply["inputs"] == [fingerprint(model)] and reply["inputs"][0]["sha256"] == source_sha
            and _sha(model) == source_sha == hashlib.sha256(read_local(path / "input_data")).hexdigest(),
            "Source and staged model differ")
    data = reply["data"]
    counts = dict(contract["expected_counts"], states=1)
    submitted = ["new", nc.open_model("input_data"), *code.split("\n"), nc.run_script("complete.scl", "scl"), "exit"]
    require(reply["parameters"] == dict(prepared_job_id=plan["job_id"], sha256=token, language="cfile")
            and contract["sha256"] == data["bundle_sha256"] == token and data["declared_contract_verified"] is True
            and data["counts"] == counts and data["dependency_count"] == 0
            and read_local(path / "program.cfile") == code.encode()
            and json.loads(read_local(path / "contract.json")) == contract
            and read_local(path / "commands.cfile").decode("ascii").splitlines() == submitted
            and read_local(path / "complete.txt").split() == [str(counts[k]).encode()
                                                              for k in ("nodes", "elements", "states")],
            "Unbound command file or completion counts")
    expected = []
    for item in contract["outputs"]:
        output = path / item["name"]
        require(output.parent == path, "Unexpected output directory")
        read_local(output)
        expected.append(dict(fingerprint(output), kind=item["kind"], validated=True))
    require(reply["artifacts"] == expected, "Wrong or changed output")
    return path


async def execute(session, profile, model, source_sha, plan, executable, version):
    require(_sha(model) == source_sha, "Changed input before execution")
    reply = await call(session, profile, "execute_native_program", prepared_job_id=plan["job_id"],
                       expected_sha256=plan["contract"]["sha256"], model=str(model), file_type="keyword",
                       graphics=False, launch_mode="c")
    return verify_execution(model, source_sha, plan, reply, executable, version)
