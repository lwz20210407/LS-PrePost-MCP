"""Offline registry, command contract and driver controls. No LS-PrePost or solver required."""
import asyncio
import builtins
import json
from contextlib import asynccontextmanager
from types import SimpleNamespace

import numpy as np
import pytest

from examples.workflows import paired_shell_native as flow
from examples.workflows import paired_shell_probe as probe
from ls_prepost_mcp.core.contracts import Artifact, JobResult
from ls_prepost_mcp.fringe_validation import digest
from ls_prepost_mcp.jobs import atomic_json, fingerprint
from ls_prepost_mcp.native import commands as nc
from ls_prepost_mcp.native_plot_receipts import Native
from ls_prepost_mcp.program_bundle import identity, python_wrapper
from tests.test_paired_shell_inventory import DECK, pair


def sample(result=True):
    # Deliberately different order from the binary and the deck. The fully deleted Part must still be present.
    data = dict(python=[3, 10], result=result, num_nodes=5, num_elements=2, num_parts=2,
                num_validparts=2, num_states=2 if result else 0, parts=[[2, "Triangle "], [1, "Panel"]],
                members=[[1, [501]], [2, [305]]], node_ids=[85, 73, 57, 28, 11],
                coordinates=[[2., 0., 1., 1., 0.], [0., 1., 1., 0., 0.], [0.] * 5],
                shells=[[501, [11, 28, 57, 73]], [305, [28, 85, 57]]])
    if result:
        data.update(current_state=2, times=[0., 1.], num_active=1, active=[501])
    return data


def parse(data, result=True):
    return probe.parse(json.dumps(data).encode("ascii"), result)


def compare(data, result=True):
    arrays = dict(node_ids=np.array([11, 28, 57, 73, 85]), element_shell_ids=np.array([305, 501]),
                  node_coordinates=np.array([[0., 0, 0], [1., 0, 0], [1., 1, 0], [0., 1, 0], [2., 0, 0]]),
                  element_shell_node_indexes=np.array([[1, 4, 2, 2], [0, 1, 2, 3]]))
    declarations = {"parts": {1: dict(heading="Panel"), 2: dict(heading="Triangle")}}
    last = dict(parts=[dict(pid=1, active_eids=[501], deleted_eids=[]),
                       dict(pid=2, active_eids=[], deleted_eids=[305])])
    return flow.compare(parse(data, result), arrays, declarations, last, [0., 1.], result=result)


@pytest.mark.parametrize("padding", [[], [0], [57]])
def test_triangle_order_and_deleted_member_retained(padding):
    data = sample()
    data["shells"][1][1].extend(padding)
    observed = compare(data)
    assert observed["active"] == observed["deleted"] == 1 and observed["clock"]["states"] == 2
    assert observed["ownership_and_connectivity_sha256"] == compare(
        sample(False), False)["ownership_and_connectivity_sha256"]


@pytest.mark.parametrize(("mutation", "reason"), [
    (dict(members=[[1, [305]], [2, [501]]]), "membership differs"),
    (dict(members=[[1, [305, 501]], [2, [501]]]), "Overlapping"),
    (dict(members=[[1, [501]], [2, []]]), "empty"),
    (dict(members=[[1, [501]], [2, [306]]]), "membership"),
    (dict(members=[[1, [501]], [1, [305]]]), "duplicate"),
    (dict(parts=[[1, "Triangle"], [2, "Panel"]]), "titles differ"),
    (dict(parts=[[17, "Triangle"], [83, "Panel"]], members=[[83, [501]], [17, [305]]]), "Part IDs"),
    (dict(parts=[[1, "Panel"], [2, None]]), "title"),
    (dict(shells=[[501, [11, 28, 57, 73]], [306, [28, 85, 57]]], members=[[1, [501]], [2, [306]]]), "EIDs differ"),
    (dict(shells=[[501, [11, 28, 57, 73]], [305, [85, 57, 28]]]), "connectivity differs"),
    (dict(shells=[[501, [11, 73, 57, 28]], [305, [28, 85, 57]]]), "connectivity differs"),
    (dict(shells=[[501, [11, 28, 57, 11]], [305, [28, 85, 57]]]), "corner"),
    (dict(shells=[[501, [11, 28, 57, 73]], [305, [28, 85, False]]]), "connectivity"),
    (dict(node_ids=[85, 73, 57, 28, 12]), "Unknown node"),
    (dict(coordinates=[[2., 0., 1., 1., 1e-12], [0., 1., 1., 0., 0.], [0.] * 5]), "coordinates differ"),
    (dict(active=[305]), "active shell EIDs differ"),
    (dict(active=[99]), "Unknown active"),
    (dict(active=[501, 501], num_active=2), "duplicate"),
    (dict(active=[True]), "Invalid"),
    (dict(num_active=True), "Invalid"),
    (dict(num_validparts=2.0), "counts"),
    (dict(num_elements=20001), "counts"),
    (dict(current_state=1), "current state"),
    (dict(current_state=2.), "current state"),
    (dict(times=[0., 1.1]), "time axis"),
    (dict(times=[2., 1.]), "decreases"),
    (dict(times=[0., float("nan")]), "time vector"),
    (dict(times=[0., True]), "time vector"),
    (dict(result=False), "registry data"),
    (dict(solids=[]), "registry data"),
    (dict(python=[3, 9]), "registry data"),
])
def test_reject_mismatches(mutation, reason):
    with pytest.raises(ValueError, match=reason):
        compare({**sample(), **mutation})


