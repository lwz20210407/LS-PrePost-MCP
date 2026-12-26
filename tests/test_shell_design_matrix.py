"""A09 matrix dimensions, independent workers, attribution and all-or-nothing preflight."""

import asyncio
import csv
import json
import xml.etree.ElementTree as ET
from contextlib import asynccontextmanager
from decimal import Decimal

import pytest

from examples.workflows import shell_design_matrix as matrix
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.service import Service
from tests.test_shell_design_sweep import source


@pytest.mark.parametrize("x", [["0", "2"], ["1", "1.0"], ["2", "1"], ["1", "NaN"], ["1"], ["1", "2;exit"]])
def test_invalid_axis(x):
    with pytest.raises(ValueError):
        matrix.grid(x, ["1", "2"])


def test_grid_size_and_order():
    axis = [str(i) for i in range(1, 11)]
    grid = matrix.grid(axis, axis[:5])
    assert len(grid) == len({c["deck"] for c in grid}) == 50
    assert grid[5]["id"] == "t02_d01" and grid[5]["density"] == "1"
    with pytest.raises(ValueError, match="50"):
        matrix.grid(axis, axis[:6])


def configure(tmp_path, monkeypatch):
    original = source(tmp_path, shared=True)
    output = tmp_path / "matrix"
    calls, active = [], set()
    concurrent = []

    @asynccontextmanager
    async def host(work, profile):
        yield Service(Settings(work))

    async def edit(service, profile, name, **kw):
        assert name == "edit_keywords" and profile == "compact"
        work = service.settings.workspace
        assert work not in active and work / "input/model.k" == matrix.Path(kw["model"])
        active.add(work)
        concurrent.append(len(active))
        calls.append(work)
        await asyncio.sleep(0)
        try:
            return service.edit_keywords(**kw)
        finally:
            active.remove(work)

    monkeypatch.delenv("LSPP_ALLOWED_ROOTS", raising=False)
    monkeypatch.setattr(matrix, "connect", host)
    monkeypatch.setattr(matrix, "call", edit)

    def run(**kwargs):
        options = dict(
            thickness=["1", "1.234567890123", "3"],
            density=["5e-9", "8e-9"],
            workers=2,
            parts=[11, 41],
            mass_unit="ton",
            length_unit="mm",
            budget="1.5e-8",
        )
        return asyncio.run(matrix.run(original, output, **{**options, **kwargs}))

    return run, output, calls, concurrent, original


def test_parallel_then_resume_preserves_rows_and_handles_failures(tmp_path, monkeypatch):
    run, output, calls, concurrent, original = configure(tmp_path, monkeypatch)
    before = original.read_bytes()
    paused = run(stop_after=2)
    assert paused["pending"] == 4 and paused["thickest_observed_within_budget"] is None
    assert max(concurrent) == len(set(calls)) == 2
    first = json.loads((output / "state.json").read_bytes())["state"]["rows"][:2]
    summary = run(resume=True)
    assert summary["failed"] == 2 and summary["succeeded"] == 4 and summary["pending"] == 0
    assert summary["thickest_observed_within_budget"] == "t03_d01"
    assert summary["within_budget"] == 3 and not summary["native_executed"] and not summary["solver_executed"]
    state = json.loads((output / "state.json").read_bytes())["state"]
    assert state["rows"][:2] == first
    rows = list(csv.DictReader((output / "summary.csv").read_text().splitlines()))
    assert [r["status"] for r in rows] == ["succeeded"] * 2 + ["failed"] * 2 + ["succeeded"] * 2
    assert [r["deck"] for r in rows[2:4]] == ["", ""]
    assert rows[4]["within_budget"] == "True" and rows[5]["within_budget"] == "False"
    assert Decimal(rows[4]["nominal_mass_per_area"]) == Decimal("1.5e-8")
    expected = (Decimal("1.5e-8") / Decimal("1.57e-8") - 1) * 100
    assert Decimal(rows[4]["delta_percent"]) == expected.quantize(Decimal("0.00000001"))
    ET.parse(output / "comparison.svg")
    plot = (output / "comparison.svg").read_text(encoding="utf8")
    assert plot.count("<circle") == 4 and 'stroke-width="2"' not in plot
    assert run(resume=True) == summary and len(calls) == 4 and before == original.read_bytes()


@pytest.mark.parametrize(
    "change",
    [
        {"workers": 1},
        {"density": ["5e-9", "6e-9"]},
        {"budget": "2e-8"},
        {"length_unit": "inch"},
        {"profile": "full"},
    ],
)
def test_changed_plan_must_not_dispatch(tmp_path, monkeypatch, change):
    run, _, calls, _, _ = configure(tmp_path, monkeypatch)
    run(stop_after=1)
    with pytest.raises(ValueError, match="Changed source"):
        run(resume=True, **change)
    assert len(calls) == 1


def test_later_worker_corruption_blocks_every_new_dispatch(tmp_path, monkeypatch):
    run, out, calls, _, _ = configure(tmp_path, monkeypatch)
    run(stop_after=2)
    (path,) = (out / "worker-02/decks").glob("*.k")
    path.write_bytes(path.read_bytes() + b"\n")
    with pytest.raises(ValueError, match="Published variant changed"):
        run(resume=True)
    assert len(calls) == 2


def test_parallel_interruption_requires_a_unique_receipt_in_each_workspace(tmp_path, monkeypatch):
    run, out, calls, _, _ = configure(tmp_path, monkeypatch)
    run(stop_after=2)
    path = out / "state.json"
    state = json.loads(path.read_bytes())["state"]
    first, second = state["rows"][:2]

    def interrupt(before):
        state["rows"][:2] = [dict(status="running", before=[]), dict(status="running", before=before)]
        matrix.atomic_json(path, dict(state=state, sha256=matrix.sweep.fingerprint(state)))

    interrupt([second["job_id"]])
    with pytest.raises(ValueError, match="no unique"):
        run(resume=True)
    assert len(calls) == 2
    interrupt([])
    assert run(resume=True)["succeeded"] == 4 and len(calls) == 4
    assert json.loads(path.read_bytes())["state"]["rows"][:2] == [first, second]
