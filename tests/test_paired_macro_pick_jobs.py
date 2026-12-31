"""Pass an explicit d3plot and keyword set to A05 without dropping either source."""

import asyncio
import hashlib
import json
from pathlib import Path

import numpy as np
import pytest

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.service import Service

MODEL = """*KEYWORD
*NODE
1,0,0,0
2,1,0,0
3,1,1,0
4,0,1,0
5,0,0,1
6,1,0,1
7,1,1,1
8,0,1,1
*ELEMENT_SOLID
101,21,1,2,3,4,5,6,7,8
*ELEMENT_SHELL
100,20,1,2,3,4
*PART
surface
20,1,1
*PART
volume
21,2,2
*INCLUDE
sets.k
*END
"""
SETS = """*SET_NODE_LIST
20
8
*SET_PART_LIST
20
21
*SET_SHELL_LIST
20
100
*SET_SOLID_LIST
20
101
"""
MACRO = "*macro begin select\ngenselect target node\ngenselect node add node &point(n)\n*macro end"


def make_case(path):
    pytest.importorskip("ansys.dyna.core")
    pytest.importorskip("lasso.dyna")
    from lasso.dyna import ArrayType, D3plot

    plot = D3plot()
    arrays = plot.arrays
    arrays[ArrayType.global_timesteps] = np.array([0.0, 1.0])
    arrays[ArrayType.node_ids] = np.arange(1, 9)
    arrays[ArrayType.node_coordinates] = np.array([
        [0., 0., 0.], [1., 0., 0.], [1., 1., 0.], [0., 1., 0.],
        [0., 0., 1.], [1., 0., 1.], [1., 1., 1.], [0., 1., 1.],
    ])
    arrays[ArrayType.element_solid_ids] = np.array([101])
    arrays[ArrayType.element_solid_part_indexes] = np.array([1])
    arrays[ArrayType.element_solid_node_indexes] = np.arange(8)[None]
    arrays[ArrayType.element_shell_ids] = np.array([100])
    arrays[ArrayType.element_shell_part_indexes] = np.array([0])
    arrays[ArrayType.element_shell_node_indexes] = np.arange(4)[None]
    arrays[ArrayType.part_ids] = np.array([20, 21])
    plot.write_d3plot(str(path / "d3plot"))
    (path / "main.k").write_text(MODEL, encoding="ascii")
    (path / "sets.k").write_text(SETS, encoding="ascii")
    return Service(Settings(path / "work", allowed_roots=(path,)))


def request(tmp_path, service, kind="node"):
    picker = dict(entity_type=kind, predicate=dict(kind="sets", ids=[20], set_type=kind))
    result = service.query_entities(
        str(tmp_path / "d3plot"), picker, source_kind="d3plot", keyword_model=str(tmp_path / "main.k"),
    )
    assert result["status"] == "partial", result["error"]
    return result


def test_single_set_pick_keeps_the_d3plot_and_both_keyword_hashes(tmp_path):
    service = make_case(tmp_path)
    result = request(tmp_path, service)
    assert result["data"]["entities"][0]["entity_id"] == 8
    preview = service.prepare_native_program("macro", code=MACRO, macro_pick_jobs={"point": result["job_id"]})
    active = preview["data"]["macro_pick_binding"]
    assert active["picks"]["point"]["entity_id"] == 8
    assert active["picks"]["point"]["query_status"] == "partial"
    assert active["model"]["paired_inputs"] == [
        row for row in service.jobs.get(result["job_id"])["inputs"] if Path(row["path"]).suffix == ".k"
    ]
    json.dumps(active, allow_nan=False)


@pytest.mark.parametrize("kind,domain,uid", [("shell", "e", 100), ("solid", "e", 101), ("part", "p", 21)])
def test_explicit_set_domains_map_to_the_result_user_id(tmp_path, kind, domain, uid):
    service = make_case(tmp_path)
    result = request(tmp_path, service, kind)
    target = "solid" if kind == "part" else kind
    command = (f"*macro begin select\ngenselect target {target}\n"
               f"genselect {target} add {kind} &point({domain})\n*macro end")
    preview = service.prepare_native_program("macro", code=command, macro_pick_jobs={"point": result["job_id"]})
    pick = preview["data"]["macro_pick_binding"]["picks"]["point"]
    assert (pick["job_id"], pick["entity_type"], pick["entity_id"]) == (result["job_id"], kind, uid)
    assert pick["warnings"] == result["warnings"] and pick["query_status"] == "partial"


