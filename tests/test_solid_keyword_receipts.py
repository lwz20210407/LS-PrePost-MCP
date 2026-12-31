"""Replay archived P09 counts, identity, dates and host/native differences without launching LS-PrePost."""

import hashlib
import json
import re
from datetime import datetime
from pathlib import Path

from examples.workflows import solid_keyword_audit as audit

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/decisions/evidence/p09-solid-audit/observations.json"


def test_p09_source_and_build_history():
    raw = EVIDENCE.read_text(encoding="utf8")
    assert hashlib.sha256(raw.encode()).hexdigest() == "25e22afc54940f48a23fa84e3c1113386f35ad2c71180712a2e2dfb40991bcc5"
    assert not re.search(r"(?<!\w)[A-Za-z]:[\\/]|\\\\|/Users/|/home/|/tmp/", raw)
    item = json.loads(raw)
    assert item["source_url"] == audit.SOURCE
    assert item["source_sha256"] == audit.PINS["clean"]
    assert item["program_sha256"] == hashlib.sha256(audit.PROGRAM.encode("ascii")).hexdigest()
    assert item["schema"] == 1 and item["solver_run"] is False and item["read_only"] is True
    assert item["coincidence_tolerance"] == 1e-6 and item["aspect_limit"] == 1.5
    assert item["measured_source"]["git_tree"] == "2dc1f2067d948216c345b564a636c87497673e0a"
    assert item["measured_source"]["working_tree_dirty"] is True
    failed = item["original_rejection"]
    assert failed["status"] == "rejected" and failed["file_version"] == "4.14.0.1"
    assert failed["input_sha256"] == audit.PINS["clean"] and failed["program_sha256"] == item["program_sha256"]
    assert failed["reason"] == "Different Keyword Check counts or details"
    assert failed["report_sha256"] == "b5b5abb91a04fec8d2b5c9c3ae82e9bf108d2f34163e26fc33a8d6407fed5a3c"
    runs = {r["version"]: r for r in item["runs"]}
    assert len(item["runs"]) == len(runs) == 5
    assert set(runs) == {"4.10.0.1", "4.11.0.1", "4.12.0.1", "4.13.0.1", "4.14.0.1"}
    assert runs["4.14.0.1"]["cases"]["clean"]["report_sha256"] == failed["report_sha256"]
    ids = {failed["job_id"]}
    times = []
    for version, run in runs.items():
        legacy_conflict = version in ("4.10.0.1", "4.11.0.1")
        policy = "regression_subset" if legacy_conflict else ("primary" if version == "4.13.0.1" else "best_effort")
        assert run["capabilities"] == dict(policy=policy, file_version=version,
                                           fixed_file_version="4.9.0.1" if legacy_conflict else version,
                                           version_source="file_version_resource", resource_conflict=legacy_conflict,
                                           runtime_verified=False)
        assert run["profile"] == ("compact" if version in ("4.11.0.1", "4.14.0.1") else "full")
        assert run["run_kind"] == ("mcp_audit" if version in ("4.13.0.1", "4.14.0.1") else "compatibility_probe")
        assert re.fullmatch("[a-f0-9]{64}", run["executable_sha256"])
        assert set(run["cases"]) == set(audit.PINS)
        for name, case in run["cases"].items():
            for key in ("job_id", "prepared"):
                assert re.fullmatch("[a-f0-9]{32}", case[key]) and case[key] not in ids
                ids.add(case[key])
            for key in ("report_sha256", "manifest_sha256", "native_echo_sha256", "native_log_sha256"):
                assert re.fullmatch("[a-f0-9]{64}", case[key])
            assert case["process_id"] > 0 and case["returncode"] == 0 and case["isolation"] == "windows_job"
            assert case["engine_status"] == "unverified"
            assert case["timed_out"] is case["graphics"] is case["source_modified"] is False
            assert case["input_sha256"] == audit.PINS[name]
            assert case["host"] == runs["4.13.0.1"]["cases"][name]["host"]
            identical = case["report_sha256"] == runs["4.13.0.1"]["cases"][name]["report_sha256"]
            assert identical is (version != "4.14.0.1"
                                 and not (name == "missing_node" and version in ("4.10.0.1", "4.12.0.1")))
            times.append((datetime.fromisoformat(case["started_at"]), datetime.fromisoformat(case["finished_at"])))
    assert all(start < end for start, end in times)
    assert all(x[1] <= y[0] for x, y in zip(sorted(times), sorted(times)[1:]))


