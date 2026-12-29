"""P02.6 ties the material states in four exports to INCLUDE saves and distinct reopen jobs."""
import json
import re
from datetime import datetime

import pytest

from tests.material_contract_history import HERE, digest, property_route

RECEIPT = HERE / "bolt-d72.json"
DATA = json.loads(RECEIPT.read_bytes())
ARCHIVE = json.loads((HERE.parent / "p02-five-builds/evidence.json").read_bytes())
NAMES = ["mainboltaexpl.k", "includes.k", "bolted_connection_a.k", "control_explicit.k"]
BUILDS = {"413": "full", "414": "compact"}


def test_keep_the_failed_path_assertion_out_of_the_verified_runs():
    path = HERE / "bolt-d72-e1.json"
    assert digest(path) == "6539a830f59b33fca3e8e491bf27afabc75f341b07a53c9ee1246e269db5bf4c"
    failed = json.loads(path.read_bytes())
    retry = DATA["exports"]["413"][0]
    assert failed["status"] == "preserved_driver_failure"
    assert failed["unchanged"] and failed["rerun_required"] and failed["final_preference_check"] == "not inferred"
    assert failed["job"] == "f34993ff391742cdb34e03e1fb77a358" and failed["job"] not in json.dumps(DATA)
    assert failed["original_driver"] != retry["driver"] and failed["opened"]["pid"] != retry["opened"]["pid"]
    assert failed["source"] == retry["source"] and failed["definitions"] == retry["definitions"]
    assert failed["opened"]["directory_only"] and failed["opened"]["names"] == NAMES
    assert failed["opened"]["main_sha256"] == ARCHIVE["source"][NAMES[0]]


def test_two_builds_reopened_and_exported_the_saved_materials_in_separate_serial_processes():
    assert digest(RECEIPT) == "db760f5e49c82ac6eaedfd4ab524ad5e9066e3dde59de637fade14113e74e100"
    route = property_route()
    assert DATA["schema"] == 1 and DATA["task"] == "P02.6"
    assert DATA["dirty"] is DATA["solver_executed"] is DATA["acceptance_changed"] is False
    assert DATA["engine_status"] == "unverified" and DATA["scope"] == "native definition readback"
    assert all(DATA[key] == route[key] for key in ("head", "tree", "snapshot", "count"))
    assert DATA["builds"] == list(BUILDS) == [x["build"] for x in DATA["runs"]] == list(DATA["exports"])
    assert DATA["original"] == ARCHIVE["source"]
    assert DATA["plan"] == "47ec2c2e015806e064199c8f715ced571afab8e5ad7bab565edf6ce4f4fc8ad0"
    assert not re.search(r"(?i)[a-z]:[\\/]|\\\\|/users/|/home/|/tmp/|appdata|pythonwoking", json.dumps(DATA))
    ids = [job["job"] for group in route["comparison"] for job in group["jobs"]]
    intervals = []
    for row in DATA["runs"]:
        ids.extend(row["all_jobs"])
        assert len(row["all_jobs"]) == 10 and len(row["native"]) == 4
        for record in row["native"]:
            assert record["pid"] > 0 and record["engine"] == "unverified"
            assert record["action"] == "inspect_model" and record["returncode"] == 0
            assert record["graphics"] is record["timed_out"] is record["source_modified"] is False
            assert record["file_version"] == row["version"] and record["configuration_sha256"] == row["private_config_sha256"]
            assert record["isolation"] == "windows_job"
            assert record["evidence_counts"] == dict(nodes=1946, elements=1341, states=1)
            assert record["part_ids"] == [10, 20, 100]
            intervals.append((record["started"], record["ended"]))
        for exported in DATA["exports"][row["build"]]:
            assert datetime.fromisoformat(row["ended"]) < datetime.fromisoformat(exported["started_at"])
            intervals.append((exported["started_at"], exported["ended_at"]))
            ids.append(exported["job_id"])
    assert len(ids) == len(set(ids)) == 50 and all(re.fullmatch("[a-f0-9]{32}", uid) for uid in ids)
    ordered = sorted((datetime.fromisoformat(a), datetime.fromisoformat(b)) for a, b in intervals)
    assert DATA["nonoverlap"] and len(ordered) == DATA["native_jobs"] == 12
    assert all(a < b for a, b in ordered) and all(a[1] <= b[0] for a, b in zip(ordered, ordered[1:]))


