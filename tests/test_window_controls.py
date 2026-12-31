"""Verify the recorded Q02 control outcomes without distributing images or starting LS-PrePost."""

import hashlib
import json
from pathlib import Path

from ls_prepost_mcp import fringe_image

SUMMARY = (
    Path(__file__).resolve().parents[1] / "docs/decisions/evidence/q02-window-controls/observations.json"
)


def evidence():
    raw = SUMMARY.read_bytes().replace(b"\r\n", b"\n")
    assert (
        hashlib.sha256(raw).hexdigest() == "3e0b5b24fcce902bea0a842d8a4943dd58fb83075d5c17d546ac397bd2adeaed"
    )
    return json.loads(raw)


def test_visible_and_separate_desktop_agree_without_certifying_nographics():
    d = evidence()
    assert d["version"] == "4.14.0.1" and d["size"] == [1657, 767] and d["graphics"] is True
    visible, separate = (d["jobs"][k] for k in ("visible01", "desk01"))
    assert (visible["desktop"], separate["desktop"]) == ("current", "separate")
    assert visible["pid"] != separate["pid"] and visible["receipt_sha256"] != separate["receipt_sha256"]
    assert visible["field"] == separate["field"] == "uq-mid"
    for key in ("commands_sha256", "scl_sha256", "csv_sha256"):
        assert visible[key] == separate[key]
    pair = [i for i in d["images"] if i["job"] in ("visible01", "desk01")]
    assert len(pair) == 2 and pair[0]["sha256"] == pair[1]["sha256"]
    assert d["fields"]["uq-mid"]["labels"]["title"] is None
    assert d["fields"]["part-x"]["labels"]["title"] == "50 percent rund"
    assert d["fields"]["solid"]["labels"]["title"] == "Projectile Penetrating Plate"


def test_visible_readings_still_match_stored_extrema_and_display_precision():
    d = evidence()
    root = Path(fringe_image.__file__).resolve().parents[2]
    catalog = json.loads((root / "docs/decisions/evidence/q02-fringe-display/titles.json").read_bytes())[
        "sources"
    ]
    for source, sha in d["families"].items():
        assert catalog[source]["family_sha256"] == sha
    for field in d["fields"].values():
        assert field["source"] in d["families"]
        assert sum(field["mask_counts"].values()) == field["native_rows"]
        assert field["alive"] == field["native_rows"] - field["mask_counts"].get("0", 0)
        assert 1 <= field["stored_point"] <= field["stored_points"]
        data = dict(
            field["labels"],
            time_digits=6,
            min_id=field["min_id"],
            max_id=field["max_id"],
            quantity=field["quantity"],
        )
        bounds = {field["min_id"]: field["min_active"], field["max_id"]: field["max_active"]}
        assert fringe_image.compare(data, time=field["time"], values=bounds, quantity=field["quantity"]) == []
    solid = d["fields"]["solid"]
    assert (solid["native_rows"], solid["alive"], solid["mask_counts"]["2"]) == (5664, 5050, 3559)
    assert (solid["min_id"], solid["max_id"]) == (305, 1722)


def test_five_image_rejections_remain_distinct_from_the_wrong_display_command():
    d = evidence()
    assert (len(d["jobs"]), len(d["images"])) == (10, 14)
    rejected = {r["png"]: r["diagnostic"] for r in d["images"] if r["status"] == "rejected"}
    assert set(rejected) == {"z0.png", "z1.png", "z2.png", "z3.png", "fringe.png"}
    assert "margin" in rejected["z0.png"] and "bands" in rejected["fringe.png"]
    assert all("0.5%" in rejected[f"z{i}.png"] for i in (1, 2, 3))
    readable = [i for i in d["images"] if i["status"] == "labels_agree_with_reader_and_active_csv"]
    assert len(readable) == 9 and {i["palette"] for i in readable} == {"5bf1982f47b7472f", "657d92433d165de2"}
    (corrected,) = [i for i in readable if i["job"] == "projZoom"]
    assert corrected["zoom"] == 0.65 and "min_id" in corrected["unfiltered_errors"]
    bad = d["jobs"]["desk06"]
    assert bad["request"] == "range avgfrng nodal" and bad["nodal_mode_verified"] is False
    assert bad["display"] == "agrees_with_unaveraged_element_bands"
    assert d["jobs"]["desk07"]["request"] == "range avgfrng node"
    for key in ("visible01", "desk06"):
        p = d["projection"][key]
        assert p["matching_user_ids"] == p["four_connected_regions"] == sum(p["regions_per_band"]) == 75
        assert p["color_pixels"] == sum(p["pixels_per_band"]) == 18368
        assert p["black_grid_points"] == 638 and p["minimum_projected_edge_distance_px"] > 0
        assert p["largest_channel_error"] <= 3 and p["nearest_other_color_margin"] > 20
