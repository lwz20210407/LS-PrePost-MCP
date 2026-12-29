"""A09 host-only interruption recovery with the same table as the serial native run."""

import csv
import hashlib
import io
import json
import math
import re
import subprocess
from pathlib import Path

import pytest

from ls_prepost_mcp.automation.sweeps import _plot
from tests.sweep_source_checks import check_sweep_sources

ROOT = Path(__file__).resolve().parents[1]
HERE = ROOT / "docs/decisions/evidence/a09-host-grid"
HISTORY = HERE.parent / "a09-serial-grid"
CURRENT = json.loads((HERE / "observations.json").read_bytes())
RECOVERY = json.loads((HERE / "recovery-observations.json").read_bytes())
PERSISTENCE = json.loads((HERE / "persistence-observations.json").read_bytes())
DISCOVERY = json.loads((HERE / "contact-observations.json").read_bytes())
DECK = json.loads((HERE / "deck-observations.json").read_bytes())
VALIDATED = json.loads((HERE / "validation-observations.json").read_bytes())
SUMMARY = json.loads((HERE / "schema2-observations.json").read_bytes())
BEFORE = json.loads((HERE / "discovery-before-observations.json").read_bytes())
PRIOR = json.loads((HISTORY / "observations.json").read_bytes())


def sha(data):
    return hashlib.sha256(data).hexdigest()


def stable(data):
    return sha(json.dumps(data, sort_keys=True, allow_nan=False).encode())


def lf(path):
    return path.read_bytes().replace(b"\r\n", b"\n")


REPLAYS = pytest.mark.parametrize(
    ("prefix", "record"), [("discovery-before-", BEFORE), ("", CURRENT), ("recovery-", RECOVERY),
                           ("persistence-", PERSISTENCE), ("contact-", DISCOVERY), ("deck-", DECK), ("schema2-", SUMMARY),
                           ("validation-", VALIDATED)],
    ids=["before", "discovery", "recovery", "persistence", "contact", "deck", "schema2", "validation"],
)


