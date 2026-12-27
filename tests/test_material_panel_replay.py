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
