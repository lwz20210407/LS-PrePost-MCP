"""Cross-check pre-dispatch inputs without treating the host runs as native jobs."""

import json
import re
import subprocess
from collections import Counter

from tests.contact_audit_scope import CURRENT, EV, ROOT, lf, mesh_replay, observations, raw, sha

UPDATED = "e2d2d955d80acf9cccbd96d9871aa30ef209c9cc"


def test_replayed_routes_bind_each_change_and_retain_the_original_counterexamples():
    data = mesh_replay()
    prior = observations()
    assert data["previous"] == prior["current"] and data["discovery"] == prior["discovery"]
    assert data["entry_boundary"] == "Service.run_script" and data["source"] == "4.13.0.1"
    assert not data["native_executed"] and not data["solver_run"] and data["only_replaced_absolute_model_path"]
    assert data["tree"] == "576dbf519536ddabd1978c8104509c5c2a1095e9"
    assert data["current"] == dict(head=UPDATED, snapshot="161e6cceee604cae07299cf59851a2c5bffb7addd3d077eb8d6e87eafa89b5a8",
                                   dirty=False, count=1240)
    files = subprocess.check_output(
        ["git", "diff", "--name-only", CURRENT, UPDATED, "--", "src"], cwd=ROOT, timeout=30, text=True
    ).splitlines()
    assert set(files) == set(data["changed"]) == {
        "src/ls_prepost_mcp/" + name + ".py"
        for name in ("domain/model/operations", "domain/model/selectors", "domain/model/quality",
                     "domain/model/joint_checks", "native/versions", "native_views")
    }
    for path in files:
        versions = data["changed"][path]
        assert sha(raw(CURRENT, path)) == versions["before"] != versions["after"] == sha(raw(UPDATED, path))
    assert len(set(data["raw_verified_sha256_lf"])) == 2
    rows = data["rows"]
    assert [r for r in rows if r["group"] != "entry"] == prior["rows"]
    assert len(rows) == data["route_count"] == 50
    assert sum(len(r["host"]) for r in rows) == data["host_checks"] == 70
    assert Counter(r["group"] for r in rows) == dict(entry=10, defaults=10, options=10, p09t1=10, p09t2=10)
    assert len({(r["group"], r["case"]) for r in rows}) == 50
    assert all(re.fullmatch("[0-9a-f]{64}", h["mesh"]) for r in rows for h in r["host"])
    direct = [r for r in rows if r["group"] == "entry"]
    defaults = [r for r in rows if r["group"] == "defaults"]
    for entry in direct:
        counterpart, = (r for r in defaults if r["model"] == entry["model"])
        for name in ("script", "recipe", "parameters", "options"):
            assert entry[name] == counterpart[name]
        assert entry["host"][1:] == counterpart["host"] and entry["host"][0]["check"] == "passed"
    for group in ("p09t1", "p09t2"):
        assert {r["case"] for r in rows if r["group"] == group and r["host"][0]["check"] == "failed"} == {
            "compact", "missing_material", "duplicate_material", "missing_node", "inverted", "coincident"}


def test_every_native_family_used_exactly_the_same_inputs_at_the_measured_boundary():
    data = mesh_replay()
    names = {"defaults": "p06-identified-contact-replay/defaults.json",
             "options": "p06-identified-contact-replay/options.json",
             "entry": "p06-identified-contact-replay/entry.json",
             "p09t1": "p09-model-audit-t1-replay/entry.json", "p09t2": "p09-model-audit-t2-replay/recipes.json"}
    assert set(names.values()) == set(data["archive_sha256_lf"])
    versions = {f"4.{version}.0.1" for version in range(10, 15)}
    for group, path in names.items():
        source = lf((EV / path).read_bytes())
        assert sha(source) == data["archive_sha256_lf"][path]
        runs = json.loads(source)["runs"]
        for row in (r for r in data["rows"] if r["group"] == group):
            assert row["entry"] == ("run_recipe" if group in ("defaults", "p09t2") else "check_model")
            if group.startswith("p09"):
                assert row["task"] == "P09" and len(runs) == 5
                assert {r["version"] for r in runs} == versions
                programs = [r["cases"][row["case"]]["program"] for r in runs]
            else:
                assert row["task"] == "P06"
                case, phase = row["case"].split("/")
                subset = [r for r in runs if r["leaf"] == case]
                assert {r["file_version"] for r in subset} == versions
                assert all(r["recipe"] == row["recipe"] and r["parameters"] == row["parameters"] for r in subset)
                assert all(r[phase]["operation"] == row["entry"] for r in subset)
                programs = [r[phase]["steps"][0] for r in subset]
                assert {p["phase"] for p in programs} == {"count"}
            assert len(programs) == 5
            assert {p["model_sha256"] for p in programs} == {row["model"]}
            assert {p["program_sha256"] for p in programs} == {row["script"]}
