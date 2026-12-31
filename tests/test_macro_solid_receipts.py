"""Offline verification of the A05.3 mixed-model selections. No native process."""

import hashlib
import json
import re
from datetime import datetime
from pathlib import Path

import pytest

from ls_prepost_mcp.native_macros import compile_macro

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "docs/decisions/evidence"
FIXTURE = ROOT / "examples/native/macro_pick"
RAW = (DATA / "a05-solid-selection/observations.json").read_bytes().replace(b"\r\n", b"\n")
OBS = json.loads(RAW)
BOLT = json.loads((DATA / "a05-mixed-picks/observations.json").read_bytes())["fixtures"]
CASES = {
    "demo-solid": [106],
    "demo-core": [101, 106],
    "bolt-solid": [100000],
    "bolt-core": list(range(100000, 100784)),
}


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def digest(rows):
    return sha(json.dumps(rows, sort_keys=True, separators=(",", ":")).encode("ascii"))


def native_lines(lines):
    return sha("".join(f"{line}\r\n" for line in lines).encode("ascii"))


def test_coverage_and_serial_intervals():
    assert sha(RAW) == "616f29dde6352806a8bff690ad1ff7bf548200c5919b8b71b70c194480496916"
    assert not re.search(rb"(?i)pythonwoking|[a-z]:[\\/]|users|appdata|/temp/", RAW)
    assert OBS["head"] == "fa95be45cdcd25868549bc2e7f4ec1ce3fc82162"
    assert OBS["tree"] == "eabaad3c5c0fd861b9dd92e71e610e5657f15f67"
    assert OBS["snapshot"] == "b4b262112a57f4af645666f0b5c98c359f731d9c2aee7654bf27df47124a5580"
    assert not any(OBS[k] for k in ("formal_acceptance", "native_panel", "interactive", "solver"))
    expected = {(str(v), case) for v in range(410, 415) for case in CASES}
    jobs = set()
    previews = set()
    intervals = []
    exports = set()
    runs = OBS["runs"]
    assert set(OBS["profiles"]) == {str(v) for v in range(410, 415)}
    for version, info in OBS["profiles"].items():
        assert info["file_version"] == f"4.{version[1:]}.0.1"
        assert info["conflict"] == (version in ("410", "411"))
        assert info["fixed_file_version"] == ("4.9.0.1" if info["conflict"] else info["file_version"])
    for row in runs:
        actions = ["query_entities", "prepare_native_program", "prepare_native_program"]
        statuses = ["succeeded", "prepared", "prepared"]
        case = row["case"]
        assert row["profile"] == ("compact" if case.endswith("-core") else "full")
        assert (row["phase"] == "original") == (row["version"] == "413" and case.startswith("bolt-"))
        if "observed" in row:
            obs = row["observed"]
            expected.remove((row["version"], case))
            assert row["status"] == "succeeded" and row["artifacts"] == 6
            assert obs["isolation"] == "windows_job" and obs["returncode"] == 0 and obs["engine"] == "unverified"
            intervals.append(tuple(datetime.fromisoformat(obs[k]) for k in ("start", "finish")))
            exports.add(obs["export_sha256"])
            actions.append("execute_native_program")
            statuses.append("succeeded")
        else:
            assert row["version"] == "413" and row["status"] == "prepared" and row["artifacts"] == 4
            previews.add(case)
        assert [j["action"] for j in row["jobs"]] == actions
        assert [j["status"] for j in row["jobs"]] == statuses
        for job in row["jobs"]:
            assert re.fullmatch("[a-f0-9]{32}", job["id"]) and job["id"] not in jobs
            jobs.add(job["id"])
    assert not expected and previews == CASES.keys()
    assert len(intervals) == len(exports) == OBS["native"] == 20
    assert len(previews) == OBS["previews"] == 4
    assert len(jobs) == OBS["jobs"] == 92 and OBS["files"] == sum(r["files"] for r in runs)
    assert sum(r["artifacts"] for r in runs) == 136
    for version in OBS["profiles"]:
        for dataset in ("demo", "bolt"):
            pair = [
                r["observed"]["normalized_export_sha256"]
                for r in runs
                if "observed" in r and r["version"] == version and r["case"].startswith(dataset + "-")
            ]
            assert len(pair) == 2 and pair[0] == pair[1]
    intervals.sort()
    assert all(a < b for a, b in intervals)
    assert all(x[1] < y[0] for x, y in zip(intervals, intervals[1:]))


