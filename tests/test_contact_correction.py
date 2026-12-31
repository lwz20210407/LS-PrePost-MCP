"""P06. Demonstrate an explicit Part translation on a separate copy, then recheck both sides."""

import asyncio
import json
from contextlib import asynccontextmanager
from pathlib import Path

import pytest

from examples.workflows import contact_correction as flow
from examples.workflows import contact_readback as sample
from examples.workflows.fixture_roundtrip import fixture
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.service import Service


def penetration(root):
    pytest.importorskip("ansys.dyna.core")
    root.mkdir()
    model = root / "input.k"
    model.write_bytes(fixture())
    service = Service(Settings(root))
    definition = sample.contact("surface")
    definition["recipe"] = "eroding_surface_to_surface"
    add = service.create_entities(str(model), [definition])
    assert add["status"] == "succeeded"
    move = flow.movement(2, [0, 0, -1.4], 1e-10)
    shift = service.mesh_ops(add["data"]["main"], [move])
    assert shift["status"] == "succeeded"
    path = Path(shift["data"]["main"])
    assert model.read_bytes() == fixture()
    return path


@pytest.mark.parametrize("args", [
    (None, [0, 0, .6], 0), (True, [0, 0, .6], 0), (2, None, 0), (2, [0, 0, .6], None),
    (2, [0, 0, 0], 0), (2, [0, 0, .6], .6), (2, [0, 0, float("inf")], .01),
    (2, [0, True, .6], .01), (2, [0, 0, .6], float("nan")),
])
def test_explicit_body_and_correction_vector_required(args):
    with pytest.raises(ValueError):
        flow.movement(*args)


def test_default_inspection_leaves_overlap_and_rejects_wrong_body(tmp_path):
    model = penetration(tmp_path / "setup")
    original = model.read_bytes()
    result = asyncio.run(flow.run(model=model, output=tmp_path / "check"))
    assert result["before"]["host_a_to_b"] == 9 and result["status"] == "inspection_only"
    assert result["correction"] is None and "after" not in result and not result["native"]
    assert not list((tmp_path / "check/work/jobs").glob("*/deck"))
    with pytest.raises(ValueError, match="side A"):
        asyncio.run(flow.run(model=model, output=tmp_path / "wrong", part_id=1, translate=[0, 0, .6], tolerance=1e-10))
    assert (tmp_path / "check/work/before.k").read_bytes() == model.read_bytes() == original


async def exercise(root, profile, executable=None):
    model = penetration(root / "setup")
    original = model.read_bytes()
    output = root / "correct"
    result = await flow.run(model=model, output=output, part_id=2, translate=[0., 0., .6], tolerance=1e-10,
                            profile=profile, native_executable=executable)
    assert result["status"] == ("native_clear" if executable else "host_clear")
    assert (output / result["backup"]).read_bytes() == model.read_bytes() == original
    move = result["correction"]
    assert move["moved_nodes"] == 27 and move["max_coordinate_error"] <= 1e-10
    assert move["operation"] == flow.movement(2, [0., 0., .6], 1e-10)
    candidate = output / move["candidate"]
    assert result["before"]["host_a_to_b"] == 9 and result["after"]["host_a_to_b"] == 0
    assert result["before"]["input_sha256"] == flow.digest(model)
    assert result["after"]["input_sha256"] == move["sha256"] == flow.digest(candidate)
    if executable:
        assert result["before"]["native_count"] == 10 and result["after"]["native_count"] == 0
        assert result["before"]["side_counts"] == {"A": 9, "B": 1} and result["after"]["side_counts"] == {"A": 0, "B": 0}
        assert len(set(result["before"]["native_jobs"] + result["after"]["native_jobs"])) == 3
        for tag in ("before", "after"):
            report = json.loads((output / f"{tag}.json").read_bytes())
            row = report["data"]["contact_check"]
            assert row["read_only"] and not row["repair_performed"] and not row["solver_validated"]
            assert row["max_depth"] == pytest.approx(.4 if tag == "before" else 0., abs=1.1e-5)
            assert sorted(n["node"] for n in row["nodes"] if n["side"] == "A") == (sample.NODES if tag == "before" else [])
            assert [n["node"] for n in row["nodes"] if n["side"] == "B"] == ([38] if tag == "before" else [])


def test_explicit_host_correction_retains_verified_original(tmp_path):
    asyncio.run(exercise(tmp_path, "full"))


def test_insufficient_correction_is_not_reported_clear(tmp_path):
    model = penetration(tmp_path / "setup")
    before = model.read_bytes()
    out = tmp_path / "small"
    result = asyncio.run(flow.run(model=model, output=out, part_id=2, translate=[0, 0, .1], tolerance=1e-10))
    assert result["status"] == "remaining" and result["after"]["host_a_to_b"] == 9
    assert model.read_bytes() == (out / result["backup"]).read_bytes() == before
    assert (out / result["correction"]["candidate"]).read_bytes() != before


def test_unverified_check_cannot_trigger_a_repair(tmp_path, monkeypatch):
    model = penetration(tmp_path / "setup")
    source = model.read_bytes()
    out = tmp_path / "bad"
    calls = []

    @asynccontextmanager
    async def connection(work, profile, executable):
        assert (work / "before.k").read_bytes() == source and executable is None
        yield object()

    async def failed(session, profile, action, **params):
        calls.append(action)
        assert action == "check_model" and not params["native_contact"]
        raise ValueError("Check unavailable")

    monkeypatch.setattr(flow, "call", failed)
    monkeypatch.setattr(flow, "connect", connection)
    with pytest.raises(ValueError, match="Check unavailable"):
        asyncio.run(flow.run(model=model, output=out, part_id=2, translate=[0, 0, .6], tolerance=1e-10))
    assert calls == ["check_model"] and not (out / "summary.json").exists()
    assert model.read_bytes() == (out / "work/before.k").read_bytes() == source


def test_shared_interface_is_rejected_before_moving_any_nodes(tmp_path):
    model = penetration(tmp_path / "setup")
    lines = model.read_text("ascii").splitlines()
    selected = False
    for i, line in enumerate(lines):
        if line.startswith("*"):
            selected = line == "*ELEMENT_SOLID"
        elif selected and line and not line.startswith("$"):
            values = line.replace(",", " ").split()
            if len(values) >= 10 and values[1] == "2":
                values[2] = "1"
                lines[i] = ",".join(values)
                break
    else:
        pytest.fail("Missing second body")
    bad = tmp_path / "shared.k"
    bad.write_text("\n".join(lines) + "\n", encoding="ascii")
    with pytest.raises(ValueError, match="shares nodes"):
        flow.inspect_parts(bad)


@pytest.mark.native
@pytest.mark.parametrize("profile", ["full", "compact"])
def test_explicit_correction_rechecks_native_contact(pytestconfig, profile):
    if not pytestconfig.getoption("--run-native"):
        pytest.skip("Use --run-native for P06 Contact Check")
    exe = pytestconfig.getoption("--native-executable")
    if not exe:
        unavailable = pytest.fail if pytestconfig.getoption("--native-strict") else pytest.skip
        unavailable("Provide --native-executable")
    root = pytestconfig._native_root / f"p06-correction-{profile}"
    root.mkdir()
    asyncio.run(exercise(root, profile, Path(exe)))
