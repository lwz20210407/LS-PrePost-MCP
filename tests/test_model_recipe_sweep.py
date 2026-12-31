"""A09 cross-recipe host sweeps. Exercise the real Service in isolated temporary workspaces."""
import asyncio
import csv
import json
import xml.etree.ElementTree as ET
from contextlib import asynccontextmanager

import pytest

from examples.workflows import model_recipe_sweep as client
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.service import Service

MODEL = b"*KEYWORD\n*TITLE\nstudy\n*CONTROL_TERMINATION\n  0.020000\n*DATABASE_BINARY_D3PLOT\n  0.001000\n*END\n"


def variant(name, recipe, **params):
    return dict(id=name, recipe="model:" + recipe, parameters=dict(params=params))


@pytest.fixture
def study(tmp_path, monkeypatch):
    pytest.importorskip("ansys.dyna.core")
    monkeypatch.delenv("LSPP_ALLOWED_ROOTS", raising=False)
    model, cases, out = tmp_path / "source.k", tmp_path / "input.json", tmp_path / "out"
    model.write_bytes(MODEL)
    cases.write_text(json.dumps([
        variant("stop", "control-termination", endtim=0.01),
        variant("ascii", "output-ascii", names=["glstat", "matsum"], dt=0.0002),
        variant("dangling", "output-d3plot", dt=0.0003, lcdt=122334),
        variant("same", "output-d3plot", dt=0.001),
        variant("energy", "control-energy", hgen=2),
        variant("step", "control-timestep", tssfac=0.8),
        variant("schema", "control-hourglass", qh=0.04),
        dict(id="multi", recipe="model:control-output", parameters=dict(
            termination=dict(endtim=0.025), d3plot=dict(dt=0.0004),
            hourglass=dict(ihq=4, qh=0.04), ascii=dict(names=["matsum"], dt=0.0004))),
    ]), encoding="utf8")
    calls, busy = [], set()

    @asynccontextmanager
    async def host(work, profile):
        yield Service(Settings(work))

    async def invoke(app, profile, operation, **kw):
        assert operation in ("find_recipe", "run_recipe")
        if operation == "find_recipe":
            return app.find_recipe(**kw)
        assert kw["recipe"].startswith("model:") and "@" in kw["recipe"]
        assert app.settings.workspace not in busy
        busy.add(app.settings.workspace)
        calls.append((kw["recipe"], len(busy)))
        try:
            await asyncio.sleep(0)
            return app.run_recipe(**kw)
        finally:
            busy.remove(app.settings.workspace)

    monkeypatch.setattr(client, "connect", host)
    monkeypatch.setattr(client, "call", invoke)

    def run(**options):
        defaults = dict(units="model time", workers=2)
        return asyncio.run(client.run(model, cases, out, **{**defaults, **options}))

    return model, cases, out, run, calls


def change_state(out, fn):
    path = out / "state.json"
    state = json.loads(path.read_bytes())["state"]
    fn(state["rows"])
    client.atomic_json(path, dict(state=state, sha256=client.sweep.fingerprint(state)))


def test_chart_preserves_gaps_per_quantity_and_keeps_isolated_points():
    data = {"dt": [(0, 0.1, "a"), (1, 0.2, "b"), (3, 0.3, "c"), (5, 0.4, "d"), (6, 0.5, "e")],
            "endtim": [(1, 1.0, "b"), (3, 1.0, "c")]}
    svg = ET.fromstring(client.chart(data, 7, "s"))
    points = svg.findall(".//{*}circle")
    assert len(points) == 7
    xy = [f"{p.attrib['cx']},{p.attrib['cy']}" for p in points]
    lines = [p.attrib["points"].split() for p in svg.findall(".//{*}polyline")]
    assert lines == [xy[:2], xy[3:5]]


def test_no_chart_segment_across_failed_or_pending_cases(study):
    _, cases, out, run, _ = study
    cases.write_text(json.dumps([
        variant("first", "output-d3plot", dt=0.002),
        variant("same", "output-d3plot", dt=0.001),
        variant("third", "output-d3plot", dt=0.003),
        variant("fourth", "output-d3plot", dt=0.004),
    ]), encoding="utf8")
    first = run(stop_after=3, workers=1)
    assert first["counts"] == {"succeeded": 2, "failed": 1, "pending": 1}
    svg = ET.parse(out / "comparison.svg")
    assert len(svg.findall(".//{*}circle")) == 2 and not svg.findall(".//{*}polyline")
    final = run(resume=True, workers=1)
    assert final["counts"] == {"succeeded": 3, "failed": 1}
    svg = ET.parse(out / "comparison.svg")
    assert len(svg.findall(".//{*}circle")) == 3
    line, = svg.findall(".//{*}polyline")
    assert [xy.split(",")[0] for xy in line.attrib["points"].split()] == ["538.667", "792.000"]


