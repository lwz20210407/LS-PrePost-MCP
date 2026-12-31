"""P11. Reconcile every published save with the actual P02 edit and both native reads."""

import hashlib
import json
import re
from pathlib import Path

from tests.embedded_registry_evidence import before_registry_guards
from tests.export_notice_evidence import SERVICE_NAME, check_nonexport_service

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/decisions/evidence"
SUBJECT = "bolted_connection_a.k"
MAIN = "mainboltaexpl.k"
FIXED = "b86f1af24ec0542fd8959787e7e75f5a5503ed78e678015b945411ac05b7cbef"
ADDED = "62dd7ce49ec4e69990a9ab260f4246bd718f361beb2974651d85ebad9f994c48"


def _sha(path):
    return hashlib.sha256(before_registry_guards(path)).hexdigest()


def _load(tag, checksum):
    source = EVIDENCE / f"p11-edited-include/saved-{tag}.json"
    assert _sha(source) == checksum
    capture = json.loads(source.read_bytes())
    assert capture["task"] == "P11"
    material = EVIDENCE / f"p02-p03-material-routing/native-d{tag}.json"
    assert _sha(material) == capture["material_receipt_sha256"]
    native = json.loads(material.read_bytes())
    assert native["native_executed"] and not native["dirty"] and not native["solver_executed"]
    assert capture["head"] == native["head"] and capture["snapshot"] == native["snapshot"]
    assert len(capture["modules_lf"]) == 20
    assert {
        "src/ls_prepost_mcp/" + name
        for name in (
            "operation_registry.py",
            "workflow_runtime.py",
            "data/operations.json",
            "domain/model/persist.py",
            "domain/model/tree.py",
            "model_save.py",
            "compact_server.py",
        )
    } <= capture["modules_lf"].keys()
    assert capture["insert_sha256"] == "f1a3fcc203f6faf8998c9a7b7af875bab6d5d2d9661ea45fd21cd0b692968540"
    return capture, native["runs"]["p02"]


def _audit(capture, prior):
    baseline = json.loads((EVIDENCE / "p11-save-stdio/zero-counts.json").read_bytes())
    source = baseline["input_tree"]["files"]
    assert set(source) == {MAIN, SUBJECT, "control_explicit.k", "includes.k"}
    assert len({source[SUBJECT], FIXED, ADDED}) == 3
    assert {row["build"] for row in capture["runs"]} == {"410", "411", "412", "413", "414"}
    assert {row["profile"] for row in capture["runs"]} == {"full", "compact"}
    assert len(capture["runs"]) == 5
    jobs, blobs = set(), set()
    for group, original in zip(capture["runs"], prior, strict=True):
        assert group["build"] == original["build"] and group["profile"] == original["profile"]
        assert original["source_unchanged"] and original["preferences_unchanged"]
        assert group["source"] == source
        raw = {x["job"]: x for x in original["native"]}
        assert len(raw) == 4 and len(group["saves"]) == 2
        assert original["edits"][0]["output"] == {**source, SUBJECT: FIXED}
        assert original["edits"][2]["output"] == original["edits"][0]["output"]
        for idx, (item, prior_save) in enumerate(
            zip(group["saves"], original["saves"], strict=True), start=1
        ):
            assert item["from_job"] == original["edits"][idx]["job"]
            assert item["job"] == prior_save["save"]
            assert item["source_unchanged"] and item["distinct_files"]
            jobs.update((item["from_job"], item["job"]))
            blobs.add(item["manifest_sha256"])
            assert (
                item["saved_sha256"]
                == original["edits"][idx]["output"]
                == {
                    **source,
                    SUBJECT: ADDED if idx == 1 else FIXED,
                }
            )
            assert item["checks"] == [
                "input_tree_unchanged",
                "saved_bytes_verified",
                "native_reopen_counts",
                "native_reopen_parts",
            ]
            directory = f"jobs/{item['job']}/deck"
            assert item["output"] == f"{directory}/{MAIN}"
            assert item["input_open"] == dict(normalized=False, load_name=MAIN, cwd=directory)
            assert [x["job"] for x in item["readbacks"]] == prior_save["readback_jobs"]
            assert prior_save["counts"] == {"nodes": 1946, "elements": 1341, "states": 1}
            assert prior_save["parts"] == [10, 20, 100]
            for after, child in zip((False, True), item["readbacks"], strict=True):
                job = child["job"]
                assert child["raw"] is after and child["manifest_sha256"] == raw[job]["manifest"]
                assert raw[job]["file_version"] == original["version"] and raw[job]["pid"] > 0
                assert raw[job]["engine"] == "unverified" and raw[job]["returncode"] == 0
                assert not raw[job]["graphics"] and not raw[job]["timed_out"]
                jobs.add(job)
                blobs.update((child["manifest_sha256"], child["response_sha256"]))
    assert len(jobs) == 40 and all(re.fullmatch("[0-9a-f]{32}", k) for k in jobs)
    assert len(blobs) == 50 and all(re.fullmatch("[0-9a-f]{64}", k) for k in blobs)
    return jobs


def test_reopen_of_both_edited_bolt_trees_matches_the_four_files_and_the_edit_manifest():
    capture, prior = _load("69r", "c3b8c26672ebd4e7adb66667dddffed38d3cebc15f8bac17a7b6e90573827557")
    assert capture["head"] == "b4574709761d16d133ba3e86a6c622023f97fef5"
    original = _audit(capture, prior)
    latest, rows = _load("74", "9364cfceaad2684afa86fe875b0a5f948033623d81f850a51b0974aa2d87f88c")
    assert latest["head"] == "5e3412a86e86a682b83b30334c798104d2e32ad5"
    assert latest["snapshot"] == "d052d1b8054efedda0d7fae17d925ae77aa2d01fc28a3ccb81575c962405ae82"
    middle = _audit(latest, rows)
    assert original.isdisjoint(middle)
    exclusive, entries = _load("75", "3270de0c703575faa37d9aa9df4b2bc7a8cb6f98a0b496fe1cb38d59e8806d27")
    assert exclusive["head"] == "a6dde2a55e0040b92b77af25596cbc47468134ff"
    assert exclusive["snapshot"] == "29726996091591bd0f262cab244e1126d9ae3facea7c022f40c761a635c75734"
    assert (original | middle).isdisjoint(_audit(exclusive, entries))
    previous, current = capture["modules_lf"], latest["modules_lf"]
    assert previous.keys() == current.keys()
    assert {p for p in previous if previous[p] != current[p]} == {"src/ls_prepost_mcp/model_target_tools.py"}
    measured = exclusive["modules_lf"]
    assert measured.keys() == current.keys()
    assert {p for p in measured if measured[p] != current[p]} == {"src/ls_prepost_mcp/domain/model/persist.py"}
    for name, token in measured.items():
        if name == SERVICE_NAME:
            check_nonexport_service(ROOT / name, token)
        else:
            assert _sha(ROOT / name) == token, name
    _compare_saves(capture, latest)
    _compare_saves(latest, exclusive)


def _compare_saves(before, after):
    for first, second in zip(before["runs"], after["runs"], strict=True):
        for key in ("build", "profile", "source"):
            assert first[key] == second[key]
        for left, right in zip(first["saves"], second["saves"], strict=True):
            assert left["saved_sha256"] == right["saved_sha256"]
