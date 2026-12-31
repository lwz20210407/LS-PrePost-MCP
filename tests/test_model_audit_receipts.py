"""P09. Bound host/native findings for the one-call model audit, including a rejected campaign."""

import hashlib
import json
import re
import subprocess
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
REPLAY = FILE.parents[1] / "p09-model-audit-t2-replay" / "recipes.json"
LATEST = json.loads(REPLAY.read_bytes())
SOURCES = ARCHIVE["measured_sources"]
PINS = dict(full=hashlib.sha256(mixed()).hexdigest(), compact=hashlib.sha256(mixed(0.)).hexdigest(), **public.PINS)


def check_source(path, checksum, commit=LATEST["head"]):
    """Check exactly the revision that produced each receipt, including the archived D34b run."""
    data = subprocess.check_output(["git", "show", f"{commit}:{path}"], cwd=PROJECT, timeout=30)
    assert hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest() == checksum


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def test_model_audit_registration_and_source_identity(tmp_path):
    assert digest(FILE) == "e2c73b111195a988db9cdc015960942526f56d064c1315844c2c3b0a78e50c2b"
    assert ARCHIVE["schema"] == 1 and ARCHIVE["read_only"] and not ARCHIVE["solver_run"]
    assert ARCHIVE["source_sha256"] == public.PINS["clean"] and ARCHIVE["source_url"] == public.SOURCE
    assert SOURCES["a"]["git_tree"] == "13213cf9d79c264e5c8cc51e02b189b3e8c662db"
    assert SOURCES["b"]["git_tree"] == "0da68d0389b61fd7e5b34ab6c14f5f51221fdaf0"
    verifier = "examples/workflows/solid_keyword_audit.py"
    archived = subprocess.check_output(["git", "show", f"{LATEST['head']}:{verifier}"], cwd=PROJECT, timeout=30)
    assert SOURCES["b"]["case_verifier_sha256_lf"] == LATEST["source_files_lf"][verifier] == hashlib.sha256(
        archived.replace(b"\r\n", b"\n")
    ).hexdigest()
    # The public workflow now checks the ungraded solid separately. Preserve all native parsing and fixtures.
    current = (PROJECT / verifier).read_text(encoding="utf8")
    previous = archived.decode("utf8").replace("\r\n", "\n")
    assert current.split("def _host_coverage(")[0] == previous.split("def host_findings(")[0]
    assert current.split("def expected_details(")[1] == previous.split("def expected_details(")[1]
    assert SOURCES["a"]["case_verifier_sha256_lf"] != SOURCES["b"]["case_verifier_sha256_lf"]
    for path in ("src/ls_prepost_mcp/automation/model_audit.py", "src/ls_prepost_mcp/automation/keyword_check.py",
                 "src/ls_prepost_mcp/native/recipes/model_audit/template.cfile", "tests/test_model_audit_recipe.py"):
        for ctx in SOURCES.values():
            value = ctx["source_files"][path]["sha256_lf"]
            if path.endswith("/model_audit.py"):
                assert value == "674f92a8ed0c4ff689a9f28c637fd33e94fcfdae6cb117fb7ab6bf35e071450f"
            elif path == "tests/test_model_audit_recipe.py":
                assert value == LATEST["source_files_lf"][path]
                check_source(path, value)
            else:
                assert value == digest(PROJECT / path)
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


def test_the_latest_run_recipe_source_and_model_are_identified():
    assert digest(REPLAY) == "20280193357a52a082b0aba342d128171f1df5b4595120fe853cea8ffe23bf03"
    assert LATEST["schema"] == 1 and LATEST["task"] == "P09" and LATEST["mode"] == "p09t2"
    assert LATEST["previous_sha256_lf"] == digest(FILE)
    assert LATEST["read_only"] is LATEST["originals_unchanged"] is True and LATEST["solver_run"] is False
    assert LATEST["source_sha256"] == public.PINS["clean"] and LATEST["source_url"] == public.SOURCE
    assert LATEST["head"] == "b946e7b515ffe656b47f4b25f36d8f148b241640"
    assert LATEST["tree"] == "f3fdeb79e4812d94d75025cc13fa8c25a0e22401"
    assert LATEST["snapshot"] == "56e84cec7e53f2d1d6753b0d173b2165d2ae8b1bf536475063dc1daefbe1212b"
    assert LATEST["file_count"] == 1181 and LATEST["dirty"] is False
    assert LATEST["plan"] == "c9d9643ac024cd002f30b12a759fd19c8a3f45306e5a655cd660914123e6eb65"
    active = LATEST["source_files_lf"]
    before = SOURCES["b"]["source_files"]
    assert set(active) == set(before) | {
        "examples/workflows/solid_keyword_audit.py", "src/ls_prepost_mcp/model_target_tools.py",
        "src/ls_prepost_mcp/domain/model/operations.py", "src/ls_prepost_mcp/domain/model/quality.py",
    }
    assert {p for p, info in before.items() if info["sha256_lf"] != active[p]} == {
        "src/ls_prepost_mcp/automation/model_audit.py", "src/ls_prepost_mcp/automation/recipes.py",
        "src/ls_prepost_mcp/native/recipes/model_audit/recipe.yaml", "src/ls_prepost_mcp/programs.py",
        "src/ls_prepost_mcp/script_tools.py",
    }
    assert len(active) == 15
    for path, checksum in active.items():
        check_source(path, checksum)


