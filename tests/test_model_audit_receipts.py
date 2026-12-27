"""P09. Bound host/native findings for the one-call model audit, including a rejected campaign."""

import hashlib
import json
import re
from datetime import datetime
from pathlib import Path

from examples.workflows import solid_keyword_audit as public
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.service import Service
from tests.test_model_audit_recipe import LIMITS, mixed

PROJECT = Path(__file__).resolve().parents[1]
REPORT = "docs/decisions/evidence/p09-model-audit/report.md"
FILE = (PROJECT / REPORT).with_name("recipes.json")
ARCHIVE = json.loads(FILE.read_bytes())
SOURCES = ARCHIVE["measured_sources"]
PINS = dict(full=hashlib.sha256(mixed()).hexdigest(), compact=hashlib.sha256(mixed(0.)).hexdigest(), **public.PINS)


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def test_model_audit_registration_and_source_identity(tmp_path):
    assert digest(FILE) == "e2c73b111195a988db9cdc015960942526f56d064c1315844c2c3b0a78e50c2b"
    assert ARCHIVE["schema"] == 1 and ARCHIVE["read_only"] and not ARCHIVE["solver_run"]
    assert ARCHIVE["source_sha256"] == public.PINS["clean"] and ARCHIVE["source_url"] == public.SOURCE
    assert SOURCES["a"]["git_tree"] == "13213cf9d79c264e5c8cc51e02b189b3e8c662db"
    assert SOURCES["b"]["git_tree"] == "0da68d0389b61fd7e5b34ab6c14f5f51221fdaf0"
    assert SOURCES["b"]["case_verifier_sha256_lf"] == digest(PROJECT / "examples/workflows/solid_keyword_audit.py")
    assert SOURCES["a"]["case_verifier_sha256_lf"] != SOURCES["b"]["case_verifier_sha256_lf"]
    for path in ("src/ls_prepost_mcp/automation/model_audit.py", "src/ls_prepost_mcp/automation/keyword_check.py",
                 "src/ls_prepost_mcp/native/recipes/model_audit/template.cfile", "tests/test_model_audit_recipe.py"):
        for ctx in SOURCES.values():
            assert ctx["source_files"][path]["sha256_lf"] == digest(PROJECT / path)
    result, = Service(Settings(tmp_path)).find_recipe("model_audit", task_id="P09", limit=1)
    assert result["reference"] == "model_audit" and result["tier"] == "T2"
    assert result["versions_verified"] == list(public.BUILDS)
    assert result["execution_modes"]["c_nographics"] == dict(
        status="verified", by_version=dict.fromkeys(public.BUILDS, "verified"), evidence=REPORT)
    assert result["execution_modes"]["runc"]["status"] == "unverified"


