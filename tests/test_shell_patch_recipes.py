"""P08 test model for explicit seam separation and interior smoothing."""

import asyncio
import json
from pathlib import Path

import numpy as np
import pytest

from examples.workflows.engineering_request import call, connect
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.domain.model import KeywordDeck, geometry
from ls_prepost_mcp.service import Service

pytest.importorskip("ansys.dyna.core")


def sheet(path):
    path.write_text("""*KEYWORD
*MAT_ELASTIC
1,1,100,0.3
*SECTION_SHELL
1,2
0.1,0.1,0.1,0.1
*PART
Plate
1,1,1
*NODE
1,0,0,0
2,1,0,0
3,2,0,0
4,0,1,0
5,1.2,0.8,0
6,2,1,0
7,0,2,0
8,1,2,0
9,2,2,0
*ELEMENT_SHELL
101,1,1,2,5,4
102,1,2,3,6,5
103,1,4,5,8,7
104,1,5,6,9,8
*END
""", encoding="ascii")
    return path


def read(path):
    deck = KeywordDeck.load(path)
    ids, coords = geometry.nodes(deck)
    shells, _, connections = geometry.elements(deck, "*ELEMENT_SHELL", 4)
    return dict(zip(ids, coords.tolist(), strict=True)), dict(zip(shells, connections.tolist(), strict=True))


def execute(tmp_path, op):
    source = sheet(tmp_path / "plate.k")
    before = source.read_bytes()
    job = Service(Settings(tmp_path)).mesh_ops(str(source), [op])
    assert before == source.read_bytes()
    assert job["status"] == "succeeded", job["error"]
    return read(source), read(Path(job["data"]["main"]))


def test_detach(tmp_path):
    (points, old), (new, faces) = execute(tmp_path, dict(op="detach_shells", ids=[101, 103]))
    assert new == {**points, 10: points[2], 11: points[5], 12: points[8]}
    assert faces == {**old, 101: [1, 10, 11, 4], 103: [4, 11, 12, 7]}


def test_smooth(tmp_path):
    (points, old), (new, faces) = execute(tmp_path, dict(op="smooth_shells", ids=[101, 102, 103, 104]))
    assert faces == old
    np.testing.assert_allclose(new[5], [1.1, 0.9, 0])
    assert {**new, 5: points[5]} == points


def cases():
    return dict(detach_shells=dict(ids=[101, 103]), smooth_shells=dict(ids=[101, 102, 103, 104], iterations=1,
                                                                       relaxation=.5, fixed_nodes=[1]),
                array_elements=dict(ids=[101], count=2, translate=[0., 0., 3.], keyword="*ELEMENT_SHELL"),
                offset_shells=dict(ids=[101], distance=.75, copy=True))


@pytest.mark.parametrize("profile", ["full", "compact"])
def test_find_and_run_four_shell_recipes_over_stdio(tmp_path, profile):
    async def exercise():
        work = tmp_path / "work"
        work.mkdir()
        path = sheet(work / "model.k")
        raw = path.read_bytes()
        points, conn = read(path)
        async with connect(work, profile) as session:
            rows = await call(session, profile, "find_recipe", task_id="P08", include_candidates=True, channel="keyword")
            found = {r["id"].removeprefix("mesh:"): r for r in rows if r["id"].startswith("mesh:")}
            assert found.keys() == cases().keys()
            for op, params in cases().items():
                row = found[op]
                assert row["versions_verified"] == [] and row["native_executed"] is False
                assert row["reference"].startswith("mesh:" + op + "@")
                requested = dict(params, units="mm")
                result = await call(session, profile, "run_recipe", recipe=row["reference"],
                                    parameters=requested, model=str(path))
                assert result["status"] == "succeeded", result.get("error")
                assert result["operation"] == "run_recipe"
                assert result["data"]["recipe"]["parameters"] == requested
                assert path.read_bytes() == raw
                artifact = Path(result["data"]["main"])
                assert artifact.is_relative_to(work / "jobs" / result["job_id"])
                assert json.loads((work / "jobs" / result["job_id"] / "recipe-result.json").read_bytes()) == result
                new, actual = read(artifact)
                if op == "smooth_shells":
                    np.testing.assert_allclose(new[5], [1.1, .9, 0])
                    assert {**new, 5: points[5]} == points and actual == conn
                elif op == "detach_shells":
                    assert new == {**points, 10: points[2], 11: points[5], 12: points[8]}
                    assert actual == {**conn, 101: [1, 10, 11, 4], 103: [4, 11, 12, 7]}
                else:
                    levels = [.75] if op == "offset_shells" else [3., 6.]
                    assert len(new) == len(points) + 4 * len(levels)
                    assert len(actual) == len(conn) + len(levels)
                    assert points.items() <= new.items() and conn.items() <= actual.items()
                    for eid, z in enumerate(levels, 105):
                        np.testing.assert_allclose([new[n] for n in actual[eid]],
                                                   [[*points[n][:2], z] for n in conn[101]])
    asyncio.run(exercise())


