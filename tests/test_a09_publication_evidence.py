"""Check host-only A09 failure, recovery and post-response modification observations."""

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

ROOT = Path(__file__).resolve().parents[1]
HERE = ROOT / "docs/decisions/evidence/a09-publication-guard"
DATA = json.loads((HERE / "observations.json").read_bytes())
CURRENT = json.loads((HERE / "physical-lines.json").read_bytes())
PERSISTENCE = json.loads((HERE / "persistence-lines.json").read_bytes())
DISCOVERY = json.loads((HERE / "contact-lines.json").read_bytes())
DECK = json.loads((HERE / "deck-lines.json").read_bytes())
VALIDATED = json.loads((HERE / "validation-lines.json").read_bytes())
SUMMARY = json.loads((HERE / "schema2-lines.json").read_bytes())
HEADS = {
    "D34": "c7e5663c553718f81328e42108cf388ac7cf07bf",
    "D35": "455b0de94d1d8b710aef1577393015beb697bf86",
    "D36": "a02e19b53e43297ac6eacc27922aa5bc47b1c9ac",
    "D37": "9eb73cf856ccc0a8441763a24fc0b84b3db5443e",
}


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def lf(path):
    return path.read_bytes().replace(b"\r\n", b"\n")


def stable(value):
    return sha(json.dumps(value, sort_keys=True, allow_nan=False).encode())