def test_native_receipts_are_disjoint_and_preserve_the_original_411_rejection():
    runs = ARCHIVE["runs"]
    rejected, = [row for row in runs if row["validation"] == "rejected"]
    assert rejected["file_version"] == "4.11.0.1" and rejected["measured"] == "a"
    assert rejected["rejection"] == "Different Keyword Check counts or details"
    passed = {row["file_version"]: row for row in runs if row["validation"] == "passed"}
    assert len(runs) == 6 and set(passed) == set(public.BUILDS)
    retry = passed["4.11.0.1"]
    assert retry["measured"] == "b" and set(rejected["cases"]) == set(list(PINS)[:7])
    for field in ("model_sha256", "host_sha256", "report_sha256", "program_sha256", "keyword_totals", "issues"):
        assert rejected["cases"]["missing_node"][field] == retry["cases"]["missing_node"][field]
    prior = FILE.parents[1] / "p09-solid-audit/observations.json"
    old = {r["version"]: r["cases"] for r in json.loads(prior.read_bytes())["runs"]}
    ids, times, executables, hosts = set(), [], {}, {}
    for run in runs:
        version = run["file_version"]
        if run["validation"] == "passed":
            assert set(run["cases"]) == set(PINS) and run["rejection"] is None
            assert run["measured"] == ("b" if version == "4.11.0.1" else "a")
        for name, job in run["cases"].items():
            for key in ("job_id", "prepared"):
                assert re.fullmatch("[0-9a-f]{32}", job[key]) and job[key] not in ids
                ids.add(job[key])
            assert executables.setdefault(version, job["executable_sha256"]) == job["executable_sha256"]
            assert job["file_version"] == version and job["runtime_verified"] is False
            assert job["resource_conflict"] is (version in ("4.10.0.1", "4.11.0.1"))
            assert job["fixed_file_version"] == ("4.9.0.1" if job["resource_conflict"] else version)
            assert job["engine_status"] == "unverified" and job["returncode"] == 0
            assert job["process_id"] > 0 and job["isolation"] == "windows_job"
            assert job["launch_mode"] == "c" and job["timed_out"] is job["graphics"] is job["source_modified"] is False
            assert job["profile"] == ("full" if name == "full" else "compact")
            assert job["model_sha256"] == PINS[name] and hosts.setdefault(name, job["host_sha256"]) == job["host_sha256"]
            source = SOURCES[run["measured"]]["source_files"]
            assert job["program_sha256"] == source["src/ls_prepost_mcp/native/recipes/model_audit/template.cfile"]["sha256"]
            times.append((datetime.fromisoformat(job["started_at"]), datetime.fromisoformat(job["finished_at"])))
            if name in public.PINS:
                compared = version
                if name == "missing_node" and version in public.BUILDS[:3]:
                    compared = "4.10.0.1" if version == "4.11.0.1" else "4.13.0.1"
                observed = old[compared][name]
                assert job["report_sha256"] == observed["report_sha256"]
                assert job["keyword_totals"] == observed["keyword_totals"]
    assert len(ids) == 114 and len(times) == 57 and len(set(executables.values())) == 5
    assert all(before[0] < before[1] <= after[0] < after[1] for before, after in zip(sorted(times), sorted(times)[1:]))


def test_one_call_retains_every_injected_user_id_threshold_and_coverage_gap():
    expected = {
        "full": set(), "clean": set(),
        "compact": {("threshold_exceeded", 501), ("threshold_exceeded", 601),
                    ("unused_definition", 901), ("coincident_nodes", 301)},
        "unused": {("unused_definition", 901)},
        "coincident": {("coincident_nodes", 1)},
        "stretched": {("threshold_exceeded", 5)},
        "missing_material": {("dangling_references", 902), ("unused_definition", 1)},
        "missing_node": {("dangling_references", 90), ("solids_with_undefined_nodes", 1)},
        "duplicate_material": {("duplicate_ids", 1)},
        "inverted": {("inverted_or_degenerate_hexahedra", 1)},
    }
    for run in ARCHIVE["runs"]:
        for name, case in run["cases"].items():
            host = [r for r in case["issues"] if r["source"] == "check_model"]
            assert {(i["kind"], i["entity_id"]) for i in host} == expected[name]
            assert len(host) == len(expected[name])
            assert all(type(i["entity_id"]) is int and i["entity_id"] > 0 for i in case["issues"])
            assert case["check_status"] == ("failed" if expected[name] else "passed")
            assert bool(case["issues"]) == bool(expected[name])
            assert case["thresholds"] == ({} if name == "full" else LIMITS if name == "compact" else {"aspect_ratio": 1.5})
            assert case["threshold_violations"] == {"compact": 2, "stretched": 1}.get(name, 0)
            assert case["complete"] is (name not in ("missing_material", "missing_node", "duplicate_material"))
            assert bool(case["coverage_gaps"]) == bool(case["log_lines"]) == (not case["complete"])
            if name == "missing_node":
                assert "Cells with missing nodes cannot be graded" in case["coverage_gaps"]
                assert case["keyword_totals"]["error"] == int(run["file_version"] == "4.11.0.1")
            if name == "inverted":
                assert case["keyword_totals"]["error"] == int(run["file_version"] != "4.14.0.1")
            pairs = case["coincident_nodes"]
            assert pairs["mode"] == ("exact" if name == "full" else "within_tolerance")
            assert pairs["count"] == len(pairs["pairs"]) == int(name in ("compact", "coincident"))
            if pairs["count"]:
                a, b = (301, 701) if name == "compact" else (1, 70)
                assert pairs["pairs"] == [dict(a=a, b=b, distance=0.)]
