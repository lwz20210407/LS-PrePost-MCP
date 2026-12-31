"""Explicit, bounded shell-only DataCenter requests and receipt validation for the 4.13 pilot."""
import hashlib
import json
import math
import re

import psutil

from examples.workflows.inventory_readback import positive_ids
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.core.native_log import decode_with_info, native_errors
from ls_prepost_mcp.fringe_validation import artifact_paths, digest, require
from ls_prepost_mcp.native import commands as nc
from ls_prepost_mcp.native_plot_receipts import execution
from ls_prepost_mcp.program_bundle import identity, python_wrapper

VERSION = "4.13.0.1"
EXE = "ce76fdf75a2f14c0a3e94964809ddd178934d04381f7f31e1e1eb05592bd5414"
LIMIT = 20_000
NAME = "shell-registry.json"

# Shell-specific getters from native/recipes/shell_patch/template.py and embedded.py.
# State selection and model-wide activity follow inventory_program.py. No beam reads.
SCRIPT = r'''import json
import sys
import DataCenter as dc
import LsPrePost as lp

get = dc.get_data

def count(key, maximum, **options):
    n = get(key, **options)
    if type(n) is not int or not 0 <= n <= maximum:
        raise ValueError("Invalid scalar " + key)
    return n

def vector(values, maximum):
    if values is None or len(values) > maximum:
        raise ValueError("Missing or oversized registry")
    return [values[i] for i in range(len(values))]

def ids(values, count):
    result = vector(values, count)
    if (len(result) != count or len(set(result)) != count
            or any(type(v) is not int or not 0 < v <= 99999999 for v in result)):
        raise ValueError("Expected distinct user IDs")
    return result

result = PARAMETERS["result"]
if type(result) is not bool or sys.version_info[:2] != (3, 10):
    raise ValueError("Unsupported registry probe or embedded interpreter")
n = count("num_nodes", 20000)
m = count("num_elements", 20000)
p = count("num_parts", 10000)
states = count("num_states", 100000)
if (not n or not m or not p or (result and not states) or p != count("num_validparts", 10000)
        or m != count("num_shell_elements", 20000) or count("num_solid_elements", 0)
        or count("num_tshell_elements", 0) or count("num_beam_elements", 0)):
    raise ValueError("Expected a bounded shell-only model")
out = dict(python=list(sys.version_info[:2]), result=result, num_nodes=n, num_elements=m,
           num_parts=p, num_validparts=p, num_states=states)
pids = ids(get("validpart_ids"), p)
out["parts"] = [[pid, get("part_name", id=pid)] for pid in pids]
out["node_ids"] = ids(get("node_ids"), n)
out["coordinates"] = [vector(get(k, type=dc.Type.NODE), n) for k in ("node_x", "node_y", "node_z")]
eids = ids(get("element_ids", type=dc.Type.SHELL), m)
out["shells"] = [[eid, vector(get("element_connectivity", type=dc.Type.SHELL, id=eid), 4)] for eid in eids]
out["members"] = []
remaining = m
for pid in pids:
    members = vector(get("elemofpart_ids", type=1, id=pid), remaining)
    if not members:
        raise ValueError("Empty Part")
    remaining -= len(members)
    out["members"].append([pid, members])
if remaining:
    raise ValueError("Incomplete membership")
if result:
    out["times"] = vector(get("state_times"), states)
    lp.execute_command("state " + str(states))
    out["current_state"] = get("current_state")
    if out["current_state"] != states:
        raise ValueError("Wrong current state")
    active = count("num_active_elements", m, type=dc.Type.SHELL)
    out["num_active"] = active
    out["active"] = ids(get("active_elements_ids", type=dc.Type.SHELL), active)
with open("shell-registry.json", "x") as stream:
    json.dump(out, stream, ensure_ascii=True, allow_nan=False, separators=(",", ":"))
'''


