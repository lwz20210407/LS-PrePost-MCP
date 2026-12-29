"""P06 native Contact Check via full/compact MCP. Native jobs require explicit opt-in."""

import asyncio
import hashlib
import json
from pathlib import Path

import pytest

from examples.workflows import contact_readback as fixed
from examples.workflows.engineering_request import call, connect
from examples.workflows.fixture_roundtrip import fixture
from ls_prepost_mcp.automation import contact_check as c
from ls_prepost_mcp.automation.recipes import ROOT, load_recipe
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import Artifact, JobResult
from ls_prepost_mcp.core.script_parameters import render_cfile
from ls_prepost_mcp.jobs import atomic_json, fingerprint
from ls_prepost_mcp.native import commands as nc
from ls_prepost_mcp.service import Service

FAMILIES = ("parts", "nodes", "eroding", "part_sets", "segment_sets")
FORMS = {
    "nodes": ("node_set", "master_part", 1, 1, 4, 3, 17),
    "parts": ("slave_part", "master_part", 2, 1, 3, 3, 19),
    "eroding": ("slave_part", "master_part", 2, 1, 3, 3, 19),
    "part_sets": ("slave_part_set", "master_part_set", 1, 2, 2, 2, 19),
    "segment_sets": ("slave_segment_set", "master_segment_set", 1, 2, 0, 0, 19),
}
RENUMBER = [dict(op="renumber", kind="part", mapping={"1": 21, "2": 42})]
TRANSLATE = [dict(op="transform_nodes", selector=dict(entity_type="node", predicate=dict(kind="parts", ids=[42])),
                  translate=[0, 0, -1.4])]


def inputs(kind):
    actions = []
    if kind == "nodes":
        actions.append(dict(op="create_set", kind="node", sid=31, ids=fixed.NODES))
    action = fixed.contact("nodes" if kind == "nodes" else "surface")
    action.update(a=dict(node_set=31) if kind == "nodes" else dict(part=42), b=dict(part=21))
    params = dict(node_set=31, master_part=21) if kind == "nodes" else dict(slave_part=42, master_part=21)
    if kind == "eroding":
        action.update(recipe="eroding_surface_to_surface")
    if kind in ("part_sets", "segment_sets"):
        set_kind = "part" if kind == "part_sets" else "segment"
        key_a, key_b = FORMS[kind][:2]
        for sid, pid in ((71, 42), (83, 21)):
            members = dict(ids=[pid]) if set_kind == "part" else dict(select=dict(parts=[pid]))
            actions.append(dict(op="create_set", kind=set_kind, sid=sid, **members))
        action.update(a={set_kind + "_set": 71}, b={set_kind + "_set": 83})
        params = {key_a: 71, key_b: 83}
    return "contact_check_" + kind, params, [*actions, action]


def script(kind):
    recipe, values, _ = inputs(kind)
    spec, program, *_ = load_recipe(ROOT / recipe / "recipe.yaml")
    assert spec.id == recipe and spec.task_id == "P06" and spec.input_kind == "keyword"
    assert spec.requires_model and spec.contexts == ["batch"] and spec.channel == "cfile"
    assert spec.l2_case == f"tests/test_contact_check_recipe.py::test_contact_check_native[{kind}]"
    return render_cfile(program, values)


@pytest.mark.parametrize("kind", FAMILIES)
def test_contact_recipe_reproduces_reviewed_program_and_rejects_unknown_ids_before_execution(tmp_path, kind, monkeypatch):
    recipe, params, _ = inputs(kind)
    _, template, *_ = load_recipe(ROOT / recipe / "recipe.yaml")
    key_a, key_b, a, b, ta, tb, code = FORMS[kind]
    original = {key_a: a, key_b: b}
    command = f"inipene check contact {a} {b} {ta} {tb} 0 0 1 1 2 0 1 {code} 0 1.025 0 -1 0 0 0 0 1"
    if kind in ("nodes", "parts"):
        assert command == fixed.CHECKS["nodes" if kind == "nodes" else "surface"]
    assert render_cfile(template, original).splitlines() == [*c.SETUP, command]
    assert c.recipe_for(c.FAMILIES[recipe].keyword, ta, tb) == (recipe, key_a, key_b)
    service = Service(Settings(tmp_path))
    row, = service.find_recipe(recipe, task_id="P06", include_candidates=True, limit=1)
    assert row["reference"] == recipe
    monkeypatch.setattr(service, "run_script", lambda *a, **kw: pytest.fail("Preflight must reject"))
    bad = [dict(params, **{key: v}) for key in (key_a, key_b) for v in (False, 0, "1", -1, 1.1)]
    for values in (dict(params, fix=True), {}, *bad):
        with pytest.raises(ValueError):
            service.run_recipe(recipe, values, model="unopened.k")
    for options in (dict(launch_mode="runc"), dict(file_type="d3plot"), dict(session_id="invalid")):
        with pytest.raises(ValueError):
            service.run_recipe(recipe, params, model="unopened.k", **options)


