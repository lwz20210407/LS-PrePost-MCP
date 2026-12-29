"""Bind a checked node to the /0 history selector without enabling arithmetic."""

import asyncio
import json
from pathlib import Path

import pytest

from ls_prepost_mcp.native_macros import compile_macro

FIXTURE = Path(__file__).resolve().parents[1] / "examples/native/macro_pick"
PICK = "genselect node add node &N1(n)/0"
MACRO = f"""*macro begin inspect
genselect clear
genselect target shell
genselect shell add part &P1(p)
genselect shell add shell &{{E1}}(e)
genselect clear
genselect target node
{PICK}
*macro end"""
VALUES = {"N1": 79, "E1": 103, "P1": 7}


@pytest.mark.parametrize("command", [PICK, "  GenSelect\tnode ADD node &{N1}(n)/0\t"])
def test_bound_node_history_slot_compiles_to_the_same_commands_as_the_literal(command):
    source = MACRO.replace(PICK, command)
    original = compile_macro(source, VALUES)
    bound = compile_macro(source, VALUES, bound_picks=VALUES)
    assert bound == original
    commands, native, metadata = bound
    assert commands.rstrip().endswith("node 79/0") and command in native
    assert metadata["pick_domains"] == {"N1": "node", "E1": "element", "P1": "part"}
    assert metadata["source_lines"][-1] == 8


@pytest.mark.parametrize("command", [
    "genselect node add node &N1(n)/1", "genselect node add node &N1(n)/00", "genselect node add node &N1(n)/0+1",
    "genselect node add node &N1(n)/0 extra", "genselect node add node &N1(n) /0", "translate &N1(n)/0",
    "genselect node add node N&N1(n)/0", 'genselect node add node "&N1(n)/0"', "genselect node add node &N1(e)/0",
    "genselect node add node &N1(p)/0", "genselect node add node &N1/0", "genselect node delete node &N1(n)/0",
    "genselect shell add shell &E1(e)/0", "genselect shell add part &P1(p)/0",
])
def test_history_exception_does_not_weaken_other_pick_boundaries(command):
    with pytest.raises(ValueError, match=r"^line 8:"):
        compile_macro(MACRO.replace(PICK, command), VALUES, bound_picks=VALUES)


@pytest.mark.parametrize("profile", ["full", "compact"])
def test_query_jobs_for_all_three_domains_preserve_node_history_suffix_over_stdio(tmp_path, profile):
    pytest.importorskip("ansys.dyna.core")
    from examples.workflows.engineering_request import call, connect

    work = tmp_path / "work"
    work.mkdir()
    source = work / "plate.k"
    source.write_bytes((FIXTURE / "plate.k").read_bytes())
    selectors = {
        "N1": json.loads((FIXTURE / "node.json").read_bytes()),
        "E1": dict(entity_type="shell", predicate=dict(kind="ids", ids=[103])),
        "P1": dict(entity_type="part", predicate=dict(kind="ids", ids=[7])),
    }

    async def check():
        async with connect(work, profile) as client:
            jobs = {}
            for key, selector in selectors.items():
                query = await call(client, profile, "query_entities", path=str(source), selector=selector)
                assert query["status"] == "succeeded", query
                assert [r["entity_id"] for r in query["data"]["entities"]] == [VALUES[key]]
                jobs[key] = query["job_id"]
            assert len(set(jobs.values())) == 3
            args = dict(language="macro", code=MACRO)
            literal = await call(client, profile, "prepare_native_program", **args, parameters=VALUES)
            preview = await call(client, profile, "prepare_native_program", **args, macro_pick_jobs=jobs)
            assert literal["status"] == preview["status"] == "prepared"
            data = preview["data"]
            assert data["rendered_source"] == literal["data"]["rendered_source"]
            assert data["rendered_source"].endswith("genselect node add node 79/0\n")
            assert data["source_sha256"] == literal["data"]["source_sha256"] != data["sha256"]
            assert data["native_macro"]["parameters"] == VALUES
            assert data["macro_pick_binding"]["picks"] == {
                key: dict(job_id=job, entity_type=selectors[key]["entity_type"], entity_id=VALUES[key])
                for key, job in jobs.items()
            }

    asyncio.run(check())
    assert source.read_bytes() == (FIXTURE / "plate.k").read_bytes()
    assert not list(work.rglob("engine-result.json"))
