"""P09 cross-check the raw nested assembly case against every published observation."""

import ast
import hashlib
import json
import re
import subprocess
from datetime import datetime
from pathlib import Path

from tests.p06_p09_replay import assert_after_host
from tests.test_include_model_audit import assembly

ROOT = Path(__file__).resolve().parents[1]
OBS = ROOT / "docs/decisions/evidence/p09-nested-check/observations.json"


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def test_nested_check_binds_exercised_entry_point_and_snapshot_producers():
    raw = OBS.read_bytes().replace(b"\r\n", b"\n")
    assert digest(raw) == "ff9a95d81bf14da0ca2bb78c2d91b751954dd0033eddbce17fe43ed7e4751c13"
    data = json.loads(raw)
    assert data["capture"] == dict(head="423dd785cc3643cf26fc22b4924ae9aa4aea6927",
                                   tree="1d4c0763199fe29c604d801498795a113d991e25",
                                   snapshot="1f5482d3c1b27231c126bbfc6c8f5de538436f3c88852ddb013c4adfc7e2448c",
                                   count=1208)
    assert data["solver"] is False and len(data["source_lf"]) == 7
    for relative, expected in data["source_lf"].items():
        raw = subprocess.check_output(["git", "show", data["capture"]["head"] + ":" + relative], cwd=ROOT)
        body = raw.replace(b"\r\n", b"\n")
        if relative.endswith("model_target_tools.py"):
            # The shared module also contains the unrelated mesh and selection entry points.
            text = body.decode()
            fn, = (node for node in ast.walk(ast.parse(text))
                   if isinstance(node, ast.FunctionDef) and node.name == "check_model")
            body = ast.get_source_segment(text, fn).encode()
        assert digest(body) == expected, relative


def test_each_assembly_retains_inputs_findings_quality_and_native_job_identity(tmp_path):
    builds = json.loads(OBS.read_bytes())["builds"]
    assert set(builds) == {"410", "411", "412", "413", "414"}
    seen = set()
    for version, group in builds.items():
        assert group["file_version"] == f"4.{version[1:]}.0.1"
        assert all(re.fullmatch("[0-9a-f]{64}", group[k]) for k in ("executable", "binding", "report"))
        assert len(group["rows"]) == 4
        assert {(r["profile"], r["label"]) for r in group["rows"]} == {
            (p, case) for p in ("full", "compact") for case in ("clean", "defects")}
        for row in group["rows"]:
            assert re.fullmatch("[0-9a-f]{32}", row["job"]) and row["job"] not in seen
            seen.add(row["job"])
            assert all(re.fullmatch("[0-9a-f]{64}", row[k]) for k in ("manifest", "result", "findings"))
            assert datetime.fromisoformat(row["finished"]) >= datetime.fromisoformat(row["started"])
            assert row["returncode"] == 0 and row["source_modified"] is False and row["read_only"] is True
            dirty = row["label"] == "defects"
            _, expanded, originals = assembly(tmp_path, dirty)
            assert {p.name: digest(raw) for p, raw in originals.items()} == row["files"]
            assert digest(expanded) == row["snapshot"]
            assert row["ok"] is not dirty and row["nodes"] == 85 + int(dirty)
            assert row["shapes"] == [1, 1, 24] and row["hex_volume"] == 125
            assert row["shell_area"] == 1 and row["tet_volume"] == 1 / 6
            items = row["issues_by_id"]
            assert row["issues"] == len(items) == (6 if dirty else 0)
            assert row["totals"] == dict(warning=0, error=0, undefine=0, unref=2 if dirty else 0)
            if dirty:
                assert {(i["source"], i["kind"], i["entity_id"]) for i in items} == {
                    ("keyword_check", "unref", 901), ("keyword_check", "unref", 701),
                    ("check_model", "unused_definition", 901), ("exact_coordinates", "coincident_nodes", 301),
                    ("check_model", "threshold_exceeded", 501), ("check_model", "threshold_exceeded", 601)}
                pair, = (i for i in items if i["entity_id"] == 301)
                assert pair["other_id"] == 701 and pair["distance"] == 0.0
    assert len(seen) == 20