@pytest.mark.parametrize("missing", sorted(sample()))
def test_missing_field(missing):
    data = sample()
    del data[missing]
    with pytest.raises(ValueError, match="Missing"):
        parse(data)


def test_duplicate_json_keys_and_unverified_builds():
    with pytest.raises(ValueError, match="Duplicate registry key"):
        probe.parse(b'{"parts":[],"parts":[]}', False)
    for version, result in (("4.14.0.1", True), ("4.12.0.1", False), (probe.VERSION, 1)):
        with pytest.raises(ValueError):
            probe.request(version, result)


@pytest.mark.parametrize("result", [True, False])
@pytest.mark.parametrize("mixed", [True, False])
def test_embedded_program_with_reused_buffers(tmp_path, monkeypatch, result, mixed):
    monkeypatch.chdir(tmp_path)
    request = probe.request(probe.VERSION, result)
    assert request["parameters"] == {"result": result}
    assert request["file_type"] == ("d3plot" if result else "keyword")
    assert request["outputs"] == [{"name": probe.NAME, "kind": "json"}]
    assert all(s not in request["code"] for s in ("Panel", "Triangle", "501", "305", "Type.BEAM", "Type.SOLID"))
    ref = sample(result)
    commands, buffer = [], []
    scalars = dict(num_solid_elements=0, num_beam_elements=int(mixed), num_tshell_elements=0, num_shell_elements=2)
    if result:
        scalars["num_active_elements"] = ref["num_active"]
    scalars.update({k: v for k, v in ref.items() if k.startswith("num_") or k == "current_state"})

    def get(key, **options):
        if key == "num_active_elements":
            assert options == {"type": "shell"} and commands == ["state 2"]
        if key in scalars:
            return scalars[key]
        assert not mixed, "A vector was requested before mixed-model refusal"
        if key == "part_name":
            return dict(ref["parts"])[options["id"]]
        if key == "element_connectivity":
            assert options["type"] == "shell"
            values = dict(ref["shells"])[options["id"]]
        elif key == "elemofpart_ids":
            assert options["type"] == 1
            values = dict(ref["members"])[options["id"]]
        elif key in ("node_x", "node_y", "node_z"):
            assert options == {"type": "node"}
            values = ref["coordinates"]["xyz".index(key[-1])]
        else:
            if key in ("active_elements_ids", "element_ids"):
                assert options == {"type": "shell"}
            values = {"node_ids": ref["node_ids"], "validpart_ids": [2, 1], "element_ids": [501, 305],
                      "state_times": [0., 1.], "active_elements_ids": [501]}[key]
        buffer[:] = values
        return buffer

    modules = {"json": json, "sys": SimpleNamespace(version_info=(3, 10)),
               "DataCenter": SimpleNamespace(get_data=get, Type=SimpleNamespace(SHELL="shell", NODE="node")),
               "LsPrePost": SimpleNamespace(execute_command=commands.append)}
    namespace = {"PARAMETERS": request["parameters"],
                 "__builtins__": dict(vars(builtins), __import__=lambda key, *args: modules[key])}
    if mixed:
        with pytest.raises(ValueError, match="num_beam_elements"):
            exec(request["code"], namespace)
        assert not commands and not (tmp_path / probe.NAME).exists()
    else:
        exec(request["code"], namespace)
        assert commands == (["state 2"] if result else [])
        assert compare(json.loads((tmp_path / probe.NAME).read_bytes()), result)["shells"] == 2


