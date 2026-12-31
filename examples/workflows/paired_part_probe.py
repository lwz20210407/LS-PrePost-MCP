"""Read Part membership and ordered connectivity from the open, staged model.
Only for prechecked, single-mesh solid pairs. No reader IDs, titles, counts or reference values enter the native request.
"""
import json

from ls_prepost_mcp import inventory_titles
from ls_prepost_mcp.core.native_log import decode_with_info
from ls_prepost_mcp.fringe_validation import artifact_paths, digest, require
from ls_prepost_mcp.inventory_titles import READ_TITLES
from ls_prepost_mcp.native import commands as nc
from ls_prepost_mcp.native.versions import requires_scl_part_titles
from ls_prepost_mcp.native_plot_receipts import execution
from ls_prepost_mcp.program_bundle import identity, python_wrapper

OUTPUTS = [{"name": "registry.json", "kind": "json"}]
_HEAD = r'''import json
import sys
import DataCenter as dc
import LsPrePost as lp

get = dc.get_data

def vector(array, limit):
    if array is None or len(array) > limit:
        raise ValueError("Missing or oversized registry")
    return [array[i] for i in range(len(array))]

out = {"python": list(sys.version_info[:2])}
for key in ("num_states", "num_nodes", "num_elements", "num_parts", "num_validparts"):
    out[key] = get(key)
if not 0 < out["num_elements"] <= 200000 or not 0 < out["num_nodes"] <= 200000:
    raise ValueError("Requires a bounded mesh")
pids = vector(get("validpart_ids"), 10000)
'''
_NAMES = 'out["parts"] = [{"id": p, "title": get("part_name", id=p)} for p in pids]\n'
_BODY = r'''out["members"] = []
remaining = out["num_elements"]
for pid in pids:
    members = vector(get("elemofpart_ids", type=1, id=pid), remaining)
    remaining -= len(members)
    out["members"].append([pid, members])
out["node_ids"] = vector(get("node_ids"), out["num_nodes"])
out["coordinates"] = [vector(get(k, type=dc.Type.NODE), out["num_nodes"]) for k in ("node_x", "node_y", "node_z")]
out["families"] = {}
for name in ("solid", "shell", "beam", "tshell"):
    count = get("num_" + name + "_elements")
    if not count:
        continue
    kind = getattr(dc.Type, name.upper())
    ids = vector(get("element_ids", type=kind), out["num_elements"])
    if len(ids) != count:
        raise ValueError("Unexpected element count")
    out["families"][name] = [[uid, vector(get("element_connectivity", type=kind, id=uid), 16)] for uid in ids]
if PARAMETERS["result"]:
    lp.execute_command("state " + str(out["num_states"]))
    out["current_state"] = get("current_state")
    out["times"] = vector(get("state_times"), 100000)
    out["num_active"] = get("num_active_elements", type=kind)
    out["active"] = vector(get("active_elements_ids", type=kind), out["num_elements"])
with open("registry.json", "x") as stream:
    json.dump(out, stream, ensure_ascii=True, allow_nan=False, separators=(",", ":"))
'''


def program(version):
    return _HEAD + (READ_TITLES if requires_scl_part_titles(version) else _NAMES) + _BODY


def request(version, result):
    code = program(version)
    outputs = list(OUTPUTS)
    if not result:
        code += "lp.execute_command(" + repr(nc.save_keyword("registry.k")) + ")\n"
        outputs.append(dict(name="registry.k", kind="keyword"))
    return dict(language="python", code=code, outputs=outputs, parameters={"result": result},
                file_type="d3plot" if result else "keyword")


def observe(job, work, executable, config, version, *, family=None, model=None):
    """Rebind each observation to a single known input, staged bytes, program, echo and process."""
    result = family is not None
    require(result != (model is not None), "Use exactly one native model")
    req = request(version, result)
    files, folder, read, record, proc, cfile = execution(
        job, work, executable, config, version, req, family=family, model=model)
    raw, contract = read("program.py"), json.loads(read("contract.json"))
    require(raw.decode().replace("\r\n", "\n") == req["code"] == job.data["requested_source"]
            and contract["language"] == "python" and contract["program"] == "program.py"
            and not contract["dependencies"] and not contract["expected_counts"]
            and contract["outputs"] == req["outputs"] and contract["python_parameters"] == req["parameters"]
            and contract["source_sha256"] == digest(folder / "program.py")
            and identity(raw, contract) == contract["sha256"] == job.data["bundle_sha256"]
            and contract["sha256"] == record["parameters"]["sha256"]
            and job.data["declared_contract_verified"] is True and job.data["context"] == "batch"
            and job.data["python_result"] == {"ok": True}
            and read("bootstrap.py").decode().splitlines() == python_wrapper(folder, [], req["parameters"]).splitlines(),
            "Native registry program or contract differs")
    observed = json.loads(read("registry.json"))
    extra = []
    if requires_scl_part_titles(version):
        require("parts" not in observed and read("titles.scl") == inventory_titles.SCL.encode("ascii"),
                "Legacy Part registry script differs")
        observed["parts"] = inventory_titles.parse(read("titles.tsv", 2*1024*1024), observed["part_registry"],
                                                   observed["num_validparts"])
        extra.append(nc.run_script("titles.scl", "scl"))
    commands = ["new", nc.open_model("d3plot", "d3plot", openc=True) if result else nc.open_model("input_data"),
                nc.run_script("bootstrap.py"), nc.run_script("complete.scl", "scl"), "exit"]
    extra.append(f"state {observed['current_state']}" if result else nc.save_keyword("registry.k"))
    text, encoding = decode_with_info(read("lspost.msg"))
    lines = text.splitlines()
    actual = [line for line in lines[1:] if line in ("new", "exit")
              or line.startswith(("open ", "openc ", "runpython ", "runscript ", "save ", "state "))]
    require(lines and not encoding["lossy"] and lines[0] == nc.run_script(cfile, "cfile", style="native")
            and read("commands.cfile").decode().splitlines() == commands
            and actual == [*commands[:3], *extra, *commands[3:]]
            and not any(line.strip().lower().startswith("error:") for line in lines)
            and read("native-echo.log") == read("lspost.msg"), "Native registry command echo differs")
    require(all(type(observed["num_" + k]) is int and observed["num_" + k] == job.data["counts"][k]
                for k in ("nodes", "elements", "states")), "Registry counts differ from completion marker")
    names = ["contract.json", "program.py", "bootstrap.py", "commands.cfile", "lspost.msg", "native-echo.log",
             "job.json", "engine-result.json", "script-result.json", "complete.txt", *files]
    if requires_scl_part_titles(version):
        names.extend(("titles.scl", "titles.tsv"))
    proof = dict(job_id=job.job_id, prepared=record["parameters"]["prepared_job_id"], pid=proc["pid"],
                 version=version, returncode=proc["returncode"], graphics=proc["graphics"], timed_out=proc["timed_out"],
                 python=observed["python"], sha256={name: digest(folder / name) for name in names})
    require(artifact_paths(job, work, {item["name"]: item["kind"] for item in req["outputs"]}) == files,
            "Native evidence changed")
    return observed, files.get("registry.k"), proof
