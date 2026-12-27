"""MCP stdio macro-order checks with no native process."""

import asyncio
import json
from importlib.util import find_spec
from pathlib import Path

import pytest

from examples.workflows import macro_order as order

PLATE = order.replay.gate.EXAMPLE.with_name("plate.k")


@pytest.mark.parametrize("profile", ["compact", "full"])
def test_stdio_same_names_same_outputs_under_both_orders(tmp_path, monkeypatch, profile):
    pytest.importorskip("ansys.dyna.core", reason="The panel block requires named shell fields")
    root = tmp_path / "preview"
    monkeypatch.setenv("LSPP_EXECUTABLE", str(tmp_path / "never-used"))
    report = asyncio.run(order.run(PLATE, 79, 7, 137, root, profile=profile))
    assert report == json.loads((root / "summary.json").read_bytes())
    assert report["profile"] == profile and report["status"] == "prepared"
    assert report["client_sha256"] == order.digest(Path(order.__file__))
    assert report["model_sha256"] == order.digest(PLATE) and report["executable_sha256"] is None
    assert len(report["runs"]) == 6
    work = root / "work"
    files = {key: (work / key / "probe.mac") for key in ("AB", "BA")}
    assert order.digest(files["AB"]) != order.digest(files["BA"])
    blocks = [p.read_text(encoding="ascii").split("*macro begin ")[1:] for p in files.values()]
    assert len(blocks[0]) == 2 and blocks[0] == blocks[1][::-1]
    jobs = set()
    pairs = {}
    cases = {
        "joint.k": ("joint", 79, [79], {}),
        "panel.k": ("panel", 7, [103], {}),
        "alternate.k": ("joint", 137, [137], dict(probe=137, target="alternate.k")),
    }
    pending = {(key, name) for key in files for name in cases}
    for row in report["runs"]:
        key, target = row["order"], row["export_name"]
        pending.remove((key, target))
        name, uid, ids, overrides = cases[target]
        assert row["status"] == "prepared" and row["profile"] == profile and row["transport"] == "stdio"
        assert row["macro"] == name and row["overrides"] == overrides
        assert row["entity_id"] == uid and row["expected_selection"] == ids
        assert row["parameters"] == dict(probe=uid, target=target)
        assert row["source_sha256"] == order.digest(files[key])
        assert blocks[int(key == "BA")][row["position"] - 1].startswith(name + "\n")
        jobs.update((row["macro_job_id"], row["prepared_job_id"]))
        prepared = work / "jobs" / row["prepared_job_id"]
        bound = work / "jobs" / row["macro_job_id"] / "bound.mac"
        assert row["replay_sha256"] == order.digest(bound) == order.digest(prepared / "replay.mac")
        text = bound.read_text(encoding="ascii")
        assert text.count("*macro begin ") == text.count("*macro end") == 1
        assert "probe " + str(uid) + "\n" in text and f'parameter target "{target}"' in text
        ref = "&{probe}(n)" if name == "joint" else "&probe(p)"
        assert ref in text and "save keyword &target" in text
        pair = (row["bundle_sha256"], row["replay_sha256"])
        assert pairs.setdefault(target, pair) == pair
    assert not pending and len(set(pairs.values())) == 3
    assert len(jobs) == 12 and jobs == {p.name for p in (work / "jobs").iterdir()}
    assert list(root.rglob("*.k")) == [work / "model.k"]


@pytest.mark.parametrize("args", [(True, 7, 137), (79, 79, 137), (79, 7, 79), (79, 0, 137), (79, 7, 2**31)])
def test_no_invalid_or_indistinguishable_parameters(args):
    with pytest.raises(ValueError):
        order.design(*args)


@pytest.mark.parametrize("requested", [None, "unknown", "Joint"])
def test_neither_file_order_implicitly_selects_a_block(requested):
    sources, _ = order.design(79, 7, 137)
    for text in sources.values():
        with pytest.raises(ValueError, match="Multiple native macros|Unknown native macro_name"):
            order.replay.compile_macro(text, {}, requested)


@pytest.mark.parametrize("args", [(999, 7, 137), (79, 7, 999), (79, 999, 137)])
def test_all_defaults_and_overrides_checked_before_mcp(tmp_path, monkeypatch, args):
    monkeypatch.setattr(order.replay, "connect", lambda *args: pytest.fail("Connected before validation"))
    if args[0] == 999:
        expected = "Selection"
    else:
        # The first node is valid. Minimal installations must refuse the panel
        # before any later override can be prepared on incomplete geometry.
        try:
            pydyna = find_spec("ansys.dyna.core")
        except ModuleNotFoundError:
            pydyna = None
        expected = "Selection" if pydyna else "Incomplete keyword geometry"
    with pytest.raises(ValueError, match=expected):
        asyncio.run(order.run(PLATE, *args, tmp_path / "invalid"))


def test_fresh_root_and_exact_export_set(tmp_path):
    with pytest.raises(FileExistsError):
        asyncio.run(order.run(PLATE, 79, 7, 137, tmp_path))
    joint = tmp_path / "joint.k"
    panel = tmp_path / "PANEL.K"
    joint.write_bytes(PLATE.read_bytes())
    expected = {joint: order.digest(joint)}
    order.check_exports(tmp_path, expected)
    panel.write_bytes(joint.read_bytes())
    with pytest.raises(ValueError, match="keyword file"):
        order.check_exports(tmp_path, expected)
    expected[panel] = order.digest(panel)
    panel.write_bytes(b"changed")
    with pytest.raises(ValueError, match="keyword file"):
        order.check_exports(tmp_path, expected)


TRACE = """new
open keyword "input_data"
genselect clear
runscript "ready.scl"
openc
parameter probe 79
parameter target "joint.k"
genselect clear
genselect target node
genselect node add node 79(n)
save keyword joint.k
runscript "selection.scl"
runscript "complete.scl"
exit
"""


@pytest.mark.parametrize(
    ("original", "substitute"),
    [
        ("probe 79", "probe 137"),
        ("target node", "target shell"),
        ("79(n)", "79(p)"),
        ("79(n)", "137"),
        ("save keyword joint.k", "save keyword panel.k"),
        ("save keyword joint.k", "save keyword joint.k\nsave keyword panel.k"),
        ("genselect clear\n", ""),
        ('runscript "selection.scl"', "openc"),
    ],
)
def test_readback_rejects_wrong_entity_defaults_or_sibling_side_effects(original, substitute):
    assert order.check_trace(TRACE, "joint", 79, "joint.k")
    with pytest.raises(ValueError, match="command trace"):
        order.check_trace(TRACE.replace(original, substitute), "joint", 79, "joint.k")


def test_part_parameter_trace_with_expanded_numeric_pick():
    panel = TRACE.replace("79(n)", "7").replace("probe 79", "probe 7")
    panel = panel.replace("joint.k", "panel.k").replace("target node", "target shell")
    panel = panel.replace("node add node", "shell add part")
    assert order.check_trace(panel, "panel", 7, "panel.k")
