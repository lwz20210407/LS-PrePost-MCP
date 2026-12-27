"""Read only requested last-state operands from a private native Python batch."""

import json
from pathlib import Path

from . import inventory_titles
from .core.native_log import decode_with_info
from .fringe_validation import artifact_paths, confirm_staging, digest, require
from .jobs import fingerprint
from .native import commands as nc
from .native.versions import requires_scl_part_titles
from .program_bundle import identity, python_wrapper

OUTPUTS = [{"name": "inventory.json", "kind": "json"}]

# Parameters contain variable names, selectors and counts only. Never pass reference values or IDs.
_HEAD = r'''import json
import sys
import DataCenter as dc
import LsPrePost as lp

get = dc.get_data

def copy_vector(values, expected):
    # The next native query may reuse the same underlying buffer.
    if values is None or len(values) != expected:
        raise ValueError("Missing or incomplete native result vector")
    return [values[i] for i in range(expected)]

def count(key, maximum, **options):
    value = get(key, **options)
    if type(value) is not int or not 0 <= value <= maximum:
        raise ValueError("Invalid native count: " + key)
    return value

state = count("num_states", 100000)
if not state:
    raise ValueError("Empty native state axis")
out = dict(python=list(sys.version_info[:2]), num_states=state, times=copy_vector(get("state_times"), state),
           num_nodes=count("num_nodes", 2000000000), num_elements=count("num_elements", 200000),
           num_parts=count("num_parts", 10000), num_validparts=count("num_validparts", 10000), elements={})
pids = copy_vector(get("validpart_ids"), out["num_validparts"])
'''
_TITLES = 'out["parts"] = [{"id": uid, "title": get("part_name", id=uid)} for uid in pids]\n'
_STATE = r'''lp.execute_command("state " + str(state))
out["current_state"] = get("current_state")
if out["current_state"] != state:
    raise ValueError("Could not activate the last state")
remaining = 500000
for family in ("solid", "shell", "tshell", "beam"):
    n = count("num_" + family + "_elements", 200000)
    if not n:
        continue
    spec = PARAMETERS["families"][family]
    if n != spec["count"]:
        raise ValueError("Unexpected native element count for " + family)
    kind = getattr(dc.Type, family.upper())
    ids = copy_vector(get("element_ids", type=kind), n)
    row = dict(ids=ids, fields={})
    out["elements"][family] = row
    if "active" not in out:
        # DataCenter returns a model-wide registry even with a type argument.
        out["num_active"] = count("num_active_elements", 200000, type=kind)
        out["active"] = copy_vector(get("active_elements_ids", type=kind), out["num_active"])
    for label in spec["selectors"]:
        ipt = getattr(dc.Ipt, label) if family == "shell" else int(label)
        table = {}
        row["fields"][label] = table
        for key in spec["fields"]:
            remaining -= n
            if remaining < 0:
                raise ValueError("Native field budget exhausted")
            table[key] = copy_vector(get(key, type=kind, ipt=ipt, ist=state), n)
with open("inventory.json", "w") as stream:
    json.dump(out, stream, ensure_ascii=True, allow_nan=False, separators=(",", ":"))
'''
SCRIPT = _HEAD + _TITLES + _STATE


def for_version(version):
    if requires_scl_part_titles(version):
        return _HEAD + inventory_titles.READ_TITLES + _STATE
    return SCRIPT


