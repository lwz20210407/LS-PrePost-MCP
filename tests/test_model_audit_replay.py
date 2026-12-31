"""Verify the new direct and recipe checks independently of the earlier D34b run."""

import hashlib
import json
import re
from datetime import datetime

from tests.p06_p09_replay import assert_after_host
from tests.test_model_audit_entry_receipts import DIRECT, ENTRY
from tests.test_model_audit_receipts import (
    ARCHIVE,
    LATEST,
    PINS,
    PROJECT,
    REPLAY,
    check_program,
    check_source,
    digest,
)

FOLDER = REPLAY.parents[1] / "p09-coverage-audit"
HEAD = "b01da85d37537780e38dd9ed6b0ebbef50b1a003"
OBS = {
    "p09t1": (FOLDER / "entry.json", ENTRY, DIRECT, "871e03385e6c430bc33311ccb4274d66285294b0dcefbe67b66dc6236cec6fca"),
    "p09t2": (FOLDER / "recipes.json", REPLAY, LATEST, "2945d35f44dc19ea358aebf07ea4cf001bf3b07498541c2fafc48e35e3a05bb6"),
}
ADDED = {
    "src/ls_prepost_mcp/domain/model/schema.py", "src/ls_prepost_mcp/server.py",
    "src/ls_prepost_mcp/compact_server.py", "tests/test_model_audit_coincident.py",
}
CHANGED = {
    "src/ls_prepost_mcp/automation/model_audit.py", "src/ls_prepost_mcp/automation/recipes.py",
    "src/ls_prepost_mcp/domain/model/operations.py", "src/ls_prepost_mcp/domain/model/quality.py",
    "src/ls_prepost_mcp/model_target_tools.py", "tests/test_model_audit_recipe.py",
}
INCOMPLETE = {"missing_node", "missing_material", "duplicate_material"}


def load(mode):
    file, previous, before, expected = OBS[mode]
    assert digest(file) == expected
    row = json.loads(file.read_bytes())
    assert row["schema"] == 2 and row["mode"] == mode and row["task"] == "P09"
    assert row["previous_sha256_lf"] == digest(previous)
    assert row["source_sha256"] == before["source_sha256"] == PINS["clean"]
    assert row["source_url"] == before["source_url"]
    assert row["verified_job_count"] == 50 and len(row["runs"]) == 5
    assert row["read_only"] is row["originals_unchanged"] is True
    assert row["solver_run"] is row["dirty"] is False
    assert row["head"] == HEAD and row["file_count"] == 1254
    assert row["tree"] == "b6c8b9bf9fcf1ba85445f0dd9cf2046b42ec1f77"
    assert row["snapshot"] == "e8a4f69b9a48e6a93efd3c418a75587a222155c2be985eaf2e379cc3020b6938"
    assert row["plan"] == "c98985e23bd01d9b17174fca9b08afcd644b11a961914eeed9068df227dafc11"
    return row


def _sources():
    pins = {}
    for mode, (_, _, earlier, _) in OBS.items():
        observed = load(mode)
        old = earlier["source_files_lf"]
        new = observed["source_files_lf"]
        assert set(new) == set(old) | ADDED
        changed = {path for path in old if new[path] != old[path]}
        other = {"src/ls_prepost_mcp/automation/native_keyword_audit.py"} if mode == "p09t1" else set()
        assert changed == CHANGED | other
        for path, checksum in new.items():
            assert pins.setdefault(path, checksum) == checksum
    return pins


