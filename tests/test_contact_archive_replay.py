"""D59 host entry comparison, preserving the exact D35f native measurements."""

import json
import re
from collections import Counter

from tests.contact_audit_scope import COMMITS, EV, OBSERVATIONS, contact_replay, lf, mesh_replay, raw, sha


def _digest(obj):
    return sha(json.dumps(obj, sort_keys=True, ensure_ascii=True, separators=(",", ":")).encode())


def test_current_entry_projection_explains_each_changed_host_outcome():
    proof, previous = contact_replay(), mesh_replay()
    assert not proof["native_executed"] and not proof["solver_run"]
    assert proof["source"] == "4.13.0.1" and proof["entry_boundary"] == "Service.run_script"
    assert proof["only_replaced_absolute_model_path"] and proof["discovery"] == previous["discovery"]
    assert set(proof["changed"]) == {
        "src/ls_prepost_mcp/" + name + ".py" for name in (
            "automation/recipes", "automation/contact_check", "automation/native_contact_audit",
            "model_target_tools", "domain/model/contacts", "domain/model/contact",
            "domain/model/operations", "domain/model/quality",
        )
    }
    for name, entry in proof["changed"].items():
        assert entry["measured"] == sha(raw(COMMITS["P06"], name))
        assert entry["before"] == sha(raw(proof["previous"]["head"], name))
        assert entry["after"] == sha(raw(proof["current"]["head"], name)) != entry["before"]

    assert proof["calls"] == previous["route_count"] == 50
    assert proof["host_checks"] == previous["host_checks"] == 70
    changes, unavailable = set(), set()
    used = Counter()
    for before, now in zip(previous["rows"], proof["rows"], strict=True):
        assert {**now, "host": before["host"]} == before
        for old, current in zip(before["host"], now["host"], strict=True):
            assert current.keys() == old.keys() == {"status", "check", "mesh"}
            assert current["status"] == old["status"] == "succeeded"
            if current["check"] != old["check"]:
                assert current["check"] == "failed" and old["check"] == "passed"
                changes.add((now["group"], now["case"]))
            key = current["mesh"]
            used[key] += 1
            data = proof["projections"][key]
            assert _digest(data) == key
            old_quality = dict(data["quality"])
            coverage = old_quality.pop("quality_coverage")
            if now["case"] == "missing_node":
                assert coverage == {
                    "complete": False, "thresholds_incomplete": ["aspect_ratio"],
                    "not_evaluated": [{"keyword": "*ELEMENT_SOLID", "count": 1, "ids": [1],
                                       "ids_truncated": False, "reason": "undefined node references"}],
                }
                unavailable.add(now["group"])
            else:
                assert coverage == {"complete": True}
            assert _digest({**data, "quality": old_quality}) == old["mesh"]
    assert len(used) == 26 and used.keys() == proof["projections"].keys() and sum(used.values()) == 70
    assert unavailable == {"p09t1", "p09t2"}
    assert changes == {(route, case) for route in unavailable for case in ("unused", "stretched")}


def test_historical_contact_output_reparses_every_version_model_and_pass():
    proof = contact_replay()
    replay = json.loads(OBSERVATIONS.with_name("contact-logs.json").read_bytes())
    assert replay["head"] == proof["current"]["head"] and replay["tree"] == proof["tree"]
    assert replay["snapshot"] == proof["current"]["snapshot"]
    assert replay["source_count"] == proof["current"]["count"]
    assert replay["native_executed"] is False and replay["models"] == 150
    assert replay["reparsed"] == replay["prepared"] == replay["executed_historically"] == 225
    assert replay["versions"] == [f"4.{i}.0.1" for i in range(10, 15)]
    assert set(replay["sources"]) == {"defaults", "entry", "options"}
    rows = {(r["group"], r["version"], r["leaf"], r["stage"]): r for r in replay["routes"]}
    assert len(rows) == len(replay["routes"]) == 150
    commands = {(r["group"], r["case"]): r for r in proof["rows"] if r["task"] == "P06"}
    assert len(commands) == 30
    jobs = set()
    for group, expected in replay["sources"].items():
        content = lf((EV / "p06-identified-contact-replay" / (group + ".json")).read_bytes())
        assert sha(content) == expected
        original = json.loads(content)
        assert original["measured_source"]["actual_git_head"] == COMMITS["P06"]
        assert Counter(case["file_version"] for case in original["runs"]) == {v: 5 for v in replay["versions"]}
        for case in original["runs"]:
            for phase, count in (("gap", 1), ("overlap", 2)):
                recorded = case[phase]
                row = rows.pop((group, case["file_version"], case["leaf"], phase))
                assert re.fullmatch("[0-9a-f]{64}", row["summary"])
                assert row["reply_sha256"] == recorded["reply_sha256"]
                assert row["checks"] == count == len(recorded["steps"])
                assert row["jobs"] == [step["job_id"] for step in recorded["steps"]]
                for step in recorded["steps"]:
                    jobs.update((step["job_id"], step["prepared"]))
                command = commands[group, case["leaf"] + "/" + phase]
                assert command["script"] == recorded["steps"][0]["program_sha256"]
                assert command["model"] == recorded["model_sha256"] and command["entry"] == recorded["operation"]
                assert command["parameters"] == case["parameters"] and command["recipe"] == case["recipe"]
    assert len(jobs) == 450 and not rows
