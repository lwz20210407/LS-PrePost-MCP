"""One Q01 inventory request. No installation, GUI or solver is used in these tests."""
import json
import sys
from types import SimpleNamespace

import pytest

from examples.workflows.inventory_calibration import write
from ls_prepost_mcp import inventory_checks, inventory_program, inventory_titles, result_overview
from ls_prepost_mcp.compact_server import CompactTools
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import Artifact, JobResult
from ls_prepost_mcp.fringe_validation import digest
from ls_prepost_mcp.jobs import atomic_json, fingerprint
from ls_prepost_mcp.native import commands as nc
from ls_prepost_mcp.native import versions
from ls_prepost_mcp.native_results import STRESS_KEYS
from ls_prepost_mcp.program_bundle import identity, python_wrapper
from ls_prepost_mcp.service import Service

REQUEST = dict(native_check=True, native_scope="inventory")


def test_inventory_opt_in_and_compact_discovery(tmp_path):
    service = Service(Settings(tmp_path))
    for kw in (dict(native_scope="inventory"), dict(native_check=1, native_scope="inventory"), dict(native_scope="all")):
        with pytest.raises(ValueError):
            service.result_info("d3plot", **kw)
    client = CompactTools(service)
    assert client.lspp_run_operation("result_info", dict(path="d3plot", **REQUEST), "direct", preview=True)["executed"] is False
    assert not service.jobs.list()


def test_inventory_budget_and_no_unreadable_hsv_probe():
    row = dict(count=5000, history_variables=0, deleted_at_last_state=0, header_extra_values_per_point=6)
    data = dict(states=2, parts=[], variables=["element_shell_is_alive"], elements=dict(shell=row))
    assert inventory_checks.request(data)["families"]["shell"]["fields"] == []
    data["variables"].extend(["element_shell_history_vars", "element_shell_stress"])
    for count, channels in ((5000, 64), (3, 65), (200001, 1), (1, 0)):
        row.update(count=count, history_variables=channels)
        with pytest.raises(ValueError):
            inventory_checks.request(data)


def _native_simulator(code, params, folder, monkeypatch, fault):
    """Independent nonconsecutive IDs in reverse order. Model-wide active lists include both families."""
    static = dict(num_states=3, state_times=[0., .01, .02], num_nodes=24, num_elements=6,
                  num_validparts=2, num_parts=2, validpart_ids=[80, 35], current_state=3,
                  num_solid_elements=3, num_shell_elements=3, num_beam_elements=0, num_tshell_elements=0,
                  num_active_elements=6, active_elements_ids=[11, 21, 31, 101, 201, 301])

    legacy = code != inventory_program.SCRIPT

    def get(key, **kw):
        if key in static:
            return static[key]
        if key == "part_name":
            assert not legacy, "4.10-4.12 cannot query part_name via the Python user ID"
            return {35: "cube", 80: "plate"}[kw["id"]]
        shell = kw["type"] == "SHELL"
        if key == "element_ids":
            return [31, 21, 11] if shell else [301, 201, 101]
        assert kw["ist"] == 3
        if key == "effective_plastic_strain":
            return [.5 if shell else .25]*3
        if key in STRESS_KEYS:
            return [0.]*3
        assert key in ("historyvar 1", "historyvar 2", "historyvar 3")
        channel = int(key[-1])
        return [103+channel+9*i+3*kw["ipt"] if shell else 18+channel+3*i for i in (2, 1, 0)]

    commands = []

    def execute(command):
        commands.append(command)
        if command == 'runscript "titles.scl"':
            assert legacy and (folder / "titles.scl").read_bytes() == inventory_titles.SCL.encode("ascii")
            # The SCL internal ordering differs from Python's list of valid user IDs.
            (folder / "titles.tsv").write_bytes(b"0\t35\t0\t0\tcube    \r\n1\t80\t1\t0\tplate    \r\n")

    fake = SimpleNamespace(get_data=get, Type=SimpleNamespace(SOLID="SOLID", SHELL="SHELL"),
                           Ipt=SimpleNamespace(MIDDLE=0, LOWER=1, UPPER=2))
    with monkeypatch.context() as context:
        context.setitem(sys.modules, "DataCenter", fake)
        context.setitem(sys.modules, "LsPrePost", SimpleNamespace(execute_command=execute))
        context.chdir(folder)
        exec(code, {"PARAMETERS": params, "__file__": str(folder / "program.py")})
    assert commands == (['runscript "titles.scl"', "state 3"] if legacy else ["state 3"])
    path = folder / "inventory.json"
    data = json.loads(path.read_bytes())
    shell = data["elements"]["shell"]
    if fault == "hsv":
        shell["fields"]["LOWER"]["historyvar 3"][2] = -.5
    elif fault == "stress":
        shell["fields"]["UPPER"]["stress_zx"][0] = 1
    elif fault == "plastic":
        del shell["fields"]["MIDDLE"]["effective_plastic_strain"]
    elif fault == "clock":
        data["times"][1] += .005
    elif fault == "parts":
        data["parts"][0]["title"] = "cube"
    elif fault == "ids":
        shell["ids"][0] = 1002
    elif fault == "active":
        data["active"][-1] = 1002
    elif fault == "duplicate":
        data["active"][-1] = 101
    elif fault == "legacy_titles":
        (folder / "titles.tsv").write_bytes(b"0\t35\t0\t0\tplate\n1\t80\t1\t0\tcube\n")
    elif fault == "extra_parts":
        data["parts"] = [{"id": 35, "title": "cube"}, {"id": 80, "title": "plate"}]
    atomic_json(path, data)
    return path