def test_d57_host_replay_keeps_d55_native_evidence_and_explicit_coverage_gaps():
    path = FOLDER / "host-review.json"
    assert digest(path) == "3bb54968412fd989877b60bebe6ac9c56afa0250573af32b35d13df8d4491b65"
    review = json.loads(path.read_bytes())
    assert review["native_executed"] is False and review["native_source"] == HEAD
    assert review["boundary"] == "Service.run_script"
    after = review["after"]
    before = review["before"]
    assert before["head"] == HEAD and before["count"] == 1254
    assert before["tree"] == load("p09t1")["tree"] and before["snapshot"] == load("p09t1")["snapshot"]
    assert after["head"] == "2b639fafde8049342b796d389fd52a68b3f0bb22"
    assert after["tree"] == "13c19bc59e7451af88adbbf41e32613264735bd2" and after["count"] == 1277
    assert after["snapshot"] == "0739c7e7ba92ab87e4c6d74f9044574826856cd4af6dec6ecbdaa9c10ce1c62d"
    first, last = review["prior_modules"], review["modules"]
    assert set(first) == set(last) and len(first) == 28
    assert {k for k in first if first[k] != last[k]} == {
        "src/ls_prepost_mcp/automation/recipes.py", "src/ls_prepost_mcp/automation/contact_check.py",
        "src/ls_prepost_mcp/domain/model/operations.py", "src/ls_prepost_mcp/domain/model/references.py",
        "src/ls_prepost_mcp/model_target_tools.py",
    }
    assert _sources().items() <= first.items()
    for name, token in first.items():
        check_source(name, token, HEAD)
        check_source(name, last[name], after["head"])
    rows = review["rows"]
    assert len(rows) == 20 and {(r["mode"], r["name"]) for r in rows} == {
        (m, n) for m in OBS for n in PINS
    }
    assert review["before_rows_sha256"] == review["after_rows_sha256"] == (
        "da9695282f512b58d9edb1ffc25a61a20e81d252d096fe23e92410959353f64d"
    )
    identities = set()
    for row in rows:
        mode, name = row["mode"], row["name"]
        assert row["model"] == PINS[name]
        assert len(row["comparisons"]) == 5
        for run, match in zip(load(mode)["runs"], row["comparisons"], strict=True):
            item = run["cases"][name]
            assert row["host"] == item["host_sha256"]
            assert row["script"] == item["program"]["program_sha256"]
            assert row["checks"].items() <= item["checks"].items()
            assert match["job"] == item["job"] and match["verified"] == item["check"]
            assert re.fullmatch("[0-9a-f]{64}", match["recomputed"])
            identities.add(match["job"])
            if name == "missing_node":
                # The old host skipped one solid despite claiming complete coverage.
                # The combined result still rejects the deck and lists the ungraded cell.
                assert row["complete"] and row["checks"]["quality_coverage"] == "passed"
                assert row["checks"]["defect:solids_with_undefined_nodes"] == "failed"
                assert item["checks"]["audit_coverage"] == "missing" and item["check"] == "failed"
    assert len(identities) == 100


def test_original_measured_source_pins_cover_both_profiles():
    assert len(_sources()) == 22


def check_findings(case, name, version):
    checks = case["checks"]
    assert case["check"] == ("passed" if name in {"clean", "full"} else "failed")
    assert case["complete"] is (name not in INCOMPLETE)
    assert checks["audit_coverage"] == ("missing" if name in INCOMPLETE else "passed")
    assert bool(case["coverage_gaps"]) is (name in INCOMPLETE)
    assert checks["quality_coverage"] == checks["all_blocks_read"] == "passed"
    assert checks["keyword_report"] == "passed"
    if name in INCOMPLETE:
        assert checks["objective_defects"] == checks["input_diagnostics"] == "failed"
    if name == "missing_node":
        assert case["totals"]["unref"] == case["totals"]["undefine"] == 1
        assert checks["defect:solids_with_undefined_nodes"] == "failed"
        assert any(row["entity_id"] == 90 for row in case["issues"])
        assert "Cells with missing nodes cannot be graded" in case["coverage_gaps"]
    if name == "missing_material":
        assert checks["defect:dangling_references"] == "failed"
    if name == "duplicate_material":
        assert checks["defect:duplicate_ids"] == "failed"
    if name == "inverted":
        # 4.14 reported no native findings. The host still rejected the inverted hexahedron.
        assert checks["defect:inverted_or_degenerate_hexahedra"] == "failed"
        assert checks["objective_defects"] == "failed"
        assert case["totals"]["error"] == int(version != "4.14.0.1")
        assert checks["keyword_findings"] == ("passed" if version == "4.14.0.1" else "failed")
    if name == "full":
        assert checks["caller_quality_limits"] == "not_applicable"
    else:
        assert checks["caller_quality_limits"] == ("failed" if name in {"compact", "stretched"} else "passed")
    assert checks["unused_definitions"] == ("failed" if name in {"unused", "compact", "missing_material"} else "passed")
    pairs = case["coincident_nodes"]
    assert pairs["truncated"] is False and pairs["count"] == int(name in {"compact", "coincident"})
    assert checks["coincident_nodes"] == ("failed" if pairs["count"] else "passed")


