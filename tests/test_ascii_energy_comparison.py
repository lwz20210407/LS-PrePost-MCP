"""Q12 check_energy. A local double supplies native job files. No process is launched."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from ls_prepost_mcp import native_ascii_energy as native
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.fringe_validation import digest
from ls_prepost_mcp.jobs import atomic_json
from ls_prepost_mcp.native import commands as nc
from ls_prepost_mcp.program_bundle import identity
from ls_prepost_mcp.service import Service

# A missing printed column stays absent. A recorded but unsupported column stays outside the comparison.
TEXT = """GLSTAT local control
 time....................... 0.00000E+00
 total energy............... 1.00000E+00
 internal energy............ 1.00000E+00
 external work.............. 0.00000E+00
 eroded internal energy..... 0.00000E+00
 drilling energy............ 0.00000E+00
 time....................... 1.00000E+00
 total energy............... 3.00000E+00
 internal energy............ 2.00000E+00
 external work.............. 1.25000E+00
 eroded internal energy..... 2.50000E-01
 drilling energy............ 1.00000E-01
"""
LABELS = {2: ("Internal Energy", 1, 2), 3: ("Total Energy", 1, 3),
          9: ("External Work", 0, 1.25), 11: ("Eroded IE", 0, 0.25)}


def controlled_response(state, language, code, outputs, dependencies):
    """Model two renderings of the same channel and a regular noninteractive native transcript."""
    service, src, exe, conf = state.service, state.source, state.exe, state.config
    assert language == "cfile" and dependencies == [dict(name="glstat", path=str(src), sha256=digest(src))]
    assert len(outputs) == 8
    folder, manifest = service.jobs.create("execute_native_program", {})
    state.calls.append(folder)
    cfg = folder / "native-config"
    cfg.mkdir()
    (cfg / "lsppconf").write_bytes(conf.read_bytes())
    (folder / "glstat").write_bytes(src.read_bytes())
    content = code.encode()
    (folder / "program.cfile").write_bytes(content)
    dependency = dict(name="glstat", source=str(src), size=src.stat().st_size, sha256=digest(src))
    contract = dict(language=language, source_sha256=digest(folder / "program.cfile"),
                    expected_counts={}, outputs=outputs, dependencies=[dependency])
    token = contract["sha256"] = identity(content, contract)
    atomic_json(folder / "contract.json", contract)
    commands = ["new", *code.splitlines(), nc.run_script("complete.scl", "scl"), "exit"]
    cfile = folder / "commands.cfile"
    cfile.write_bytes("\n".join(commands).encode())
    echo = [nc.run_script(cfile, "cfile", style="native")]
    for line in commands:
        echo.append(line)
        if line.startswith("xyplot "):
            echo.append("Writing XY data to file: " + line.split('"')[1])
    for name in ("lspost.msg", "native-echo.log"):
        (folder / name).write_bytes("\n".join(echo).encode())
    for i, (name, first, last) in LABELS.items():
        xy = f"2\n{0:.10e} {first:.10e}\n{1:.10e} {last:.10e}\n"
        csv = f"control,{name}\nTime,{name},\n{0:.10e},{first:.10e},\n{1:.10e},{last:.10e},\n"
        (folder / f"gl{i}.xy").write_bytes(xy.encode())
        (folder / f"gl{i}.csv").write_bytes(csv.encode())
    process = dict(configuration=dict(source_modified=False, directory=str(cfg), source=str(conf),
                                      source_sha256=digest(conf)), returncode=0, graphics=False,
                   timed_out=False, diagnostics=[], launch_mode="c", argv=[str(exe), f"c={cfile}", "-nographics"],
                   cwd=str(folder), pid=101, capabilities=dict(file_version="4.13.0.1"))
    if state.mutate:
        state.mutate(folder, process)
    manifest.update(status="succeeded", process=process, executable=dict(path=str(exe)), parameters=dict(sha256=token))
    atomic_json(folder / "job.json", manifest)
    files = [folder / a["name"] for a in outputs]
    data = dict(context="batch", language=language, requested_source=code, rendered_source=code,
                dependency_count=1, diagnostics=[], declared_contract_verified=True, bundle_sha256=token,
                native_echo=dict(errors=[], decoding_lossy=False))
    artifacts = [dict(path=str(p), verification="verified", kind="text", sha256=digest(p),
                      size_bytes=p.stat().st_size) for p in files]
    reply = JobResult(job_id=folder.name, status="succeeded", backend="lsprepost", operation="run_script",
                      data=data, artifacts=artifacts).model_dump(mode="json")
    atomic_json(folder / "script-result.json", reply)
    return reply


@pytest.fixture
def case(tmp_path, monkeypatch):
    src, exe, cfg = (tmp_path / name for name in ("example.glstat", "stub", "lsppconf"))
    src.write_text(TEXT, encoding="ascii")
    exe.write_bytes(b"only an identity")
    cfg.write_bytes(b"placeholder")
    service = Service(Settings(tmp_path / "work", exe, (tmp_path,)))
    state = SimpleNamespace(service=service, source=src, exe=exe, config=cfg, calls=[], mutate=None)
    monkeypatch.setenv("LSPP_CONFIG_SOURCE", str(cfg))
    monkeypatch.setattr(Settings, "native_executable", lambda self: exe)
    monkeypatch.setattr(native, "require_capability", lambda *a: {
        "file_version": "4.13.0.1", "version_source": "file_version_resource"})
    monkeypatch.setattr(service, "run_script", lambda **kw: controlled_response(state, **kw))
    return state


def submit(case, **options):
    args = dict(path=str(case.source), units="declared", include_parts=False, native_check=True)
    result = case.service.check_energy(**{**args, **options})
    if result["job_id"]:
        manifest = case.service.jobs.get(result["job_id"])
        assert manifest["result"] == result
        if case.calls:
            assert manifest["native_jobs"] == [case.calls[-1].name]
    return result


def rejected(result, reason):
    assert result["status"] == "failed" and not result["data"] and not result["artifacts"]
    assert reason.lower() in result["error"]["message"].lower(), result


def test_opt_in_preserves_host_energy_and_does_not_supply_missing_values(case):
    host = submit(case, native_check=False)
    assert not case.calls and host["status"] == "succeeded"
    result = submit(case)
    assert result["status"] == "succeeded", result.get("error")
    assert len(case.calls) == 1
    data = result["data"]
    assert data["passed"] is None and data["energy_budget"]["final_eroded_energy"] is None
    assert data["balance_residual"]["final_residual"] == 0.75
    assert data["input_identity_policy"] == "full SHA256"
    assert result["artifacts"][0]["sha256"] == host["artifacts"][0]["sha256"]
    assert result["checks"][0]["name"] == "native_ascii_glstat_energy_subset"
    native = data["native_comparison"]
    assert native["status"] == "verified_subset" and native["series_count"] == 4 and native["sample_count"] == 8
    branch = native["branches"]["glstat"]
    assert branch["stored_components_not_compared"] == ["drilling_energy"]
    assert branch["components"] == ["internal_energy", "total_energy", "external_work", "eroded_internal_energy"]
    assert native["jobs"][0]["curves"]["eroded_internal_energy"]["nonzero"] == 1
    assert json.loads(Path(result["artifacts"][-1]["path"]).read_bytes()) == data


def test_explicit_threshold_failure_is_distinct_from_agreeing_native_columns(case):
    result = submit(case, input_format="ascii", residual_ratio_limit=0.1)
    assert result["status"] == "succeeded" and result["data"]["passed"] is False
    assert result["checks"][0]["status"] == "passed"


@pytest.mark.parametrize(("change", "reason"), [
    (lambda f, p: (f / "gl11.csv").write_bytes((f / "gl11.csv").read_bytes().replace(b"IE", b"KE")), "identity"),
    (lambda f, p: (f / "gl2.xy").write_bytes((f / "gl2.xy").read_bytes().replace(b"2.0", b"5.0")), "sample 2"),
    (lambda f, p: (f / "gl3.csv").write_bytes(b""), "sample count"),
    (lambda f, p: (f / "lspost.msg").write_bytes(b"unrelated"), "echo"),
    (lambda f, p: (f / "glstat").write_bytes(b"other input"), "bundle"),
    (lambda f, p: p.update(returncode=1), "process"),
    (lambda f, p: p["configuration"].update(source_modified=True), "configuration"),
    (lambda f, p: p["capabilities"].update(file_version="4.14.0.1"), "changed during"),
])
def test_mismatch_never_publishes_a_successful_host_report(case, change, reason):
    case.mutate = change
    result = submit(case)
    rejected(result, reason)
    assert len(case.calls) == 1
    assert not (case.calls[0].parent / result["job_id"] / "energy_balance.csv").exists()


def test_unsupported_inputs_do_not_schedule_any_native_job(case):
    rejected(submit(case, include_parts=True), "ASCII GLSTAT")
    rejected(submit(case, native_check=1), "Boolean")
    with case.service._native_context.using(object()):
        rejected(submit(case), "direct batch")
    case.source.write_text(TEXT.replace(" external work.............. 1.25000E+00\n", ""), encoding="ascii")
    rejected(submit(case), "external_work")
    case.source.write_text(TEXT.replace("1.00000E+00\n total", "0.00000E+00\n total"), encoding="ascii")
    rejected(submit(case), "increasing")
    assert not case.calls