def test_sources_are_bound_to_measured_checkouts():
    raw = lf(HERE / "observations.json")
    assert sha(raw) == "ea036b9b078ccb1079693374bff7fe57a1c8d74273eb48f61b7d0bb0c3df4aa2"
    assert not re.search(rb"(?i)[a-z]:[\\/]|\\\\|pythonwoking|appdata", raw)
    assert DATA["task"] == "A09" and DATA["schema_version"] == 1
    assert all(DATA[k] is False for k in ("native_executed", "solver_executed", "acceptance_changed"))
    controls = DATA["controls"]
    assert {k: c["head"] for k, c in controls.items()} == HEADS
    assert [c["files"] for c in controls.values()] == [1180, 1187, 1196, 1197]
    assert controls["D37"]["snapshot"] == "2201175cff5b49d977fbfee05728334346943a9d95998b8072c12f05574a4a9e"
    assert len(DATA["source_lf"]) == 24
    sweep = "src/ls_prepost_mcp/automation/sweeps.py"
    assert DATA["source_lf"][sweep] == controls["D37"]["sweeps_lf"]
    updated = lf(HERE / "physical-lines.json")
    assert sha(updated) == "ba5ef3ec0ddb02fd9a9457b0d5cbe6ff905ca10734542843abfb426ebb9795bc"
    assert not re.search(rb"(?i)[a-z]:[\/]|\\|pythonwoking|appdata", updated)
    assert CURRENT["previous_archive_lf"] == sha(raw) and CURRENT["schema_version"] == 2
    assert set(CURRENT["controls"]) == set(CURRENT["mcp"]) == {"D56"}
    assert all(CURRENT[k] == DATA[k] for k in (
        "task", "native_executed", "solver_executed", "acceptance_changed",
        "model", "model_nodes", "table", "legacy_table_lf", "legacy_native_sources",
    ))
    latest = CURRENT["controls"]["D56"]
    assert latest["head"] == "9d77ff8f0070e80a7162c399969cc46dbb07ad93"
    assert latest["files"] == 1276 and latest["native"] is False
    assert latest["snapshot"] == "f1c33484e536f3b282cd8ce597a5df192b0c26d804e8509b6f742794a20d9509"
    assert latest["sweeps_lf"] == CURRENT["source_lf"][sweep] == DECK["source_lf"][sweep]
    assert CURRENT["source_lf"].keys() == DATA["source_lf"].keys()
    assert {k for k, v in CURRENT["source_lf"].items() if v != DATA["source_lf"][k]} == {
        sweep, "src/ls_prepost_mcp/automation/recipes.py", "src/ls_prepost_mcp/server.py",
        "src/ls_prepost_mcp/domain/model/geometry.py",
    }
    replay = lf(HERE / "persistence-lines.json")
    assert sha(replay) == "8639886c48f8b11db14166c0beac506c28f85f559828e582571acb111f1dfffe"
    assert not re.search(rb"(?i)[a-z]:[\/]|\\|pythonwoking|appdata", replay)
    assert PERSISTENCE["schema_version"] == 3 and PERSISTENCE["previous_physical_lines_lf"] == sha(updated)
    assert PERSISTENCE["previous_archive_lf"] == sha(raw)
    assert set(PERSISTENCE["controls"]) == set(PERSISTENCE["mcp"]) == {"D59"}
    assert all(PERSISTENCE[k] == CURRENT[k] for k in (
        "task", "native_executed", "solver_executed", "acceptance_changed",
        "model", "model_nodes", "table", "legacy_table_lf", "legacy_native_sources",
    ))
    refreshed = PERSISTENCE["controls"]["D59"]
    assert refreshed["head"] == "648be4db083f78f8b7304190093100e4593787ae"
    assert refreshed["files"] == 1286 and not refreshed["native"]
    assert refreshed["snapshot"] == "4cd698456e62e7d08a9dc6a5798407cd0c23349a9f89732956d5642c51e00e47"
    assert refreshed["sweeps_lf"] == latest["sweeps_lf"]
    grid = json.loads((HERE.parent / "a09-host-grid/persistence-observations.json").read_bytes())
    assert PERSISTENCE["source_lf"] == grid["bindings"]
    assert PERSISTENCE["source_lf"].keys() == CURRENT["source_lf"].keys()
    assert [k for k, v in PERSISTENCE["source_lf"].items() if CURRENT["source_lf"][k] != v] == [
        "src/ls_prepost_mcp/domain/model/persist.py",
    ]
    contact = lf(HERE / "contact-lines.json")
    assert sha(contact) == "630697ff0c28b94b4e196fd026145abe9bf333e76ff6acc685595f58c794eb8a"
    assert not re.search(rb"(?i)[a-z]:[\\/]|\\\\|pythonwoking|appdata", contact)
    assert DISCOVERY["schema_version"] == 4 and DISCOVERY["previous_persistence_lines_lf"] == sha(replay)
    assert DISCOVERY["previous_physical_lines_lf"] == sha(updated)
    assert DISCOVERY["previous_archive_lf"] == sha(raw)
    assert set(DISCOVERY["controls"]) == set(DISCOVERY["mcp"]) == {"D62"}
    assert all(DISCOVERY[k] == PERSISTENCE[k] for k in (
        "task", "native_executed", "solver_executed", "acceptance_changed",
        "model", "model_nodes", "table", "legacy_table_lf", "legacy_native_sources",
    ))
    active = DISCOVERY["controls"]["D62"]
    assert active["head"] == "426616d8770b2c9db0ccd2f9e13104891230b436"
    assert active["files"] == 1295 and not active["native"]
    assert active["snapshot"] == "fa33dc98ff8771bfdbf3e931e3aaedfaaf72957e670af0933ae4025ef39373b7"
    assert active["sweeps_lf"] == refreshed["sweeps_lf"]
    grid = json.loads((HERE.parent / "a09-host-grid/contact-observations.json").read_bytes())
    assert DISCOVERY["source_lf"] == grid["bindings"]
    assert DISCOVERY["source_lf"].keys() == PERSISTENCE["source_lf"].keys()
    assert [k for k, v in DISCOVERY["source_lf"].items() if PERSISTENCE["source_lf"][k] != v] == [
        "src/ls_prepost_mcp/automation/recipes.py",
        "src/ls_prepost_mcp/automation/velocity_sweep.py",
        "src/ls_prepost_mcp/domain/model/geometry.py",
        "src/ls_prepost_mcp/server.py",
    ]
    deck = lf(HERE / "deck-lines.json")
    assert sha(deck) == "823b3cceec638eeb280b823bafbbe93838dcf90415b1c791a84f3c1bd1121479"
    assert not re.search(rb"(?i)[a-z]:[\\/]|\\\\|pythonwoking|appdata", deck)
    assert DECK["schema_version"] == 5 and DECK["previous_contact_lines_lf"] == sha(contact)
    assert DECK["previous_persistence_lines_lf"] == sha(replay)
    assert DECK["previous_physical_lines_lf"] == sha(updated)
    assert DECK["previous_archive_lf"] == sha(raw)
    assert set(DECK["controls"]) == set(DECK["mcp"]) == {"D68"}
    assert all(DECK[k] == DISCOVERY[k] for k in (
        "task", "native_executed", "solver_executed", "acceptance_changed",
        "model", "model_nodes", "table", "legacy_table_lf", "legacy_native_sources",
    ))
    latest_deck = DECK["controls"]["D68"]
    assert latest_deck["head"] == "ee5d35c810e1eec60c47a9795940f082dfe33741"
    assert latest_deck["files"] == 1333 and not latest_deck["native"]
    assert latest_deck["snapshot"] == "ed28089a392dc5788946f3130206c792a36ac8d4b289a4563983f5d060fa86e1"
    assert latest_deck["sweeps_lf"] == active["sweeps_lf"]
    assert DECK["source_lf"].keys() == DISCOVERY["source_lf"].keys()
    assert [k for k, v in DECK["source_lf"].items() if DISCOVERY["source_lf"][k] != v] == [
        "src/ls_prepost_mcp/domain/model/deck.py", "src/ls_prepost_mcp/domain/model/persist.py",
        "src/ls_prepost_mcp/service.py",
    ]
    summary = lf(HERE / "schema2-lines.json")
    assert sha(summary) == "fed4e5d4c48beb734f290d23b00f390ef634ab1232cbb2cd07742ae98801d6a7"
    assert not re.search(rb"(?i)[a-z]:[\\/]|\\\\|pythonwoking|appdata", summary)
    assert SUMMARY["schema_version"] == 6 and SUMMARY["previous_deck_lines_lf"] == sha(deck)
    assert set(SUMMARY["controls"]) == set(SUMMARY["mcp"]) == {"D69"}
    for key in ("task", "native_executed", "solver_executed", "acceptance_changed", "model", "model_nodes",
                "table", "legacy_table_lf", "legacy_native_sources", "previous_archive_lf",
                "previous_physical_lines_lf", "previous_persistence_lines_lf", "previous_contact_lines_lf"):
        assert SUMMARY[key] == DECK[key]
    control = SUMMARY["controls"]["D69"]
    assert control["head"] == "ac0032ef9c150d93397ac839c71ffc1e3eca97bd"
    assert control["files"] == 1344 and not control["native"]
    assert control["snapshot"] == "1e487e37ee5e92e11a436e41ffcedf6373bd71af8962f143fe9b47a6ddb82723"
    assert control["sweeps_lf"] == SUMMARY["source_lf"][sweep] != latest_deck["sweeps_lf"]
    assert SUMMARY["source_lf"].keys() == DECK["source_lf"].keys()
    assert [k for k, v in SUMMARY["source_lf"].items() if DECK["source_lf"][k] != v] == [
        sweep, "src/ls_prepost_mcp/automation/velocity_sweep.py",
        "src/ls_prepost_mcp/compact_server.py", "src/ls_prepost_mcp/domain/model/geometry.py",
    ]

    validation = lf(HERE / "validation-lines.json")
    assert sha(validation) == "9ecd77b2aa27c0c61776770ce9c9da1e5b9993ae9335e6a9b6aacbecad41188a"
    assert not re.search(rb"(?i)[a-z]:[\\/]|\\\\|pythonwoking|appdata", validation)
    assert VALIDATED["schema_version"] == 7 and VALIDATED["previous_schema2_lines_lf"] == sha(summary)
    assert set(VALIDATED["controls"]) == set(VALIDATED["mcp"]) == {"D75"}
    for key in ("task", "native_executed", "solver_executed", "acceptance_changed", "model", "model_nodes",
                "table", "legacy_table_lf", "legacy_native_sources", "previous_archive_lf",
                "previous_physical_lines_lf", "previous_persistence_lines_lf", "previous_contact_lines_lf",
                "previous_deck_lines_lf"):
        assert VALIDATED[key] == SUMMARY[key]
    fresh = VALIDATED["controls"]["D75"]
    assert fresh["head"] == "a6dde2a55e0040b92b77af25596cbc47468134ff"
    assert fresh["files"] == 1381 and not fresh["native"]
    assert fresh["snapshot"] == "29726996091591bd0f262cab244e1126d9ae3facea7c022f40c761a635c75734"
    assert fresh["sweeps_lf"] == VALIDATED["source_lf"][sweep] == control["sweeps_lf"]
    assert VALIDATED["source_lf"].keys() == SUMMARY["source_lf"].keys()
    assert {p: v for p, v in VALIDATED["source_lf"].items() if SUMMARY["source_lf"][p] != v} == {
        "src/ls_prepost_mcp/automation/recipes.py": "36614cecc5be83e1d190cf8bfc196ebfe51f120c74769915a442fbb05fa53383",
        "src/ls_prepost_mcp/domain/model/persist.py": "a9865c23103af80470c36a654e422bb459c5b75703c1f2b8cd5fb60ca8b75f43",
    }
    for path, digest in VALIDATED["source_lf"].items():
        assert sha(lf(ROOT / path)) == digest, path

    def git(*args, data=None):
        return subprocess.check_output(["git", *args], cwd=ROOT, input=data, timeout=30)

    if git("rev-parse", "--is-shallow-repository").strip() == b"true":
        pytest.skip("The original checkout comparison requires complete Git history")
    sources = {f"{HEADS[k]}:src/ls_prepost_mcp/automation/sweeps.py": c["sweeps_lf"] for k, c in controls.items()}
    sources.update({HEADS["D37"] + ":" + p: v for p, v in DATA["source_lf"].items()})
    assert git("rev-parse", latest["head"] + "^{tree}").decode().strip() == CURRENT["review_tree"]
    sources.update({latest["head"] + ":" + p: v for p, v in CURRENT["source_lf"].items()})
    assert git("rev-parse", refreshed["head"] + "^{tree}").decode().strip() == PERSISTENCE["review_tree"]
    sources.update({refreshed["head"] + ":" + p: v for p, v in PERSISTENCE["source_lf"].items()})
    assert git("rev-parse", active["head"] + "^{tree}").decode().strip() == DISCOVERY["review_tree"]
    sources.update({active["head"] + ":" + p: v for p, v in DISCOVERY["source_lf"].items()})
    assert git("rev-parse", latest_deck["head"] + "^{tree}").decode().strip() == DECK["review_tree"]
    sources.update({latest_deck["head"] + ":" + p: v for p, v in DECK["source_lf"].items()})
    assert git("rev-parse", control["head"] + "^{tree}").decode().strip() == SUMMARY["review_tree"]
    sources.update({control["head"] + ":" + p: v for p, v in SUMMARY["source_lf"].items()})
    assert git("rev-parse", fresh["head"] + "^{tree}").decode().strip() == VALIDATED["review_tree"]
    sources.update({fresh["head"] + ":" + p: v for p, v in VALIDATED["source_lf"].items()})
    stream = io.BytesIO(git("cat-file", "--batch", data="".join(f"{ref}\n" for ref in sources).encode()))
    for ref, digest in sources.items():
        _, kind, size = stream.readline().split()
        assert kind == b"blob" and sha(stream.read(int(size)).replace(b"\r\n", b"\n")) == digest, ref
        assert stream.read(1) == b"\n"
    assert not stream.read()