@REPLAYS
def test_host_measurements_preserve_the_serial_execution_and_its_input(prefix, record):
    raw = lf(HERE / (prefix + "observations.json"))
    if record is VALIDATED:
        assert sha(raw) == "edfc43d318d83d818ea08a3752409e506fc2616e6dc026eb83c7dc623c3d9521"
    elif record is SUMMARY:
        assert sha(raw) == "ba01be1f9a58f3572ca1ded543c861fdf1d5e78d5bfe2d52d3081c98833766ce"
    elif record is DECK:
        assert sha(raw) == "ab3d50ff9ce0232cce397e3e2ba20f8a91dfdc74fce206565fc69671aac58a2e"
    elif record is DISCOVERY:
        assert sha(raw) == "a335c5e60b153b111ff40e26e43eba399a1f80dbd1f97b620a4240a0a4679c64"
    elif record is PERSISTENCE:
        assert sha(raw) == "330adb6cd8a04afdb5858f7c1fe65bcdfb9bb5ab2eeb21399618778e7fb91296"
    elif record is RECOVERY:
        assert sha(raw) == "02b49a8e4e40a2de1481307273108a1b49a1de48d13ce2bc94dbcbc162414d8f"
    elif record is BEFORE:
        assert sha(raw) == "6bbc65931e1119599bf5445c0dd0843aa67d3947bdc633c62cd6fe8898ae1fd4"
    else:
        assert sha(raw) == "712fc601135ce03e5c7bdb4d96abe2190290ba1d567e4bc3315a5806579f9a17"
    public_url = b"https://lsdyna.synopsys.com/example-14/"
    assert raw.count(public_url) == 1
    assert not re.search(rb"(?i)pythonwoking|appdata|[a-z]:[\\/]", raw.replace(public_url, b""))
    assert sha(lf(HISTORY / "observations.json")) == record["history"]
    assert sha(lf(HISTORY / "summary.csv")) == record["history_csv"]
    assert record["backend"] == "keyword" and record["workers"] == 2
    assert not record["accepted"] and not record["native_executed"] and not record["solver_executed"]
    assert record["parent"] != PRIOR["parent"] and record["plan"] != PRIOR["plan"]
    assert record["raw_files"] == 142 and record["status"] == "partial"
    assert record["counts"] == {"succeeded": 49, "failed": 1}
    assert record["source"]["model"] == PRIOR["model"] == record["aggregates"]["model.k"][0]
    assert record["source"]["cases"] == stable(PRIOR["cases"])
    if record is VALIDATED:
        assert record["source"]["files"] == 1381
        assert record["source"]["head"] == "a6dde2a55e0040b92b77af25596cbc47468134ff"
        assert record["source"]["source"] == "29726996091591bd0f262cab244e1126d9ae3facea7c022f40c761a635c75734"
    elif record is SUMMARY:
        assert record["source"]["files"] == 1344
        assert record["source"]["head"] == "ac0032ef9c150d93397ac839c71ffc1e3eca97bd"
        assert record["source"]["source"] == "1e487e37ee5e92e11a436e41ffcedf6373bd71af8962f143fe9b47a6ddb82723"
    elif record is DECK:
        assert record["source"]["files"] == 1333
        assert record["source"]["head"] == "ee5d35c810e1eec60c47a9795940f082dfe33741"
        assert record["source"]["source"] == "ed28089a392dc5788946f3130206c792a36ac8d4b289a4563983f5d060fa86e1"
    elif record is DISCOVERY:
        assert record["source"]["files"] == 1295
        assert record["source"]["head"] == "426616d8770b2c9db0ccd2f9e13104891230b436"
        assert record["source"]["source"] == "fa33dc98ff8771bfdbf3e931e3aaedfaaf72957e670af0933ae4025ef39373b7"
    elif record is PERSISTENCE:
        assert record["source"]["files"] == 1286
        assert record["source"]["head"] == "648be4db083f78f8b7304190093100e4593787ae"
        assert record["source"]["source"] == "4cd698456e62e7d08a9dc6a5798407cd0c23349a9f89732956d5642c51e00e47"
    elif record is RECOVERY:
        assert record["source"]["files"] == 1276
        assert record["source"]["head"] == "9d77ff8f0070e80a7162c399969cc46dbb07ad93"
        assert record["source"]["source"] == "f1c33484e536f3b282cd8ce597a5df192b0c26d804e8509b6f742794a20d9509"
    elif record is BEFORE:
        assert record["source"]["files"] == 1200
        assert record["source"]["head"] == "e4a759614b7c245a4ab585e2f3783d4b28644208"
        assert record["source"]["source"] == "5baf840f473bebdb2ce91532ac7acfca83bf6ab6316cd1e091457798d23cd2e8"
    else:
        assert record["source"]["files"] == 1226
        assert record["source"]["head"] == "565bf203fb9d52a31c2a74469a995b75749d2b52"
        assert record["source"]["source"] == "1c7846ba41f1a3025375a80cb9d035d254c9bf37e3156708bb9abc7cdcbbeaf4"
    previous = json.loads((HERE.parent / "a09-publication-guard/observations.json").read_bytes())["source_lf"]
    assert previous.keys() == record["bindings"].keys() and len(previous) == 24
    changed = [path for path, value in record["bindings"].items() if value != previous[path]]
    if record is BEFORE:
        assert previous == record["bindings"]
    elif record is CURRENT:
        assert changed == ["src/ls_prepost_mcp/automation/recipes.py"]
    elif record is RECOVERY:
        assert [k for k, v in record["bindings"].items() if v != CURRENT["bindings"][k]] == [
            "src/ls_prepost_mcp/automation/recipes.py", "src/ls_prepost_mcp/automation/sweeps.py",
            "src/ls_prepost_mcp/domain/model/geometry.py", "src/ls_prepost_mcp/server.py",
        ]
    elif record is PERSISTENCE:
        assert [k for k, v in record["bindings"].items() if v != RECOVERY["bindings"][k]] == [
            "src/ls_prepost_mcp/domain/model/persist.py",
        ]
    elif record is DISCOVERY:
        assert [k for k, v in record["bindings"].items() if v != PERSISTENCE["bindings"][k]] == [
            "src/ls_prepost_mcp/automation/recipes.py",
            "src/ls_prepost_mcp/automation/velocity_sweep.py",
            "src/ls_prepost_mcp/domain/model/geometry.py",
            "src/ls_prepost_mcp/server.py",
        ]
    elif record is DECK:
        assert [k for k, v in record["bindings"].items() if v != DISCOVERY["bindings"][k]] == [
            "src/ls_prepost_mcp/domain/model/deck.py", "src/ls_prepost_mcp/domain/model/persist.py",
            "src/ls_prepost_mcp/service.py",
        ]
        independent = json.loads((HERE.parent / "a09-publication-guard/deck-lines.json").read_bytes())
        assert record["bindings"] == independent["source_lf"]
        assert record["source"]["head"] == independent["controls"]["D68"]["head"]
    elif record is SUMMARY:
        assert [k for k, v in record["bindings"].items() if v != DECK["bindings"][k]] == [
            "src/ls_prepost_mcp/automation/sweeps.py", "src/ls_prepost_mcp/automation/velocity_sweep.py",
            "src/ls_prepost_mcp/compact_server.py", "src/ls_prepost_mcp/domain/model/geometry.py",
        ]
        independent = json.loads((HERE.parent / "a09-publication-guard/schema2-lines.json").read_bytes())
        assert record["bindings"] == independent["source_lf"]
        assert record["source"]["head"] == independent["controls"]["D69"]["head"]
    else:
        assert record is VALIDATED
        assert record["bindings"].keys() == SUMMARY["bindings"].keys()
        assert [k for k, v in record["bindings"].items() if v != SUMMARY["bindings"][k]] == [
            "src/ls_prepost_mcp/automation/recipes.py", "src/ls_prepost_mcp/domain/model/persist.py",
        ]
        independent = json.loads((HERE.parent / "a09-publication-guard/validation-lines.json").read_bytes())
        assert record["bindings"] == independent["source_lf"]
        assert record["source"]["head"] == independent["controls"]["D75"]["head"]
        assert record["parent"] != independent["mcp"]["D75"]["job"]
        check_sweep_sources(record["bindings"])


