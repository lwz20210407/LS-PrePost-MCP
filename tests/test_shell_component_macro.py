"""Offline shell-component graph, emitted macro and visibility receipt checks."""

import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from examples.workflows import _panel413
from examples.workflows import shell_component_macro as flow
from ls_prepost_mcp.native_macros import compile_macro

QUALITY = Path(__file__).resolve().parents[1] / "examples/native/quality/shells.k"
# Two shells touch only at a vertex. The third shares an edge in reverse order.
# A fourth shell is disconnected and belongs to the same part as the first.
MESH = {
    17: [8, 1, 2, 3, 4],
    23: [9, 4, 5, 6, 6],
    39: [9, 6, 5, 7, 8],
    58: [8, 10, 11, 12, 13],
}


def test_shared_features_and_multi_component_parts():
    assert flow.select(MESH, "node", 2) == [17, 23, 39]
    assert flow.select(MESH, "shell", 17, "edge") == [17]
    assert flow.select(MESH, "shell", 39, "edge") == [23, 39]
    assert flow.select(MESH, "shell", 39, "edge", True) == [17, 58]
    assert flow.select(MESH, "part", 8, "edge") == [17, 58]
    assert flow.select(MESH, "node", 4, "edge") == [17, 23, 39]
    assert flow.select(MESH, "part", 8) == sorted(MESH)
    # Sharing two nonconsecutive corner IDs is not edge sharing.
    diagonal = {**MESH, 66: [9, 1, 14, 3, 15]}
    assert flow.select(diagonal, "shell", 17, "edge") == [17]


@pytest.mark.parametrize(
    "args",
    [
        ("node", True),
        ("part", 0),
        ("shell", 1),
        ("shell", 17, "face"),
        ("part", 8, "node", 1),
        ("beam", 1),
        ("node", 100),
    ],
)
def test_reject_unknown_or_ambiguous_graph_input(args):
    with pytest.raises(ValueError):
        flow.select(MESH, *args)


@pytest.mark.parametrize("members", [[], list(MESH), [1]])
def test_do_not_certify_noop_empty_or_unknown(members):
    with pytest.raises(ValueError):
        flow.macro(MESH, members)


def test_high_valence_incidence_is_visited_once():
    fan = {i: [1, 1, 2 * i, 2 * i + 1, 2 * i + 1] for i in range(1, 10_001)}
    assert flow.select(fan, "shell", 9) == sorted(fan)
    assert flow.select(fan, "shell", 9, "edge") == [9]


def test_preview_standalone_block_and_cli(tmp_path, monkeypatch):
    monkeypatch.setenv("LSPP_ALLOWED_ROOTS", str(QUALITY.parent))
    monkeypatch.setattr(flow, "_dispatch", lambda *args: pytest.fail("Unexpected execution"))
    output = tmp_path / "preview"
    plan = flow.run(QUALITY, output, "shell", 607)
    assert plan["status"] == "preview" and plan["expected_visible"] == [607, 709, 913]
    assert plan["macro_sha256"] == flow._digest(output / "component.mac")
    assert plan["model_sha256"] == flow._digest(QUALITY) == flow._digest(output / "input.k")
    assert not (output / "verified.json").exists() and not list((output / "run").iterdir())
    text = (output / "component.mac").read_text(encoding="ascii")
    expanded, native, meta = compile_macro(text, {}, flow.NAME)
    assert native == text and meta["available_macros"] == [flow.NAME]
    assert "runscript" not in expanded and "save " not in expanded
    assert [int(line.split()[-1]) for line in expanded.splitlines() if " add " in line] == plan[
        "expected_visible"
    ]
    with pytest.raises(ValueError, match="fresh"):
        flow.run(QUALITY, output, "shell", 607)
    other = tmp_path / "complement"
    flow.main(
        [
            "--model",
            str(QUALITY),
            "--kind",
            "part",
            "--seed",
            "22",
            "--adjacency",
            "edge",
            "--complement",
            "--mode",
            "panel",
            "--output",
            str(other),
        ]
    )
    second = json.loads((other / "plan.json").read_bytes())
    assert second["mode"] == "panel" and second["expected_visible"] == [607, 709, 811, 913]


