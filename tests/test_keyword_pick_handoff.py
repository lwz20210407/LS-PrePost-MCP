"""A05 must recheck the exact G03 node owners, including beam and discrete endpoints."""

import asyncio
import json
from pathlib import Path

import pytest

from examples.workflows import mcp_macro_replay as replay
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.service import Service
from tests.test_entity_endpoint_owners import SOURCE

EXAMPLE = Path(__file__).resolve().parents[1] / "examples/native/macro_pick"
CODE = (EXAMPLE / "pick.mac").read_text(encoding="utf8")


def query(tmp_path, *, beam):
    pytest.importorskip("ansys.dyna.core")
    model = tmp_path / "mesh.k"
    if beam:
        model.write_bytes(SOURCE.encode("ascii"))
        selector = dict(entity_type="node", predicate=dict(kind="boolean", operator="intersection", operands=[
            dict(kind="parts", ids=[7]), dict(kind="parts", ids=[8]),
        ]))
    else:
        model.write_bytes((EXAMPLE / "plate.k").read_bytes())
        selector = json.loads((EXAMPLE / "node.json").read_bytes())
    service = Service(Settings(tmp_path / "work", allowed_roots=(tmp_path,)))
    result = service.query_entities(str(model), selector)
    assert result["status"] == "succeeded" and result["data"]["count"] == 1
    return service, result


def prepare(service, job):
    return service.prepare_native_program("macro", code=CODE, macro_name="pick_node",
                                          macro_pick_jobs={"N1": job})


def test_node_at_shared_beam_and_discrete_endpoint_reaches_a05_without_orientation(tmp_path):
    service, result = query(tmp_path, beam=True)
    row, = result["data"]["entities"]
    assert row["entity_id"] == 22 and row["part_ids"] == [7, 8, 9, 10]
    preview = prepare(service, result["job_id"])["data"]
    assert preview["macro_pick_binding"]["picks"]["N1"] == dict(
        job_id=result["job_id"], entity_id=22, entity_type="node",
    )
    assert "genselect node add node 22" in preview["rendered_source"].splitlines()
    assert "55" not in preview["rendered_source"]


@pytest.mark.parametrize("fault", ["coordinates", "material_ids", "part_ids", "stage", "missing_check", "failed_check"])
def test_matching_node_id_cannot_hide_unverified_geometry_or_checks(tmp_path, fault):
    service, result = query(tmp_path, beam=False)
    job = result["job_id"]
    record = service.jobs.get(job)
    checked = record["result"]
    row, = checked["data"]["entities"]
    assert row["entity_id"] == 79
    if fault == "stage":
        checked["stage"] = "preparation"
    elif fault == "missing_check":
        checked["checks"][0]["required"] = False
    elif fault == "failed_check":
        checked["checks"].append(dict(checked["checks"][0], status="failed"))
    else:
        row[fault][0] = 999
    (service.jobs.root / job / "job.json").write_text(json.dumps(record), encoding="utf8")
    with pytest.raises(ValueError, match="Macro|macro|query_entities"):
        prepare(service, job)


@pytest.mark.parametrize("profile", ["full", "compact"])
def test_mcp_selector_to_macro_preserves_the_same_pick_job(tmp_path, profile):
    pytest.importorskip("ansys.dyna.core")
    model = tmp_path / "mesh.k"
    model.write_bytes(SOURCE.encode("ascii"))
    output = tmp_path / "handoff"
    selector = dict(entity_type="node", predicate=dict(kind="boolean", operator="intersection", operands=[
        dict(kind="sets", set_type="part", ids=[99]), dict(kind="parts", ids=[9]),
    ]))
    preview = asyncio.run(replay.run(model, EXAMPLE / "verify.mac", "check_joint", output,
                                     profile=profile, selector=selector))
    assert preview["status"] == "prepared" and preview["transport"] == "stdio"
    assert preview["entity_id"] == 22 and preview["expected_selection"] == [22]
    assert "parameter joint 22" in preview["bound_source"].splitlines()
    assert "genselect node add node &{joint}(n)" in preview["bound_source"].splitlines()
    jobs = output / "work/jobs"
    query_id = preview["selector_jobs"]["joint"]
    query_receipt = json.loads((jobs / query_id / "job.json").read_bytes())
    assert query_receipt["action"] == "query_entities" and query_receipt["result"]["job_id"] == query_id
    assert query_receipt["parameters"]["selector"]["predicate"] == selector["predicate"]
    assert query_receipt["inputs"][0]["sha256"] == preview["model_sha256"]
    assert query_receipt["result"]["data"]["entities"][0]["entity_id"] == preview["entity_id"]
    prepared_dir = jobs / preview["macro_job_id"]
    assert "genselect node add node 22" in (prepared_dir / "program.cfile").read_text(encoding="utf8").splitlines()
    prepared = json.loads((prepared_dir / "contract.json").read_bytes())
    assert prepared["macro_pick_binding"]["model"] == {
        "path": query_receipt["inputs"][0]["path"], "sha256": preview["model_sha256"],
    }
    assert prepared["macro_pick_binding"]["picks"]["joint"] == dict(
        job_id=query_id, entity_type="node", entity_id=22,
    )
    assert not list(jobs.rglob("engine-result.json"))


@pytest.mark.parametrize("old,new", [
    ("71,8,22,33,55", "71,8,22,999,55"),
    ("71,8,22,33,55", "71,88,22,33,55"),
    ("61,7,11,22,55", "61,7,11,0,55"),
    ("*SECTION_BEAM\n37", "*SECTION_BEAM\n39"),
    ("*PART\nbeam\n7,37,17", "*PART\nbeam\n7,37,17\n*PART\nother\n7,37,17"),
])
def test_partial_or_ambiguous_node_ownership_cannot_be_used_for_pick(tmp_path, old, new):
    pytest.importorskip("ansys.dyna.core")
    model = tmp_path / "broken.k"
    model.write_bytes(SOURCE.replace(old, new).encode("ascii"))
    service = Service(Settings(tmp_path / "work", allowed_roots=(tmp_path,)))
    selector = dict(entity_type="node", predicate=dict(kind="ids", ids=[22]))
    result = service.query_entities(str(model), selector)
    assert result["status"] in {"partial", "failed"}
    with pytest.raises(ValueError, match="query_entities"):
        prepare(service, result["job_id"])
    assert not list(service.jobs.root.rglob("bound.mac"))