def test_every_replayed_check_preserves_report_identity_and_host_coverage():
    lookup = {c["job_id"]: c for run in ARCHIVE["runs"] if run["validation"] == "passed"
              for c in run["cases"].values()}
    old_ids = {c[k] for run in ARCHIVE["runs"] for c in run["cases"].values() for k in ("job_id", "prepared")}
    old_ids.update(c["program"][k] for prev in (LATEST, DIRECT) for run in prev["runs"]
                   for c in run["cases"].values() for k in ("job_id", "prepared"))
    hosts, intervals, ids = {}, [], set()
    for mode, (_, _, previous, _) in OBS.items():
        current = load(mode)
        prior = {run["version"]: run for run in previous["runs"]}
        assert {r["version"] for r in current["runs"]} == set(prior)
        for run in current["runs"]:
            version = run["version"]
            old = prior[version]
            assert run["mode"] == mode
            assert run["exact_observation"] == old["exact_observation"]
            assert run["config_sha256"] == old["config_sha256"]
            assert set(run["cases"]) == set(PINS)
            for name, case in run["cases"].items():
                check_findings(case, name, version)
                earlier = old["cases"][name]
                for field in ("profile", "source", "counts", "check", "complete", "caller_thresholds",
                              "coverage_gaps", "threshold_violations"):
                    assert case[field] == earlier[field]
                assert case["coincident_nodes"] == dict(earlier["coincident_nodes"], truncated=False)
                if case["input_uid"] != earlier["input_uid"]:
                    assert name == "missing_node" and version in {"4.10.0.1", "4.11.0.1", "4.12.0.1"}
                original = lookup[case["input_uid"]]
                assert case["totals"] == original["keyword_totals"]
                for key in ("report_sha256", "issues"):
                    assert case[key] == original[key]
                assert hosts.setdefault(name, case["host_sha256"]) == case["host_sha256"]
                for key in ("reply_sha256", "recipe_result_sha256"):
                    assert re.fullmatch("[a-f0-9]{64}", case[key]) and case[key] != earlier[key]
                program = case["program"]
                check_program(program, run, earlier["program"], name)
                assert case["job"] == program["job_id"] and case["counts"] == program["counts"]
                for key in ("job_id", "prepared"):
                    uid = program[key]
                    assert re.fullmatch("[a-f0-9]{32}", uid) and uid not in ids | old_ids
                    ids.add(uid)
                intervals.append(tuple(datetime.fromisoformat(program[k]) for k in ("started_at", "finished_at")))
    assert len(ids) == 200 and len(intervals) == 100
    intervals.sort()
    assert all(a < b <= c < d for (a, b), (c, d) in zip(intervals, intervals[1:]))