def test_pause_restore_after_receipt_and_isolate_real_edit_failure(study):
    model, _, out, run, calls = study
    paused = run(stop_after=2)
    assert paused["status"] == "paused" and paused["counts"] == {"succeeded": 2, "pending": 6}
    assert max(n for _, n in calls) == 2
    job_ids = [r["job_id"] for r in json.loads((out / "state.json").read_bytes())["state"]["rows"][:2]]
    # Simulate interruption between durable engine completion and publication/checkpoint.
    change_state(out, lambda rows: rows.__setitem__(0, dict(status="running", before=[])))
    (out / "decks/01_stop.k").unlink()
    result = run(resume=True)
    assert result["counts"] == {"succeeded": 5, "failed": 3} and result["native_executed"] is False
    with (out / "summary.csv").open(encoding="utf8", newline="") as f:
        rows = list(csv.DictReader(f))
    assert [r["job_id"] for r in rows[:2]] == job_ids
    assert rows[2]["status"] == "failed" and rows[2]["job_id"] and not rows[2]["deck"]
    assert rows[3]["failure"] == "No model change" and "Recipe parameters" in rows[6]["failure"]
    assert all(rows[i]["status"] == "succeeded" for i in (4, 5, 7))
    assert all(client.digest(out / r["deck"]) == r["sha256"] for r in rows if r["deck"])
    assert len(list((out / "decks").glob("*.k"))) == 5
    assert (out / rows[0]["deck"]).read_bytes() == MODEL.replace(b"  0.020000", b"      0.01")
    ET.parse(out / "comparison.svg")
    assert "*DATABASE_MATSUM.dt" in (out / "comparison.svg").read_text()
    assert run(resume=True) == result and len(calls) == 6 and model.read_bytes() == MODEL


@pytest.mark.parametrize("bad", ["units", "model", "table", "profile", "workers", "job", "receipt", "deck",
                                  "swapped", "untracked", "extra_file", "ambiguous"])
def test_resumption_refuses_drift_before_dispatch(study, bad):
    model, cases, out, run, calls = study
    run(stop_after=2)
    options = {}
    if bad in ("profile", "units", "workers"):
        options[bad] = dict(profile="full", units="ms", workers=1)[bad]
    elif bad in ("model", "table"):
        path = model if bad == "model" else cases
        path.write_bytes(path.read_bytes() + b"\n")
    elif bad in ("job", "receipt"):
        path = next((out / "worker-01/jobs").glob("*/" + ("job.json" if bad == "job" else "recipe-result.json")))
        path.write_bytes(path.read_bytes() + b"\n")
    elif bad == "deck":
        (out / "decks/01_stop.k").write_bytes(MODEL)
    elif bad == "swapped":
        change_state(out, lambda rows: rows.__setitem__(slice(0, 2), rows[1::-1]))
    elif bad == "untracked":
        (out / "decks/extra.k").write_bytes(MODEL)
    elif bad == "extra_file":
        folder = next((out / "worker-01/jobs").glob("*/deck"))
        (folder / "other.k").write_bytes(MODEL)
    else:
        change_state(out, lambda rows: rows.__setitem__(2, dict(status="running", before=[rows[0]["job_id"]])))
    with pytest.raises(ValueError):
        run(resume=True, **options)
    assert len(calls) == 2


@pytest.mark.parametrize("bad", ["duplicate", "duplicate_key", "native", "too_many", "path", "units"])
def test_invalid_table_is_rejected_before_any_work(study, bad):
    _, cases, out, run, calls = study
    items = json.loads(cases.read_bytes())
    if bad == "duplicate":
        items[1]["id"] = "STOP"
    elif bad == "native":
        items[1]["recipe"] = "node_coordinates"
    elif bad == "too_many":
        items = items * 7
    elif bad == "path":
        items[1]["id"] = "../alias"
    cases.write_text('[{"id":"one","id":"two"}]' if bad == "duplicate_key" else json.dumps(items))
    with pytest.raises(ValueError):
        run(**({"units": ""} if bad == "units" else {}))
    assert not out.exists() and not calls


def test_concurrent_resume_and_pending_foreign_job_are_refused(study):
    _, _, out, run, calls = study
    run(stop_after=2)
    state = (out / "state.json").read_bytes()
    with client.sweep.exclusive(out / ".lock"):
        with pytest.raises(ValueError, match="Another sweep"):
            run(resume=True)
    (out / "worker-01/jobs" / ("0" * 32)).mkdir()
    with pytest.raises(ValueError, match="Untracked job"):
        run(resume=True)
    assert (out / "state.json").read_bytes() == state and len(calls) == 2


@pytest.mark.parametrize("bad", ["size", "nan", "missing_end", "workers", "include", "outside"])
def test_resource_and_input_guards_precede_any_output(study, bad, monkeypatch):
    model, cases, out, run, calls = study
    if bad == "size":
        cases.write_bytes(b" " * (256 * 1024 + 1))
    elif bad == "nan":
        cases.write_text(cases.read_text().replace("0.01", "NaN", 1))
    elif bad == "missing_end":
        model.write_bytes(MODEL.replace(b"*END", b""))
    elif bad == "include":
        model.write_bytes(MODEL.replace(b"*END", b"*INCLUDE\nmissing.k\n*END"))
    elif bad == "outside":
        monkeypatch.setenv("LSPP_ALLOWED_ROOTS", str(out))
    with pytest.raises((ValueError, PermissionError)):
        run(workers=9 if bad == "workers" else 2)
    assert not out.exists() and not calls