def request(version, result):
    require(version == VERSION and type(result) is bool, "Only the pinned 4.13 shell pilot is supported")
    return dict(language="python", code=SCRIPT, outputs=[dict(name=NAME, kind="json")],
                parameters={"result": result}, file_type="d3plot" if result else "keyword")


def _unique(pairs):
    require(len(dict(pairs)) == len(pairs), "Duplicate registry key")
    return dict(pairs)


def _table(rows, n, label):
    require(type(rows) is list and all(type(r) is list and len(r) == 2 for r in rows), f"Malformed {label}")
    positive_ids([r[0] for r in rows], n, label)
    return dict(rows)


def _numbers(values, n):
    return (type(values) is list and len(values) == n and
            all(type(v) in (int, float) and math.isfinite(v) for v in values))


def parse(raw, result):
    """Reject incomplete tables and ambiguous IDs before comparing any expected values."""
    require(type(result) is bool and 0 < len(raw) <= 32 * 1024**2, "Invalid registry size or mode")
    data = json.loads(raw.decode("ascii"), object_pairs_hook=_unique)
    fields = {"python", "result", "num_nodes", "num_elements", "num_parts", "num_validparts", "num_states",
              "parts", "members", "node_ids", "coordinates", "shells"}
    if result:
        fields.update(("current_state", "times", "num_active", "active"))
    require(type(data) is dict and set(data) == fields and data["result"] is result and data["python"] == [3, 10]
            and all(type(i) is int for i in data["python"]), "Missing or unexpected registry data")
    n, m, p, states = (data["num_" + k] for k in ("nodes", "elements", "parts", "states"))
    require(all(type(v) is int for v in (n, m, p, states, data["num_validparts"]))
            and 0 < n <= LIMIT and 0 < m <= LIMIT and 0 < p <= min(m, 10000)
            and data["num_validparts"] == p and int(result) <= states <= 100000, "Invalid registry counts")
    nodes = positive_ids(data["node_ids"], n, "node")
    xyz = data["coordinates"]
    require(type(xyz) is list and len(xyz) == 3 and all(_numbers(axis, n) for axis in xyz), "Invalid coordinates")
    titles = _table(data["parts"], p, "Part")
    require(all(type(t) is str and t.strip() and t.isprintable() for t in titles.values()), "Invalid title")
    members = _table(data["members"], p, "membership")
    require(members.keys() == titles.keys(), "Missing Part membership")
    owners = {}
    for pid, values in members.items():
        require(type(values) is list and values, "Invalid or empty Part")
        owned = positive_ids(values, len(values), "owned shell")
        require(owned.isdisjoint(owners), "Overlapping membership")
        owners.update(dict.fromkeys(owned, pid))
    shells = _table(data["shells"], m, "shell")
    require(shells.keys() == owners.keys(), "Missing or extra shell EIDs in membership")
    for eid, corners in shells.items():
        require(type(corners) is list and len(corners) in (3, 4) and all(type(v) is int for v in corners),
                f"Invalid connectivity at shell {eid}")
        # Keep the first corner and direction. Only normalize the three documented Tri3 representations.
        if len(corners) == 4 and corners[3] in (0, corners[2]):
            corners = corners[:3]
        require(positive_ids(corners, len(corners), "corner") <= nodes, f"Unknown node at shell {eid}")
        shells[eid] = corners if len(corners) == 4 else [*corners, corners[2]]
    if result:
        require(type(data["current_state"]) is int and data["current_state"] == states
                and _numbers(data["times"], states), "Wrong current state or time vector")
        require(positive_ids(data["active"], data["num_active"], "active shell") <= shells.keys(),
                "Unknown active shell")
    return data, titles, owners, shells


