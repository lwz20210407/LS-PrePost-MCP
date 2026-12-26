"""Check the published scope, input identity and numerical links without requiring LS-PrePost."""
import json
import math
import re
from pathlib import Path

import pytest

from ls_prepost_mcp.automation.workflow_plans import workflow_plan
from tests.test_engineering_request import EXAMPLES, UNSUPPORTED
from tools.check_force_runs import CASES, source_page

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/decisions/evidence/a10-engineering-workflows"


def read(name):
    raw = (EVIDENCE / f"{name}.json").read_bytes()
    assert not re.search(rb"(?i)[a-z]:\\\\|/users/|/home/|file://", raw)
    return json.loads(raw)


def test_published_discovery_names_questions_and_both_transports():
    data = read("discovery")
    expected = {q: key for key, queries in EXAMPLES.items() for q in queries}
    expected.update(dict.fromkeys(UNSUPPORTED))
    assert data["profiles"] == ["full", "compact"]
    assert len(data["matches"]) == len(expected) == 52 and dict(data["matches"]) == expected
    for query, name in data["matches"]:
        assert (workflow_plan(query) or {}).get("id") == name


def test_force_reference_side_units_and_sample_counts():
    ref = read("force-reference")
    assert ref["mode"] == "reference" and not ref["native_execution_verified"]
    assert (ref["cases"], ref["series"], ref["rows"], ref["xyz_values"], ref["impulse_values"]) == (
        8, 12, 8809, 26427, 26427)
    assert {c["case"] for c in ref["results"]} == set(CASES)
    for c in ref["results"]:
        name = c["case"]
        samples, digest = CASES[name]
        box = name.startswith("crash")
        assert c["source_page"] == source_page(name)
        assert c["inputs"] == {"rcforc" if box else "secforc": digest}
        assert c["entity_id"] == (48 if box else 1)
        assert c["impulse_unit"] == ("N*s" if box else "as_stored*as_stored")
        assert [s["side"] for s in c["series"]] == ([0, 1] if box else [None])
        for series in c["series"]:
            peak = series["peak"]
            assert series["samples"] == samples and series["first_time"] <= peak["time"] <= series["last_time"]
            assert math.hypot(*peak["xyz"]) == pytest.approx(peak["value"], rel=1e-12)
            assert len(series["impulse_xyz"]) == 3 and all(map(math.isfinite, series["impulse_xyz"]))


def test_part_scope_and_refusals_remain_separate_from_the_native_matrix():
    ref = {c["case"]: c for c in read("part-reference")["cases"]}
    actual = read("part-peak")
    assert actual["host_only"] and len(actual["checks"]) == 4
    for item in actual["checks"]:
        case, scope = item["case"].split("-")
        pid = None if scope == "all" else int(scope)
        assert item["part_ids"] == (None if pid is None else [pid])
        assert item["part_id_scope"] == "stored_user_ids"
        r, = [v for v in ref[case]["comparisons"] if v["filter_pid"] == pid and v["stored_point"] is None]
        assert item["peak"]["id"] == r["peak_id"] and item["count"] == r["final_alive"]
        assert item["state"] == ref[case]["states"] and item["stored_points"] == ref[case]["point_count"]
        assert item["last_mises"] == pytest.approx(r["von_mises"], rel=1e-12)
        assert item["peak"]["value"] == pytest.approx(r["triaxiality"], rel=1e-12)
    assert {c["case"]: c["peak"]["id"] for c in actual["checks"]} == {
        "bolt-10": 100058, "order-1000": 12, "order-all": 12, "order-2000": 14}
    assert {d["case"]: d["actions"] for d in actual["denials"]} == {
        "reject-title": ["result_info"], "reject-missing": ["result_info"],
        "reject-empty": ["extract_field", "result_info"], "reject-ambiguous": ["query_entities"],
        "reject-undefined": ["extract_database"],
    }


def test_serial_matrix_has_exact_inputs_operations_artifacts_and_versions():
    matrix = read("matrix")
    versions = matrix["versions"]
    assert matrix["base_commit"] == "40e7816b8d396dee39346d0017aef55e34b7a1ce"
    assert matrix["command"] == "c -nographics" and set(versions) == {"410", "411", "412", "413"}
    models = {c["case"]: c for c in read("models")["cases"]}
    assert len(models) == len({r["sha256"] for r in models.values()}) == 5
    expected = {*models, *CASES, "box_mesh", "bolt", "projectile"}
    profiles = {case: set() for case in expected}
    csvs = {}
    jobs = set()
    assert len({v["executable_sha256"] for v in versions.values()}) == 4
    for key, version in versions.items():
        identity = version["identity"]
        assert identity["version"].replace(".", "") == key
        assert identity["file_version"].startswith(identity["version"] + ".")
        assert identity["version_source"] == "file_version_resource"
        assert identity["resource_conflict"] == (key in {"410", "411"})
        assert set(version["runs"]) == expected and version["native_jobs"] == 46
        for case, result in version["runs"].items():
            profiles[case].add(result["profile"])
            assert result["query"] in EXAMPLES[result["plan"]]
            assert re.fullmatch("[a-f0-9]{64}", result["summary_sha256"])
            ids = result["native_job_ids"]
            for jid in ids:
                assert re.fullmatch("[a-f0-9]{32}", jid) and jid not in jobs
                jobs.add(jid)
            if case in models:
                reference = models[case]
                assert result["plan"] == "macro_pick" and len(ids) == 1
                assert result["node"] == reference["node"]["id"] and reference["ambiguous_count"] > 1
                assert re.fullmatch("[a-f0-9]{64}", result["export_sha256"])
            elif case in CASES:
                contact = case.startswith("crash")
                assert result["plan"] == ("contact_force_history" if contact else "section_force_history")
                assert len(ids) == (6 if contact else 3)
                assert len(result["csv_sha256"]) == (2 if contact else 1)
                assert 0 <= result["max_force_error"] <= (0.004 if contact else 3e-7)
                assert 0 <= result["max_time_error"] <= (1e-9 if contact else 1e-6)
            elif case == "box_mesh":
                assert result["plan"] == case and len(ids) == 1
                assert (result["nodes"], result["solids"]) == (8, 1)
                assert result["parameters"] == {"width": 5, "height": 1.5, "depth": 2.25}
            else:
                ref = matrix["solid_reference"][case]
                assert result["plan"] == "solid_peak_history" and len(ids) == 2
                assert result["user_id"] == ref["user_id"] == (1681 if case == "projectile" else 100058)
                assert ref["deleted"] == (614 if case == "projectile" else 0)
                assert result["clock_error"] <= 5e-6 and result["stress_error"] <= 5e-9
                assert len(result["csv_sha256"]) == 2
            if "csv_sha256" in result:
                assert csvs.setdefault(case, result["csv_sha256"]) == result["csv_sha256"]
    assert all(seen == {"full", "compact"} for seen in profiles.values())
    assert len(jobs) == matrix["native_jobs"] == 184
