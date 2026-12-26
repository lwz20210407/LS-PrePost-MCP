"""Route the historical one-parameter box and frozen Python bundle to a stopped native boundary."""

import asyncio
import hashlib
import json
import os
import re
import sys
from functools import wraps
from pathlib import Path

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from examples.workflows import legacy_recipe_check as current
from examples.workflows.engineering_request import call
from ls_prepost_mcp import gui_programs
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.operation_registry import MIGRATION_META_NAMESPACE
from ls_prepost_mcp.program_bundle import checked_dependencies, identity
from ls_prepost_mcp.service import Service

ROOT = Path(current.__file__).resolve().parents[2]
RECORD = Path(__file__).resolve().parents[1] / "docs/decisions/evidence/a08-legacy-generators/observations.json"
HELPER = 'import json\ndef calculate(factor):\n    return json.load(open("data/config.json"))["base"]*factor\n'
PROGRAM = 'from pkg.helper import calculate\nimport json\njson.dump(calculate({{factor}}),open("value.json","w"))'


def stopped_server():
    from ls_prepost_mcp.server import main

    def forbidden(*args, **kwargs):
        raise AssertionError("Native launch or GUI access forbidden in offline check")

    @wraps(Service.execute_native_program)
    def batch(service, job, token, *args, **kwargs):
        assert args == (None, "keyword", False) and not kwargs
        assert service.jobs.get(job)["data"]["sha256"] == token
        raise ValueError("STOP_batch_" + job)

    def gui(service, sid, job, token, contract, content, deps, **kwargs):
        assert sid == "a" * 32 and kwargs["journal_action"] == "run_native_macro"
        assert identity(content, contract) == token
        assert checked_dependencies(service.jobs.root / job, contract) == deps
        raise ValueError("STOP_session_" + job)

    if not __debug__ or "LSPP_EXECUTABLE" in os.environ or "LSPP_EXECUTABLES" in os.environ:
        raise SystemExit("Offline interpreter required")
    Settings.native_executable = forbidden
    Service._session_manager = forbidden
    Service.execute_native_program = batch
    gui_programs.execute_prepared = gui
    main()


async def reject(session, profile, op, args, pattern):
    if profile == "compact":
        args = dict(operation=op, execution="direct", arguments=args)
        op = "lspp_run_operation"
    result = await session.call_tool(op, args)
    assert result.isError
    match = re.search(pattern, "\n".join(part.text for part in result.content))
    assert match
    return match


def read(path):
    return json.loads(path.read_bytes())


def fixture(work, bundle):
    if not bundle:
        code = (ROOT / "examples/native/box.cfile").read_text().replace("2 3 4", "{{width}} 3 4")
        return dict(name="box width", language="cfile", code=code, defaults={"width": 2},
                    outputs=[dict(name="mesh.k", kind="keyword")], expected_counts=dict(nodes=8, elements=1))
    assets = {"pkg/helper.py": HELPER, "pkg/__init__.py": "", "data/config.json": '{"base":5}'}
    inputs = []
    for name, content in assets.items():
        file = work / "sources" / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(content, encoding="utf8")
        inputs.append(dict(path=str(file), name=name))
    return dict(name="bundle scale", language="python", code=PROGRAM, defaults={"factor": 2},
                outputs=[dict(name="value.json", kind="json")], expected_counts=dict(nodes=8), dependencies=inputs)