def _simulate(service, cfg, exe, source, monkeypatch, fault, *, language, code, model, file_type, outputs,
              parameters, version="4.13.0.1"):
    assert language == "python" and code == inventory_program.for_version(version)
    assert str(source) == model and file_type == "d3plot" and outputs == inventory_program.OUTPUTS
    folder, manifest = service.jobs.create("execute_native_program", {})
    (folder/"native-config").mkdir()
    members = sorted(source.parent.glob("d3plot*"))
    for p in members:
        (folder/p.name).write_bytes(p.read_bytes())
    out = _native_simulator(code, parameters, folder, monkeypatch, fault)
    program = folder / "program.py"
    program.write_text(code, encoding="utf8")
    contract = dict(language="python", dependencies=[], outputs=outputs,
                    python_parameters=parameters, expected_counts={}, source_sha256=digest(program))
    contract["sha256"] = identity(program.read_bytes(), contract)
    atomic_json(folder/"contract.json", contract)
    (folder/"bootstrap.py").write_text(python_wrapper(folder, [], parameters), encoding="utf8")
    commands = ["new", nc.open_model("d3plot", "d3plot", openc=True), nc.run_script("bootstrap.py"),
                nc.run_script("complete.scl", "scl"), "exit"]
    cfile = folder/"commands.cfile"
    cfile.write_text("\n".join(commands), encoding="utf8")
    echo = [nc.run_script(cfile, "cfile", style="native"), *commands[:3], "state 3", *commands[3:]]
    if versions.requires_scl_part_titles(version) and fault != "missing_echo":
        echo.insert(4, 'runscript "titles.scl"')
    for name in ("native-echo.log", "lspost.msg"):
        (folder/name).write_text("\n".join(echo), encoding="utf8")
    conf = dict(source=str(cfg), source_modified=False, source_sha256=digest(cfg), directory=str(folder/"native-config"))
    proc = dict(argv=[str(exe), "c="+str(cfile), "-nographics"], cwd=str(folder), launch_mode="c",
                pid=1, returncode=0, timed_out=False, graphics=False, configuration=conf, diagnostics=[],
                capabilities=dict(file_version=version, version_source="file_version_resource"))
    manifest.update(status="succeeded", inputs=[fingerprint(p) for p in members], executable=fingerprint(exe),
                    process=proc, parameters=dict(sha256=contract["sha256"]), engine_result=dict(job_id=folder.name))
    if fault == "other_input":
        manifest["inputs"][0]["path"] = str(cfg)
    atomic_json(folder/"job.json", manifest)
    atomic_json(folder/"engine-result.json", manifest["engine_result"])
    job = JobResult(operation="run_script", job_id=folder.name, status="succeeded", backend="lsprepost",
                    artifacts=(Artifact(path=str(out), kind="json", sha256=digest(out),
                                        size_bytes=out.stat().st_size, verification="verified"),),
                    data=dict(counts=dict(nodes=24, elements=6, states=3), requested_source=code, context="batch",
                              python_result={"ok": True}, declared_contract_verified=True,
                              bundle_sha256=contract["sha256"]))
    atomic_json(folder/"script-result.json", job.model_dump(mode="json"))
    if fault == "sibling":
        source.with_name("glstat").write_text("changed", encoding="ascii")
    elif fault == "source":
        source.write_bytes(b"changed")
    elif fault == "family":
        source.with_name("d3plot77").write_bytes(b"unexpected continuation")
    elif fault == "config":
        cfg.write_bytes(b"changed")
    elif fault in ("inventory.json", "program.py", "native-echo.log", "d3plot", "engine-result.json",
                   "titles.scl", "titles.tsv"):
        (folder/fault).write_bytes(b"changed")
    return job.model_dump(mode="json")