@pytest.fixture
def receipt(tmp_path, monkeypatch, request):
    """Genuine staged-receipt checks against synthetic JSON and inert text, never a process."""
    model, exe, config = (tmp_path / n for n in ("model.k", "binary.txt", "config"))
    for p in (model, exe, config):
        p.write_text(p.name)
    monkeypatch.setattr(probe, "EXE", digest(exe))
    native = Native(exe, config, probe.VERSION, digest(exe), digest(config))
    jid = "c" * 32
    folder = tmp_path / "jobs" / jid
    (folder / "native-config").mkdir(parents=True)
    result = getattr(request, "param", False)
    states = 2 if result else 0
    if result:
        source = tmp_path / "source"
        source.mkdir()
        for name in ("d3plot", "d3plot01"):
            (source / name).write_text(name)
            (folder / name).write_bytes((source / name).read_bytes())
        family = flow.plan_family(source / "d3plot").capture()
        sources = family.plan.paths
        inputs = dict(family=family)
    else:
        (folder / "input_data").write_bytes(model.read_bytes())
        sources = [model]
        inputs = dict(model=model)
    cfile = folder / "commands.cfile"
    open_cmd = nc.open_model("d3plot", "d3plot", openc=True) if result else nc.open_model("input_data")
    commands = ["new", open_cmd, nc.run_script("bootstrap.py"),
                nc.run_script("complete.scl", "scl"), "exit"]
    cfile.write_text("\n".join(commands))
    extra = ["state 2"] if result else []
    log = "\n".join([nc.run_script(cfile, "cfile", style="native"), *commands[:3], *extra, *commands[3:]])
    for name in ("lspost.msg", "native-echo.log"):
        (folder / name).write_text(log)
    req = probe.request(probe.VERSION, result)
    (folder / "program.py").write_text(req["code"])
    (folder / "bootstrap.py").write_text(python_wrapper(folder, [], req["parameters"]))
    (folder / "complete.txt").write_text(f"5 2 {states}\n")
    atomic_json(folder / "python-result.json", {"ok": True})
    contract = dict(program="program.py", source_sha256=digest(folder / "program.py"),
                    language="python", dependencies=[], outputs=req["outputs"], expected_counts={},
                    python_parameters=req["parameters"])
    token = contract["sha256"] = identity((folder / "program.py").read_bytes(), contract)
    atomic_json(folder / "contract.json", contract)
    path = folder / probe.NAME
    atomic_json(path, sample(result))
    job = JobResult(job_id=jid, operation="run_script", backend="lsprepost", status="succeeded",
                    artifacts=[Artifact(path=str(path), kind="json", verification="verified",
                                        sha256=digest(path), size_bytes=path.stat().st_size)],
                    data=dict(requested_source=req["code"], bundle_sha256=token, declared_contract_verified=True,
                              context="batch", python_result={"ok": True}, counts=dict(nodes=5, elements=2, states=states)))
    atomic_json(folder / "script-result.json", job.model_dump(mode="json"))
    cap = dict(version_source="file_version_resource", resource_conflict=False, resource_string_conflict=False,
               file_version=probe.VERSION, product_version=probe.VERSION, fixed_file_version=probe.VERSION)
    proc = dict(configuration=dict(source_modified=False, source_sha256=digest(config), source=str(config),
                                   directory=str(folder / "native-config")),
                capabilities=cap, pid=4721, returncode=0, timed_out=False, diagnostics=[], cwd=str(folder),
                graphics=False, process_isolation="windows_job", launch_mode="c",
                argv=[str(exe), f"c={cfile}", "-nographics"])
    engine = JobResult(job_id=jid, operation="execute_native_program", backend="lsprepost",
                       status="unverified", data=proc).model_dump(mode="json")
    atomic_json(folder / "engine-result.json", engine)
    record = dict(status="succeeded", action="execute_native_program", job_id=jid, inputs=[fingerprint(p) for p in sources],
                  parameters=dict(prepared_job_id="b"*32, sha256=token), executable=fingerprint(exe),
                  engine_result=engine, process=dict(proc, engine_status="unverified", engine_error=None))
    atomic_json(folder / "job.json", record)
    monkeypatch.setattr(probe.psutil, "pid_exists", lambda pid: False)
    return lambda: probe.observe(job, tmp_path, native, **inputs), folder