@REPLAYS
def test_archived_grid_sources_match_the_recorded_tree(prefix, record):
    def git(*args, data=None):
        return subprocess.check_output(["git", *args], cwd=ROOT, input=data, timeout=35)

    if git("rev-parse", "--is-shallow-repository").strip() == b"true":
        pytest.skip("The measured files require the original Git objects")
    head = record["source"]["head"]
    assert git("rev-parse", head + "^{tree}").decode().strip() == record["source"]["tree"]
    rows = "".join(f"{head}:{path}\n" for path in record["bindings"])
    stream = io.BytesIO(git("cat-file", "--batch", data=rows.encode()))
    for path, value in record["bindings"].items():
        _, kind, length = stream.readline().split()
        assert kind == b"blob" and sha(stream.read(int(length)).replace(b"\r\n", b"\n")) == value, path
        assert stream.read(1) == b"\n"
    assert not stream.read()


@REPLAYS
def test_interrupted_case_and_completed_files_are_never_rewritten(prefix, record):
    stamps = record["stamps"]
    assert len(stamps) == 99 and "c24/distance.csv" not in stamps
    assert record["prior_receipts"] == 25 and record["case24"] == PRIOR["invalid"]
    assert record["case25"]["id"] == "grid_4_4"
    assert record["case25"]["sha256"] == stamps["c25/distance.csv"][1]
    assert set(record["aggregates"]) == {"distance.svg", "job.json", "model.k", "summary.csv"}
    assert all(time > 0 and re.fullmatch("[a-f0-9]{64}", digest) for time, digest in stamps.values())
    assert all(time > 0 and re.fullmatch("[a-f0-9]{64}", digest) for digest, time in record["aggregates"].values())
    assert len(record["phases"]) == 4
    for step, phase, profile, code, count, end in zip(
        record["phases"], ("pause", "stop", "resume", "repeat"), ("full", "compact", "full", "compact"),
        (0, 77, 0, 0), (26, 50, 99, 99), (13, 25, 50, 50),
    ):
        assert (step["phase"], step["profile"], step["code"], step["files"]) == (phase, profile, code, count)
        assert step["samples"] > 0 and not step["orphaned"] and step["native_processes"] == 0
        assert (step["reply"] is None) is (phase == "stop")
        names = {f"c{i:02}/case.json" for i in range(end)}
        names |= {f"c{i:02}/distance.csv" for i in range(end) if i != 24}
        arguments = dict(model="plate.k", cases=PRIOR["cases"], backend="keyword", recipe="node_distance",
                         workers=2, launch_mode="c")
        if phase != "pause":
            arguments["resume_job_id"] = record["parent"]
        if phase in ("pause", "stop"):
            arguments["max_cases"] = 13
        if phase == "stop":
            names.add("c25/distance.csv")
            assert "c25/case.json" not in names
        if profile == "compact":
            arguments = dict(operation="run_sweep", execution="direct", arguments=arguments)
        assert step["tool"] == ("lspp_run_operation" if profile == "compact" else "run_sweep")
        assert stable(dict(name=step["tool"], arguments=arguments)) == step["request"]
        assert len(names) == count and stable({p: stamps[p] for p in names}) == step["manifest"]


