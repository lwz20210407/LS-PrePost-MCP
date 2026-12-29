"""Link P03.2 panel pixels to D34b saved job, fresh output and earlier transcriptions."""

import hashlib
import json
import re
from datetime import datetime
from pathlib import Path

EV = Path(__file__).resolve().parents[1] / "docs/decisions/evidence"
ROOT = EV / "p03-binding-replay"


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def test_part_data_replays_the_same_saved_d34b_model_and_all_cells():
    path = ROOT / "panel.json"
    before = EV / "p03-native-bindings/observations.json"
    assert digest(path) == "c0c0d5c87284ca856649527949f3880ec8051731764547513beb01a3f2cb5263"
    doc = json.loads(path.read_bytes())
    assert doc["schema"] == 1 and doc["task"] == "P03.2" and doc["dirty"] is False
    assert doc["previous_dialogs_sha256_lf"] == digest(before)
    assert doc["bindings_sha256_lf"] == digest(ROOT / "evidence.json")
    bindings = json.loads((ROOT / "evidence.json").read_bytes())
    for key in ("head", "snapshot", "tree"):
        assert doc[key] == bindings["source"][key]
    assert doc["source_count"] == bindings["source"]["count"] == 1181
    run, = [r for r in bindings["runs"] if r["version"] == doc["source_version"] == "4.13.0.1"]
    panel = doc["panel"]
    assert panel["mode"] == "private_desktop" and panel["exit_code"] == 0
    assert panel["guards_verified"] and panel["prefs_before_after_equal"] and not panel["solver_executed"]
    assert panel["lspp_executable_sha256"] == run["exe_sha256"]
    assert panel["private_config_sha256"] == run["cfg_sha256"]
    assert datetime.fromisoformat(run["ended"]) < datetime.fromisoformat(panel["started"]) < datetime.fromisoformat(
        panel["ended"])
    assert doc["menu_path"] == ["FEM", "Model and Part", "Part Data"]
    assert panel["selection"] == dict(show=1, total=2, selected=2, mode="Show", button="All")
    src = panel["source"]
    assert src["source_save_job"] == run["saved"]["save_job"]
    assert src["source_report"] == run["raw_report_sha256"]
    assert src["source_verified_sha256"] == run["checks_sha256"]
    assert src["model_sha256"] == run["recipes"][-1]["sha256"] and src["plan"] == bindings["source"]["plan"]
    assert doc["inventory"] == dict(num_nodes=77, num_elements=24, num_solid_elements=24, num_shell_elements=0,
                                    num_beam_elements=0, num_parts=2, part_ids=[1, 2], pid=panel["proc"])
    assert panel["proc"] > 0 and panel["uia_field_values"] is False
    assert panel["known_diagnostic_present"]
    notices = panel["diagnostics"]
    assert notices["build"] == "4.13.4" and notices["unregistered_pointer_messages"] == 1
    assert notices["other_detected_warnings"] == 0
    previous = json.loads(before.read_bytes())["part_data"]
    table = panel["observed"]
    assert table["fields"] == previous["fields"] and table["rows"] == previous["rows"]
    assert [row[1:5] for row in table["rows"]] == src["parts"] == run["records"]["parts"] == run["export"]["parts"]
    assert doc["model_names"] == ["plate", "block"] and doc["name_region_pixels_different"] == 0
    assert [row[6:8] for row in table["rows"]] == [[16, 50], [8, 27]]
    assert table["size"] == [820, 650] and table["rgb_table_bounds"] == [12, 92, 733, 169]
    assert doc["table_pixels_different"] == 0 and doc["dialog_pixels_different"] == 17
    assert table["observed_png_sha256"] == doc["screenshot_sha256"]["all"] != table["reference_png_sha256"]
    assert {r["dialog_sha256"] for r in previous["runs"][1:]} == {table["reference_png_sha256"]}
    assert table["table_sha256"] == "76810e9461f39f53a308ef5bad67ba3d61cb8c35e1a7cd794f7efad6020cd92a"
    assert table["header_sha256"] == "2eb0c1dac8daf38eeb79a3fcce84693f7d3cf8772c7debc57383ef8c53a2007f"
    assert [len(row) for row in table["cell_sha256"]] == [12, 12]
    assert all(re.fullmatch("[0-9a-f]{64}", token) for row in table["cell_sha256"] for token in row)


