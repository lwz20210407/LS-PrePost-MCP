"""Review existing PART/CNRB overlaps without changing the shared creation guard."""
import asyncio

import pytest

from examples.workflows.engineering_request import call, connect
from tests.test_load_pid_boundary import BODY, CNRB, files, model


def audit(reply, counts, objective, *, extra=False):
    data = reply["data"]
    assert reply["status"] == "succeeded" and data["read_only"] and not data["ok"]
    conflicts = data["references"]["pid_conflicts"]
    assert conflicts["counts"] == dict(zip(("same_kind", "mixed", "cross_kind"), counts))
    assert conflicts["count"] == sum(counts)
    defect, = [e for e in data["errors"] if e["kind"] == "duplicate_ids"]
    assert defect["count"] == sum(counts) + int(extra)
    checks = {entry["name"]: entry["status"] for entry in reply["checks"]}
    assert checks["defect:duplicate_ids"] == "failed"
    assert checks["objective_defects"] == objective
    if counts[1] + counts[2]:
        assert not data["complete"] and not conflicts["solver_validated"]
        assert checks["part_cnrb_pid_binding"] == "missing"
        assert defect["confirmed_count"] == counts[0] + counts[1] + int(extra)
        assert defect["ambiguous_only_count"] == counts[2]
        assert any("CNRB" in message for message in data["warnings"])
    return conflicts


@pytest.mark.parametrize("main,child,counts,objective", [
    (BODY + "1,0,1\n", "", (0, 0, 1), "missing"),
    (BODY + "2,0,1\n2,0,1\n", "", (1, 0, 0), "failed"),
    ("", "*PART\nOther\n1,1,1\n", (1, 0, 0), "failed"),
    (BODY + "1,0,1\n", BODY + "1,0,1\n", (0, 1, 0), "failed"),
    (BODY + "1,0,1\n", "*PART\nOther\n1,1,1\n", (0, 1, 0), "failed"),
    (BODY + "1,0,1\n2,0,1\n2,0,1\n", "", (1, 0, 1), "failed"),
    (BODY + "1,0,1\n", "*SET_PART_LIST\n55\n999\n", (0, 0, 1), "failed"),
])
def test_scope_preserves_real_duplicates_and_unrelated_defects(tmp_path, main, child, counts, objective):
    pytest.importorskip("ansys.dyna.core")
    path, service = model(tmp_path, main, child)
    before = files(path)
    reply = service.check_model(str(path), include_mesh=False)
    audit(reply, counts, objective)
    if "999" in child:
        assert any(e["kind"] == "dangling_references" for e in reply["data"]["errors"])
    assert files(path) == before


def test_duplicate_material_prevents_an_inconclusive_overall_verdict(tmp_path):
    pytest.importorskip("ansys.dyna.core")
    path, service = model(tmp_path, BODY + "1,0,1\n", "*MAT_ELASTIC\n1,1,1,0.3\n")
    audit(service.check_model(str(path), include_mesh=False), (0, 0, 1), "failed", extra=True)


@pytest.mark.parametrize("profile", ("full", "compact"))
def test_more_than_50_overlaps_are_counted_before_sampling_and_cannot_be_reallocated(tmp_path, profile):
    pytest.importorskip("ansys.dyna.core")
    child = "".join(f"*PART\nmember {i}\n{i},1,1\n" for i in range(2, 74))
    path, _ = model(tmp_path, BODY + "".join(f"{i},0,1\n" for i in range(1, 74)), child)
    before = files(path)

    async def run():
        async with connect(tmp_path, profile) as session:
            reply = await call(session, profile, "check_model", model=str(path))
            findings = audit(reply, (0, 0, 73), "missing")
            duplicate, = (e for e in reply["data"]["errors"] if e["kind"] == "duplicate_ids")
            assert len(duplicate["sample"]) == 50 and not findings["ids_truncated"]
            assert findings["ids"]["cross_kind"] == list(range(1, 74))
            outcome = await call(session, profile, "create_entities", model=str(path), entities=[dict(CNRB, pid=73)])
            assert outcome["status"] == "failed" and not outcome["artifacts"]
            assert files(path) == before

    asyncio.run(run())