@pytest.mark.parametrize("receipt", [True, False], indirect=True)
def test_checked_receipt(receipt):
    collect, _ = receipt
    observation, proof = collect()
    assert observation[2] == {305: 2, 501: 1}
    assert proof["sha256"]["lspost.msg"] == proof["sha256"]["native-echo.log"]


@pytest.mark.parametrize("file", ["input_data", "program.py", "bootstrap.py", "commands.cfile", "lspost.msg",
                                  "native-echo.log", "complete.txt", "python-result.json", probe.NAME,
                                  "contract.json", "script-result.json", "job.json", "engine-result.json"])
def test_changed_receipt(receipt, file):
    collect, folder = receipt
    (folder / file).write_bytes(b"replaced")
    with pytest.raises(ValueError):
        collect()


@pytest.mark.parametrize("receipt", [True], indirect=True)
@pytest.mark.parametrize("member", ["d3plot", "d3plot01", "d3plot02"])
def test_wrong_staging(receipt, member):
    collect, folder = receipt
    (folder / member).write_bytes(b"wrong or additional member")
    with pytest.raises(ValueError, match="Native input"):
        collect()


def test_residual_process(receipt, monkeypatch):
    collect, _ = receipt
    monkeypatch.setattr(probe.psutil, "pid_exists", lambda pid: True)
    with pytest.raises(ValueError, match="cleanup"):
        collect()


@pytest.mark.parametrize("profile", ["full", "compact"])
def test_real_shell_preflight_dry_run(tmp_path, profile, monkeypatch):
    model, plot = pair(tmp_path / "in")
    output = tmp_path / "out"
    monkeypatch.setattr(probe, "request", lambda *args: pytest.fail("native request in dry run"))
    report = asyncio.run(flow.run(model, plot, output, profile=profile))
    assert report["status"] == "reader_only" and report["native_run"] is False
    assert report["reader_status"] == "partial" and report["unconfirmed_title_labels"] == [17, 83]
    assert report["last_state"]["parts"][0]["active_eids"] == [501]
    assert "observations" not in json.loads((output / "summary.json").read_bytes())


@pytest.mark.parametrize("damage", ["mix", "owner", "heading", "activity", "keyword", None])
def test_sequential_dispatch_only_after_validation(tmp_path, monkeypatch, damage):
    model, plot = pair(tmp_path / "in")
    output = tmp_path / "out"
    if damage == "mix":
        model.write_text(DECK.replace("*END", "*ELEMENT_SOLID\n5,1,1,2\n*END"))
    if damage == "owner":
        model.write_text(DECK.replace("305,2", "305,1"))
    if damage == "heading":
        model.write_text(DECK.replace("Triangle", "wrong"))
    monkeypatch.setenv("LSPP_CONFIG_SOURCE", "unused")
    calls = []
    native = SimpleNamespace(version=probe.VERSION, config_sha256="d"*64, exe_sha256=probe.EXE,
                             verify=lambda: None, executable=tmp_path / "unused")
    original, original_call = flow.opened, flow.call

    @asynccontextmanager
    async def session(inputs, folder, profile, executable):
        async with original(inputs, folder, profile, None) as (channel, _):
            yield channel, native

    async def call(channel, profile, operation, **args):
        if operation == "result_info":
            return await original_call(channel, profile, operation, **args)
        assert operation == "run_script"
        result = args["parameters"]["result"]
        assert args == dict(model=str(plot if result else model), **probe.request(probe.VERSION, result))
        calls.append(result)
        return JobResult(operation=operation, status="succeeded").model_dump(mode="json")

    def observe(job, work, native, *, family, model):
        result = family is not None
        record = sample(result)
        if damage == "keyword" and not result:
            record["members"] = [[1, [305]], [2, [501]]]
        if damage == "activity" and result:
            record["active"] = [305]
        return parse(record, result), dict(job_id=("a" if result else "b")*32,
                                           prepared=("c" if result else "d")*32, sha256={})

    monkeypatch.setattr(flow, "opened", session)
    monkeypatch.setattr(flow, "call", call)
    monkeypatch.setattr(flow, "_install", lambda *args: None)
    monkeypatch.setattr(flow, "_processes", lambda *args: set())
    monkeypatch.setattr(probe, "observe", observe)

    def invoke():
        return asyncio.run(flow.run(model, plot, output, native_executable=native.executable))

    if damage == "mix":
        with pytest.raises(ValueError, match="shell-only"):
            invoke()
    elif damage:
        with pytest.raises(ExceptionGroup) as error:
            invoke()
        assert error.group_contains(ValueError, match={"owner": "Part set", "heading": "title text",
                                                      "activity": "active shell", "keyword": "membership"}[damage])
    else:
        assert invoke()["status"] == "compared"
    assert calls == ([False, True] if damage in ("activity", None) else [False] if damage == "keyword" else [])
    assert (output / "summary.json").exists() == (damage is None)


