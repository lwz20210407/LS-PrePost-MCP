"""No installed resources, LS-PrePost process or third-party input required."""
import asyncio
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from examples.workflows import installed_taylor as t


@pytest.mark.parametrize("invalid", [False, True, 0, -215, 2.5, float("nan"), float("inf"), "215", 10_000])
def test_speed_is_positive_integer_in_recorded_units(invalid):
    with pytest.raises(ValueError):
        t.speed_values(invalid)


def test_only_the_velocity_pair_changes():
    a, b = t.speed_values(215), t.speed_values(300)
    assert a["VELTN"] == -215 and b["VELTN"] == -300 and t.UNITS == "mm-ms-kg-GPa"
    assert {k for k in a if a[k] != b[k]} == {"VELT", "VELTN"}


def test_missing_template_fails_before_output(tmp_path):
    with pytest.raises(ValueError, match="Taylor assets"):
        t.asset_snapshot({"filters": [], "templates": []}, tmp_path)


@pytest.mark.parametrize("key,index", [(t.TEMPLATE, 0), (t.TEMPLATE, 1), (t.FILTER, 0)])
def test_stale_identity_even_if_template_reference_unchanged(monkeypatch, tmp_path, key, index):
    sources = {k: [{"sha256": h} for h in group] for k, group in t.PINS.items()}
    catalog = {"filters": [{"id": t.FILTER}], "templates": [{"id": t.TEMPLATE}]}
    monkeypatch.setattr(t, "inventory", lambda *a: sources)
    assert t.asset_snapshot(catalog, tmp_path)[1] == sources
    sources[key][index]["sha256"] = "0"*64
    with pytest.raises(ValueError, match="differs"):
        t.asset_snapshot(catalog, tmp_path)


def test_asset_change_is_detected_between_operations(tmp_path):
    f = tmp_path / "source.txt"
    f.write_text("original")
    sources = {t.TEMPLATE: [t.fingerprint(f)]}
    t.unchanged(sources)
    f.write_text("modified")
    with pytest.raises(ValueError):
        t.unchanged(sources)


@pytest.mark.parametrize("fake", ["offsite", "bad_digest", "job_path"])
def test_artifact_is_in_the_owning_job_and_intact(fake, tmp_path):
    job = tmp_path / "jobs/a"
    job.mkdir(parents=True)
    path = job / "model.k"
    path.write_bytes(b"test")
    item = {"path": str(path), "sha256": t.digest(path)}
    result = {"job_id": "a", "artifacts": [item]}
    assert t.artifact(tmp_path, result, "model.k") == path
    if fake == "offsite":
        item["path"] = str(tmp_path / "model.k")
    elif fake == "bad_digest":
        path.write_bytes(b"unexpected")
    else:
        result["job_id"] = "../jobs/a"
    with pytest.raises(ValueError):
        t.artifact(tmp_path, result, "model.k")


@pytest.mark.parametrize("invalid", [{"tier": "verified"}, {"reference": "unbound"},
                                      {"versions_verified": ["4.13"]}, {"l2_case": "unexpected"}])
def test_no_native_support_claims_for_a_candidate(invalid):
    ref = "installed:test"
    claims = {"tier": "candidate", "origin": "installation", "reference": ref, "l2_case": None,
              "versions_verified": []}
    event = dict(operation="run_recipe", status="succeeded",
                 data=dict(backend="installation_adapter", recipe=claims, solver_validated=False))
    t.recipe(event, ref)
    claims.update(invalid)
    with pytest.raises(ValueError):
        t.recipe(event, ref)


@pytest.mark.parametrize("name", ["nodes", "elements", "states"])
def test_counts_must_be_exact(name):
    good = {"nodes": 3388, "elements": 3168, "states": 1}
    t.count_check(good)
    good[name] -= 1
    with pytest.raises(ValueError):
        t.count_check(good)


def fixtures(monkeypatch, path):
    records = {
        "*INITIAL_VELOCITY*": [dict(id=10, styp=2, vx=0, vy=-215, vz=0, omega=0, ivatn=0, icid=0, phase=0, irigid=0)],
        "*PART": [dict(pid=10, secid=10, mid=9999, eosid=0), dict(pid=20, secid=10, mid=20, eosid=0)],
        "*SECTION_SHELL": [dict(elform=14)],
        "*CONTROL_TERMINATION": [dict(endtim=.05)],
        "*DATABASE_BINARY_D3PLOT": [dict(npltc=40)],
        "*DATABASE_ELOUT": [dict(dt=2.5e-6)],
    }
    velocity = SimpleNamespace(parameter="veltn")
    def blocks(key):
        name = "*INITIAL_VELOCITY_GENERATION" if key == "*INITIAL_VELOCITY*" else key
        return [SimpleNamespace(name=name, data=item) for item in records[key]]

    def fields(block):
        return [SimpleNamespace(name=k, value=v, parameter=velocity.parameter if k == "vy" else None)
                for k, v in block.data.items()]

    deck = SimpleNamespace(warnings=[], includes=[], files=[path], blocks=blocks, fields=fields,
                           get=lambda block, key: SimpleNamespace(value=block.data[key]))
    monkeypatch.setattr(t.KeywordDeck, "load", lambda *a, **kw: deck)
    nodes = np.arange(1, 3389)
    coords = np.zeros((3388, 3))
    elems = np.arange(1, 3169)
    parts = np.where(elems % 2, 10, 20)
    links = np.column_stack([elems+x for x in range(4)])
    monkeypatch.setattr(t.geometry, "nodes", lambda d: (nodes, coords))
    monkeypatch.setattr(t.geometry, "elements", lambda *a: (elems, parts, links))
    return records, velocity, nodes, coords, elems, parts, links