@pytest.mark.parametrize("build", list(BUILDS))
def test_material_901_is_present_only_in_the_insert_export_and_does_not_rewire_parts(build):
    profile = BUILDS[build]
    row, = [r for r in DATA["runs"] if r["build"] == build]
    baseline, = [r for r in ARCHIVE["runs"] if r["build"] == build]
    host = DATA["host"]["p02-" + profile]
    group, = [g for g in property_route()["comparison"] if g["task"] == "p02" and g["profile"] == profile]
    assert group["active_report"] == host["report"]
    assert row["profile"] == profile and row["version"] == baseline["version"] == f"4.{build[1:]}.0.1"
    assert row["preferences_unchanged"] and row["source_unchanged"]
    assert [item["status"] for item in row["edits"]] == ["succeeded"] * 3 + ["failed"]
    assert not row["edits"][-1]["output"]
    for job, original, replay in zip(group["jobs"], host["edits"], row["edits"], strict=True):
        assert job["job"] == original["job"] == replay["compared"] != replay["job"]
        assert job["output"] == original["output"] == replay["output"]
    assert row["edits"][0]["output"] == row["edits"][2]["output"] != row["edits"][1]["output"]
    assert [x["tree"] for x in row["saves"]] == ARCHIVE["save_trees"]
    assert [uid for saved in row["saves"] for uid in saved["readback_jobs"]] == [r["job"] for r in row["native"]]
    assert row["field_readback"]["before"]["sigy"] == 0.18 and row["field_readback"]["after"]["sigy"] == 0.19
    assert row["field_readback"]["before"]["parameters"] == row["field_readback"]["after"]["parameters"]
    for i, (save, exported) in enumerate(zip(row["saves"], DATA["exports"][build], strict=True)):
        source = exported["source"]
        assert source["phase"] == ("insert", "delete")[i] and source["save"] == save["save"]
        assert source["tree"] == save["tree"] and source["files"] == row["edits"][i + 1]["output"]
        assert source["report"] == row["report"] and source["verified"] == row["verified"]
        assert [k for k in NAMES if source["files"][k] != DATA["original"][k]] == ["bolted_connection_a.k"]
        assert all(exported[key] == DATA[key] for key in ("head", "tree", "snapshot", "plan", "driver"))
        assert exported["version"] == build and exported["profile"] == profile and exported["run"] == "e2"
        assert exported["config"] == row["private_config_sha256"] == baseline["config_sha256"]
        assert exported["exe"] == row["exe_sha256"] == baseline["exe_sha256"]
        assert exported["exit"] == 0 and exported["graphics"] is exported["solver"] is False
        assert exported["preferences_unchanged"] and exported["source_unchanged"]
        assert exported["action"] == "P02.6_material_readback" and exported["isolation"] == "windows_job"
        for key in ("verified", "manifest", "log", "process_receipt", "export_sha256", "cfile", "script"):
            assert re.fullmatch("[a-f0-9]{64}", exported[key])
        inv = exported["inventory"]
        assert exported["opened"] == dict(directory_only=True, names=NAMES, pid=inv["pid"], main_sha256=save["main_sha256"])
        assert inv["pid"] > 0 and inv["num_parts"] == 3 and inv["part_ids"] == save["parts"] == [10, 20, 100]
        assert inv["num_nodes"] == save["counts"]["nodes"] == 1946
        counts = [inv[f"num_{kind}_elements"] for kind in ("solid", "shell", "beam")]
        assert counts == [784, 556, 1] and sum(counts) == inv["num_elements"] == save["counts"]["elements"] == 1341
        materials = {
            "10": dict(keyword="*MAT_PLASTIC_KINEMATIC", sigy=0.19),
            "20": dict(keyword="*MAT_PLASTIC_KINEMATIC", sigy=0.18),
            "100": dict(keyword="*MAT_SPOTWELD", sigy=0.64),
        }
        if i == 0:
            materials["901"] = dict(keyword="*MAT_ELASTIC", e=210.0, pr=0.3, ro=7.85e-6)
        expected = dict(parts=[[pid] * 3 for pid in save["parts"]], materials=materials,
                        material_count=4 - i, has901=i == 0, sigy10=0.19)
        assert exported["definitions"] == source["definitions"] == expected
