"""Receipts for A08 motion and checks that preflight failures cannot start LS-PrePost."""

import asyncio
import csv
import json
from collections import Counter
from itertools import product
from pathlib import Path
from unittest.mock import Mock

import pytest

from examples.workflows import measure_motion as client
from examples.workflows.engineering_request import connect

DATA = Path(__file__).resolve().parents[1] / "docs/decisions/evidence/a08-motion"
RECIPES = set(client.motion.INPUTS)
VERSIONS = {f"4.{n}.0.1" for n in range(10, 14)}


def test_sources_and_native_jobs():
    models = json.loads((DATA / "sources.json").read_bytes())
    indexed = {m["case"]: m for m in models}
    assert len(indexed) == 8 and sum(m["files"] for m in models) == 162
    assert sum(len(m["requests"]) for m in models) == 39
    assert "node_speed_peak" not in indexed["hat"]["requests"]
    with (DATA / "jobs.csv").open(encoding="utf8", newline="") as file:
        jobs = list(csv.DictReader(file))
    assert len({r["job_id"] for r in jobs}) == len(jobs) == 165
    fields = ("version", "recipe", "mode", "status")
    assert {tuple(r[k] for k in fields) for r in jobs if r["scope"] == "fixture"} == set(
        product(VERSIONS, RECIPES, ("c", "runc"), ("passed", "rejected")))
    assert Counter((r["scope"], r["status"]) for r in jobs) == {
        ("fixture", "passed"): 40, ("fixture", "rejected"): 40, ("additional", "passed"): 81,
        ("missing_velocity", "rejected"): 4,
    }
    observations = {}
    for row in jobs:
        recipe = row["recipe"]
        model = indexed[row["case"]]
        params = json.loads(row["params"])
        if row["status"] == "rejected":
            assert not row["csv_sha256"] and not row["measured"]
            if row["scope"] == "missing_velocity":
                assert recipe == "node_speed_peak" and row["reason"] == "Missing stored node_velocity"
            else:
                assert params["end_state"] == model["states"] + 1
            continue
        actual = json.loads(row["measured"])
        assert len(row["csv_sha256"]) == 64 and all(actual[k] == v for k, v in params.items())
        assert 1 <= params["start_state"] < params["end_state"] <= model["states"]
        assert actual["start_time"] <= actual["end_time"]
        if row["scope"] == "additional":
            assert params == model["requests"][recipe]
        key = row["case"], recipe, tuple(params[k] for k in client.motion.INPUTS[recipe])
        assert actual == pytest.approx(observations.setdefault(key, actual), rel=2e-6, abs=1e-10)
    assert {r["version"] for r in jobs if r["scope"] == "missing_velocity"} == VERSIONS
    all_requests = {(m["case"], name) for m in models for name in m["requests"]}
    for version in VERSIONS:
        expected = all_requests if version == "4.13.0.1" else {
            item for item in all_requests if item[0] in ("hat", "uqpy", "Bolt_B_Explicit")}
        assert {(r["case"], r["recipe"]) for r in jobs
                if r["scope"] == "additional" and r["version"] == version} == expected


def test_diagnostic_values_change_even_when_display_state_does_not():
    rows = json.loads((DATA / "state-diagnostic.json").read_bytes())["rows"]
    assert [r["request"] for r in rows] == [3, 22]
    assert all(r["current"] == 1 and r["rc"] == 1 and r["all_exact"] for r in rows)
    assert rows[0]["x"] != rows[1]["x"] and rows[0]["time"] < rows[1]["time"]


@pytest.mark.parametrize("profile", ["compact", "full"])
def test_motion_bundle_discovery_over_stdio(profile, tmp_path):
    requests = json.loads((DATA / "sources.json").read_bytes())[0]["requests"]

    async def check():
        async with connect(tmp_path / "work", profile) as session:
            assert set(await client.discover(session, profile, requests)) == RECIPES

    asyncio.run(check())


@pytest.mark.parametrize("failure", ["missing", "changed", "file-type", "arity", "inside-source"])
def test_bad_measurement_stops_before_mcp(tmp_path, failure, monkeypatch):
    monkeypatch.delenv("LSPP_ALLOWED_ROOTS", raising=False)
    folder = tmp_path / "files"
    folder.mkdir()
    source = folder / ("d3plot01" if failure == "file-type" else "d3plot")
    source.write_bytes(b"synthetic for preflight")
    output = (folder if failure == "inside-source" else tmp_path) / "output"
    start = Mock(side_effect=AssertionError("must not open MCP"))
    monkeypatch.setattr(client, "mesh_session", start)
    ref = Mock(side_effect=ValueError("Missing stored node_velocity") if failure == "missing" else None,
               return_value={"family_sha256": "not-this-model"})
    monkeypatch.setattr(client.motion, "reference", ref)
    with pytest.raises(ValueError):
        asyncio.run(client.run(source, "node_speed_peak", [] if failure == "arity" else [12],
                               1, 2, output, Path(__file__)))
    start.assert_not_called()
    assert not output.exists()


def test_client_jobs_match_independent_fixture_captures():
    rows = json.loads((DATA / "clients.json").read_bytes())
    source = next(s for s in json.loads((DATA / "sources.json").read_bytes()) if s["case"] == "solid-int")
    with (DATA / "jobs.csv").open(encoding="utf8", newline="") as file:
        jobs = list(csv.DictReader(file))
    assert len(rows) == len({r["job_id"] for r in rows}) == 5
    assert not {r["job_id"] for r in rows}.intersection(j["job_id"] for j in jobs)
    assert {r["recipe"] for r in rows} == RECIPES
    assert {(r["profile"], r["mode"]) for r in rows} == {("compact", "c"), ("full", "runc")}
    for row in rows:
        recipe = row["recipe"]
        assert row["status"] == "succeeded" and row["file_version"] == "4.13.0.1"
        assert row["row_count"] == 1 and row["units"] == "as_stored"
        assert row["family_files"] == source["files"] and row["family_sha256"] == source["family_sha256"]
        assert row["parameters"] == source["requests"][recipe]
        match, = (j for j in jobs if j["scope"] == "fixture" and j["status"] == "passed"
                  and j["version"] == row["file_version"] and j["mode"] == row["mode"]
                  and j["recipe"] == recipe)
        assert json.loads(match["params"]) == row["parameters"]
        assert match["csv_sha256"] == row["csv_sha256"]
        assert json.loads(match["measured"]) == row["measured"]
        assert row["measured"].keys() == row["expected"].keys()
        for key, value in row["expected"].items():
            actual = row["measured"][key]
            if type(value) is int:
                assert type(actual) is int and actual == value
            else:
                assert actual == pytest.approx(value, rel=2e-6, abs=3e-5 if key.endswith("_deg") else 0)