def check_program(program, run, prior, name):
    v = run["version"]
    assert program["model_sha256"] == PINS[name]
    assert program["program_sha256"] == prior["program_sha256"]
    assert program["executable_sha256"] == run["executable_sha256"] == prior["executable_sha256"]
    assert program["file_version"] == v and program["runtime_verified"] is False
    assert program["resource_conflict"] is (v in ("4.10.0.1", "4.11.0.1"))
    assert program["fixed_file_version"] == ("4.9.0.1" if program["resource_conflict"] else v)
    assert program["engine_status"] == "unverified" and program["returncode"] == 0
    assert program["process_id"] > 0 and program["isolation"] == "windows_job"
    assert program["launch_mode"] == "c" and program["timed_out"] is False
    assert program["graphics"] is program["source_modified"] is False
    for key in ("manifest_sha256", "native_log_sha256", "command_echo_sha256"):
        assert re.fullmatch("[0-9a-f]{64}", program[key])


def test_serial_replay_compares_exact_reports_keeps_faults_and_independent_job_ids():
    earlier = {r["file_version"]: r["cases"] for r in ARCHIVE["runs"] if r["validation"] == "passed"}
    previous = {c[k] for r in ARCHIVE["runs"] for c in r["cases"].values() for k in ("job_id", "prepared")}
    assert len(LATEST["runs"]) == 5 and {r["version"] for r in LATEST["runs"]} == set(public.BUILDS)
    ids, times, hosts = set(), [], {}
    for run in LATEST["runs"]:
        version = run["version"]
        assert run["mode"] == "p09t2" and run["exact_observation"] is None
        assert run["build"] == version.split(".")[0] + version.split(".")[1]
        assert set(run["cases"]) == set(PINS)
        for key in ("report", "log", "verified", "config_sha256"):
            assert re.fullmatch("[0-9a-f]{64}", run[key])
        for name, case in run["cases"].items():
            prior = earlier[version][name]
            observed = prior
            # Exact historical missing-corner diagnostics, including the observed volume variant.
            if name == "missing_node":
                observed = earlier[{"4.11.0.1": "4.10.0.1"}.get(version, version)][name]
            assert case["input_uid"] == observed["job_id"]
            assert case["profile"] == prior["profile"] and case["source"] == PINS[name]
            assert case["check"] == prior["check_status"] and case["totals"] == observed["keyword_totals"]
            assert case["report_sha256"] == observed["report_sha256"] and case["issues"] == observed["issues"]
            assert case["caller_thresholds"] == prior["thresholds"]
            for key in ("complete", "coverage_gaps", "threshold_violations"):
                assert case[key] == prior[key]
            pairs = prior["coincident_nodes"]
            assert case["coincident_nodes"] == (pairs if name == "full" else dict(pairs, truncated=False))
            assert hosts.setdefault(name, case["host_sha256"]) == case["host_sha256"]
            for key in ("reply_sha256", "recipe_result_sha256", "host_sha256"):
                assert re.fullmatch("[0-9a-f]{64}", case[key])
            program = case["program"]
            check_program(program, run, prior, name)
            assert program["counts"] == case["counts"] == prior["counts"]
            assert program["job_id"] == case["job"]
            for key in ("job_id", "prepared"):
                uid = program[key]
                assert re.fullmatch("[0-9a-f]{32}", uid) and uid not in ids and uid not in previous
                ids.add(uid)
            times.append((datetime.fromisoformat(program["started_at"]), datetime.fromisoformat(program["finished_at"])))
    assert len(ids) == 100 and len(times) == LATEST["verified_job_count"] == 50
    assert all(a[0] < a[1] <= b[0] < b[1] for a, b in zip(sorted(times), sorted(times)[1:]))