def test_missing_corner_changes_only_the_affected_coverage_and_limit_checks():
    path = FOLDER / "quality-replay.json"
    assert digest(path) == "bef4c7a50d88db6555c643784ba8d9c9c1f30e221d91f8a8f3062ef28962ba13"
    proof = json.loads(path.read_bytes())
    assert proof["boundary"] == "Service.run_script" and proof["native_executed"] is False
    assert proof["source_of_native_reports"] == HEAD
    previous = json.loads((FOLDER / "host-review.json").read_bytes())
    coverage, latest = proof["coverage_source"], proof["latest_source"]
    assert coverage["head"] == "a443cb2110d84ec6e51b8ea3cbd551f17d9368cd"
    assert coverage["tree"] == "44c2ceabddab922de1da85e5093cf109f612443e" and coverage["count"] == 1282
    assert coverage["snapshot"] == "c1d1535d233ce516cdb6c4f7da41403715ca8322be6e16b8d8b1044e1c5c260e"
    assert latest["head"] == "648be4db083f78f8b7304190093100e4593787ae"
    assert latest["tree"] == "5539dd7f3ac035c7c8cfbe19e358713a4439050a" and latest["count"] == 1286
    assert latest["snapshot"] == "4cd698456e62e7d08a9dc6a5798407cd0c23349a9f89732956d5642c51e00e47"
    earlier, amended, active = previous["modules"], proof["coverage_modules"], proof["latest_modules"]
    assert earlier.keys() == amended.keys() == active.keys()
    assert {k for k in earlier if earlier[k] != amended[k]} == {
        "src/ls_prepost_mcp/domain/model/quality.py", "src/ls_prepost_mcp/model_target_tools.py",
    }
    assert {k for k in amended if active[k] != amended[k]} == {"src/ls_prepost_mcp/automation/contact_check.py"}
    for name, token in active.items():
        if earlier[name] != amended[name]:
            check_source(name, amended[name], coverage["head"])
        if token != amended[name]:
            check_source(name, token, latest["head"])
        assert_after_host(name, token)
    assert set(proof["related_tests"]) == {"tests/test_incomplete_cell_quality.py", "tests/test_incomplete_cell_limits.py"}
    for name, token in proof["related_tests"].items():
        check_source(name, token, coverage["head"])
        assert digest(PROJECT / name) == token
    rows = proof["rows"]
    actual_hash = hashlib.sha256(json.dumps(rows, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    assert actual_hash == proof["latest_rows_sha256"] == proof["coverage_rows_sha256"]
    assert actual_hash == "87e7df3ea107996655fe3c464a8286b6d57672ddc6860fdee68c0edeebb96f91"
    for label in ("coverage", "latest"):
        receipt = dict(source=proof[label + "_source"], driver=proof[label + "_driver"], rows=rows,
                       native_executed=False, modules=proof[label + "_modules"])
        raw = (json.dumps(receipt, indent=2, sort_keys=True) + "\n").encode()
        assert hashlib.sha256(raw).hexdigest() == proof[label + "_receipt"]
    seen, changed = set(), set()
    for old, current in zip(previous["rows"], rows, strict=True):
        if old["name"] != "missing_node":
            assert current == old
            continue
        changed.add(current["mode"])
        assert set(current) == set(old)
        assert {k for k in old if current[k] != old[k]} == {"host", "checks", "comparisons", "complete"}
        assert old["complete"] is True and current["complete"] is False
        assert current["checks"] == dict(old["checks"], quality_coverage="missing", caller_quality_limits="missing")
        assert current["checks"]["objective_defects"] == current["status"] == "failed"
        assert current["checks"]["defect:solids_with_undefined_nodes"] == "failed"
        assert current["checks"]["defect:dangling_references"] == "failed"
        assert current["host"] == "7f3fef6766447e05dcff67c4b3456bef8d44c87fa2de98419343e7ac3a7aac9c"
        for first, recomputed in zip(old["comparisons"], current["comparisons"], strict=True):
            assert recomputed == dict(first, recomputed=recomputed["recomputed"])
            assert first["recomputed"] != recomputed["recomputed"] and recomputed["verified"] == "failed"
            seen.add(first["job"])
    assert changed == {"p09t1", "p09t2"} and len(seen) == 10
