"""Cross-check the manual Keyword Manager transcript against the pinned host observations."""

import hashlib
import json
import re
from collections import Counter
from pathlib import Path

EVIDENCE = Path(__file__).resolve().parents[1] / "docs/decisions/evidence"


def test_manager_counts_match_the_public_include_inventory():
    raw = (EVIDENCE / "p01-keyword-manager/observations.json").read_text(encoding="utf8")
    assert not re.search(r"(?<!\w)[a-zA-Z]:[\\/]|/Users/|/home/|\\\\", raw)
    data = json.loads(raw)
    host = data["host"]
    source = (EVIDENCE / "p01-contact/geometry.json").read_bytes()
    assert hashlib.sha256(source.replace(b"\r\n", b"\n")).hexdigest() == host["geometry_sha256"]
    geometry = json.loads(source)
    assert host["report_sha256"] == geometry["runs"]["compact"]["report_sha256"]
    assert host["inputs"] == geometry["inputs"] and [i["level"] for i in host["inputs"]] == [0, 1, 2, 2]
    top, expanded = data["collapsed"], data["expanded"]
    assert top == {k: sum(v.values()) for k, v in expanded.items()}
    assert len(top) == 17 and sum(map(len, expanded.values())) == 46
    assert top["INCLUDE"] == sum(i["via"] is not None for i in host["inputs"]) == 3
    groups = host["groups"]
    assert set(groups) == {"PART", "MAT", "SECTION", "SET", "ELEMENT"}
    for family, counts in groups.items():
        assert sum(counts.values()) == top[family]
        translated = {}
        for name, count in counts.items():
            label = name.removeprefix("*").removeprefix(family + "_").removesuffix("_TITLE")
            if family == "MAT":
                label = {"PLASTIC_KINEMATIC": "003-PLASTIC_KINEMATIC", "SPOTWELD": "100-SPOTWELD"}[label]
            translated[label] = count
        assert translated == expanded[family]
    assert host["selected"] == {key.lower(): n for key, n in expanded["ELEMENT"].items()}
    assert top["NODE"] == 1946 and top["ELEMENT"] == 1341 and top["PART"] == 3
    assert top["MAT"] == top["SECTION"] == 3 and top["SET"] == 8
    trial, paged, repeated = data["observations"]
    for item in (trial, paged, repeated):
        assert item["exit_code"] == 0 and item["uia_field_values"] is False
        assert item["source_unchanged"] is item["preferences_unchanged"] is item["owner_matched"] is True
        assert item["menu"] == ["FEM", "Model and Part", "Keyword Manager"]
        dc = item["observed"]
        assert dc["num_nodes"] == top["NODE"] and dc["num_elements"] == top["ELEMENT"]
        assert dc["num_parts"] == top["PART"] and dc["part_ids"] == [10, 20, 100]
        assert all(dc["num_" + k + "_elements"] == n for k, n in host["selected"].items())
    assert trial["cwd_error"] == paged["cwd_error"] == 267
    assert repeated["closing"] == "exit" and repeated["cwd_error"] is None
    assert repeated["pages_equal_to_previous"] is True
    assert [r["offset"] for r in paged["pages"]["model"]] == [0, 6]
    assert [r["offset"] for r in paged["pages"]["expanded"]] == [0, 11, 22, 33, 44, 52]
    assert len({r["sha256"] for pages in paged["pages"].values() for r in pages}) == 8


def test_direct_mcp_contact_inventory_uses_the_same_files_and_manager_counts():
    base = EVIDENCE / "p01-keyword-manager"
    raw = (base / "direct-parts.json").read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == "ecce1b884f6184058f4a91aaaaf1343f5c1f1ee3d630ef9d3bf53f7303b98b01"
    live = json.loads(raw)
    original = (base / "observations.json").read_bytes().replace(b"\r\n", b"\n")
    assert live["keyword_manager_sha256_lf"] == hashlib.sha256(original).hexdigest()
    manager = json.loads(original)
    assert live["models"] == manager["host"]["inputs"]
    assert live["tool"] == "model_info" and live["profile_data_equal"] and live["read_only"]
    assert [(r["profile"], r["status"]) for r in live["calls"]] == [
        ("full", "succeeded"), ("compact", "succeeded")]
    assert len({r["raw_capture_sha256"] for r in live["calls"]}) == 2
    groups = {k: dict(Counter(v["keyword"] for v in rows)) for k, rows in live["families"].items()}
    groups["ELEMENT"] = live["elements"]
    assert groups == manager["host"]["groups"]
    assert all(manager["collapsed"][key] == sum(counts.values()) for key, counts in groups.items())
    parts = live["families"]["PART"]
    assert [p["pid"] for p in parts] == manager["observations"][-1]["observed"]["part_ids"]
    assert parts[-1] == dict(file="bolted_connection_a.k", line=181, keyword="*PART_CONTACT",
                             pid=100, mid=100, secid=100)
