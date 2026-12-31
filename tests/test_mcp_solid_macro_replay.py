"""A05 selects either a solid element or all the solids belonging to one part."""

import asyncio
import hashlib
import json
from pathlib import Path

import numpy as np
import pytest

from examples.workflows import mcp_macro_replay as replay

FOLDER = Path(__file__).resolve().parents[1] / "examples/native/macro_pick"
MODEL = FOLDER / "core.k"
MACRO = FOLDER / "solid.mac"
SOURCE = MACRO.read_text(encoding="ascii")
ROWS = [[101, 10, 11, 12, 13, 14, 21, 22, 23, 24], [106, 10, 21, 22, 23, 24, 31, 32, 33, 34]]


def token(rows):
    return hashlib.sha256(json.dumps(rows, separators=(",", ":")).encode("ascii")).hexdigest()


def selector(name):
    return json.loads((FOLDER / (name + ".json")).read_bytes())


@pytest.mark.parametrize("profile", ["full", "compact"])
@pytest.mark.parametrize("scope,key,uid,rows", [("core", "Core", 10, ROWS), ("solid", "Cell", 106, ROWS[1:])])
def test_stdio_prepare_selects_solid_by_set_or_part(tmp_path, profile, scope, key, uid, rows):
    pytest.importorskip("ansys.dyna.core")
    dest = tmp_path / "replay"
    request = selector(scope)
    summary = asyncio.run(replay.run(
        MODEL, MACRO, "check_" + scope, dest, selector=request, profile=profile,
    ))
    assert summary["status"] == "prepared" and summary["profile"] == profile
    assert summary["node_count"] == 16 and summary["parameters"] == {key: uid}
    assert summary["expected_selection"] == [row[0] for row in rows]
    assert summary["solid_topology_sha256"] == token(rows)
    assert summary["selection_kind"] == ("pick_solid" if scope == "solid" else "solids_of_part")
    assert summary["selector_jobs"].keys() == {key}
    command = "genselect solid add " + request["entity_type"] + " "
    assert command in summary["bound_source"] and "genselect shell" not in summary["bound_source"]
    root = dest / "work/jobs"
    query = json.loads((root / summary["selector_jobs"][key] / "job.json").read_bytes())
    assert query["result"]["data"]["entity_type"] == request["entity_type"]
    assert query["result"]["data"]["entities"][0]["entity_id"] == uid
    assert "native_job_id" not in summary and len(list(root.iterdir())) == 3


@pytest.mark.parametrize("keyword,kind,uid,rows", [
    ("solid", "pick_solid", 106, ROWS[1:]),
    ("core", "solids_of_part", 10, ROWS),
])
def test_reference_compares_element_id_part_and_node_order(keyword, kind, uid, rows):
    pytest.importorskip("ansys.dyna.core")
    (ids, _, selected), fingerprint = replay.gate.selection_reference(MODEL, kind, uid)
    assert len(ids) == 16 and selected == [row[0] for row in rows]
    assert fingerprint == token(rows)
    spec, *_ = replay.plan(SOURCE, "check_" + keyword, {}, selector(keyword))
    assert spec["kind"] == kind


@pytest.mark.parametrize("before,after,match", [
    ("106,10,", "117,10,", "duplicate solid"),
    ("106,10,", "106,0,", "owner"),
    ("106,10,21,22", "106,10,21,999", "connectivity"),
    ("106,10,21,22,23,24,31,32,33,34", "106,10,21,22,23,23,23,23,23,23", "connectivity"),
])
def test_rejects_ambiguous_or_incomplete_solids(tmp_path, before, after, match):
    pytest.importorskip("ansys.dyna.core")
    path = tmp_path / "ambiguous.k"
    path.write_text(MODEL.read_text(encoding="ascii").replace(before, after), encoding="ascii")
    with pytest.raises(ValueError, match=match):
        replay.gate.selection_reference(path, "pick_solid", 117 if after == "117,10," else 106)


@pytest.mark.parametrize("change", ["target", "source", "node", "part", "selector"])
def test_solid_block_type_must_match_both_source_and_selector(change):
    changes = {
        "target": ("target solid", "target shell"),
        "source": ("add solid", "add shell"),
        "node": ("add solid", "add node"),
        "part": ("(e)", "(p)"),
        "selector": ("(e)", "(e)"),
    }
    with pytest.raises(ValueError, match="line 5|annotated ID"):
        replay.plan(SOURCE.replace(*changes[change]), "check_solid", {},
                    selector("core" if change == "selector" else "solid"))


def test_solid_workflow_keeps_the_previously_reviewed_macro_list_separate():
    for block in ("pick_solid", "solids_of_part"):
        with pytest.raises(ValueError, match="reviewed macro"):
            replay.gate.bind(block, 10)