@pytest.mark.parametrize("fault", [
    None, "unconfirmed", "times_file", "hsv", "stress", "plastic", "parts", "ids", "duplicate", "clock", "active",
    "source", "sibling", "family", "other_input", "config", "inventory.json", "program.py", "native-echo.log",
    "d3plot", "engine-result.json",
])
def test_one_call_complete_inventory_and_evidence_failures(tmp_path, monkeypatch, fault):
    pytest.importorskip("lasso.dyna")
    source = write(tmp_path / "source")
    cfg, exe = tmp_path/"config", tmp_path/"fixture.exe"
    cfg.write_bytes(b"initialized")
    exe.write_bytes(b"offline only")
    monkeypatch.setenv("LSPP_CONFIG_SOURCE", str(cfg))
    monkeypatch.setattr(versions, "read_version_resource", lambda _: dict(
        file_version="4.13.0.1", product_version="4.13.0.1", product_name="LS-PrePost"))
    if fault == "times_file":
        monkeypatch.setattr(result_overview, "INLINE_TIME_LIMIT", 2)
    if fault == "unconfirmed":
        from ls_prepost_mcp.domain.results import lasso_backend as lb

        original = lb.overview

        def unconfirmed(path):
            data = original(path)
            data.update(part_id_scope="unconfirmed_title_ids", part_title_mapping="unconfirmed",
                        parts=[{"id": 1, "title": None}, {"id": 2, "title": None}])
            return data

        monkeypatch.setattr(lb, "overview", unconfirmed)
    service = Service(Settings(tmp_path/"work", exe, allowed_roots=(source.parent,)))
    calls = []

    def run(**kw):
        calls.append(kw)
        return _simulate(service, cfg, exe, source, monkeypatch, fault, **kw)

    monkeypatch.setattr(service, "run_script", run)
    result = service.result_info(str(source), **REQUEST)
    assert len(calls) == 1, result["error"]
    main = service.jobs.get(result["job_id"])
    assert main["result"] == result
    if fault not in (None, "times_file", "unconfirmed"):
        assert result["status"] == "failed" and not result["data"] and not result["artifacts"]
        assert result["error"]["jobs"] == main["jobs"]
        return
    assert result["status"] == ("partial" if fault == "unconfirmed" else "succeeded"), result["error"]
    values = result["data"]
    proof = values["inventory"]
    assert proof["parts"]["confirmed"] is (fault != "unconfirmed")
    assert proof["native"]["job_id"] == main["jobs"]["native"]
    assert proof["reader_job_id"] == main["jobs"]["reader"]
    assert proof["nodes"] == 24 and values["states"] == 3 and values["comparison"]["times_equal"]
    shell = proof["elements"]["shell"]
    assert shell["history_variables"] == 3 and shell["compared_values"] == 90
    assert proof["elements"]["solid"]["compared_values"] == 30
    for index, selector in enumerate(("MIDDLE", "LOWER", "UPPER"), 1):
        row = shell["selectors"][selector]
        assert row["common_stress_points"] == [1, 2, 3]
        for i in (1, 2, 3):
            assert row["fields"][f"historyvar {i}"]["matches"] == [index]
    if fault == "times_file":
        assert values["times"] is values["lsprepost"]["times"] is None and len(result["artifacts"]) == 1
    else:
        assert len(values["times"]) == len(values["lsprepost"]["times"]) == 3


