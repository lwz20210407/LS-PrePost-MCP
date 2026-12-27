"""Local and whole-contact coverage are different even when check_model succeeds."""

import asyncio
import copy
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from examples.workflows import contact_window as cw

BASE = dict(
    slave=1,
    master=2,
    box=[-1, -1, 0.01, 2, 2, 0.09],
    moves=[[0, 0, -0.06]],
    recipe="automatic_surface_to_surface",
    friction=0.0,
    tolerance=0.0,
)


@pytest.mark.parametrize(
    "change",
    [
        dict(slave=True),
        dict(master=1),
        dict(master=2.5),
        dict(box=[0] * 6),
        dict(friction=float("nan")),
        dict(tolerance=-1.0),
        dict(recipe="automatic_single_surface"),
        dict(moves=[[0, 0, 0]]),
        dict(moves=[[float("inf"), 0, 0]]),
        dict(moves=[[1, 2]]),
    ],
)
def test_explicit_geometry_only(change):
    with pytest.raises(ValueError):
        cw.validate(**{**BASE, **change})


def entry():
    return dict(
        checked=True,
        file="case.k",
        line=42,
        keyword="*CONTACT_AUTOMATIC_SURFACE_TO_SURFACE",
        slave=dict(segment_set=7),
        master=dict(parts=[2]),
        master_faces=1,
        slave_nodes=4,
        coverage=dict(slave_nodes=4, nearest_feature_evaluated=4, unsearched_slave_nodes=0),
        penetrating=1,
        max_depth=0.03,
        nodes=[dict(node=51, depth=0.03, master_face=[11, 12, 13, 14])],
    )


def local(rows):
    return cw.local(
        dict(
            evaluated=rows,
            tolerance=0.0,
            candidates=[
                dict(hit, file=r["file"], line=r["line"], keyword=r["keyword"])
                for r in rows
                for hit in r["nodes"]
            ],
        ),
        "case.k",
        dict(keyword=entry()["keyword"], line=42, sid=7),
        2,
        dict(nodes={50, 51, 52, 53}, target={(11, 12, 13, 14)}),
    )


def test_local_zero_needs_evaluated_complete_row():
    assert local([entry()])["max_depth"] == 0.03
    assert local([dict(entry(), penetrating=0, nodes=[], max_depth=0.0)])["candidates"] == []
    for rows in ([], [entry(), entry()], [dict(entry(), line=13)], [dict(entry(), checked=False)]):
        with pytest.raises(ValueError):
            local(rows)


@pytest.mark.parametrize(
    "mutate",
    [
        lambda r: r.update(penetrating=3),
        lambda r: r.update(file="wrong.k"),
        lambda r: r.update(master=dict(parts=[3])),
        lambda r: r.update(slave=dict(segment_set=3)),
        lambda r: r["coverage"].update(unsearched_slave_nodes=1),
        lambda r: r.update(max_depth=0.04),
        lambda r: r["nodes"][0].update(node=99),
        lambda r: r["nodes"][0].update(master_face=[11, 12, 13, 15]),
        lambda r: r["nodes"][0].update(depth=float("inf")),
        lambda r: r["nodes"].append(copy.deepcopy(r["nodes"][0])),
    ],
)
def test_refuse_truncated_mislabeled_or_changed_candidates(mutate):
    row = entry()
    mutate(row)
    with pytest.raises(ValueError):
        local([row])