@pytest.mark.parametrize("fault", [
    "mesh", "set_digest", "missing_guard", "missing_include", "tampered_set", "missing_path", "missing_keyword",
    "part_path", "reordered", "unexpected_include", "state", "malformed", "bool_count", "missing_hash",
    "digest_but_wrong_mesh", "warning",
])
def test_paired_macro_never_accepts_an_incomplete_or_changed_companion(tmp_path, fault):
    service = make_case(tmp_path)
    result = request(tmp_path, service)
    key = result["job_id"]
    job = service.jobs.get(key)
    paired = job["result"]["data"]["paired_keyword"]
    if fault == "mesh":
        paired["mesh"]["nodes"] += 1
    elif fault == "set_digest":
        paired["resolved_sets"][0]["ids_sha256"] = "0" * 64
    elif fault == "missing_guard":
        job["result"]["checks"].pop()
    elif fault == "missing_include":
        job["inputs"].pop()
    elif fault == "tampered_set":
        (tmp_path / "sets.k").write_text(SETS.replace("\n8\n", "\n7\n"), encoding="ascii")
    elif fault == "missing_path":
        job["parameters"].pop("keyword_model")
    elif fault == "missing_keyword":
        job["result"]["data"].pop("paired_keyword")
    elif fault == "part_path":
        paired["path"] = str(tmp_path / "other.k")
    elif fault == "malformed":
        job["result"]["data"]["paired_keyword"] = []
    elif fault == "bool_count":
        paired["files"] = True
    elif fault == "missing_hash":
        job["inputs"][-1].pop("sha256")
    elif fault == "digest_but_wrong_mesh":
        main = tmp_path / "main.k"
        main.write_text(MODEL.replace("8,0,1,1", "8,0,2,1"), encoding="ascii")
        job["inputs"][-2]["sha256"] = paired["sha256"] = hashlib.sha256(main.read_bytes()).hexdigest()
    elif fault == "warning":
        job["result"]["warnings"].append("unrelated missing field")
    elif fault == "reordered":
        job["inputs"].reverse()
    elif fault == "unexpected_include":
        job["inputs"].append(job["inputs"][-1])
        paired["files"] += 1
    else:
        job["parameters"]["state"] = 1
    (service.jobs.root / key / "job.json").write_text(json.dumps(job), encoding="utf8")
    with pytest.raises(ValueError, match="(query_entities|Macro pick|macro pick|Paired reference coordinates)"):
        service.prepare_native_program("macro", code=MACRO, macro_pick_jobs={"point": key})
    assert not list(service.jobs.root.rglob("bound.mac"))


@pytest.mark.parametrize("name", ["main.k", "sets.k"])
def test_companion_drift_after_preparation_never_starts_a_batch(tmp_path, name, monkeypatch):
    service = make_case(tmp_path)
    result = request(tmp_path, service)
    preview = service.prepare_native_program("macro", code=MACRO, macro_pick_jobs={"point": result["job_id"]})
    source = tmp_path / name
    source.write_bytes(source.read_bytes() + b"$ revision changed\n")
    monkeypatch.setattr(Settings, "native_executable", lambda self: pytest.fail("Unexpected native launch"))
    with pytest.raises(ValueError, match="Paired keyword"):
        service.execute_native_program(preview["job_id"], preview["data"]["sha256"],
                                       file_type="d3plot", model=str(tmp_path / "d3plot"))
    assert not list(service.jobs.root.rglob("engine-result.json"))


@pytest.mark.parametrize("profile", ["full", "compact"])
def test_explicit_keyword_sets_reach_a05_over_stdio(tmp_path, profile):
    """Resolve the same set inside a Boolean selector on both public MCP surfaces."""
    from examples.workflows.engineering_request import call, connect

    workspace = tmp_path / "workspace"
    workspace.mkdir()
    make_case(workspace)
    predicate = dict(kind="boolean", operator="intersection", operands=[
        dict(kind="sets", set_type="node", ids=[20]),
        dict(kind="ids", ids=[1, 8]),
    ])

    async def check():
        async with connect(workspace, profile) as session:
            job = await call(session, profile, "query_entities", path=str(workspace / "d3plot"),
                             source_kind="d3plot", selector=dict(entity_type="node", predicate=predicate),
                             keyword_model=str(workspace / "main.k"))
            assert job["status"] == "partial", job["error"]
            assert [row["entity_id"] for row in job["data"]["entities"]] == [8]
            assert job["data"]["paired_keyword"]["files"] == 2
            preview = await call(session, profile, "prepare_native_program", language="macro",
                                 code=MACRO, macro_pick_jobs={"point": job["job_id"]})
            assert preview["status"] == "prepared", preview
            data = preview["data"]
            assert data["native_macro"]["parameters"] == {"point": 8}
            assert data["rendered_source"] == "parameter point 8\ngenselect target node\ngenselect node add node 8\n"
            assert data["native_macro"]["source_text_sha256"] == hashlib.sha256(MACRO.encode()).hexdigest()
            program = Path(preview["job_directory"]) / data["program"]
            assert data["source_sha256"] == hashlib.sha256(program.read_bytes()).hexdigest()
            binding = data["macro_pick_binding"]
            assert binding["picks"]["point"] == dict(job_id=job["job_id"], entity_type="node", entity_id=8,
                                                      query_status="partial", warnings=job["warnings"])
            assert binding["model"]["paired_inputs"] == [
                dict(path=str(workspace / name), sha256=hashlib.sha256((workspace / name).read_bytes()).hexdigest())
                for name in ("main.k", "sets.k")
            ]
            assert binding["model"]["family"] == [
                dict(suffix=suffix, sha256=hashlib.sha256((workspace / ("d3plot" + suffix)).read_bytes()).hexdigest())
                for suffix in ("", "01")
            ]

    asyncio.run(check())
    assert not list(workspace.rglob("engine-result.json"))


def test_two_picks_on_distinct_companions_cannot_share_a_model(tmp_path):
    service = make_case(tmp_path)
    result = request(tmp_path, service)
    (tmp_path / "other.k").write_bytes((tmp_path / "main.k").read_bytes())
    other = service.query_entities(
        str(tmp_path / "d3plot"), dict(entity_type="part", predicate=dict(kind="sets", ids=[20], set_type="part")),
        source_kind="d3plot", keyword_model=str(tmp_path / "other.k"),
    )
    assert other["status"] == "partial"
    script = MACRO.replace("*macro end", "genselect node add part &volume(p)\n*macro end")
    jobs = dict(point=result["job_id"], volume=other["job_id"])
    with pytest.raises(ValueError, match="must use the same"):
        service.prepare_native_program("macro", code=script, macro_pick_jobs=jobs)
    jobs["volume"] = request(tmp_path, service, "part")["job_id"]
    preview = service.prepare_native_program("macro", code=script, macro_pick_jobs=jobs)
    assert preview["data"]["native_macro"]["parameters"] == {"point": 8, "volume": 21}