def native_log(commands, count, dump):
    lines = [commands[0], commands[1], *commands[1:], f"{count} nodes to surface penetrations for contact 1"]
    if count:
        lines.append("Largest penetration. dist.: 0.400000")
    if dump:
        lines.extend([c.DUMP, f"{count} penetrating nodes written to file: {c.REPORT}"])
    return "\n".join([*lines, c.COMPLETE, "exit"]) + "\n"


@pytest.mark.parametrize("edit", [
    ("10 nodes", "9 nodes"), ("contact 1\n", "contact 2\n"), ("10 penetrating", "9 penetrating"),
    ("Largest penetration", "No penetration"), ("0.400000", "nan"), ("0.400000", "0.000000"),
    (c.DUMP, c.DUMP + "\n" + c.DUMP), ("exit", "Warning - Missing part\nexit"), ("exit", ""),
    ("exit", "0 nodes to surface penetrations for contact 1\nexit"), ("selectentity getalllabel\n", ""),
    ("displayentity Contact General on 1", "displayentity Contact General on 2"),
])
def test_native_log_rejects_amended_counts_ids_and_diagnostics(edit):
    commands = script("parts").splitlines()
    clean = native_log(commands, 10, True)
    assert c.parse_log(clean, commands, dump=True) == (10, .4)
    assert edit[0] in clean
    with pytest.raises(ValueError):
        c.parse_log(clean.replace(*edit), commands, dump=True)


def test_zero_requires_explicit_count_no_peak_and_no_dump():
    commands = script("nodes").splitlines()
    log = native_log(commands, 0, False)
    assert c.parse_log(log, commands, dump=False) == (0, 0)
    for text in (log.replace("0 nodes to surface penetrations for contact 1\n", ""),
                 log.replace(c.COMPLETE, "Largest penetration. dist.: 0.400000\n" + c.COMPLETE),
                 log.replace(c.COMPLETE, c.DUMP + "\n" + c.COMPLETE)):
        with pytest.raises(ValueError):
            c.parse_log(text, commands, dump=False)


@pytest.mark.parametrize("bad", [
    "0 0.000000 0.000000 0.400000", "101 0.000000 0.000000 0.400000", "38 nan 0.000000 0.400000",
    "38 0.000000 0.000000 -0.400000 extra", "38 0.000000 0.000000 0.600000", "38 0.000000 0.000000 0.000000",
    "99 0.000000 0.000000 0.400000", "",
])
def test_vector_membership_resolution_uniqueness_and_maximum(bad):
    plan = c.Input(Path("input.k"), {}, {}, c.FAMILIES["contact_check_parts"][0], {101}, {38}, {}, [])
    row = "101 0.000000 -0.240000 -0.320000\n"
    text = row + "38 0.000000 0.000000 0.400000"
    first, last = c.parse_vectors(text, plan, 2, .4)
    assert first["side"] == "A" and first["depth"] == pytest.approx(.4)
    assert last["side"] == "B" and last["node"] == 38
    with pytest.raises(ValueError):
        c.parse_vectors(row + bad, plan, 2, .4)
    plan.keyword = c.FAMILIES["contact_check_nodes"][0]
    with pytest.raises(ValueError):
        c.parse_vectors(text, plan, 2, .4)


@pytest.fixture(scope="module")
def models(tmp_path_factory):
    pytest.importorskip("ansys.dyna.core")
    root = tmp_path_factory.mktemp("contact-setup")
    service = Service(Settings(root))
    model = root / "impact.k"
    model.write_bytes(fixture())
    numbered = service.mesh_ops(str(model), RENUMBER)
    assert numbered["status"] == "succeeded", numbered["error"]
    samples = {}
    for kind in FAMILIES:
        _, _, items = inputs(kind)
        new = service.create_entities(numbered["data"]["main"], items)
        assert new["status"] == "succeeded", new["error"]
        moved = service.mesh_ops(new["data"]["main"], TRANSLATE)
        assert moved["status"] == "succeeded", moved["error"]
        samples[kind] = tuple(Path(v["data"]["main"]).read_bytes() for v in (new, moved))
    return samples