def test_three_row_controls_preserve_both_original_false_successes():
    controls = {**DATA["controls"], **CURRENT["controls"], **PERSISTENCE["controls"], **DISCOVERY["controls"],
                **DECK["controls"], **SUMMARY["controls"], **VALIDATED["controls"]}
    for i, filename in enumerate(("distance.csv", "case.json")):
        old = controls["D34"]["results"][i]
        assert old["false_success"] and old["filename"] == filename
        assert old["damaged_sha256"] == sha(b"not a measurement or a receipt\n") != old["original_sha256"]
        if i == 0:
            # The old successful row still advertised the original measurement.
            assert old["csv_sha256"] == old["original_sha256"] != old["damaged_sha256"]
        else:
            # The old parent accepted the digest of a now-unreadable receipt.
            assert old["receipt_sha256"] == old["damaged_sha256"] != old["original_sha256"]
        for label in ("D35", "D36", "D37", "D56", "D59", "D62", "D68", "D69", "D75"):
            case = controls[label]["results"][i]
            assert all(case[k] == old[k] for k in (
                "retained_job", "retained_manifest_sha256", "filename", "original_sha256", "damaged_sha256", "input_digest",
            ))
            assert not case["false_success"] and case["prior_publication_intact"]
            assert case["restored"] and case["repeat_unchanged"] and case["newly_dispatched"] == [1, 2]
            first, retry, repeated = case["refusals"]
            assert "before publication" in first and "C0" in first and retry == repeated
            if label != "D35":
                assert "C0" in retry and f"c00/{filename}" in retry


