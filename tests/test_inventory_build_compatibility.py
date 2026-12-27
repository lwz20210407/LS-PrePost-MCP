"""Audit the first five-build inventory series, including failed jobs and title probes."""

import hashlib
import json
import re
from collections import Counter
from datetime import datetime
from pathlib import Path

from ls_prepost_mcp import inventory_program

FOLDER = Path(__file__).resolve().parents[1] / "docs/decisions/evidence/q01-inventory"
CASES = {"b": "bolt", "c": "synthetic", "s": "shell", "i": "solid-int", "p": "projectile"}
VERSIONS = {str(i) for i in range(410, 415)}
LEGACY = {"410", "411", "412"}


def load(filename, digest):
    raw = (FOLDER / filename).read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == digest
    return json.loads(raw)


FIRST = load("d27-first.json", "473f3904e3a98427c26613420e1ec1b28d1f5cc90b9df0ed916caf4d61a4d960")
PROBES = load("d27-probes.json", "d82a9098b7310e8f54ea05777b878d8d8f1efdd5bc9f95505bb19d45457e9450")
OLDER = load("mcp413.json", "64f9a0cc8b8d847e4bb1b9aaf46e8e039d80cb13f890e6ad24acba161f7597f6")["runs"]


def check_jobs(runs):
    assert set(runs) == {label + version for label in CASES for version in VERSIONS}
    slots = sorted((datetime.fromisoformat(r["started"]), datetime.fromisoformat(r["finished"]))
                   for r in runs.values())
    assert all(start < end for start, end in slots)
    assert all(later[0] > earlier[1] for earlier, later in zip(slots, slots[1:]))
    ids = set()
    for code, record in runs.items():
        assert record["case"] == CASES[code[0]] and record["profile"] in ("compact", "full")
        assert record["returncode"] == 0 and not record["graphics"] and record["pid"] > 0
        for role in ("host", "reader", "native", "prepared"):
            assert re.fullmatch("[0-9a-f]{32}", record[role]) and record[role] not in ids
            ids.add(record[role])
        assert {"host", "reader", "prepared", "mcp", "job.json", "engine-result.json", "commands.cfile",
                "program.py", "contract.json", "script-result.json", "native-echo.log"} <= record["sha256"].keys()
        assert all(re.fullmatch("[0-9a-f]{64}", h) for h in record["sha256"].values())
    assert len(ids) == 100
    assert len({r["sha256"]["engine-result.json"] for r in runs.values()}) == 25
    return ids


def test_initial_file_resources_and_concurrency_are_identifiable():
    capture = FIRST["capture"]
    assert capture["head"] == PROBES["head"] == "20131ff2fbde4a017b1e871f561f9405f9fcb234"
    assert capture["tree"] == "134eed201210514fd38c40a680d7151122ea70fd"
    assert capture["source_snapshot_sha256"] == PROBES["snapshot"]
    assert capture["source_count"] == 1101 and capture["dirty"] is False
    assert FIRST["script_sha256_lf"] == hashlib.sha256(inventory_program.SCRIPT.encode()).hexdigest()
    assert set(FIRST["profiles"]) == VERSIONS
    assert len({p["exe_sha256"] for p in FIRST["profiles"].values()}) == 5
    for version, profile in FIRST["profiles"].items():
        assert profile["version"] == profile["product_version"] == "4." + version[1:] + ".0.1"
        assert profile["version_source"] == "file_version_resource"
        assert not profile["resource_string_conflict"] and not profile["configured_label_conflict"]
        assert profile["resource_conflict"] == (version in {"410", "411"})
        assert profile["fixed_file_version"] == ("4.9.0.1" if profile["resource_conflict"] else profile["version"])
    ids = check_jobs(FIRST["runs"] | FIRST["failed"])
    assert ids.isdisjoint({j for r in OLDER.values() for j in (r["reader_job"], r["native"]["job_id"])})


def test_initial_title_failures_stay_failed_even_when_the_native_process_exited_normally():
    assert set(FIRST["failed"]) == {k + v for k in "bcis" for v in LEGACY}
    assert Counter(r["reason"] for r in FIRST["failed"].values()) == {
        "empty_title": 2, "duplicate_invalid_title": 2, "part_name_utf8_error": 8}
    for run in FIRST["failed"].values():
        assert run["status"] == "failed" and run["published_values"] == run["artifacts"] == 0
        decoding = run["reason"] == "part_name_utf8_error"
        assert run["failure_stage"] == ("native" if decoding else "comparison")
        assert ("inventory.json" not in run["sha256"]) == decoding
    assert FIRST["unconfirmed_duplicate_titles"] == ["p410", "p411", "p412"]
    assert len(FIRST["runs"]) == 13
    for key, run in FIRST["runs"].items():
        assert run["status"] == ("partial" if key[0] == "p" else "succeeded")
        assert run["checks"]["part_identity"] == ("missing" if key[0] == "p" else "passed")
        assert FIRST["samples"][run["case"]]["parts"]["confirmed"] == (key[0] != "p")
        assert FIRST["samples"][run["case"]]["source_family_sha256"] == OLDER[run["case"]]["family_sha256"]


def test_legacy_title_probe_and_missing_entry_point_are_not_direct_inventory_results():
    probes = PROBES["records"]
    parts = {"b410": 7, "p410": 2, "c411": 2, "s412": 4}
    ids = check_jobs(FIRST["runs"] | FIRST["failed"])
    assert len(probes) == 8
    assert {(r["probe"], r["group"]) for r in probes} == {(p, k) for p in ("ta", "tb") for k in parts}
    for row in probes:
        assert row["family_sha256"] == OLDER[row["file"]]["family_sha256"]
        assert row["pid"] > 0 and row["returncode"] == 0 and row["graphics"] is False
        for key in ("prepared", "native"):
            assert row[key] not in ids
            ids.add(row[key])
        if row["probe"] == "ta":
            assert row["status"] == "failed" and row["reason"] == "probe_missing_main_call"
            assert "titles.tsv" not in row["sha256"]
        else:
            assert row["status"] == "succeeded" and row["round_trip"] and row["title_match_413"]
            assert row["checked_parts"] == parts[row["group"]]
            assert "titles.tsv" in row["sha256"]
    assert len(ids) == 116