@pytest.mark.parametrize("kind", FAMILIES)
def test_preflight_is_bound_to_both_sides_and_recognizes_non_fixture_ids(tmp_path, models, kind):
    service = Service(Settings(tmp_path))
    model = tmp_path / "source.k"
    recipe, params, _ = inputs(kind)
    for shifted, raw in enumerate(models[kind]):
        model.write_bytes(raw)
        plan = c.prepare(service, recipe, str(model), params, script(kind))
        assert plan.host["complete"] and plan.counts == dict(nodes=77, elements=24, states=1)
        assert sorted(v["node"] for v in plan.host["candidates"]) == (fixed.NODES if shifted else [])
        assert set(fixed.NODES) <= plan.slave and 38 in plan.master and model.read_bytes() == raw
        if kind != "nodes":
            assert plan.reverse_host["direction"] == "B_to_A" and not plan.reverse_host["complete"]
            assert plan.reverse_host["coverage"] == dict(slave_nodes=50, nearest_feature_evaluated=18,
                                                          unsearched_slave_nodes=32)
            assert [v["node"] for v in plan.reverse_host["candidates"]] == ([38] if shifted else [])
        else:
            assert plan.reverse_host is None
    for changed in (dict(params, **{key: 30}) for key in params):
        _, template, *_ = load_recipe(ROOT / recipe / "recipe.yaml")
        with pytest.raises(ValueError, match="IDs"):
            c.prepare(service, recipe, str(model), changed, render_cfile(template, changed))
    with pytest.raises(ValueError, match="program"):
        c.prepare(service, recipe, str(model), params, script(kind) + "\nexit")
    other = "parts" if kind == "nodes" else "nodes"
    other_recipe, other_params, _ = inputs(other)
    with pytest.raises(ValueError):
        c.prepare(service, other_recipe, str(model), other_params, script(other))


def fake_native(service, model, code, outputs, counts, fault):
    folder, manifest = service.jobs.create("execute_native_program", {})
    token = hashlib.sha256(code.encode()).hexdigest()
    contract = dict(language="cfile", program="program.cfile", source_sha256=token, dependencies=[],
                    script_references={"program.cfile": []}, outputs=outputs, expected_counts=counts, sha256=token)
    atomic_json(folder / "contract.json", contract)
    (folder / "program.cfile").write_bytes(code.encode())
    (folder / "input_data").write_bytes(model.read_bytes())
    (folder / "complete.txt").write_bytes(b"77 24 1\n")
    commands = code.splitlines()
    echoes = ["new", nc.open_model("input_data"), *commands[:2], *commands[1:], c.COMPLETE, "exit"]
    (folder / "lspost.cfile").write_bytes("\n".join(echoes).encode())
    count = 0 if fault in ("gap", "stale") else 10
    if outputs and fault == "repeat":
        count = 9
    log = native_log(commands[:-1] if outputs else commands, count, bool(outputs)).encode()
    (folder / "lspost.msg").write_bytes(log)
    log_path = folder / "native-echo.log"
    log_path.write_bytes(log)
    receipt = Artifact(path=str(log_path), kind="native_log", sha256=hashlib.sha256(log).hexdigest(),
                       size_bytes=len(log), verification="verified")
    data = dict(counts=counts, bundle_sha256=token, declared_contract_verified=True)
    proc = dict(pid=50, timed_out=False, graphics=False, configuration=dict(source_modified=False),
                diagnostics=[], returncode=0, engine_error=None, launch_mode="c", argv=["-nographics"],
                capabilities=dict(file_version="4.13.0.1"))
    manifest.update(job_directory=str(folder), backend="lsprepost", native_channel="cfile", status="succeeded",
                    process=proc, inputs=[fingerprint(model)], executable=fingerprint(service.settings.native_executable()),
                    data=data, parameters=dict(sha256=token))
    artifacts = []
    if outputs or fault == "stale":
        rows = "".join(f"{n} 0.000000 0.000000 -0.400000\n" for n in [38, *fixed.NODES][-max(1, count):])
        out = folder / c.REPORT
        out.write_bytes(rows.encode())
        item = fingerprint(out)
        manifest["artifacts"] = [dict(item, kind="text", validated=True)]
        artifacts.append(Artifact(path=str(out), kind="text", size_bytes=item["size"], sha256=item["sha256"],
                                  verification="verified"))
    if outputs and fault == "config":
        proc["configuration"]["source_modified"] = True
    elif outputs and fault == "model":
        model.write_bytes(b"modified")
    elif outputs and fault not in (None, "repeat"):
        (folder / fault).write_bytes(b"modified")
    atomic_json(folder / "job.json", manifest)
    return JobResult(operation="run_script", backend="lsprepost", job_id=folder.name, status="succeeded",
                     artifacts=artifacts, evidence=[receipt], data=dict(data, native_echo=dict(decoding_lossy=False)))


