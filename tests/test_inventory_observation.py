"""Host-only fixture for the Q01 readback boundary. No native executable is invoked."""

import json

import pytest

from examples.workflows import inventory_observation as probe
from ls_prepost_mcp.core.contracts import Artifact, JobResult
from ls_prepost_mcp.domain.results.family import plan_family
from ls_prepost_mcp.fringe_validation import digest
from ls_prepost_mcp.native import commands as nc
from ls_prepost_mcp.program_bundle import identity, python_wrapper


def write_json(path, value):
    path.write_text(json.dumps(value, allow_nan=False), encoding="utf8")


@pytest.fixture()
def observation(tmp_path):
    work = tmp_path.resolve()
    config, exe = work / "source.ini", work / "standin"
    config.write_text("fixture", encoding="utf8")
    exe.write_text("host-only", encoding="utf8")
    source = work / "source" / "plot"
    source.parent.mkdir()
    source.write_bytes(b"family")
    snapshot = plan_family(source).capture()
    job_id = "a" * 32
    folder = work / "jobs" / job_id
    (folder / "native-config").mkdir(parents=True)
    (folder / "d3plot").write_bytes(source.read_bytes())
    counts = dict(nodes=16, elements=2, states=3)
    raw = {**{"num_" + key: value for key, value in counts.items()}, "current_state": 3, "python": [3, 10]}
    request = dict(channels={})
    output = folder / "inventory.json"
    write_json(output, raw)
    program = folder / "program.py"
    program.write_text(probe.SCRIPT, encoding="utf8")
    contract = dict(language="python", dependencies=[], outputs=probe.OUTPUTS,
                    python_parameters=request, expected_counts={}, source_sha256=digest(program))
    contract["sha256"] = identity(program.read_bytes(), contract)
    write_json(folder / "contract.json", contract)
    (folder / "bootstrap.py").write_text(python_wrapper(folder, [], request), encoding="utf8")
    commands = ["new", nc.open_model("d3plot", "d3plot", openc=True), nc.run_script("bootstrap.py"),
                nc.run_script("complete.scl", "scl"), "exit"]
    cfile = folder / "commands.cfile"
    cfile.write_text("\n".join(commands), encoding="utf8")
    echo = [nc.run_script(cfile, "cfile", style="native"), *commands[:3], "state 3", *commands[3:]]
    for name in ("native-echo.log", "lspost.msg"):
        (folder / name).write_text("\n".join(echo), encoding="utf8")
    conf = dict(source_modified=False, source=str(config), source_sha256=digest(config),
                directory=str(folder / "native-config"))
    proc = dict(argv=[str(exe), "c=" + str(cfile), "-nographics"], cwd=str(folder), launch_mode="c",
                pid=1, returncode=0, timed_out=False, graphics=False, capabilities=dict(file_version="fixture"),
                configuration=conf, diagnostics=[])
    write_json(folder / "job.json", dict(job_id=job_id, action="execute_native_program", status="succeeded",
                                         executable=dict(path=str(exe)), process=proc,
                                         parameters=dict(sha256=contract["sha256"])))
    job = JobResult(operation="run_script", job_id=job_id, status="succeeded", backend="lsprepost",
                    artifacts=(Artifact(path=str(output), kind="json", sha256=digest(output),
                                        size_bytes=output.stat().st_size, verification="verified"),),
                    data=dict(counts=counts, requested_source=probe.SCRIPT, context="batch",
                              python_result={"ok": True}, declared_contract_verified=True,
                              bundle_sha256=contract["sha256"]))
    write_json(folder / "script-result.json", job.model_dump(mode="json"))
    return (job, work, exe, config, snapshot, request), folder, raw


def test_bound_inventory(observation):
    args, folder, raw = observation
    actual, proof = probe.observe(*args)
    assert actual == raw
    assert proof["version"] == "fixture" and proof["graphics"] is False
    assert proof["sha256"]["inventory.json"] == digest(folder / "inventory.json")


@pytest.mark.parametrize("name", ["commands.cfile", "program.py", "bootstrap.py", "inventory.json",
                                  "lspost.msg", "native-echo.log", "d3plot"])
def test_changed_evidence_cannot_be_reused(observation, name):
    args, folder, _ = observation
    (folder / name).write_bytes(b"changed")
    with pytest.raises(ValueError):
        probe.observe(*args)


@pytest.mark.parametrize("name,parts,value", [
    ("job.json", ["process", "pid"], 0),
    ("job.json", ["process", "timed_out"], True),
    ("job.json", ["process", "graphics"], True),
    ("job.json", ["process", "configuration", "source_modified"], True),
    ("job.json", ["process", "configuration", "source_sha256"], "0" * 64),
    ("script-result.json", ["status"], "failed"),
    ("contract.json", ["python_parameters"], {"channels": {"solid": 5}}),
    ("contract.json", ["source_sha256"], "0" * 64),
])
def test_changed_contract_is_rejected(observation, name, parts, value):
    args, folder, _ = observation
    path = folder / name
    data = row = json.loads(path.read_bytes())
    for key in parts[:-1]:
        row = row[key]
    row[parts[-1]] = value
    write_json(path, data)
    with pytest.raises(ValueError):
        probe.observe(*args)