@pytest.mark.parametrize("version", ["4.10.0.1", "4.11.0.1", "4.12.0.1", "4.13.0.1", "4.14.0.1"])
def test_bound_build_selects_a_single_title_path_and_preserves_user_ids(tmp_path, monkeypatch, version):
    legacy = version in ("4.10.0.1", "4.11.0.1", "4.12.0.1")
    job = _title_call(tmp_path, monkeypatch, version, None)
    assert job["status"] == "succeeded", job["error"]
    proof = job["data"]["inventory"]
    assert proof["parts"]["confirmed"] is True
    native = proof["native"]
    assert native["file_version"] == version
    assert ("titles.tsv" in native["sha256"]) == ("titles.scl" in native["sha256"]) == legacy
    assert native["title_source"] == (
        "SCLGetDataCenterString.internal_id_round_trip" if legacy else "DataCenter.part_name_by_user_id")


@pytest.mark.parametrize("fault", ["titles.tsv", "titles.scl", "legacy_titles", "extra_parts", "missing_echo"])
def test_legacy_title_readback_is_mandatory_and_cannot_be_replaced(tmp_path, monkeypatch, fault):
    job = _title_call(tmp_path, monkeypatch, "4.10.0.1", fault)
    assert job["status"] == "failed" and not job["data"] and not job["artifacts"]
    assert job["error"]["stage"] == ("comparison" if fault == "legacy_titles" else "native")


def _title_call(tmp_path, monkeypatch, version, fault):
    pytest.importorskip("lasso.dyna")
    source = write(tmp_path / "source")
    cfg, exe = tmp_path / "config", tmp_path / "fixture.exe"
    cfg.write_bytes(b"initialized")
    exe.write_bytes(b"offline only")
    monkeypatch.setenv("LSPP_CONFIG_SOURCE", str(cfg))
    monkeypatch.setattr(versions, "read_version_resource", lambda _: dict(
        file_version=version, product_version=version, product_name="LS-PrePost"))
    service = Service(Settings(tmp_path / "work", exe, allowed_roots=(source.parent,)))
    calls = []

    def run(**kw):
        calls.append(kw)
        return _simulate(service, cfg, exe, source, monkeypatch, fault, version=version, **kw)

    monkeypatch.setattr(service, "run_script", run)
    result = service.result_info(str(source), **REQUEST)
    assert len(calls) == 1, result.get("error")
    return result


@pytest.mark.parametrize("bad", [
    b"0\t35\t0\t0\tcube\n", b"1\t80\t0\t0\tplate\n", b"1\t80\t1\t1\tplate\n",
    b"1\t80\t1\t0\tplate", b"1\t80\t1\t0\t\xff\n", b"1\t80\t1\t0\tplate\x01\n",
    b"1\t35\t1\t0\tplate\n", b"1\t81\t1\t0\tplate\n", b"1\t80\t1\t0\tp\tlate\n",
])
def test_reject_ambiguous_corrupt_or_incomplete_title_record(bad):
    with pytest.raises(ValueError):
        inventory_titles.parse(b"0\t35\t0\t0\tcube\n" + bad, [80, 35], 2)