@pytest.mark.parametrize("case", ["sign", "target", "x_axis", "rotation", "frame", "material", "section",
                                  "termination", "interval", "plot_count", "duplicate_node", "duplicate_element",
                                  "undefined_node", "nan", "other_part"])
def test_host_checks_fields_as_well_as_mesh(monkeypatch, tmp_path, case):
    path = tmp_path / "original.k"
    r, _, n, c, e, p, links = fixtures(monkeypatch, path)
    t.inspect_deck(path, 215)
    if case in ("sign", "target", "x_axis", "rotation", "frame"):
        key = dict(sign="vy", target="id", x_axis="vx", rotation="omega", frame="icid")[case]
        r["*INITIAL_VELOCITY*"][0][key] = 215
    elif case == "material":
        r["*PART"][0]["mid"] = 20
    elif case == "section":
        r["*SECTION_SHELL"][0]["elform"] = 16
    elif case == "termination":
        r["*CONTROL_TERMINATION"][0]["endtim"] = .06
    elif case == "interval":
        r["*DATABASE_ELOUT"][0]["dt"] *= 2
    elif case == "plot_count":
        r["*DATABASE_BINARY_D3PLOT"][0]["npltc"] = 39
    elif case == "duplicate_node":
        n[0] = n[1]
    elif case == "duplicate_element":
        e[1] = e[2]
    elif case == "undefined_node":
        links[0, 0] = 9999
    elif case == "nan":
        c[0, 0] = np.nan
    else:
        p[0] = 0
    with pytest.raises(ValueError):
        t.inspect_deck(path, 215)


def test_literal_and_reference_are_distinguished(monkeypatch, tmp_path):
    path = tmp_path / "local.k"
    _, velocity, *_ = fixtures(monkeypatch, path)
    assert t.inspect_deck(path, 215)[0]["velocity_source"] == "parameter"
    velocity.parameter = None
    with pytest.raises(ValueError):
        t.inspect_deck(path, 215)
    assert t.inspect_deck(path, 215, exported=True)[0]["velocity_source"] == "literal"


def test_existing_output_or_installation_is_never_used(tmp_path):
    templates = tmp_path / "install/templates"
    templates.mkdir(parents=True)
    with pytest.raises(ValueError):
        asyncio.run(t.run(templates, tmp_path / "install/other", 215))
    with pytest.raises(FileExistsError):
        asyncio.run(t.run(templates, tmp_path, 215))


def test_records_are_tied_to_the_client():
    src = Path(t.__file__).read_bytes().replace(b"\r\n", b"\n")
    root = Path(__file__).resolve().parents[1]
    record = json.loads((root / "docs/decisions/evidence/a08-taylor/observations.json").read_bytes())
    assert record["client_lf_sha256"] == hashlib.sha256(src).hexdigest()
    assert record["assets"] == {k: list(v) for k, v in t.PINS.items()}
    assert record["matches"] == 30 and record["matches_sha256"] == t.MATCHES
    assert record["asset_release"] == "4.13" and record["solver_validated"] is False
    assert record["native_velocity_evaluated"] is False
    assert record["changed_declaration_lines"] == [19, 22]
    assert len(record["runs"]) == 8
    assert {(r["version"], r["speed"], r["profile"]) for r in record["runs"]} == {
        (f"4.{v}", speed, profile) for v in range(10, 14) for speed, profile in ((215, "compact"), (300, "full"))
    }
    jobs = set()
    for r in record["runs"]:
        assert r["build"].startswith(r["version"] + ".")
        assert r["vy_mm_ms"] == -r["speed"] and r["velocity_source"] == "parameter"
        assert r["native_counts"] == {"nodes": 3388, "elements": 3168, "states": 1}
        assert r["part_ids"] == [10, 20] and r["max_coordinate_error_mm"] == 0
        assert r["model_sha256"] == record["host"][str(r["speed"])]["model_sha256"]
        assert len(r["export_sha256"]) == 64 and r["export_sha256"] != r["model_sha256"]
        assert set(r["jobs"]) == {"offline", "filter", "repeated", "inspect", "export"}
        jobs.update(r["jobs"].values())
    assert len(jobs) == 40