@pytest.mark.parametrize("fault", [
    None, "gap", "stale", "repeat", "config", "model", "input_data", "contract.json", "program.cfile",
    "complete.txt", "lspost.cfile", "lspost.msg", "native-echo.log", c.REPORT,
])
def test_contact_recipe_serial_count_then_positive_only_dump(tmp_path, models, monkeypatch, fault):
    service = Service(Settings(tmp_path))
    path = tmp_path / "source.k"
    path.write_bytes(models["parts"][int(fault not in ("gap", "stale"))])
    recipe, params, _ = inputs("parts")
    monkeypatch.setattr(Settings, "native_executable", lambda self: Path(__file__).resolve())
    calls = []

    def execute(language, code, *, model, outputs, expected_counts):
        calls.append(code)
        assert language == "cfile" and Path(model) == path and bool(outputs) == (len(calls) == 2)
        return fake_native(service, path, code, outputs, expected_counts, fault)

    monkeypatch.setattr(service, "run_script", execute)
    result = JobResult.model_validate(service.run_recipe(recipe, params, model=str(path)))
    assert len(calls) == (1 if fault in ("gap", "stale") else 2)
    assert c.DUMP not in calls[0] and (len(calls) == 1 or calls[1] == calls[0] + c.DUMP + "\n")
    if fault in (None, "gap"):
        assert result.execution_accepted and result.check_status == ("passed" if fault else "failed")
        row = result.data["contact_check"]
        assert row["native_count"] == (0 if fault else 10)
        if not fault:
            assert [p["peak_token"] for p in row["passes"]] == ["0.400000", "0.400000"]
        assert row["side_counts"] == (dict(A=0, B=0) if fault else dict(A=9, B=1))
        assert row["read_only"] and not row["repair_performed"] and not row["solver_validated"]
        assert not row["comparison_a_to_b"]["host_only"] and len(result.evidence) == len(calls)
    else:
        assert result.status == "failed" and "contact_check" not in result.data
        assert all(a.verification == "unverified" for a in result.artifacts)


