"""Native half of inventory_readback. Only the channel counts cross into the probe."""

import hashlib
import json
from pathlib import Path

from ls_prepost_mcp.core.native_log import decode_with_info
from ls_prepost_mcp.fringe_validation import artifact_paths, confirm_staging, digest, require
from ls_prepost_mcp.native import commands as nc
from ls_prepost_mcp.program_bundle import identity, python_wrapper

OUTPUTS = [{"name": "inventory.json", "kind": "json"}]
SCRIPT = r'''import json
import sys
import DataCenter as dc
import LsPrePost as lp

get = dc.get_data

def vector(value, limit):
    # Copy each array before a second DataCenter call can reuse its buffer.
    if value is None or len(value) > limit:
        raise ValueError("Missing or oversized DataCenter vector")
    return [value[i] for i in range(len(value))]

out = {"python": list(sys.version_info[:2])}
for key in ("num_states", "num_nodes", "num_elements", "num_parts", "num_validparts"):
    out[key] = get(key)
out["times"] = vector(get("state_times"), 100000)
pids = vector(get("validpart_ids"), 10000)
out["parts"] = [{"id": uid, "title": get("part_name", id=uid)} for uid in pids]
state = out["num_states"]
if type(state) is not int or state < 1 or state != len(out["times"]):
    raise ValueError("Invalid state registry")
lp.execute_command("state " + str(state))
out["current_state"] = get("current_state")
if out["current_state"] != state:
    raise ValueError("Final state was not activated")
out["elements"] = {}
for name in ("solid", "shell", "tshell", "beam"):
    count = get("num_" + name + "_elements")
    if count == 0:
        continue
    kind = getattr(dc.Type, name.upper())
    row = {"count": count, "ids": vector(get("element_ids", type=kind), 200000), "channels": {}}
    out["elements"][name] = row
    if "active" not in out:
        # This registry is model-wide even when queried with one family.
        out["num_active"] = get("num_active_elements", type=kind)
        out["active"] = vector(get("active_elements_ids", type=kind), 200000)
    for channel in range(1, PARAMETERS["channels"].get(name, 0) + 1):
        for label in (["LOWER", "MIDDLE", "UPPER"] if name == "shell" else ["1"]):
            ip = getattr(dc.Ipt, label) if name == "shell" else 1
            # 4.13: an unseparated suffix silently returned plastic strain on
            # the three-channel calibration. 'id' is not a channel selector.
            value = get("historyvar " + str(channel), type=kind, ipt=ip, ist=state)
            row["channels"][str(channel) + "." + label] = vector(value, 200000)
with open("inventory.json", "w") as stream:
    json.dump(out, stream, ensure_ascii=True, allow_nan=False, separators=(",", ":"))
'''


def parameters(data):
    """Bound all copied vectors before LS-PrePost starts. Never probe a nonexistent channel."""
    require(type(data["states"]) is int and 0 < data["states"] <= 100000 and len(data["parts"]) <= 10000,
            "Requires 1..100000 states and at most 10000 Parts")
    channels, elements, values = {}, 0, 0
    for family, row in data["elements"].items():
        count, n = row["count"], row["history_variables"]
        require(type(count) is int and count > 0 and type(n) is int and 0 <= n <= 64,
                "Requires positive element counts and at most 64 readable channels per family")
        elements += count
        if n:
            require(family in {"solid", "shell"}, "Only solid and shell history channels can be checked")
            channels[family] = n
            values += n * count * (3 if family == "shell" else 1)
    require(0 < elements <= 200000 and values <= 500000, "Inventory exceeds element or history budget")
    return {"channels": channels}