def test_earlier_failure_and_external_change_after_reply_are_distinct():
    for label, case in DATA["counterexamples"].items():
        assert case["original"] != case["observed"]
        assert case["returned_counts"] == {"succeeded": 34, "failed": 1, "pending": 15}
        times = case["mtime_ns"]
        assert times["summary"] <= times["plot"] <= times["manifest"] <= times["response"]
        if label == "D36":
            assert times["last_row"] < times["changed"] < times["summary"]
        else:
            assert label == "D37" and times["response"] < times["changed"]
        replay = case["readonly_recheck"]
        assert replay["unchanged"] and replay["files"] == 89 and replay["job"] == case["job"]
        assert len(replay["errors"]) == 2 and all("c00/distance.csv" in msg for msg in replay["errors"])


@pytest.mark.parametrize("label", ("D35", "D36", "D37", "D56", "D59", "D62", "D68", "D69", "D75"))
def test_fifty_row_stdio_study_resumes_only_pending_work(label):
    studies = (DATA, CURRENT, PERSISTENCE, DISCOVERY, DECK, SUMMARY, VALIDATED)
    study = {k: v for report in studies for k, v in report["mcp"].items()}[label]
    assert study["private_files"] == 134
    assert [x[0] for x in study["inventories"].values()] == [44, 74, 74, 104]
    steps = study["steps"]
    assert [s["profile"] for s in steps] == ["full", *["compact"] * 5, "full"]
    assert [s["tool"] for s in steps] == ["run_sweep", *["lspp_run_operation"] * 5, "run_sweep"]
    assert [s["error"] for s in steps] == [False, True, True, True, False, False, False]
    assert steps[0]["counts"] == {"succeeded": 19, "failed": 1, "pending": 30}
    assert all(s["counts"] == {"succeeded": 49, "failed": 1} for s in steps[4:])
    assert "case_00" in steps[1]["reason"] and "before publication" in steps[1]["reason"]
    assert steps[2]["reason"] == steps[3]["reason"]
    if label == "D35":
        assert steps[2]["reason"] == DATA["early_diagnostic_failure"]["old_output"]
        assert "not enough values to unpack" in steps[2]["reason"]
    else:
        assert all("c00/distance.csv" in s["reason"] for s in steps[1:4])
    if label in ("D59", "D62", "D68", "D69", "D75"):
        if label in ("D69", "D75"):
            assert study["job"] not in {
                run["job"] for data in studies for other, run in data["mcp"].items() if other != label
            }
        if label == "D68":
            assert study["job"] not in {PERSISTENCE["mcp"]["D59"]["job"], DISCOVERY["mcp"]["D62"]["job"]}
        if label == "D62":
            assert study["job"] != PERSISTENCE["mcp"]["D59"]["job"]
        event = study["event"]
        assert study["case35_ns"] < event["write_start_ns"] <= study["damage_ns"] <= event["write_end_ns"]
        assert study["damage_ns"] == event["after"][0]
        assert event["after"][1] == sha(b"Controlled broken distance output\n")
        assert study["job"] not in {s["job"] for s in (*DATA["mcp"].values(), *CURRENT["mcp"].values())}
        assert steps[2]["reason"] == CURRENT["mcp"]["D56"]["steps"][2]["reason"]
    elif label == "D56":
        assert study["case35_ns"] < study["damage_ns"] <= study["event"]["timestamp_ns"]
        assert study["event"]["after"][0] == study["damage_ns"]
        assert study["event"]["after"][1] == sha(b"Controlled broken distance output\n")
        assert study["job"] not in {s["job"] for s in DATA["mcp"].values()}
        log = CURRENT["outer_assertion"]
        assert log["resumed_same_job"] == study["job"] and log["observed_calls"] == 3
        assert log["actual"] == steps[2]["reason"] and log["expected"] not in log["actual"]
        assert log["actual"].endswith("Expected two physical CSV lines in c00/distance.csv")
    elif label == "D37":
        assert study["case35_ns"] < study["event"]["write_start_ns"] <= study["event"]["write_end_ns"]
        assert study["damage_ns"] > study["case35_ns"]
    else:
        assert study["damage_ns"] < study["case35_ns"]