def test_missing_source_contact_stays_missing():
    info = dict(
        status="missing",
        complete=False,
        total_contacts=1,
        evaluated_contacts=0,
        not_checked_contacts=1,
        candidate_nodes_found=0,
        candidate_nodes_reported=0,
    )
    geo = dict(
        coverage=info,
        candidates=[],
        evaluated=[],
        not_checked=[dict(keyword="*CONTACT_AUTOMATIC_SINGLE_SURFACE", line=6, reason="unsupported")],
        method="keyword_triangle_gap",
        tolerance=0.0,
        native_verified=False,
        units="model_coordinates",
    )
    result = SimpleNamespace(
        data=dict(
            references=dict(
                dangling=0, duplicates=0, unchecked_blocks={}, unverified_dangling=0, unverified_kinds=[]
            ),
            read_only=True,
            mesh_checked=True,
            errors=[],
            unchecked=[],
            complete=False,
            contact_geometry=geo,
        ),
        checks=[
            SimpleNamespace(name=k, status=s)
            for k, s in [
                ("objective_defects", "passed"),
                ("all_blocks_read", "passed"),
                ("contact_geometry_coverage", "missing"),
            ]
        ],
    )
    assert cw.coverage(result, 0.0)["missing"][0]["line"] == 6
    assert cw.coverage(result, 0.0)["candidate_count"] is None
    info["complete"] = True
    with pytest.raises(ValueError):
        cw.coverage(result, 0.0)


MODEL = """*KEYWORD
*PART
Moving brick
1,1,1
*SECTION_SOLID
1,1
*PART
Stationary sheet
2,2,1
*SECTION_SHELL
2,16
0.1,0.1,0.1,0.1
*MAT_ELASTIC
1,1,1000,.3
*NODE
1,0,0,.08
2,1,0,.08
3,1,1,.08
4,0,1,.08
5,0,0,1.08
6,1,0,1.08
7,1,1,1.08
8,0,1,1.08
11,-1,-1,0
12,2,-1,0
13,2,2,0
14,-1,2,0
*ELEMENT_SOLID
101,1,1,2,3,4,5,6,7,8
*ELEMENT_SHELL
102,2,11,12,13,14
*END
"""


def test_real_stdio_independent_offsets_and_source_preserved(tmp_path, monkeypatch):
    pytest.importorskip("ansys.dyna.core")
    source = tmp_path / "brick.k"
    source.write_bytes(MODEL.encode())
    monkeypatch.setenv("LSPP_ALLOWED_ROOTS", str(tmp_path))
    dest = tmp_path / "work"
    options = {**BASE, "moves": [[0, 0, -0.06], [0, 0, 0.03]]}
    report = asyncio.run(cw.run(source, dest, **options))
    assert json.loads((dest / "contact.json").read_bytes()) == report
    assert source.read_bytes() == MODEL.encode()
    assert report["native_verified"] is False
    assert report["source_contacts"]["status"] == "not_applicable"
    assert report["segment_count"] == 1 and report["moving_nodes"] == 8
    frames = report["frames"]
    assert len({r["job"]["job_id"] for r in frames}) == 3
    assert [r["whole_copy"]["complete"] for r in frames] == [True] * 3
    assert [len(r["local"]["candidates"]) for r in frames] == [0, 4, 0]
    assert {r["node"] for r in frames[1]["local"]["candidates"]} == {1, 2, 3, 4}
    for item in frames[1]["local"]["candidates"]:
        assert item["depth"] == pytest.approx(0.03)
    assert frames[2]["translation"] == [0, 0, 0.03]
    changed = frames[1]["job"]
    root = dest / "work/jobs" / changed["job_id"]
    (root / "deck" / source.name).write_bytes(MODEL.encode())
    job = json.loads((root / "job.json").read_bytes())
    with pytest.raises(ValueError):
        cw.edited(
            cw.JobResult.model_validate(job["result"]),
            dest / "work",
            Path(job["parameters"]["model"]),
            job["parameters"]["edits"],
        )


def test_never_move_shared_target_nodes(tmp_path):
    pytest.importorskip("ansys.dyna.core")
    source = tmp_path / "shared.k"
    source.write_bytes(MODEL.replace("102,2,11,", "102,2,1,").encode())
    with pytest.raises(ValueError, match="shared"):
        cw.reference(cw.KeywordDeck.load(source), 1, 2, BASE["box"])