@REPLAYS
def test_all_results_match_the_grid_and_the_separate_414_series(prefix, record):
    raw = lf(HERE / (prefix + "summary.csv"))
    assert sha(raw) == record["csv_lf"]
    assert sha(raw.replace(b"\n", b"\r\n")) == record["aggregates"]["summary.csv"][0]
    rows = list(csv.DictReader(raw.decode().splitlines(), strict=True))
    history = list(csv.DictReader(lf(HISTORY / "summary.csv").decode().splitlines(), strict=True))
    assert len(rows) == len(history) == 50
    errors, points = [], []
    for i, (row, prior) in enumerate(zip(rows, history)):
        assert all(row[k] == prior[k] for k in ("id", "start_id", "end_id", "model_sha256", "status"))
        assert row["model_sha256"] == PRIOR["model"] and row["plan_sha256"] == record["plan"]
        assert row["start_id"] == "161" and not row["job_id"]
        if record is SUMMARY or record is VALIDATED:
            assert row["error"] == (PRIOR["invalid"]["error"] if i == 24 else "")
        else:
            assert "error" not in row
        if i == 24:
            assert row["status"] == "failed" and row["end_id"] == "161" and not row["artifact"]
            assert not any(row[k] for k in ("dx", "dy", "dz", "distance", "sha256"))
            points.append({"status": "failed"})
            continue
        a, b = divmod(i - int(i > 24), 7)
        assert row["id"] == f"grid_{a + 1}_{b + 1}" and row["status"] == "succeeded"
        assert int(row["end_id"]) == 4 + 36 * (a + 1) + 4 * (b + 1)
        assert row["artifact"] == f"c{i:02}/distance.csv" and row["sha256"] == record["stamps"][row["artifact"]][1]
        expected = ((a - 3) * 1.25, (b - 3) * 1.25, 1.0)
        for key, value in zip(("dx", "dy", "dz", "distance"), (*expected, math.hypot(*expected))):
            assert float(row[key]) == value and math.isclose(value, float(prior[key]), rel_tol=1e-6)
            errors.append(abs(value - float(prior[key])))
        points.append(dict(id=row["id"], status="succeeded", values={"distance": float(row["distance"])}))
    assert len(errors) == 196 and max(errors) == record["max_error_vs_native"] < 4.328e-10
    svg = lf(HISTORY / "distance.svg")
    assert sha(svg) == record["svg_lf"] == record["aggregates"]["distance.svg"][0]
    assert svg == _plot(points) and svg.count(b"<circle ") == 49