def test_nested_replays_use_identical_expansion_and_host_checks_before_dispatch():
    proof = OBS.with_name("replay-d55.json").read_bytes().replace(b"\r\n", b"\n")
    assert digest(proof) == "b26aee9cc8b70e6741bfaaa3237e224c4f899914aa5d64e180b3e4bcd368947e"
    data = json.loads(proof)
    assert data["prior"] == digest(OBS.read_bytes().replace(b"\r\n", b"\n"))
    assert data["task"] == "P09" and data["schema"] == 1 and data["solver"] is False
    assert data["plan"] == "3681ebd1ce896ac45dfe46877e1edd93eeb725b8db4f70893d7f56386af2ee1e"
    assert data["native_source"]["head"] == "b01da85d37537780e38dd9ed6b0ebbef50b1a003"
    assert data["native_source"]["tree"] == "b6c8b9bf9fcf1ba85445f0dd9cf2046b42ec1f77"
    assert data["native_source"]["snapshot"] == "e8a4f69b9a48e6a93efd3c418a75587a222155c2be985eaf2e379cc3020b6938"
    assert data["native_source"]["count"] == 1254
    replay = data["host_review"]
    assert replay["boundary"] == "Service.run_script" and replay["native_executed"] is False
    a, b, c = replay["checks"]
    assert a["source"] == data["native_source"]
    assert b["source"]["head"] == "a443cb2110d84ec6e51b8ea3cbd551f17d9368cd"
    assert c["source"]["head"] == "648be4db083f78f8b7304190093100e4593787ae"
    assert {name for name, h in a["modules"].items() if h != b["modules"][name]} == {
        "src/ls_prepost_mcp/automation/contact_check.py", "src/ls_prepost_mcp/automation/recipes.py",
        "src/ls_prepost_mcp/domain/model/operations.py", "src/ls_prepost_mcp/domain/model/quality.py",
        "src/ls_prepost_mcp/domain/model/references.py", "src/ls_prepost_mcp/model_target_tools.py",
    }
    assert {name for name, h in b["modules"].items() if h != c["modules"][name]} == {
        "src/ls_prepost_mcp/automation/contact_check.py",
    }
    rows = replay["rows"]
    assert digest(json.dumps(rows, sort_keys=True, separators=(",", ":")).encode()) == (
        "a04a16a720d9067bd65c8e478ad138732c0476654e792c4f70343bf548d3d712"
    )
    previous = {}
    for row in replay["checks"]:
        receipt = dict(native_executed=False, source=row["source"], modules=row["modules"],
                       rows=rows, driver=row["driver"])
        assert digest((json.dumps(receipt, sort_keys=True, indent=2) + "\n").encode()) == row["receipt"]
        assert len(row["modules"]) == 28 and row["modules"].keys() == a["modules"].keys()
        all_paths = dict(row["modules"], **{"examples/workflows/engineering_request.py": row["mcp_call"]})
        for name, expected in all_paths.items():
            if previous.get(name) != expected:
                blob = subprocess.check_output(["git", "show", row["source"]["head"] + ":" + name], cwd=ROOT)
                assert digest(blob.replace(b"\r\n", b"\n")) == expected
            if row is c:
                assert_after_host(name, expected)
        previous = all_paths
    assert set(json.loads(OBS.read_bytes())["source_lf"]).issubset(previous)


def test_nested_reruns_retain_exact_findings_process_isolation_and_threshold_outcomes():
    data = json.loads(OBS.with_name("replay-d55.json").read_bytes())
    old = json.loads(OBS.read_bytes())["builds"]
    boundary = {entry["name"]: entry for entry in data["host_review"]["rows"]}
    assert len(boundary) == 4
    earlier = {entry["job"] for group in old.values() for entry in group["rows"]}
    assert data["builds"].keys() == old.keys() and len(earlier) == 20
    ids, intervals = set(), []
    for build, group in data["builds"].items():
        assert group["executable"] == old[build]["executable"]
        assert group["file_version"] == old[build]["file_version"]
        assert len(group["rows"]) == 4
        cases = {r["profile"] + "-" + r["label"]: r for r in old[build]["rows"]}
        for row in group["rows"]:
            key = row["profile"] + "-" + row["label"]
            was = cases.pop(key)
            base = boundary[key]
            dirty = row["label"] == "defects"
            for name in ("files", "snapshot", "issues", "issues_by_id", "findings", "read_only"):
                assert row[name] == was[name], name
            assert row["keyword_totals"] == was["totals"]
            assert row["check_status"] == base["status"] == ("failed" if dirty else "passed")
            assert row["complete"] is base["complete"] is True and row["quality_coverage"] == {"complete": True}
            assert row["checks"] == dict(
                base["checks"], keyword_report="passed", keyword_findings=row["check_status"],
                input_diagnostics="passed", audit_coverage="passed",
            )
            assert row["checks"]["caller_quality_limits"] == ("failed" if dirty else "not_applicable")
            assert row["checks"]["unused_definitions"] == row["checks"]["coincident_nodes"] == row["check_status"]
            assert row["caller_thresholds"] == ({"area": 1.5, "volume": 0.5} if dirty else {})
            assert row["threshold_violations"] == 2 * int(dirty)
            assert row["brick_volumes"] == [125] * 8 + [400] * 16
            pairs = [{"a": 301, "b": 701, "distance": 0.0}] if dirty else []
            assert row["coincident_nodes"] == dict(mode="exact", tolerance=None, count=len(pairs), pairs=pairs, truncated=False)
            verify, = (r for r in base["comparisons"] if r["job"] == row["job"])
            assert verify["recomputed"] == row["model_summary"] and verify["verified"] == row["check_status"]
            program = row["program"]
            assert program["counts"] == {"elements": 26, "nodes": was["nodes"], "states": 1}
            assert program["program_sha256"] == base["script"] and program["model_sha256"] == base["model"] == row["snapshot"]
            assert program["file_version"] == group["file_version"] and program["runtime_verified"] is False
            assert program["resource_conflict"] is (build in ("410", "411"))
            assert program["fixed_file_version"] == ("4.9.0.1" if build in ("410", "411") else group["file_version"])
            assert program["executable_sha256"] == group["executable"] and program["process_id"] > 0
            assert program["returncode"] == 0 and program["engine_status"] == "unverified"
            assert program["graphics"] is program["timed_out"] is program["source_modified"] is False
            assert program["isolation"] == "windows_job" and program["launch_mode"] == "c"
            assert program["manifest_sha256"] == row["manifest"]
            assert program["job_id"] == row["job"] and program["prepared"] == row["prepared"]
            for uid in (row["job"], row["prepared"]):
                assert re.fullmatch("[0-9a-f]{32}", uid) and uid not in ids and uid not in earlier
                ids.add(uid)
            intervals.append((datetime.fromisoformat(program["started_at"]), datetime.fromisoformat(program["finished_at"])))
        assert not cases
    assert len(ids) == 40 and len(intervals) == 20
    assert all(a < b <= c < d for (a, b), (c, d) in zip(sorted(intervals), sorted(intervals)[1:]))