def test_shell_pick_and_shell_only_part_do_not_turn_into_solid_picks():
    pytest.importorskip("ansys.dyna.core")
    for kind, uid in (("pick_solid", 201), ("solids_of_part", 20)):
        with pytest.raises(ValueError, match="Selection must contain"):
            replay.gate.selection_reference(MODEL, kind, uid)


def test_missing_or_unreadable_element_tables_fail_before_selecting(monkeypatch):
    def missing(deck, name, width, skipped):
        assert name == "*ELEMENT_SOLID" and width == 8
        skipped.append("PyDYNA required")
        return (), (), ()

    monkeypatch.setattr(replay.gate, "elements", missing)
    with pytest.raises(ValueError, match="Incomplete keyword geometry.*PyDYNA"):
        replay.gate.selection_reference(MODEL, "pick_solid", 106)


@pytest.mark.parametrize("kind,uid,expected", [
    ("pick_solid", 106, ROWS[1:]),
    ("solids_of_part", 10, ROWS),
])
def test_selector_digest_uses_sorted_solid_rows_not_sorted_corners(kind, uid, expected):
    data = np.array(ROWS[::-1] + [[117, 15, 31, 32, 33, 34, 41, 42, 43, 44]])
    node_ids = np.unique(data[:, 2:])
    select = replay.gate._solid_selection
    args = data[:, 0], data[:, 1], data[:, 2:], node_ids, kind, uid
    ids, digest = select(*args)
    assert ids.tolist() == [row[0] for row in expected]
    assert digest == token(expected)
    data[0, [2, 3]] = data[0, [3, 2]]
    assert select(*args)[1] != digest
    data[0, 2] = 500
    with pytest.raises(ValueError, match="connectivity"):
        select(*args)


@pytest.mark.parametrize("uid", [0, -1, True, 1.0, 2_000_000_001, "101"])
def test_invalid_solid_user_ids_do_not_coerce(uid):
    data = np.array(ROWS)
    with pytest.raises(ValueError, match="integer user ID"):
        replay.gate._solid_selection(data[:, 0], data[:, 1], data[:, 2:], np.unique(data[:, 2:]), "pick_solid", uid)


@pytest.mark.parametrize("change", ["none", "owner", "order", "summary"])
def test_synthetic_readback_with_correct_ids_still_checks_selected_solid(tmp_path, change):
    pytest.importorskip("ansys.dyna.core")
    # Build on-disk artifacts and a simulated reply. This test launches no engine.
    gate = replay.gate
    exe = tmp_path / "simulation.exe"
    exe.write_bytes(b"fixture")
    job = tmp_path / "jobs" / ("a" * 32)
    job.mkdir(parents=True)
    (job / "input_data").write_bytes(MODEL.read_bytes())
    (job / "ready.txt").write_bytes(b"16 0\n")
    (job / "selection.txt").write_bytes(b"1\n106\n")
    (job / "program.cfile").write_bytes(gate.ENTRY.encode())
    content = MODEL.read_bytes()
    if change == "owner":
        content = content.replace(b"106,10,", b"106,15,")
    elif change == "order":
        content = content.replace(b"106,10,21,22", b"106,10,22,21")
    (job / "picked.k").write_bytes(content)
    summary = dict(macro="check_solid", launch_mode="c", model_sha256=gate.digest(MODEL),
                   entity_id=106, prepared_job_id="b" * 32, bundle_sha256="c" * 64,
                   solid_topology_sha256=token(ROWS if change == "summary" else ROWS[1:]))
    reply = dict(
        action="execute_native_program", status="succeeded", backend="lsprepost",
        parameters=dict(prepared_job_id=summary["prepared_job_id"]), job_id=job.name,
        data=dict(bundle_sha256=summary["bundle_sha256"], counts=dict(nodes=16),
                  selection=dict(count=1, user_ids=[106])),
        process=dict(graphics=False, launch_mode="c", argv=[str(exe), "c=run.cmd", "-nographics"],
                     returncode=0, timed_out=False, diagnostics=[]),
        job_directory=str(job),
        artifacts=[dict(kind=r["kind"], validated=True, path=str(job / r["name"]),
                        sha256=gate.digest(job / r["name"]), size=(job / r["name"]).stat().st_size)
                   for r in gate.OUTPUTS],
    )
    args = reply, summary, tmp_path, MODEL, MODEL, gate.reference(MODEL, "pick_solid", 106), {}, exe
    if change == "none":
        assert gate.verify_run(*args, selection_kind="pick_solid")["status"] == "succeeded"
    else:
        with pytest.raises(ValueError, match="part or connectivity"):
            gate.verify_run(*args, selection_kind="pick_solid")