def verify_echo(read, cfile, state):
    result = state is not None
    commands = ["new", nc.open_model("d3plot", "d3plot", openc=True) if result else nc.open_model("input_data"),
                nc.run_script("bootstrap.py"), nc.run_script("complete.scl", "scl"), "exit"]
    raw = read("lspost.msg")
    text, info = decode_with_info(raw)
    lines = text.splitlines()
    actual = [s for s in lines[1:] if s in ("new", "exit") or s.startswith(
        ("open ", "openc ", "runpython ", "runscript ", "save ", "state "))]
    nested = [f"state {state}"] if result else []
    require(lines and not info["lossy"] and lines[0] == nc.run_script(cfile, "cfile", style="native")
            and read("commands.cfile").decode().splitlines() == commands
            and actual == [*commands[:3], *nested, *commands[3:]]
            and not native_errors(text)
            and not any(re.match(r"[\s\ufeff*]*error\s*:", s, re.IGNORECASE) for s in lines)
            and read("native-echo.log") == raw, "Shell command echo differs")


def observe(job, work, native, *, family=None, model=None):
    """Rebind the exact program and receipt using the shared staged single-input contract."""
    native.verify()
    result = family is not None
    req = request(native.version, result)
    files, folder, read, record, proc, cfile = execution(
        job, work, native.executable, native.config, native.version, req, family=family, model=model)
    code, contract = read("program.py"), json.loads(read("contract.json"), object_pairs_hook=_unique)
    engine = JobResult.model_validate(record["engine_result"])
    require(job.stage == engine.stage == "execution" and engine.operation == record["action"]
            and engine.job_id == job.job_id and engine.backend == "lsprepost"
            and engine.status == "unverified" and engine.error is None
            and engine.check_status not in ("failed", "invalid", "missing")
            and dict(engine.data, engine_status=engine.status, engine_error=engine.error) == proc,
            "Wrong engine execution receipt")
    prepared = record["parameters"]["prepared_job_id"]
    require(native.exe_sha256 == EXE and proc["process_isolation"] == "windows_job"
            and not psutil.pid_exists(proc["pid"]) and re.fullmatch("[0-9a-f]{32}", prepared)
            and prepared != job.job_id, "Wrong build, isolation, process cleanup or job identity")
    require(code.decode().replace("\r\n", "\n") == SCRIPT == job.data["requested_source"]
            and contract["language"] == "python" and contract["program"] == "program.py"
            and contract["outputs"] == req["outputs"] and not contract["dependencies"]
            and not contract["expected_counts"] and contract["python_parameters"] == req["parameters"]
            and contract["python_parameters"]["result"] is result
            and contract["source_sha256"] == hashlib.sha256(code).hexdigest()
            and identity(code, contract) == contract["sha256"] == job.data["bundle_sha256"]
            and contract["sha256"] == record["parameters"]["sha256"]
            and job.data["declared_contract_verified"] is True and job.data["context"] == "batch"
            and job.data["python_result"] == json.loads(read("python-result.json")) == {"ok": True}
            and read("bootstrap.py").decode().splitlines() == python_wrapper(folder, [], req["parameters"]).splitlines(),
            "Shell script or bundle contract differs")
    payload = read(NAME)
    require(hashlib.sha256(payload).hexdigest() == job.artifacts[0].sha256, "Unbound registry bytes")
    observation = parse(payload, result)
    data = observation[0]
    verify_echo(read, cfile, data.get("current_state"))
    counts = [data["num_" + k] for k in ("nodes", "elements", "states")]
    receipt_counts = [job.data["counts"][k] for k in ("nodes", "elements", "states")]
    require(all(type(n) is int for n in receipt_counts) and counts == receipt_counts
            == list(map(int, read("complete.txt").split())), "Wrong shell completion marker")
    names = ["contract.json", "program.py", "bootstrap.py", "commands.cfile", "lspost.msg", "native-echo.log",
             "job.json", "engine-result.json", "script-result.json", "python-result.json", "complete.txt", NAME]
    proof = dict(job_id=job.job_id, prepared=prepared, pid=proc["pid"], exited=True, version=native.version,
                 returncode=proc["returncode"], graphics=proc["graphics"], isolation=proc["process_isolation"],
                 sha256={key: digest(folder / key) for key in names})
    require(artifact_paths(job, work, {NAME: "json"}) == files, "Shell artifact changed")
    native.verify()
    return observation, proof