def test_explicit_configuration(tmp_path, monkeypatch):
    monkeypatch.delenv("LSPP_CONFIG_SOURCE", raising=False)
    with pytest.raises(ValueError, match="LSPP_CONFIG_SOURCE"):
        asyncio.run(flow.run(*pair(tmp_path / "in"), tmp_path / "out", native_executable=tmp_path / "unused"))


@pytest.mark.parametrize("result", [False, True])
def test_offline_native_bundle_preparation(result, tmp_path):
    from ls_prepost_mcp.config import Settings
    from ls_prepost_mcp.service import Service

    req = probe.request(probe.VERSION, result)
    service = Service(Settings(tmp_path))
    job = service.prepare_native_program(req["language"], code=req["code"], outputs=req["outputs"],
                                         script_parameters=req["parameters"])
    folder = tmp_path / "jobs" / job["job_id"]
    contract = json.loads((folder / "contract.json").read_bytes())
    assert job["status"] == "prepared" and not (folder / "engine-result.json").exists()
    assert contract["outputs"] == req["outputs"] and contract["python_parameters"] == req["parameters"]
    assert contract["sha256"] == identity((folder / "program.py").read_bytes(), contract)
    assert (folder / "program.py").read_text() == probe.SCRIPT


@pytest.mark.parametrize("receipt", [True, False], indirect=True, ids=["result", "keyword"])
@pytest.mark.parametrize("diagnostic", [
    "Error: failed", "Error : cannot read registry", "*** ERROR : failed",
    "\t***\teRrOr\t: failed", "\ufeffError: failed", "  \ufeff ***Error : failed", "invalid command",
])
def test_matching_echo_files_reject_native_diagnostics(receipt, diagnostic):
    collect, folder = receipt
    log = (folder / "lspost.msg").read_text()

    def write_echo(line):
        raw = (log + "\n" + line).encode("utf-8-sig")
        for name in ("lspost.msg", "native-echo.log"):
            (folder / name).write_bytes(raw)

    write_echo("Summary Error : 0\n*** Error count: 0\nNo error: registry read")
    collect()
    write_echo(diagnostic)
    with pytest.raises(ValueError, match="Shell command echo differs"):
        collect()


@pytest.mark.parametrize("state_lines", [[], ["state 1"], ["state 2", "state 2"], ["state 2", "invalid command"]])
def test_result_echo_requires_exactly_one_valid_final_state(tmp_path, state_lines):
    cfile = tmp_path / "commands.cfile"
    commands = ["new", nc.open_model("d3plot", "d3plot", openc=True), nc.run_script("bootstrap.py"),
                nc.run_script("complete.scl", "scl"), "exit"]

    def check(extra):
        log = "\n".join([nc.run_script(cfile, "cfile", style="native"), *commands[:3], *extra, *commands[3:]])
        files = {"commands.cfile": "\n".join(commands).encode(), "lspost.msg": log.encode(),
                 "native-echo.log": log.encode()}
        probe.verify_echo(files.__getitem__, cfile, 2)

    check(["state 2"])
    with pytest.raises(ValueError, match="echo"):
        check(state_lines)


@pytest.mark.parametrize("key", ["version", "exe_sha256"])
def test_wrong_native_pin_stops_before_request(key, tmp_path, monkeypatch):
    monkeypatch.setenv("LSPP_CONFIG_SOURCE", str(tmp_path))
    fake = SimpleNamespace(executable=tmp_path, config=tmp_path, exe_sha256=probe.EXE, version=probe.VERSION,
                           verify=lambda: pytest.fail("Admitted wrong installation"))
    setattr(fake, key, "unverified")
    with pytest.raises(ValueError, match="413|4.13"):
        flow._install(fake, tmp_path)


def test_wrong_engine_job_even_when_record_and_sidecar_agree(receipt):
    collect, folder = receipt
    path = folder / "job.json"
    record = json.loads(path.read_bytes())
    record["engine_result"]["job_id"] = "a"*32
    atomic_json(path, record)
    atomic_json(folder / "engine-result.json", record["engine_result"])
    with pytest.raises(ValueError, match="engine execution"):
        collect()