def test_forty_nine_matching_geometries_and_one_chart_gap():
    source = HERE.parent / "a09-parallel/full.csv"
    assert sha(lf(source)) == DATA["legacy_table_lf"]
    prior = list(csv.DictReader(lf(source).decode().splitlines(), strict=True))
    rows = list(csv.DictReader(lf(HERE / "summary.csv").decode().splitlines(), strict=True))
    assert len(rows) == len(prior) == 50
    assert sha(lf(HERE / "summary.csv")) == DATA["mcp"]["D37"]["summary_sha256_lf"]
    numbers, cases, points = [], [], []
    for i, (row, old) in enumerate(zip(rows, prior, strict=True)):
        assert row["model_sha256"] == DATA["model"] and not row["job_id"]
        assert row["id"] == old["id"] == f"case_{i:02}" and row["start_id"] == old["start_id"] == "1"
        cases.append(dict(id=row["id"], parameters=dict(start_id=1, end_id=int(row["end_id"]))))
        if i == 17:
            assert row["end_id"] == "1" and old["end_id"] == "100015"
            assert row["status"] == "failed" and not row["distance"] and not row["artifact"]
            points.append(dict(status="failed"))
            continue
        assert row["end_id"] == old["end_id"] and row["status"] == old["status"] == "succeeded"
        assert row["artifact"] == f"c{i:02}/distance.csv"
        keys = ("dx", "dy", "dz", "distance")
        vals = [float(row[k]) for k in keys]
        assert math.isclose(math.hypot(*vals[:3]), vals[-1], rel_tol=1e-14)
        assert all(math.isclose(v, float(old[k]), rel_tol=1e-6) for k, v in zip(keys, vals, strict=True))
        points.append(dict(id=row["id"], status="succeeded", values=dict(distance=vals[-1])))
        numbers.append((i, vals))
    assert stable(cases) == DATA["table"] and len(numbers) == 49
    svg = lf(HERE / "distance.svg")
    assert svg == _plot(points) and svg.count(b"<circle ") == 49 and svg.count(b"<path d=") == 52
    updated = lf(HERE / "physical-summary.csv")
    prior_bytes = lf(HERE / "summary.csv")
    plan = CURRENT["plan_binds_paths"]
    failure = CURRENT["initial_reader_failure"]
    assert failure["old_csv"] == sha(prior_bytes) != sha(updated)
    assert failure["actual_csv"] == sha(updated) == CURRENT["mcp"]["D56"]["summary_sha256_lf"]
    assert plan["keys"] == ["model", "source"] and plan["old"] != plan["current"]
    assert prior_bytes.count(plan["old"].encode()) == 50
    assert prior_bytes.replace(plan["old"].encode(), plan["current"].encode()) == updated
    refresh = lf(HERE / "persistence-summary.csv")
    replay = PERSISTENCE["plan_binds_paths"]
    assert replay["old"] == plan["old"] and replay["normalized"] == plan["normalized"]
    assert len({plan["old"], plan["current"], replay["current"]}) == 3
    assert sha(refresh) == PERSISTENCE["mcp"]["D59"]["summary_sha256_lf"]
    assert updated.replace(plan["current"].encode(), replay["current"].encode()) == refresh
    contact = lf(HERE / "contact-summary.csv")
    active = DISCOVERY["plan_binds_paths"]
    assert active["old"] == plan["old"] and active["normalized"] == plan["normalized"]
    assert len({plan["old"], plan["current"], replay["current"], active["current"]}) == 4
    assert sha(contact) == DISCOVERY["mcp"]["D62"]["summary_sha256_lf"]
    assert refresh.replace(replay["current"].encode(), active["current"].encode()) == contact
    deck = lf(HERE / "deck-summary.csv")
    newest = DECK["plan_binds_paths"]
    assert newest["old"] == plan["old"] and newest["normalized"] == plan["normalized"]
    assert newest["current"] not in {plan["old"], plan["current"], replay["current"], active["current"]}
    assert sha(deck) == DECK["mcp"]["D68"]["summary_sha256_lf"]
    assert contact.replace(active["current"].encode(), newest["current"].encode()) == deck
    table = lf(HERE / "schema2-summary.csv")
    assert sha(table) == SUMMARY["mcp"]["D69"]["summary_sha256_lf"]
    spec = SUMMARY["plan_binds_paths"]
    assert spec["keys"] == ["model", "source", "summary_schema"] and spec["summary_schema"] == 2
    assert spec["old"] == newest["old"] and spec["normalized"] == newest["normalized"]
    assert spec["current"] not in {old["current"] for old in (plan, replay, active, newest)}
    changed = list(csv.DictReader(table.decode().splitlines(), strict=True))
    previous = list(csv.DictReader(deck.decode().splitlines(), strict=True))
    assert len(changed) == len(previous) == 50
    for i, (row, old) in enumerate(zip(changed, previous, strict=True)):
        error = "ValueError: Expected two distinct existing node IDs" if i == 17 else ""
        assert row == dict(old, plan_sha256=spec["current"], error=error)
    rechecked = lf(HERE / "validation-summary.csv")
    assert sha(rechecked) == VALIDATED["mcp"]["D75"]["summary_sha256_lf"]
    latest_plan = VALIDATED["plan_binds_paths"]["current"]
    assert VALIDATED["plan_binds_paths"] == dict(spec, current=latest_plan)
    assert latest_plan not in {old["current"] for old in (plan, replay, active, newest, spec)}
    assert table.count(spec["current"].encode()) == 50
    assert table.replace(spec["current"].encode(), latest_plan.encode()) == rechecked
    for study in (
        *VALIDATED["mcp"].values(), *SUMMARY["mcp"].values(), *DECK["mcp"].values(),
        *DATA["mcp"].values(), *CURRENT["mcp"].values(), *PERSISTENCE["mcp"].values(), *DISCOVERY["mcp"].values(),
    ):
        assert stable(numbers) == study["measurements"] and sha(svg) == study["plot_sha256_lf"]