async def exercise(root, kind, executable, *, via_check=False, identifier=None, erosop=False):
    work = root / "work"
    work.mkdir()
    source = work / "input.k"
    source.write_bytes(fixture())
    profile = "full" if kind in ("parts", "eroding", "segment_sets") else "compact"
    if via_check:
        profile = "compact" if profile == "full" else "full"
    recipe, params, items = inputs(kind)
    if identifier:
        items[-1].update(cid=17, title="Impact")
    if erosop:
        assert kind == "eroding"
        items[-1]["params"]["erosop"] = 1
    async with connect(work, profile, executable) as session:
        found, = await call(session, profile, "find_recipe", query=recipe, task_id="P06", limit=1, include_candidates=True)
        assert found["reference"] == recipe
        numbered = await call(session, profile, "mesh_ops", model=str(source), operations=RENUMBER)
        base = await call(session, profile, "create_entities", model=numbered["data"]["main"], entities=items)
        moved = await call(session, profile, "mesh_ops", model=base["data"]["main"], operations=TRANSLATE)
        for result in (numbered, base, moved):
            assert JobResult.model_validate(result).check_status == "passed"
        for shifted, result in enumerate((base, moved)):
            path = Path(result["data"]["main"])
            raw = path.read_bytes()
            if identifier:
                card = (c.FAMILIES[recipe].keyword + "_ID").encode()
                assert raw.count(card) == 1
                if identifier == "TITLE":
                    # Preserve both outputs from create_entities and mesh_ops as written.
                    path = work / f"title-{shifted}.k"
                    raw = raw.replace(card, card[:-2] + b"TITLE")
                    path.write_bytes(raw)
            if via_check:
                reply = await call(session, profile, "check_model", model=str(path), native_contact=True)
            else:
                reply = await call(session, profile, "run_recipe", recipe=recipe, model=str(path), parameters=params)
            atomic_json(root / ("overlap.json" if shifted else "gap.json"), reply)
            job = JobResult.model_validate(reply)
            assert job.execution_accepted, job.error
            assert job.check_status == ("failed" if shifted else "passed")
            row = job.data["contact_check"]
            assert row["model_sha256"] == hashlib.sha256(raw).hexdigest() and path.read_bytes() == raw
            assert row["native_count"] == (9 + int(kind != "nodes") if shifted else 0)
            assert row["contact_index_1based"] == 1
            assert row["keyword"] == c.FAMILIES[recipe].keyword + ("_" + identifier if identifier else "")
            assert row.get("contact_id") == (17 if identifier else None)
            assert row.get("erosop") == (1 if erosop else None)
            assert row["host"]["complete"] and len(row["passes"]) == 1 + shifted
            assert not row["comparison_a_to_b"]["host_only"] and not row["comparison_a_to_b"]["native_only"]
            assert row["max_depth"] == pytest.approx(.4 if shifted else 0., abs=1.1e-5)
            assert sorted(n["node"] for n in row["nodes"] if n["side"] == "A") == (fixed.NODES if shifted else [])
            assert [n["node"] for n in row["nodes"] if n["side"] == "B"] == ([38] if shifted and kind != "nodes" else [])
            if kind != "nodes":
                reverse = row["comparison_b_to_a"]
                assert reverse["complete"] is False and reverse["native_count"] == shifted
                assert "native_only" not in reverse and "host_only" not in reverse
                assert row["host_b_to_a"]["coverage"]["unsearched_slave_nodes"] == 32
                assert [v["node"] for v in reverse["matched"]] == ([38] if shifted else [])
                assert all(abs(v["native_minus_host"]) <= 1.1e-5 for v in reverse["matched"])
            else:
                assert "host_b_to_a" not in row and "comparison_b_to_a" not in row
            for node in row["nodes"]:
                z = .4 if node["side"] == "B" else -.4
                assert node["depth"] == pytest.approx(.4, abs=1.1e-5)
                assert node["vector"] == pytest.approx([0., 0., z], abs=1.1e-5)
            saved = json.loads((work / "jobs" / job.job_id / "recipe-result.json").read_bytes())
            if via_check:
                assert job.operation == "check_model" and job.data["ok"] == (shifted == 0)
                assert job.data["mesh_checked"] and job.data["read_only"] and not job.data["errors"]
                assert job.data["recipe"]["id"] == recipe and job.data["recipe"]["parameters"] == params
                assert saved["operation"] == "run_recipe" and saved["data"]["contact_check"] == row
                assert saved["evidence"] == reply["evidence"] and saved["artifacts"] == reply["artifacts"]
            else:
                assert saved == reply
            assert len(job.artifacts) == shifted
    assert source.read_bytes() == fixture()


@pytest.mark.native
@pytest.mark.parametrize("kind", FAMILIES)
def test_contact_check_native(pytestconfig, kind):
    run_contact_case(pytestconfig, kind, via_check=False)


@pytest.mark.native
@pytest.mark.parametrize("kind", FAMILIES)
def test_check_model_native_contact(pytestconfig, kind):
    run_contact_case(pytestconfig, kind, via_check=True)


@pytest.mark.native
@pytest.mark.parametrize("kind,identifier,erosop", [
    ("parts", "ID", False),
    ("parts", "TITLE", False),
    ("nodes", "ID", False),
    ("eroding", None, True),
    ("eroding", "ID", True),
])
def test_explicit_contact_native(pytestconfig, kind, identifier, erosop):
    run_contact_case(pytestconfig, kind, via_check=True, identifier=identifier, erosop=erosop)