async def exercise(session, profile, work, case):
    bundle = case["name"] == "bundle scale"
    routes = {"run_native_macro": "path", "run_recipe": "recipe"}
    definition = fixture(work, bundle)
    created = await call(session, profile, "create_native_macro", **definition)
    job = work / "jobs" / created["job_id"]
    assert created["status"] == "succeeded" and Path(created["artifacts"][0]["path"]) == job / "macro.json"
    legacy = job / "macro.json"
    spec, code, _, _ = current.load_recipe(current.ROOT / "box_mesh/recipe.yaml")
    if bundle:
        (work / "sources/data/config.json").write_text('{"base":99}', encoding="utf8")
        with pytest.raises(ValueError, match="self-contained"):
            current.read_source(legacy)
    else:
        # The original 538a076 generator did not yet emit the optional dependencies field.
        legacy = work / "jobs" / ("b" * 32) / "macro.json"
        legacy.parent.mkdir()
        legacy.write_text(json.dumps(dict(schema_version=1, kind="native_macro", **definition)), encoding="utf8")
        old, _ = current.read_source(legacy)
        assert old["outputs"][0]["name"] == "mesh.k" and spec.outputs[0].name == "box.k"
        with pytest.raises(ValueError, match="source text differs"):
            current.project(old, spec, code, {})
    before = legacy.read_bytes()
    query = dict(channel=definition["language"], task_id="A08", limit=50)
    rows = await call(session, profile, "find_recipe", **query)
    assert not any(r["reference"] == str(legacy) for r in rows)
    rows = await call(session, profile, "find_recipe", include_candidates=True, **query)
    row, = [r for r in rows if r["reference"] == str(legacy)]
    assert row["tier"] == "candidate" and row["versions_verified"] == [] and row["l2_case"] is None
    assert row["parameters"] == definition["defaults"] and row["outputs"] == definition["outputs"]
    tokens = []
    for params, pair in zip(({}, {"factor": 4} if bundle else {"width": 5}), case["pairs"], strict=True):
        contracts = []
        for op, path_key in routes.items():
            args = {path_key: str(legacy), "parameters": params}
            if bundle:
                args["session_id"] = "a" * 32
            stopped = await reject(session, profile, op, args, r"STOP_" + pair["route"] + r"_([a-f0-9]{32})")
            folder = work / "jobs" / stopped[1]
            manifest = read(folder / "job.json")
            assert manifest["status"] == "prepared" and manifest["action"] == "prepare_native_program"
            contract = read(folder / "contract.json")
            program = (folder / contract["program"]).read_bytes()
            key, value = next(iter(pair["parameters"].items()))
            expected = definition["code"].replace("{{" + key + "}}", str(value))
            assert program.decode("ascii").replace("\r\n", "\n") == expected
            assert manifest["data"]["rendered_source"] == expected
            assert contract["source_sha256"] == hashlib.sha256(program).hexdigest()
            assert contract["sha256"] == identity(program, contract)
            assert all(contract[k] == definition[k] == pair[k] for k in ("outputs", "expected_counts"))
            assets = {item["name"]: data for item, data in checked_dependencies(folder, contract)}
            if bundle:
                assert assets["data/config.json"] == b'{"base":5}' and assets["pkg/__init__.py"] == b""
                assert assets["pkg/helper.py"].decode().replace("\r\n", "\n") == HELPER
            else:
                assert not assets
            if os.name == "nt":
                assert contract["sha256"] == pair["token"] and contract["source_sha256"] == pair["source_sha256"]
            contracts.append((contract, program))
        assert len(contracts) == 2 and contracts[0] == contracts[1]
        tokens.append(contracts[0][0]["sha256"])
    assert tokens[0] != tokens[1] and legacy.read_bytes() == before
    for op, path_key in routes.items():
        await reject(session, profile, op, {path_key: str(legacy), "parameters": {"extra": 1}}, "Unknown macro")
    if bundle:
        (job / "assets/data/config.json").write_text('{"base":9}', encoding="utf8")
        for op, path_key in routes.items():
            await reject(session, profile, op, {path_key: str(legacy)}, "Dependency changed since preparation")


@pytest.mark.parametrize("profile", ["full", "compact"])
def test_historical_templates_enter_both_stopped_routes(tmp_path, monkeypatch, profile):
    monkeypatch.delenv("LSPP_ALLOWED_ROOTS", raising=False)
    record = read(RECORD)
    assert record["native_executed"] is False
    data = record["profiles"][profile]
    env = {k: v for k, v in os.environ.items() if not k.startswith("LSPP_")}
    env.update(LSPP_WORKSPACE=str(tmp_path), LSPP_TOOL_PROFILE=profile, PYTHONDONTWRITEBYTECODE="1",
               PYTHONPATH=os.pathsep.join((str(ROOT / "src"), str(ROOT))))
    host = StdioServerParameters(command=sys.executable, args=["-B", str(Path(__file__).resolve())],
                                 cwd=str(tmp_path), env=env)

    async def check():
        async with stdio_client(host) as (reader, writer), ClientSession(reader, writer) as session:
            await session.initialize()
            tools = {t.name: t.model_dump(mode="json", by_alias=True) for t in (await session.list_tools()).tools}
            for name, facts in data["metadata"].items():
                if profile == "full":
                    actual = tools[name]["_meta"][MIGRATION_META_NAMESPACE]
                else:
                    actual = await call(session, profile, "lspp_describe_operation", operation=name, execution="direct")
                assert all(actual.get(k) == v for k, v in facts.items())
            assert [c["name"] for c in data["cases"]] == ["box width", "bundle scale"]
            for case in data["cases"]:
                await exercise(session, profile, tmp_path, case)

    asyncio.run(check())
    assert len(list(tmp_path.rglob("contract.json"))) == 8
    assert not list(tmp_path.rglob("engine-result.json"))


if __name__ == "__main__":
    stopped_server()