def test_solid_mesh_and_part_assignments():
    demo = OBS["models"]["demo"]
    flat = OBS["models"]["bolt"]
    for name in ("core.k", "core.json", "solid.json", "solid.mac"):
        raw = (FIXTURE / name).read_bytes().replace(b"\r\n", b"\n")
        assert sha(raw) == OBS["source_lf"][f"examples/native/macro_pick/{name}"]
    text = (FIXTURE / "core.k").read_text(encoding="ascii")
    assert sha(text.replace("\n", "\r\n").encode("ascii")) == demo["model_sha256"]
    assert BOLT["keys"]["flat.k"] == flat["model_sha256"]
    assert flat["counts"] == {"solid": 784, "shell": 648, "beam": 70}
    assert flat["singleton_sets"] == {"8701": [200004], "8702": [200000], "8703": [100000], "8704": [20]}
    assert flat["by_pid"]["solid"] == {"10": 784}
    assert flat["family_sha256"]["solid"] == OBS["cases"]["bolt-core"]["topology_sha256"]
    assert digest([[100000, *BOLT["solid"]]]) == OBS["cases"]["bolt-solid"]["topology_sha256"]
    for model, nodes, parts, total in ((demo, 16, 3, 4), (flat, 2126, 7, 1502)):
        assert (model["nodes"], model["parts"], model["total_elements"]) == (nodes, parts, total)
        assert model["coordinates_checked"] == 3 * nodes and model["max_abs_error"] == 0
        assert {k: sum(v.values()) for k, v in model["by_pid"].items()} == model["counts"]
    solids = {}
    for kind in ("solid", "shell"):
        card = text.split("*ELEMENT_" + kind.upper() + "\n")[1].split("*", 1)[0]
        rows = [list(map(int, line.split(","))) for line in card.splitlines()]
        assert digest(sorted(rows)) == demo["family_sha256"][kind]
        if kind == "solid":
            solids = {r[0]: r for r in rows}
    assert {i: r[1] for i, r in solids.items()} == {106: 10, 101: 10, 117: 15}
    assert demo["by_pid"]["shell"] == {"20": 1}
    for case in ("demo-solid", "demo-core"):
        assert digest([solids[i] for i in CASES[case]]) == OBS["cases"][case]["topology_sha256"]


@pytest.mark.parametrize("case", CASES)
def test_bound_macro_and_every_serial_readback(case):
    dataset, scope = case.split("-")
    pick = OBS["cases"][case]
    expected = CASES[case]
    assert pick["count"] == len(expected) and pick["selected_ids_sha256"] == digest(expected)
    name, uid = ("Core", 10) if scope == "core" else ("Cell", expected[0])
    assert pick["entity"] == uid and pick["parameters"] == {name: uid}
    assert pick["macro"] == "check_" + scope
    macro = (FIXTURE / "solid.mac").read_text(encoding="ascii")
    _, bound, meta = compile_macro(macro, {name: uid}, pick["macro"], bound_picks=[name])
    assert meta["pick_domains"] == {name: "element" if name == "Cell" else "part"}
    assert native_lines(bound.splitlines()) == pick["replay_sha256"]
    nodes, elements, parts = (
        (2126, 1502, [10, 20, 100, 101, 110, 120, 310]) if dataset == "bolt" else (16, 4, [10, 15, 20])
    )
    suffix = f"solid {uid}(e)" if scope == "solid" else "part 10"
    trace = [
        "new", 'open keyword "input_data"', "genselect clear", 'runscript "ready.scl"', "openc",
        f"parameter {name} {uid}", "genselect clear", "genselect target solid", f"genselect solid add {suffix}",
        f'save keyword "selected-{scope}.k"', 'runscript "selection.scl"', 'runscript "complete.scl"', "exit",
    ]
    rows = [r["observed"] for r in OBS["runs"] if r["case"] == case and "observed" in r]
    assert len(rows) == 5
    for row in rows:
        assert row["keyword_warnings"] == (2 if dataset == "bolt" else 0)
        assert row["trace_sha256"] == digest(trace)
        assert row["ready_sha256"] == native_lines([f"{nodes} 0"])
        assert row["readback_order_sha256"] == digest(expected)
        assert row["selection_sha256"] == native_lines([len(expected), *expected])
        assert row["end_sha256"] == native_lines([f"{nodes} {elements} 1"])
        assert row["visibility_sha256"] == native_lines([len(parts), *(f"{pid} 1" for pid in parts)])