def test_p09_clean_case_injected_ids_and_native_exceptions():
    for run in json.loads(EVIDENCE.read_bytes())["runs"]:
        v414 = run["version"] == "4.14.0.1"
        cases = run["cases"]
        for name, case in cases.items():
            counts = dict(ELEMENT=5, KEYWORD=1, MAT=2 if name == "unused" else 1, NODE=25 if name == "coincident" else 24,
                          PART=1, SECTION=1)
            if not v414:
                counts["TITLE"] = 1
            assert case["keyword_categories"] == counts
            extra = name == "missing_node" and run["version"] in ("4.10.0.1", "4.12.0.1")
            assert case["keyword_totals"] == dict(
                error=int(extra or (not v414 and name in ("inverted", "missing_material"))),
                warning=24 if name == "missing_material" else 0,
                unref=int(name in ("unused", "missing_material", "missing_node", "coincident")),
                undefine=int(name in ("missing_material", "missing_node")))
            assert case["log_warning_lines"] == {"duplicate_material": 2, "missing_node": 2,
                                                 "missing_material": 3}.get(name, 0)
        clean = cases["clean"]["host"]
        assert clean["ok"] and not clean["errors"] and not clean["detached_node_ids"]
        assert not clean["threshold_failed_ids"] and not clean["coincident_pairs"] and not clean["unused_material_ids"]
        assert clean["minimum_signed_volume"] == 64 and clean["maximum_aspect_ratio"] == 1 and clean["graded"] == 5
        assert cases["unused"]["host"]["unused_material_ids"] == [901]
        assert cases["missing_material"]["host"]["errors"] == ["dangling_references"]
        assert cases["duplicate_material"]["host"]["errors"] == ["duplicate_ids"]
        assert cases["missing_node"]["host"]["errors"] == ["dangling_references", "solids_with_undefined_nodes"]
        assert cases["missing_node"]["host"]["graded"] == 4
        assert cases["inverted"]["host"]["errors"] == ["inverted_or_degenerate_hexahedra"]
        assert cases["inverted"]["host"]["minimum_signed_volume"] == -64
        assert cases["coincident"]["host"]["coincident_pairs"] == [dict(a=1, b=70, distance=0)]
        assert cases["stretched"]["host"]["threshold_failed_ids"] == [5]
        assert cases["stretched"]["host"]["maximum_aspect_ratio"] == 4
        no_findings = ("duplicate_material", "stretched", "inverted") if v414 else ("duplicate_material", "stretched")
        assert all(cases[n]["report_sha256"] == cases["clean"]["report_sha256"] for n in no_findings)


def test_p09_missing_node_repeats_keep_both_reports_and_bind_the_same_inputs():
    original = json.loads(EVIDENCE.read_bytes())
    prior = {r["version"]: r for r in original["runs"]}
    raw = EVIDENCE.with_name("missing-node-replays.json").read_text(encoding="utf8")
    assert hashlib.sha256(raw.encode()).hexdigest() == "195ae71bec2de647712235262dd8e895889896735b620114f67f04ef442bcf1d"
    replay = json.loads(raw)
    assert replay["git_tree"] == "1cb55070776dc710259674f64cbec8c61b335350"
    assert replay["git_lf_sha256"] == original["measured_source"]["git_lf_sha256"]
    assert replay["solver_run"] is False and replay["read_only"] is True
    assert [r["version"] for r in replay["runs"]] == list(audit.BUILDS[:4])
    ids = {c[key] for r in prior.values() for c in r["cases"].values() for key in ("prepared", "job_id")}
    last = max(datetime.fromisoformat(c["finished_at"]) for r in prior.values() for c in r["cases"].values())
    for row in replay["runs"]:
        source = prior[row["version"]]
        case = source["cases"]["missing_node"]
        for key in ("profile", "executable_sha256"):
            assert row[key] == source[key]
        for key in ("input_sha256", "host", "engine_status", "returncode", "timed_out", "isolation",
                    "graphics", "source_modified"):
            assert row[key] == case[key]
        assert row["program_sha256"] == original["program_sha256"]
        for key in ("prepared", "job_id"):
            assert re.fullmatch("[a-f0-9]{32}", row[key]) and row[key] not in ids
            ids.add(row[key])
        assert last <= datetime.fromisoformat(row["started_at"]) < datetime.fromisoformat(row["finished_at"])
        last = datetime.fromisoformat(row["finished_at"])
        assert row["keyword_totals"] == dict(error=0, warning=0, undefine=1, unref=1)
        assert row["report_sha256"] == prior["4.13.0.1"]["cases"]["missing_node"]["report_sha256"]
        assert (row["report_sha256"] != case["report_sha256"]) is (row["version"] in ("4.10.0.1", "4.12.0.1"))