def observe(job, workspace, executable, config, snapshot, request):
    """Verify the program actually sent to the native process, its inputs and its response."""
    require(job.operation == "run_script" and job.backend == "lsprepost" and job.status == "succeeded",
            f"Native inventory did not succeed: {job.job_id} {job.error}")
    path = artifact_paths(job, workspace, {"inventory.json": "json"})["inventory.json"]
    folder = path.parent
    confirm_staging(folder, snapshot)

    def read(name):
        file = folder / name
        require(file.resolve(strict=True) == file, "Redirected batch evidence")
        return file.read_bytes()

    require(path.stat().st_size <= 32 * 1024 * 1024, "Inventory response exceeds 32 MiB")
    raw = read("inventory.json")
    require(hashlib.sha256(raw).hexdigest() == job.artifacts[0].sha256, "Inventory changed during readback")
    observed = json.loads(raw)
    require(json.loads(read("script-result.json")) == job.model_dump(mode="json"), "Unbound native reply")
    manifest = json.loads(read("job.json"))
    proc = manifest["process"]
    settings = proc["configuration"]
    require(settings["source_modified"] is False and settings["source_sha256"] == digest(config)
            and Path(settings["source"]).resolve(strict=True) == config
            and Path(settings["directory"]).resolve(strict=True) == folder / "native-config",
            "Expected a private copy of the requested configuration")
    cfile = folder / "commands.cfile"
    require(manifest["job_id"] == job.job_id and manifest["status"] == "succeeded"
            and manifest["action"] == "execute_native_program"
            and Path(manifest["executable"]["path"]).resolve(strict=True) == executable
            and Path(proc["cwd"]) == folder and type(proc["pid"]) is int and proc["pid"] > 0
            and type(proc["returncode"]) is int and proc["returncode"] == 0 and proc["timed_out"] is False
            and proc["graphics"] is False and proc["launch_mode"] == "c" and not proc["diagnostics"]
            and proc["argv"] == [str(executable), f"c={cfile}", "-nographics"], "Unexpected native process")
    program, contract = read("program.py"), json.loads(read("contract.json"))
    bundle = identity(program, contract)
    require(program.decode().replace("\r\n", "\n") == SCRIPT
            and contract["language"] == "python" and not contract["dependencies"]
            and contract["python_parameters"] == request and contract["outputs"] == OUTPUTS
            and contract["source_sha256"] == hashlib.sha256(program).hexdigest()
            and contract["sha256"] == bundle == job.data["bundle_sha256"] == manifest["parameters"]["sha256"]
            and job.data["requested_source"] == SCRIPT and job.data["context"] == "batch"
            and job.data["declared_contract_verified"] is True and job.data["python_result"] == {"ok": True}
            and read("bootstrap.py").decode().splitlines() == python_wrapper(folder, [], request).splitlines(),
            "Changed Python source or batch contract")
    commands = ["new", nc.open_model("d3plot", "d3plot", openc=True), nc.run_script("bootstrap.py"),
                nc.run_script("complete.scl", "scl"), "exit"]
    echo, decoded = decode_with_info(read("lspost.msg"))
    lines = echo.splitlines()
    actual = [line for line in lines[1:] if line in ("new", "exit")
              or line.startswith(("openc ", "runpython ", "state ", "runscript "))]
    require(read("commands.cfile").decode().splitlines() == commands and lines and not decoded["lossy"]
            and lines[0] == nc.run_script(cfile, "cfile", style="native")
            and actual == [*commands[:3], f"state {observed['current_state']}", *commands[3:]]
            and not any(line.strip().lower().startswith("error:") for line in lines)
            and read("native-echo.log") == read("lspost.msg"), "Native command echo differs")
    for key in ("nodes", "elements", "states"):
        require(job.data["counts"][key] == observed["num_" + key], "Inconsistent native count marker")
    proof = dict(job_id=job.job_id, version=proc["capabilities"]["file_version"], python=observed["python"],
                 pid=proc["pid"], returncode=proc["returncode"], graphics=proc["graphics"],
                 sha256={name: digest(folder / name) for name in ("commands.cfile", "program.py", "inventory.json",
                                                                 "lspost.msg", "bootstrap.py", "contract.json")})
    return observed, proof