def run_contact_case(pytestconfig, kind, *, via_check, identifier=None, erosop=False):
    if not pytestconfig.getoption("--run-native"):
        pytest.skip("P06 requires explicit --run-native")
    executable = pytestconfig.getoption("--native-executable")
    if not executable:
        unavailable = pytest.fail if pytestconfig.getoption("--native-strict") else pytest.skip
        unavailable("Use --native-executable")
    root = pytestconfig._native_root / (("check-model-contact-" if via_check else "contact-check-") + kind)
    if identifier or erosop:
        root = root.with_name(f"{root.name}-{identifier or 'plain'}-erosop{int(erosop)}")
    root.mkdir()
    asyncio.run(exercise(root, kind, Path(executable), via_check=via_check, identifier=identifier, erosop=erosop))


@pytest.mark.parametrize("fault", [None, "gap", "input_data", "stale", "model", "repeat"])
def test_integrated_native_contact_results_are_bound_to_checked_input(tmp_path, models, monkeypatch, fault):
    service = Service(Settings(tmp_path))
    path = tmp_path / "input.k"
    raw = models["parts"][int(fault not in ("gap", "stale"))]
    path.write_bytes(raw)
    monkeypatch.setattr(Settings, "native_executable", lambda self: Path(__file__).resolve())
    calls = []

    def execute(language, code, *, model, outputs, expected_counts):
        assert language == "cfile" and Path(model) == path
        calls.append(code)
        return fake_native(service, path, code, outputs, expected_counts, fault)

    monkeypatch.setattr(service, "run_script", execute)
    baseline = service.check_model(str(path))
    assert baseline == service.check_model(str(path), native_contact=False)
    assert not calls
    result = JobResult.model_validate(service.check_model(str(path), native_contact=True))
    assert result.operation == "check_model"
    assert result.data["references"] == baseline["data"]["references"]
    assert len(calls) == (1 if fault in ("gap", "stale") else 2)
    if fault not in (None, "gap"):
        assert result.status == "failed" and result.error
        assert result.data["ok"] is result.data["complete"] is False
        assert "contact_check" not in result.data and result.check_status == "failed"
        assert all(a.verification == "unverified" for a in result.artifacts)
        return
    assert result.execution_accepted, result.error
    assert result.data["ok"] == (fault == "gap")
    assert result.check_status == ("passed" if fault else "failed")
    row = result.data["contact_check"]
    assert result.data["recipe"]["parameters"] == inputs("parts")[1]
    assert row["native_count"] == (0 if fault else 10)
    assert row["side_counts"] == (dict(A=0, B=0) if fault else dict(A=9, B=1))
    assert row["model_sha256"] == hashlib.sha256(raw).hexdigest() and raw == path.read_bytes()
    assert row["read_only"] and not row["repair_performed"] and not row["solver_validated"]
    assert len(result.evidence) == len(calls) and result.job_id == row["passes"][-1]["job_id"]


@pytest.mark.parametrize("enabled", [None, 0, 1, "false", "true", {}, []])
def test_native_contact_never_coerces_non_boolean_opt_in(tmp_path, monkeypatch, enabled):
    service = Service(Settings(tmp_path))
    path = tmp_path / "empty.k"
    path.write_bytes(b"*KEYWORD\n*END\n")
    monkeypatch.setattr(service, "run_recipe", lambda *a, **k: pytest.fail("unrequested launch"))
    result = service.check_model(str(path), native_contact=enabled)
    assert result["status"] == "failed" and "native_contact" in result["error"]["message"]


def test_native_contact_only_runs_for_one_supported_form_with_checked_inputs(tmp_path, models, monkeypatch):
    service = Service(Settings(tmp_path))
    path = tmp_path / "input.k"
    path.write_bytes(models["nodes"][0])
    launches = []

    def reject(recipe, parameters, **kwargs):
        launches.append((recipe, parameters, kwargs))
        raise ValueError("executable unavailable")

    monkeypatch.setattr(service, "run_recipe", reject)
    for other in ({"include_mesh": False}, {"contact_geometry": {"invalid": True}}):
        assert service.check_model(str(path), native_contact=True, **other)["status"] == "failed"
    assert not launches
    result = service.check_model(str(path), native_contact=True)
    assert launches == [(*inputs("nodes")[:2], dict(model=str(path), launch_mode="c"))]
    assert result["status"] == "failed" and "executable unavailable" in result["error"]["message"]
    assert "contact_check" not in result["data"]
    path.write_bytes(fixture())
    assert service.check_model(str(path), native_contact=True)["status"] == "failed"
    assert len(launches) == 1
