"""A05 client checks for a fixed macro. No native process is launched here."""
import asyncio
from copy import deepcopy

import pytest

from examples.workflows.macro_pick import MACRO, digest, pick

SELECTOR = {
    "entity_type": "node",
    "predicate": {"kind": "boolean", "operator": "intersection", "operands": [
        {"kind": "parts", "ids": [7]},
        {"kind": "sphere", "center": [1, 2, 3], "radius": 0.01},
    ]},
}
MODEL = """*KEYWORD
*NODE
11,,2,3
79,1,2,3
137,1,3,3
208,0,3,3
*ELEMENT_SHELL
103,7,11,79,137,208
*PART
skin
7,2,3
*SECTION_SHELL
2,2
0.1,0.1,0.1,0.1
*MAT_ELASTIC
3,1,100,0.3
*END
"""


def test_preview_resolves_geometry_and_prepares_without_lsprepost(tmp_path):
    pytest.importorskip("ansys.dyna.core")
    from ls_prepost_mcp.config import Settings
    from ls_prepost_mcp.service import Service

    model = tmp_path / "mesh.k"
    model.write_text(MODEL)
    work = tmp_path / "workspace"
    service = Service(Settings(work, allowed_roots=(tmp_path,)))
    calls = []

    async def invoke(name, **kwargs):
        calls.append(name)
        assert name in {"query_entities", "prepare_native_program"}
        return getattr(service, name)(**kwargs)

    summary = asyncio.run(pick(invoke, model, SELECTOR, work))
    assert calls == ["query_entities", "prepare_native_program"]
    assert summary["status"] == "prepared" and summary["node_user_id"] == 79
    assert "genselect node add node 79\n" in summary["rendered_source"]
    assert model.read_text() == MODEL


def simulate(tmp_path, calls, fault=None):
    model = tmp_path / "mesh.k"
    model.write_text(MODEL)
    work = tmp_path / "workspace"
    uid, query_job, prepared_job, native_job, token = 79, "1"*32, "2"*32, "3"*32, "a"*64
    binding = dict(model=dict(path=str(model), sha256=digest(model)),
                   picks={"N1": dict(job_id=query_job, entity_type="node", entity_id=uid)})

    async def invoke(name, **kwargs):
        calls.append(name)
        if name == "query_entities":
            assert kwargs["source_kind"] == "keyword" and kwargs["path"] == str(model)
            ids = {"empty": [], "many": [11, 79], "boolean": [True]}.get(fault, [uid])
            rows = [dict(entity_id=i, entity_type="node") for i in ids]
            checks = [{"name": field, "status": "passed"} for field in (
                "input_bytes_unchanged", "requested_properties")]
            if fault == "unchecked":
                checks.pop()
            if fault == "changed":
                model.write_text(MODEL + "$changed\n")
            return dict(job_id=query_job, status="succeeded", operation=name, backend="keyword-engine",
                        checks=checks, data=dict(source_kind="keyword", configuration="reference",
                                                validity="all", state=None, entity_type="node",
                                                count=len(rows), entities=rows))
        if name == "prepare_native_program":
            assert kwargs["code"] == MACRO and kwargs["macro_pick_jobs"] == {"N1": query_job}
            assert "parameters" not in kwargs and kwargs["outputs"] == [{"name": "picked.k", "kind": "keyword"}]
            if fault == "job":
                binding["picks"]["N1"]["job_id"] = "9"*32
            if fault == "sha":
                binding["model"]["sha256"] = "b"*64
            rendered = 'parameter N1 79\ngenselect clear\ngenselect target node\ngenselect node add node 79\n'
            rendered += 'save keyword "picked.k"\n'
            if fault == "rendered":
                rendered = rendered.replace("add node 79", "add node 11")
            return dict(job_id=prepared_job, action=name, status="prepared",
                        data=dict(macro_pick_binding=deepcopy(binding), rendered_source=rendered, sha256=token,
                                  native_macro=dict(pick_domains={"N1": "node"}, parameters={"N1": 79})))
        assert name == "execute_native_program"
        assert kwargs == dict(prepared_job_id=prepared_job, expected_sha256=token, model=str(model),
                              file_type="keyword", graphics=False, inspect_selection=True)
        folder = work / "jobs" / native_job
        folder.mkdir(parents=True)
        (folder / "input_data").write_bytes(b"changed" if fault == "staging" else model.read_bytes())
        (folder / "selection.txt").write_text("1\n11\n" if fault == "raw" else "1\n79\n")
        export = folder / "picked.k"
        export.write_text(MODEL)
        artifact = dict(path=str(export), sha256=digest(export), kind="keyword", validated=True)
        if fault == "export":
            export.write_text("stale\n")
        if fault == "execution":
            binding["picks"]["N1"]["entity_id"] = 11
        selection = dict(count=1, user_ids=[11 if fault == "selection" else uid])
        return dict(job_id=native_job, action=name, status="succeeded", backend="lsprepost",
                    job_directory=str(folder), process=dict(graphics=False), artifacts=[artifact],
                    parameters=dict(prepared_job_id=prepared_job),
                    data=dict(bundle_sha256=token, macro_pick_binding=binding, selection=selection))

    return asyncio.run(pick(invoke, model, SELECTOR, work, native=True))


def test_one_batch_readback_is_bound_to_query_and_preview(tmp_path):
    calls = []
    summary = simulate(tmp_path, calls)
    assert calls == ["query_entities", "prepare_native_program", "execute_native_program"]
    assert summary["status"] == "succeeded" and summary["selection"] == {"count": 1, "user_ids": [79]}


@pytest.mark.parametrize("fault", ["empty", "many", "boolean", "unchecked", "changed", "job", "sha", "rendered"])
def test_unverified_pick_never_launches_native(tmp_path, fault):
    calls = []
    with pytest.raises(ValueError):
        simulate(tmp_path, calls, fault)
    assert "execute_native_program" not in calls


@pytest.mark.parametrize("fault", ["execution", "staging", "selection", "raw", "export"])
def test_mismatched_native_receipt_stops_without_retry(tmp_path, fault):
    calls = []
    with pytest.raises(ValueError):
        simulate(tmp_path, calls, fault)
    assert calls.count("execute_native_program") == 1