def test_part_data_reads_back_the_deck_after_property_validation():
    from tests.material_contract_history import property_route

    path = ROOT / "panel-d72.json"
    assert digest(path) == "4c295dfb3d85b78ffbf2845159f16b3970bed06c85137955bde6c3ce1ea91ec2"
    data = json.loads(path.read_bytes())
    route = property_route()
    assert data["task"] == "P03.2" and data["schema"] == 2
    assert data["acceptance_changed"] is data["dirty"] is False
    assert data["verification_scope"] == "definition_readback"
    for key in ("head", "tree", "snapshot"):
        assert data[key] == route[key]
    assert data["source_count"] == route["count"] == 1353
    assert data["previous_panel_lf"] == digest(ROOT / "panel.json")
    old = json.loads((ROOT / "panel.json").read_bytes())
    assert data["previous_dialogs_sha256_lf"] == old["previous_dialogs_sha256_lf"]
    assert data["menu_path"] == old["menu_path"] == ["FEM", "Model and Part", "Part Data"]
    assert data["model_names"] == old["model_names"] == ["plate", "block"]
    panel, before = data["panel"], old["panel"]
    assert panel["mode"] == "private_desktop" and panel["guards_verified"] and panel["prefs_before_after_equal"]
    assert panel["exit_code"] == 0 and panel["solver_executed"] is panel["uia_field_values"] is False
    assert panel["selection"] == before["selection"] and panel["proc"] == data["inventory"]["pid"] > 0
    assert data["inventory"] == dict(old["inventory"], pid=panel["proc"])
    assert data["table_pixels_different"] == data["name_region_pixels_different"] == 0
    assert data["dialog_pixels_different"] == 10
    observed = panel["observed"]
    assert observed["observed_png_sha256"] == data["screenshot_sha256"]["all"]
    for key in ("size", "table_sha256", "header_sha256", "cell_sha256", "rgb_table_bounds",
                "reference_png_sha256", "rows", "fields"):
        assert observed[key] == before["observed"][key]
    assert panel["known_diagnostic_present"] is True
    assert panel["diagnostics"]["build"] == "4.13.4"
    assert panel["diagnostics"]["unregistered_pointer_messages"] == 1
    assert panel["diagnostics"]["other_detected_warnings"] == 0
    source, run = panel["source"], data["source_readback"]
    assert source["plan"] == "47ec2c2e015806e064199c8f715ced571afab8e5ad7bab565edf6ce4f4fc8ad0"
    assert source["source_report"] == run["report"] and source["source_verified_sha256"] == run["verified"]
    assert panel["lspp_executable_sha256"] == before["lspp_executable_sha256"] == run["exe_sha256"]
    assert panel["private_config_sha256"] == before["private_config_sha256"] == run["private_config_sha256"]
    assert run["build"] == "413" and run["profile"] == "full"
    assert run["version"] == data["source_version"] == "4.13.0.1"
    assert datetime.fromisoformat(run["ended"]) < datetime.fromisoformat(panel["started"]) < datetime.fromisoformat(
        panel["ended"])
    saved, = run["saves"]
    assert saved["save"] == source["source_save_job"] != before["source"]["source_save_job"]
    assert saved["main_sha256"] == source["model_sha256"] != before["source"]["model_sha256"]
    assert saved["parts"] == [1, 2] and saved["counts"] == dict(nodes=77, elements=24, states=1)
    assert run["export_layout"]["saved_mat098"][-3:] == ["", "", ""]
    assert [row[1:5] for row in observed["rows"]] == source["parts"] == run["readback"]["parts"]
    assert run["export_layout"]["parts"] == source["parts"] == [[1, 1, 1, 0], [2, 41, 31, 51]]
    host, = [r for r in route["comparison"] if r["profile"] == "full" and r["task"] == "p03"]
    for received, expected in zip(run["edits"], host["jobs"], strict=True):
        assert received["compared"] == expected["job"] != received["job"]
        assert received["output"] == expected["output"] and received["status"] == "succeeded"
    assert host["jobs"][-1]["output"] == {"impact.k": source["model_sha256"]}
    assert [r["action"] for r in run["native"]] == ["inspect_model", "inspect_model", "export_keyword"]
    for row in run["native"]:
        assert row["returncode"] == 0 and row["isolation"] == "windows_job"
        assert not row["graphics"] and not row["timed_out"] and not row["source_modified"]
        assert row["part_ids"] == saved["parts"] and row["evidence_counts"] == saved["counts"]


def test_five_new_property_saves_match_the_model_opened_in_the_part_data_panel():
    panel = json.loads((ROOT / "panel-d72.json").read_bytes())["panel"]["source"]
    path = EV / "p02-p03-material-routing/native-d74.json"
    assert digest(path) == "84db2aa2ba8e068373818b815b115e169c1cc72499bd87b564654513462ada3e"
    runs = json.loads(path.read_bytes())["runs"]["p03"]
    assert len(runs) == 5 and {run["build"] for run in runs} == {"410", "411", "412", "413", "414"}
    for run in runs:
        saved, = run["saves"]
        assert saved["main_sha256"] == panel["model_sha256"]
        assert saved["save"] != panel["source_save_job"]
        assert run["readback"]["parts"] == run["export_layout"]["parts"] == panel["parts"]
        assert saved["counts"] == {"nodes": 77, "elements": 24, "states": 1}