def test_no_include_follow_or_panel_fallback(tmp_path, monkeypatch):
    monkeypatch.setenv("LSPP_ALLOWED_ROOTS", str(tmp_path))
    model = tmp_path / "include.k"
    model.write_text("*KEYWORD\n*INCLUDE\nother.k\n*END\n")
    with pytest.raises(ValueError):
        flow.run(model, tmp_path / "out", "part", 1)
    assert not (tmp_path / "out").exists()
    with pytest.raises(ValueError, match="Unknown private"):
        _panel413.private_worker([], workflow="other")


def simulate(folder):
    for stage in ("ready", "receipt"):
        (folder / (stage + ".txt")).write_text(f"id{stage} 12\n")
        rows = ["shell,part,n1,n2,n3,n4,shell_active,part_active"]
        for uid, geometry in reversed(MESH.items()):
            active = int(stage == "ready" or uid in [23, 39])
            rows.append(",".join(map(str, [uid, *geometry, active, 1])))
        (folder / (stage + ".csv")).write_text("\n".join(rows) + "\n")
    _, commands = flow.macro(MESH, [23, 39])
    (folder / "lspost.msg").write_text(
        f'runscript "{folder / "ready.scl"}"\n' + commands + f'runscript "{folder / "receipt.scl"}"\n'
    )


def test_observed_ids_pids_visibility_and_triangle_padding(tmp_path):
    simulate(tmp_path)
    path = tmp_path / "receipt.csv"
    # A native triangular record may use 0 padding instead of repeating n3.
    path.write_text(path.read_text().replace("23,9,4,5,6,6", "23,9,4,5,6,0"))
    actual = flow.verify(tmp_path, "id", 12, MESH, [23, 39])
    assert actual["visible"] == [23, 39] and actual["after_sha256"] == flow._digest(path)
    assert actual["before_sha256"] != actual["after_sha256"]


@pytest.mark.parametrize(
    "name,old,new",
    [
        ("ready.txt", "idready", "idreceipt"),
        ("receipt.txt", "12", "11"),
        ("ready.csv", "17,8,1,2,3,4,1,1", "17,8,1,2,3,4,0,1"),
        ("receipt.csv", "shell,part,", "eid,pid,"),
        ("receipt.csv", "23,9,4,5,6,6,1,1\n", ""),
        ("receipt.csv", "23,9,4", "39,9,4"),
        ("receipt.csv", "23,9,4", "23,8,4"),
        ("receipt.csv", "23,9,4,5,6,6", "23,9,4,6,5,5"),
        ("receipt.csv", "23,9,4,5,6,6,1,1", "23,9,4,5,6,6,1,0"),
        ("receipt.csv", "23,9,4,5,6,6,1,1", "23,9,4,5,6,6,0,1"),
        ("receipt.csv", "23,9,4,5,6,6,1,1", "23,9,4,5,6,6,2,1"),
        ("lspost.msg", "blank selection", "Invalid command"),
        ("lspost.msg", "blank selection", "blank selection\nblank selection"),
        ("lspost.msg", "ready.scl", "receipt.scl"),
        ("lspost.msg", "genselect target shell", "genselect target node"),
    ],
)
def test_stale_or_changed_readback(tmp_path, name, old, new):
    simulate(tmp_path)
    path = tmp_path / name
    assert old in path.read_text()
    path.write_text(path.read_text().replace(old, new))
    with pytest.raises(ValueError):
        flow.verify(tmp_path, "id", 12, MESH, [23, 39])