def test_read_only_verification_retains_four_native_histories_without_new_launches():
    for name, digest in DATA["legacy_native_sources"].items():
        assert sha(lf(HERE.parent / name / "observations.json")) == digest
    check = DATA["prior_readonly"]
    assert check["repetitions"] == 2 and check["native_launches"] == check["rewritten_files"] == 0
    serial, grid, small, large = check["receipts"]
    for row, name in ((serial, "a09-serial-recovery"), (grid, "a09-serial-grid")):
        prior = json.loads((HERE.parent / name / "observations.json").read_bytes())
        assert row["source"] == prior["head"] and row["old_plan_sha256"] == prior["plan"]
        assert row["parent"] == prior["parent"] and row["real_children"] == prior["native_jobs"]
    parallel = json.loads((HERE.parent / "a09-parallel/observations.json").read_bytes())
    for row, key in ((small, "invalid"), (large, "full")):
        assert row["parent"] == parallel[key]["job_id"] and row["source"] == parallel["commit"]
        assert row["observed_peak"] == parallel[key]["observed_peak"] == 2
        assert row["matched_events"] == len(parallel[key]["events"])
    assert [r["files"] for r in check["receipts"]] == [126, 1476, 126, 1505]
    assert sum(r["real_children"] for r in check["receipts"]) == 107 and all(r["unchanged"] for r in check["receipts"])