def test_recipe_discovery_replay_has_distinct_jobs_and_identical_numeric_results():
    assert BEFORE["parent"] != CURRENT["parent"] and BEFORE["plan"] != CURRENT["plan"]
    assert BEFORE["bindings"].keys() == CURRENT["bindings"].keys()
    changed = [p for p in CURRENT["bindings"] if CURRENT["bindings"][p] != BEFORE["bindings"][p]]
    assert changed == ["src/ls_prepost_mcp/automation/recipes.py"]
    assert len({r["parent"] for r in (BEFORE, CURRENT, RECOVERY, PERSISTENCE, DISCOVERY, DECK, SUMMARY, VALIDATED)}) == 8
    assert len({r["plan"] for r in (BEFORE, CURRENT, RECOVERY, PERSISTENCE, DISCOVERY, DECK, SUMMARY, VALIDATED)}) == 8
    for filename, record in (
        ("summary.csv", CURRENT), ("discovery-before-summary.csv", BEFORE), ("recovery-summary.csv", RECOVERY),
        ("persistence-summary.csv", PERSISTENCE), ("contact-summary.csv", DISCOVERY), ("deck-summary.csv", DECK),
        ("schema2-summary.csv", SUMMARY), ("validation-summary.csv", VALIDATED),
    ):
        rows = list(csv.DictReader(lf(HERE / filename).decode().splitlines(), strict=True))
        assert len(rows) == 50
        for i, row in enumerate(rows):
            if record is SUMMARY or record is VALIDATED:
                assert row.pop("error") == (PRIOR["invalid"]["error"] if i == 24 else "")
            assert row.pop("plan_sha256") == record["plan"]
        if record is CURRENT:
            expected = rows
        else:
            assert rows == expected


def test_caller_stop_drains_two_claims_and_resumes_each_remaining_row_once():
    raw = lf(HERE / "interrupt-observations.json")
    assert sha(raw) == "d02de3b1b019a46c96a30ff8bcea3862e72ad14b99c3fb36abe60d1860778b92"
    stop = json.loads(raw)
    assert stop["source"] == "b4574709761d16d133ba3e86a6c622023f97fef5"
    assert stop["snapshot"] == "bb9d725108414d83cd733c236b443380390426ddadc17d2e7907bbae0ee21496"
    assert stop["source_files"] == 1349 and stop["private_files"] == 127
    assert stop["interrupt"] == "_thread.interrupt_main" and stop["transport"] == "in-process"
    assert not stop["native"] and not stop["solver"] and not stop["accepted"]
    assert stop["backend"] == "keyword" and stop["workers"] == 2
    assert stop["cases"] == stable(PRIOR["cases"]) and stop["model"] == PRIOR["model"]
    assert stop["invalid"] == PRIOR["invalid"] and stop["counts"] == {"succeeded": 49, "failed": 1}
    assert stop["parent"] not in (VALIDATED["parent"], SUMMARY["parent"], PRIOR["parent"])
    assert stop["plan"] not in (VALIDATED["plan"], SUMMARY["plan"], PRIOR["plan"])
    assert len(stop["stamps"]) == 99
    for i in range(50):
        assert f"c{i:02}/case.json" in stop["stamps"]
        assert (f"c{i:02}/distance.csv" in stop["stamps"]) is (i != 24)
    phases = [("pause", "full", 0, 23), ("stop", "compact", 23, 25),
              ("resume", "full", 25, 50), ("repeat", "compact", 50, 50)]
    for (label, profile, start, end), row in zip(phases, stop["phases"], strict=True):
        assert row["phase"] == label and row["profile"] == profile
        assert row["caller_interrupted"] is (label == "stop")
        assert sorted(row["claimed"]) == sorted(row["finished"]) == list(range(start, end))
        stamps = {p: v for p, v in stop["stamps"].items() if int(p[1:3]) < end}
        assert row["stamps"] == stable(stamps) and row["files"] == len(stamps)
        assert row["receipts"] == end
        assert row["aggregates"] == stable(stop["aggregates"]["pause" if end < 50 else "resume"])
    raw_csv = lf(HERE / "interrupt-summary.csv")
    assert sha(raw_csv) == stop["csv_lf"]
    baseline = csv.DictReader(lf(HERE / "schema2-summary.csv").decode("ascii").splitlines(), strict=True)
    current = csv.DictReader(raw_csv.decode("ascii").splitlines(), strict=True)
    assert current.fieldnames == baseline.fieldnames
    for i, (actual, old, case) in enumerate(zip(current, baseline, PRIOR["cases"], strict=True)):
        assert actual.pop("plan_sha256") == stop["plan"]
        assert old.pop("plan_sha256") == SUMMARY["plan"]
        assert actual == old and actual["id"] == case["id"]
        if i == 24:
            assert actual["error"] == PRIOR["invalid"]["error"] and not actual["artifact"]
        else:
            assert actual["sha256"] == stop["stamps"][actual["artifact"]][1]