def observe(job, workspace, executable, version, config, snapshot, request):
    """Verify the native script, parameter binding, command echo and file family before comparing data."""
    require(job.operation == "run_script" and job.backend == "lsprepost" and job.status == "succeeded",
            f"Native inventory did not succeed: {job.job_id} {job.error}")
    path = artifact_paths(job, workspace, {"inventory.json": "json"})["inventory.json"]
    folder = path.parent
    confirm_staging(folder, snapshot)

    def read(name):
        file = folder / name
        require(file.resolve(strict=True) == file, f"Redirected native inventory evidence: {name}")
        return file.read_bytes()

    require(path.stat().st_size <= 32 * 1024 * 1024, "Inventory exceeds 32 MiB")
    observed = json.loads(read("inventory.json"))
    require(digest(path) == job.artifacts[0].sha256 and json.loads(read("script-result.json")) == job.model_dump(mode="json"),
            "Unbound native inventory response")
    manifest = json.loads(read("job.json"))
    require(len(manifest["inputs"]) == len(snapshot.records)
            and {r["path"]: r for r in manifest["inputs"]} == {str(p): fingerprint(p) for p in snapshot.plan.paths}
            and json.loads(read("engine-result.json")) == manifest["engine_result"],
            "Inventory batch inputs or execution receipt changed")
    proc = manifest["process"]
    cfg = proc["configuration"]
    require(cfg["source_modified"] is False and cfg["source_sha256"] == digest(config)
            and Path(cfg["source"]).resolve(strict=True) == config
            and Path(cfg["directory"]).resolve(strict=True) == folder / "native-config",
            "Expected private inventory configuration")
    cfile = folder / "commands.cfile"
    require(manifest["job_id"] == job.job_id and manifest["action"] == "execute_native_program"
            and manifest["status"] == "succeeded" and manifest["executable"] == fingerprint(executable)
            and proc["capabilities"]["file_version"] == version
            and proc["capabilities"]["version_source"] == "file_version_resource"
            and Path(proc["cwd"]) == folder and type(proc["pid"]) is int and proc["pid"] > 0
            and type(proc["returncode"]) is int and proc["returncode"] == 0 and proc["timed_out"] is False
            and proc["graphics"] is False and proc["launch_mode"] == "c" and not proc["diagnostics"]
            and proc["argv"] == [str(executable), f"c={cfile}", "-nographics"], "Unexpected inventory process")
    program, contract = read("program.py"), json.loads(read("contract.json"))
    script = for_version(version)
    require(program.decode().replace("\r\n", "\n") == script and contract["language"] == "python"
            and not contract["dependencies"] and contract["outputs"] == OUTPUTS
            and contract["python_parameters"] == request and contract["source_sha256"] == digest(folder / "program.py")
            and identity(program, contract) == contract["sha256"] == manifest["parameters"]["sha256"]
            and contract["sha256"] == job.data["bundle_sha256"] and job.data["requested_source"] == script
            and job.data["context"] == "batch" and job.data["declared_contract_verified"] is True
            and job.data["python_result"] == {"ok": True}
            and read("bootstrap.py").decode().splitlines() == python_wrapper(folder, [], request).splitlines(),
            "Changed inventory program or parameters")
    commands = ["new", nc.open_model("d3plot", "d3plot", openc=True), nc.run_script("bootstrap.py"),
                nc.run_script("complete.scl", "scl"), "exit"]
    nested = []
    title_source = "DataCenter.part_name_by_user_id"
    if requires_scl_part_titles(version):
        nested = [nc.run_script("titles.scl", "scl")]
        require("parts" not in observed and read("titles.scl") == inventory_titles.SCL.encode("ascii")
                and (folder / "titles.tsv").stat().st_size <= 2 * 1024 * 1024,
                "Changed or oversized legacy Part evidence")
        observed["parts"] = inventory_titles.parse(
            read("titles.tsv"), observed["part_registry"], observed["num_validparts"])
        title_source = "SCLGetDataCenterString.internal_id_round_trip"
    echo, decoded = decode_with_info(read("lspost.msg"))
    lines = echo.splitlines()
    actual = [line for line in lines[1:] if line in ("new", "exit")
              or line.startswith(("openc ", "runpython ", "state ", "runscript "))]
    require(read("commands.cfile").decode().splitlines() == commands and lines and not decoded["lossy"]
            and lines[0] == nc.run_script(cfile, "cfile", style="native")
            and actual == [*commands[:3], *nested, f"state {observed['current_state']}", *commands[3:]]
            and not any(line.strip().lower().startswith("error:") for line in lines)
            and read("native-echo.log") == read("lspost.msg"), "Native inventory command echo differs")
    for key in ("nodes", "elements", "states"):
        require(job.data["counts"][key] == observed["num_" + key], "Inventory completion marker differs")
    names = ("commands.cfile", "program.py", "inventory.json", "lspost.msg", "bootstrap.py", "contract.json",
             "script-result.json", "job.json", "native-echo.log", "engine-result.json")
    if nested:
        names += ("titles.scl", "titles.tsv")
    return observed, dict(job_id=job.job_id, file_version=version, python=observed["python"], pid=proc["pid"],
                          title_source=title_source,
                          sha256={name: digest(folder / name) for name in names})
