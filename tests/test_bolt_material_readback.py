"""P02.6 ties the material states in native exports to INCLUDE saves and distinct reopen jobs."""
import json
import re
from datetime import datetime

import pytest

from tests.material_contract_history import HERE, control_route, digest, property_route

RECEIPT = HERE / "bolt-d72.json"
DATA = json.loads(RECEIPT.read_bytes())
ARCHIVE = json.loads((HERE.parent / "p02-five-builds/evidence.json").read_bytes())
NAMES = ["mainboltaexpl.k", "includes.k", "bolted_connection_a.k", "control_explicit.k"]
BUILDS = {"413": "full", "414": "compact"}
FIVE = {**BUILDS, "410": "full", "411": "compact", "412": "full"}
NEW_FILE = HERE / "bolt-d74.json"
NEW = json.loads(NEW_FILE.read_bytes())
CARDS = dict(main_control=["&tend", "&dtplot"], energy=[2, 2, 2, 2], hourglass=[8, 0.1])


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


def test_early_build_relative_open_is_preserved_as_a_failure():
    path = HERE / "bolt-d74-e1.json"
    assert digest(path) == "f614dfae63e67de58d41f78c1d33a6fb0eccd07159d2df9f84f1d5bbede40c71"
    failed = json.loads(path.read_bytes())
    retry = NEW["exports"]["410"][0]
    assert failed["status"] == "preserved_driver_failure"
    assert failed["failed_check"] == "absolute_model_directory" and failed["line"] == 168
    assert failed["job"] == "740a4d7824a7493991d0c81591f843ba" and failed["job"] not in json.dumps(NEW)
    assert failed["pid"] == 4432 and failed["engine_status"] == "unverified" and failed["returncode"] == 0
    assert failed["verified"] is failed["solver"] is failed["include_trace"] is False
    assert failed["rerun_required"]
    assert failed["relative_open"] and failed["model_directory_relative"] and failed["unchanged"]
    assert failed["original_driver"] != retry["driver"] and failed["source"] == retry["source"]
    assert failed["definitions"] == retry["definitions"] and failed["exported_cards"] == retry["opened"]["cards"]
    assert retry["opened"]["cwd_matches"] and retry["run"] == "e2"


def test_five_build_export_records_reference_the_exact_prior_inspections():
    assert digest(NEW_FILE) == "8d3ff2baeb60048abc76f5f095242dc6c6fb34b617f36be20ea6a68de16085b0"
    saved = HERE / "native-d74.json"
    assert digest(saved) == "84db2aa2ba8e068373818b815b115e169c1cc72499bd87b564654513462ada3e"
    source = json.loads(saved.read_bytes())
    assert NEW["schema"] == 2 and NEW["task"] == "P02.6" and NEW["scope"] == "native definition readback"
    assert NEW["engine_status"] == "unverified"
    assert NEW["dirty"] is NEW["solver_executed"] is NEW["acceptance_changed"] is False
    route = control_route()
    assert all(NEW[key] == route[key] for key in ("head", "tree", "snapshot", "count"))
    assert NEW["builds"] == list(FIVE) == list(NEW["exports"])
    assert NEW["original"] == ARCHIVE["source"]
    assert NEW["runs"] == source["runs"]["p02"] and NEW["plan"] == source["plan"]
    assert NEW["host"] == {k: v for k, v in source["host"].items() if k.startswith("p02-")}
    assert set(NEW["drivers"]) == set(FIVE)
    assert {NEW["drivers"][v] for v in BUILDS} == {"c7708230a30e0d1c5ec6a494418debfb1cb0927a91bc15115e9277f595c32d21"}
    assert {NEW["drivers"][v] for v in FIVE.keys() - BUILDS.keys()} == {
        "b3ea456a7e260cdade38fa3cd8cb14b252774ffa9a2737bcc2bf125e144de0c3"
    }
    ids = [job["job"] for group in route["comparison"] for job in group["jobs"]]
    intervals = []
    for row in NEW["runs"]:
        ids.extend(row["all_jobs"])
        intervals.extend((entry["started"], entry["ended"]) for entry in row["native"])
        for exported in NEW["exports"][row["build"]]:
            ids.append(exported["job_id"])
            assert datetime.fromisoformat(row["ended"]) < datetime.fromisoformat(exported["started_at"])
            intervals.append((exported["started_at"], exported["ended_at"]))
    assert len(ids) == len(set(ids)) == 86 and all(re.fullmatch("[a-f0-9]{32}", uid) for uid in ids)
    ordered = sorted((datetime.fromisoformat(a), datetime.fromisoformat(b)) for a, b in intervals)
    assert NEW["nonoverlap"] and len(ordered) == NEW["native_jobs"] == 30
    assert all(a < b for a, b in ordered) and all(a[1] <= b[0] for a, b in zip(ordered, ordered[1:]))


@pytest.mark.parametrize("build", list(BUILDS))
def test_material_901_is_present_only_in_the_insert_export_and_does_not_rewire_parts(build):
    _check_materials(DATA, property_route(), build, BUILDS[build])


@pytest.mark.parametrize("build", list(FIVE))
def test_material_export_and_identity_on_each_build(build):
    _check_materials(NEW, control_route(), build, FIVE[build])


def _check_materials(data, route, build, profile):
    row, = [r for r in data["runs"] if r["build"] == build]
    baseline, = [r for r in ARCHIVE["runs"] if r["build"] == build]
    host = data["host"]["p02-" + profile]
    group, = [g for g in route["comparison"] if g["task"] == "p02" and g["profile"] == profile]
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
    for i, (save, exported) in enumerate(zip(row["saves"], data["exports"][build], strict=True)):
        source = exported["source"]
        assert source["phase"] == ("insert", "delete")[i] and source["save"] == save["save"]
        assert source["tree"] == save["tree"] and source["files"] == row["edits"][i + 1]["output"]
        assert source["report"] == row["report"] and source["verified"] == row["verified"]
        assert [k for k in NAMES if source["files"][k] != data["original"][k]] == ["bolted_connection_a.k"]
        assert all(exported[key] == data[key] for key in ("head", "tree", "snapshot", "plan"))
        assert exported["driver"] == (data["driver"] if data is DATA else data["drivers"][build])
        assert exported["version"] == build and exported["profile"] == profile and exported["run"] == (
            "e1" if data is NEW and build in BUILDS else "e2")
        assert exported["config"] == row["private_config_sha256"] == baseline["config_sha256"]
        assert exported["exe"] == row["exe_sha256"] == baseline["exe_sha256"]
        assert exported["exit"] == 0 and exported["graphics"] is exported["solver"] is False
        assert exported["preferences_unchanged"] and exported["source_unchanged"]
        assert exported["action"] == "P02.6_material_readback" and exported["isolation"] == "windows_job"
        for key in ("verified", "manifest", "log", "process_receipt", "export_sha256", "cfile", "script"):
            assert re.fullmatch("[a-f0-9]{64}", exported[key])
        inv = exported["inventory"]
        opened = dict(directory_only=True, names=NAMES, pid=inv["pid"], main_sha256=save["main_sha256"])
        if build not in BUILDS:
            opened.update(names=[], evidence="absolute_open_and_exported_cards", cwd_matches=True, cards=CARDS)
        assert exported["opened"] == opened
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