@pytest.mark.parametrize("op,invalid", [
    ("offset_shells", dict(copy="false")), ("offset_shells", dict(distance=float("nan"))),
    ("array_elements", dict(count=True)), ("array_elements", dict(translate=[0, 0, 0])),
    ("detach_shells", dict(ids=[101, 101])), ("detach_shells", dict(ids=[True])),
    ("smooth_shells", dict(iterations=0)), ("smooth_shells", dict(relaxation=1.1)),
    ("smooth_shells", dict(fixed_nodes=[{}])), ("smooth_shells", dict(fixed_nodes=[5, 5])),
    ("detach_shells", dict(unit="mm")), ("detach_shells", dict(units="")),
])
def test_mesh_recipe_rejects_ambiguous_arguments_before_dispatch(tmp_path, monkeypatch, op, invalid):
    service = Service(Settings(tmp_path))
    monkeypatch.setattr(service, "mesh_ops", lambda *a, **k: pytest.fail("unexpected edit"))
    row, = service.find_recipe("mesh:" + op, include_candidates=True)
    with pytest.raises(ValueError):
        service.run_recipe(row["reference"], {**cases()[op], "units": "mm", **invalid}, model="model.k")


def test_pin_and_keyword_only(tmp_path, monkeypatch):
    service = Service(Settings(tmp_path))
    monkeypatch.setattr(service, "mesh_ops", lambda *a, **k: pytest.fail("unexpected edit"))
    row, = service.find_recipe("mesh:detach_shells", include_candidates=True)
    ref = row["reference"]
    assert service.find_recipe(ref, include_candidates=True) == [row]
    assert not service.find_recipe(ref) and not service.find_recipe(ref, task_id="P02", include_candidates=True)
    assert not service.find_recipe(ref + "0", include_candidates=True)
    for override in (dict(recipe=ref+"0"), dict(recipe=row["id"]), dict(session_id="live"),
                     dict(file_type="d3plot"), dict(launch_mode="runc"), dict(model=None)):
        with pytest.raises(ValueError):
            service.run_recipe(**{"recipe": ref, "parameters": dict(ids=[101], units="mm"),
                                  "model": "model.k", **override})


@pytest.mark.parametrize("n4", [0, 5])
def test_detach_preserves_triangle_padding_and_source_references(tmp_path, n4):
    source = sheet(tmp_path / "plate.k")
    source.write_text(source.read_text().replace("101,1,1,2,5,4", f"101,1,1,2,5,{n4}"))
    raw = source.read_bytes()
    job = Service(Settings(tmp_path)).mesh_ops(str(source), [dict(op="detach_shells", ids=[101])])
    assert job["status"] == "succeeded", job["error"]
    points, conn = read(Path(job["data"]["main"]))
    assert conn[101] == [1, 10, 11, 11 if n4 else 0]
    assert conn[102] == [2, 3, 6, 5] and points[5] == points[11] and source.read_bytes() == raw


@pytest.mark.parametrize("op,match", [
    (dict(op="detach_shells", ids=[101, 102, 103, 104]), "no seam"),
    (dict(op="smooth_shells", ids=[101, 104]), "Disconnected shell fans"),
    (dict(op="smooth_shells", ids=[101, 102, 103, 104], fixed_nodes=[5]), "no movable"),
    (dict(op="smooth_shells", ids=[101, 102, 103, 104], fixed_nodes=[[5]]), "Fixed nodes"),
    (dict(op="smooth_shells", ids=[101, 102, 103, 104], fixed_nodes=[11]), "Fixed nodes"),
    (dict(op="smooth_shells", ids=[101, 102, 103, 104], relaxation=float("nan")), "relaxation"),
])
def test_invalid_shell_targets_leave_original_unchanged(tmp_path, op, match):
    source = sheet(tmp_path / "plate.k")
    original = source.read_bytes()
    job = Service(Settings(tmp_path)).mesh_ops(str(source), [op])
    assert job["status"] == "failed" and not job["artifacts"] and "main" not in job["data"]
    assert match in job["error"]["message"]
    assert source.read_bytes() == original


@pytest.mark.parametrize("line,match", [
    ("104,1,5,8,9,6", "inconsistently oriented"),
    ("104,1,1,2,5,4", "Repeated shell face"),
    ("104,1,5,6,8,9", "Disconnected shell fans at node 8"),
])
def test_smoothing_rejects_invalid_topology(tmp_path, line, match):
    source = sheet(tmp_path / "plate.k")
    source.write_text(source.read_text().replace("104,1,5,6,9,8", line))
    original = source.read_bytes()
    job = Service(Settings(tmp_path)).mesh_ops(str(source), [dict(op="smooth_shells", ids=[101, 102, 103, 104])])
    assert job["status"] == "failed" and not job["artifacts"]
    assert match in job["error"]["message"] and source.read_bytes() == original