@pytest.mark.parametrize("mode", ["c", "runc"])
def test_batch_routes_are_commands_not_gui(tmp_path, monkeypatch, mode):
    def observe(self, job):
        assert job.launch_mode == mode and job.cfile == tmp_path / "start.cfile"
        assert not job.graphics and job.macro_file is None
        return SimpleNamespace(
            status="unverified",
            error=None,
            data=dict(returncode=0, timed_out=False, diagnostics=[], pid=22, configuration={"a": 1}),
        )

    monkeypatch.setattr(flow.BatchEngine, "run", observe)
    result, prefs = flow._dispatch(tmp_path / "exe", mode, tmp_path, None, 12, "nonce")
    assert result["mode"] == mode and prefs == {"a": 1}


def test_exec_confined_to_owned_panel(tmp_path, monkeypatch):
    def record(exe, desktop, directory, nodes, nonce, plan):
        assert directory == tmp_path and nonce == "token" and desktop == "own" and nodes == 12
        assert plan == dict(blocks=[flow.NAME], selected=flow.NAME)
        return "ok"

    monkeypatch.setattr(_panel413, "execute", record)
    assert flow._dispatch(tmp_path / "exe", "panel", tmp_path, "own", 12, "token") == "ok"


def test_published_version_matrix_and_readback_bytes():
    base = QUALITY.parents[3] / "docs/decisions/evidence/a05-shell-component"
    raw = (base / "runs.json").read_bytes().replace(b"\r\n", b"\n")
    assert (
        hashlib.sha256(raw).hexdigest() == "767dd5e60149d13c08f9922700319dd2cd8d87184d5e11a429601a2a02f7177a"
    )
    doc = json.loads(raw)
    assert doc["tree"] == "a0bf6b9d9ead50f63439684f2bfd7d5869852e30"
    # Windows checked out the public keyword deck with CRLF. The exported block used LF.
    model = QUALITY.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
    nodes, shells = flow._mesh(QUALITY)
    assert len(nodes) == 17 and len(shells) == 10

    def table(visible):
        lines = ["shell,part,n1,n2,n3,n4,shell_active,part_active"]
        for uid, items in shells.items():
            lines.append(",".join(map(str, (uid, *items, int(uid in visible), 1))))
        return hashlib.sha256(("\r\n".join(lines) + "\r\n").encode("ascii")).hexdigest()

    assert len(doc["runs"]) == 7
    versions = {("4." + str(number) + ".0.1", "c") for number in range(10, 15)}
    versions |= {("4.13.0.1", "panel"), ("4.13.0.1", "runc")}
    assert {(r["file_version"], r["mode"]) for r in doc["runs"]} == versions
    assert len({r["log_sha256"] for r in doc["runs"]}) == 7
    assert len({r["executable_sha256"] for r in doc["runs"]}) == 5
    for r in doc["runs"]:
        assert r["status"] == "verified" and r["model_sha256"] == hashlib.sha256(model).hexdigest()
        assert r["node_count"] == 17 and r["shell_count"] == 10
        expected = [607, 709, 811, 913] if r["mode"] == "runc" else [607, 709, 913]
        selected = flow.select(shells, r["kind"], r["seed"], r["adjacency"], r["complement"])
        assert selected == r["expected_visible"] == r["visible"] == expected
        native, _ = flow.macro(shells, expected)
        assert r["macro_sha256"] == hashlib.sha256(native.encode("ascii")).hexdigest()
        assert r["before_sha256"] == table(shells) and r["after_sha256"] == table(expected)
        trigger = r["trigger"]
        assert "pid" not in trigger
        if r["mode"] == "panel":
            assert trigger["labels"] == [flow.NAME] and trigger["selected"] == flow.NAME
            assert (
                trigger["index"] == 0
                and trigger["exec_control"] == 10615
                and trigger["list_control"] == 10609
            )
            assert trigger["menu_dispatch"] == trigger["exec_dispatch"] == "sent"
        else:
            assert trigger == dict(mode=r["mode"], returncode=0)
