"""A09 shell parameter table, field boundaries, and resumable keyword-engine receipts."""

import asyncio
import csv
import json
from contextlib import asynccontextmanager
from decimal import Decimal

import pytest

from examples.workflows import shell_design_sweep as design
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.service import Service

CASES = b"id,thickness,density\nthin,1.5,7.85e-9\nbad,0,8e-9\nwide,1.234567890123,8e-9\nheavy,3,8e-9\n"


def source(root, *, shared=False):
    pytest.importorskip("ansys.dyna.core")
    folder = root / "original"
    folder.mkdir()
    model = folder / "panel.k"
    cards = ["*KEYWORD", "$ unchanged bytes", "*PART", "Panel", "        11        23        37"]
    if shared:
        cards.extend(["*PART", "Other panel", "        41        23        37"])
    cards.extend(
        [
            "*SECTION_SHELL",
            "        23         2",
            "       2.0       2.0       2.0       2.0",
            "*MAT_ELASTIC",
            "        37   7.85E-9  210000.0       0.3",
            "*NODE",
        ]
    )
    for i, (x, y) in enumerate(((0, 0), (1, 0), (1, 1), (0, 1)), 1):
        cards.append(f"{i:8d}{x:16d}{y:16d}{0:16d}")
    cards.extend(["*ELEMENT_SHELL", "      90      11       1       2       3       4"])
    if shared:
        cards.append("      91      41       1       2       3       3")
    model.write_bytes(("\r\n".join(cards + ["*END", ""])).encode())
    return model


@pytest.mark.parametrize("number", ["NaN", "1;exit", "+1.0", "=1+2", "-1e999", "1.2.3"])
def test_numeric_contract(number):
    with pytest.raises(ValueError):
        design.table(f"id,thickness,density\npanel,{number},2\n".encode())


def test_case_count_and_duplicate_names():
    header = b"id,thickness,density\n"
    raw = header + b"".join(f"p{i},1,1e-9\n".encode() for i in range(50))
    assert len(design.table(raw)) == 50
    for data in (header, raw + b"x,2,3\n", header + b"Ab,1,2\naB,1,3\n", header + b"../bad,1,2\n"):
        with pytest.raises(ValueError):
            design.table(data)


def test_shared_card_scope_and_thickness_policy(tmp_path):
    model = source(tmp_path, shared=True)
    with pytest.raises(ValueError, match="affected parts"):
        design.layout(model, [11])
    selection = design.layout(model, [41, 11])
    assert selection["parts"] == [11, 41]
    assert (selection["secid"], selection["mid"]) == (23, 37)
    thin, bad, wide, heavy = design.table(CASES)
    assert len(design.edits(thin, selection)) == 4
    assert [op["field"] for op in design.edits(heavy, selection)] == ["t1", "t2", "t3", "t4", "ro"]
    for row in (bad, wide, dict(thin, thickness="2")):
        with pytest.raises(ValueError):
            design.edits(row, selection)
    model.write_bytes(model.read_bytes().replace(b"2.0", b"3.0", 1))
    with pytest.raises(ValueError, match="uniform"):
        design.layout(model, [11, 41])


def test_byte_level_rejection_of_unrelated_change(tmp_path):
    model = source(tmp_path)
    layout = design.layout(model, [11])
    thin = design.table(CASES)[0]
    original = model.read_bytes()
    changed = original.replace(b"2.0", b"1.5")
    assert design.verify_bytes(original, changed, layout, thin)["t4"] == "1.5"
    for bad in (changed.replace(b"Panel", b"panel"), changed.replace(b"1.5", b"1.4", 1), changed[:-1]):
        with pytest.raises(ValueError):
            design.verify_bytes(original, bad, layout, thin)


def runner(monkeypatch, tmp_path, data=CASES):
    model = source(tmp_path)
    cases = tmp_path / "cases.csv"
    cases.write_bytes(data)
    output = tmp_path / "sweep"
    calls = []

    @asynccontextmanager
    async def connect(work, profile):
        yield Service(Settings(work))

    async def edit(service, profile, action, **kw):
        assert profile == "compact" and action == "edit_keywords"
        calls.append(kw)
        return service.edit_keywords(**kw)

    monkeypatch.delenv("LSPP_ALLOWED_ROOTS", raising=False)
    monkeypatch.setattr(design, "connect", connect)
    monkeypatch.setattr(design, "call", edit)

    def run(**kw):
        return asyncio.run(
            design.run(model, cases, output, parts=[11], mass_unit="ton", length_unit="mm", **kw)
        )

    return run, calls, output, model


def test_edit_isolation_pause_resume_and_tamper(monkeypatch, tmp_path):
    run, calls, out, model = runner(monkeypatch, tmp_path)
    before = model.read_bytes()
    assert run(stop_after=1)["pending"] == 3
    initial = json.loads((out / "state.json").read_bytes())["state"]["rows"][0]
    summary = run(resume=True)
    assert (summary["succeeded"], summary["failed"], summary["pending"]) == (2, 2, 0)
    assert len(calls) == 2 and len(list((out / "decks").glob("*.k"))) == 2
    cases = list(csv.DictReader((out / "summary.csv").read_text().splitlines()))
    assert [r["status"] for r in cases] == ["succeeded", "failed", "failed", "succeeded"]
    assert cases[0]["job_id"] == initial["job_id"] and not cases[2]["deck"]
    assert Decimal(cases[3]["nominal_mass_per_area"]) == Decimal("2.4e-8")
    assert run(resume=True) == summary and len(calls) == 2
    assert before == model.read_bytes()
    deck = out / cases[0]["deck"]
    deck.write_bytes(deck.read_bytes() + b"\n")
    with pytest.raises(ValueError, match="Published variant changed"):
        run(resume=True)
    assert len(calls) == 2


def test_interrupted_dispatch_requires_one_completed_job(monkeypatch, tmp_path):
    run, calls, out, _ = runner(monkeypatch, tmp_path, b"id,thickness,density\nt,1,8e-9\n")
    assert run()["succeeded"] == 1
    state = json.loads((out / "state.json").read_bytes())["state"]
    job = state["rows"][0]["job_id"]

    def interrupt(seen):
        state["rows"] = [dict(status="running", before=seen)]
        design.atomic_json(out / "state.json", dict(state=state, sha256=design.sweep.fingerprint(state)))

    interrupt([job])
    with pytest.raises(ValueError, match="no unique"):
        run(resume=True)
    interrupt([])
    assert run(resume=True)["succeeded"] == 1 and len(calls) == 1
