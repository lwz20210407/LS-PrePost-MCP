"""Exact full-frame comparisons of whole-part selector views on five LS-PrePost builds."""

import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HERE = ROOT / "docs/decisions/evidence/g01"


def test_complete_entity_frames_and_native_controls():
    raw = (HERE / "whole-entity.json").read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == "1a86b1fc9971931178e2ce3d2ca37cd0830c10cdb0ad0c2d5a4eb5827f8fef05"
    data = json.loads(raw)
    assert data["task"] == "G01.1" and data["size"] == [3300, 2550]
    assert data["capture"]["head"] == "c1ae39fcc59439969260116627242b035634da0f"
    assert data["capture"]["snapshot"] == "dbb3388d708f0d2308b6c979446442df89b390a039677d52ebe7a3e5ac4b8f56"
    original = data["before"]
    assert original["version"] == "411" and original["changed_pixels"] == 1005
    assert original["bounds"] == [28, 2517, 129, 2543]
    assert original["first"]["commands"] == original["second"]["commands"]
    assert original["first"]["pixels"] != original["second"]["pixels"]
    jobs = set()
    assert [g["version"] for g in data["runs"]] == ["410", "411", "412", "413", "414"]
    for group in data["runs"]:
        if group["version"] == "411":
            assert group["config"] != original["config"]
        assert group["settings_preserved"] is True
        rows = group["rows"]
        assert len(rows) == 12
        for name, entity, part, node_ids, eids, bounds in [
            ("prism", "solid", 3, list(range(9, 17)), [2], [1270, 705, 2029, 1844]),
            ("shell", "shell", 11, list(range(1, 7)), [21, 22], [1080, 990, 2219, 1559]),
        ]:
            selected = [rows[f"{name}-{kind}"] for kind in ("part", entity, "node", "replay")]
            part_row, elements, nodes, restored = selected
            assert part_row["selector"]["entity_type"] == "part"
            assert elements["selector"]["entity_type"] == entity
            assert sorted(elements["selector"]["predicate"]["ids"]) == eids
            assert nodes["selector"]["entity_type"] == "node"
            assert nodes["selector"]["predicate"]["ids"] == node_ids
            assert restored["selector"] == nodes["selector"]
            view = "front" if name == "prism" else "top"
            for row in selected:
                assert row["commands"] == [view, "parallel", f"m {part}", "ac", "pall", "zoom 2"]
                assert row["parts"] == [part] and row["bounds"] == bounds
                assert row["pixels"] == part_row["pixels"]
                assert row["area"] == (866400 if name == "prism" else (649800 if group["version"] in {"410", "412"} else 649230))
            other = rows[f"{name}-other"]
            assert other["parts"] == ([1] if name == "prism" else [33])
            assert other["pixels"] != part_row["pixels"] and other["bounds"] == [1080, 705, 2219, 1844]
            assert rows[f"{name}-partial"]["status"] == "unsupported"
            for case in selected + [other]:
                assert re.fullmatch("[0-9a-f]{32}", case["native"])
                assert case["native"] not in jobs
                jobs.add(case["native"])
    assert len(jobs) == 50