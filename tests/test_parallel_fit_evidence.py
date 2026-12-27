"""Check physical image bounds, command order and independent preset replay."""

import hashlib
import json
import re
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROOF = ROOT / "docs/decisions/evidence/g01/parallel-fit.json"


def test_wide_assembly_and_two_square_replays():
    raw = PROOF.read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == "a5e425f166e04d22989160be69e532aa6c9b663eaf274505c64a5f6c1e23e097"
    assert not re.search(rb"(?<!\w)[a-zA-Z]:[\\/]|/Users/|/home/|\\\\", raw)
    data = json.loads(raw)
    assert data["image_size"] == [3300, 2550] and data["model"] != data["preset_model"]
    assert data["before"] == "a4f39922f9941ded1c950ecef9f7f10bb503c3af"
    assert data["commit"] == "bc20facc6e9c2e7efa26e65309e8bd43c0eaa37e"
    assert [r["version"] for r in data["runs"]] == [f"4.{n}.0.1" for n in (13, 10, 11, 12, 14)]
    assert len({r["executable_sha256"] for r in data["runs"]}) == 5
    report = (PROOF.parent / "coverage.md").read_text(encoding="utf8")
    jobs, intervals = set(), []
    for run in data["runs"]:
        old, new = run["before"], run["after"]
        version = "4.10.11" if run["build"] == "410" else run["version"].removesuffix(".0.1")
        widths = [
            " / ".join(str(shot[part]["size"][axis]) for part in ("prism", "cube"))
            for shot, axis in ((old["all_fit"], 0), (new["all_fit"], 0), (new["wide"], 1))
        ]
        assert f"| {version} | {' | '.join(widths)} | 0 |" in report
        assert old["all_fit"]["program"] == ["front", "parallel", "ac"]
        assert old["all_fit"]["prism"]["bounds"][0] == 0 and old["all_fit"]["cube"]["bounds"][2] == 3299
        assert old["half"]["prism"]["clipped"]
        assert old["one"]["prism"]["size"] == [1520, 2280]
        assert old["two"]["prism"]["size"] == [760, 1140]
        assert old["turn"]["prism"]["size"] == [1140, 760]
        assert old["one"]["rgb_sha256"] == old["repeat"]["rgb_sha256"] == new["target"]["rgb_sha256"]
        assert new["turn"]["prism"]["size"] == [2280, 1520]
        assert new["all_fit"]["program"] == old["all_fit"]["program"] + ["zoom 1"]
        assert new["all_fit"]["rgb_sha256"] == new["repeat"]["rgb_sha256"]
        for part, expected in (("prism", 480), ("cube", 720)):
            first, second = old["both"][part], old["pan"][part]
            assert first["size"] == second["size"] and first["pixels"] == second["pixels"]
            assert [b - a for a, b in zip(first["bounds"], second["bounds"], strict=True)] == [-8, -4, -8, -4]
            for key in ("all_fit", "repeat", "wide"):
                face = new[key][part]
                w, h = face["size"]
                assert not face["clipped"] and w * h == face["pixels"]
                if key == "wide":
                    w, h = h, w
                assert abs(w - expected) <= 2 and abs(h - 720) <= 2
        for key, axis, span in (("all_fit", 0, 3300), ("wide", 1, 2550)):
            low = new[key]["prism"]["bounds"][axis]
            high = new[key]["cube"]["bounds"][axis+2]
            assert abs(high + low + 1 - span) <= 2 and abs(high - low + 1 - 2280) <= 2
        save, restore = run["shots"]
        assert save["rgb_sha256"] == restore["rgb_sha256"] and save["program_sha256"] == restore["program_sha256"]
        for r in run["shots"]:
            for face, size in zip(r["squares"], (480, 720), strict=True):
                assert not face["clipped"] and all(abs(n - size) <= 2 for n in face["size"])
        for shot in [*old.values(), *run["shots"], *new.values()]:
            assert shot["job"] not in jobs and re.fullmatch("[0-9a-f]{32}", shot["job"])
            jobs.add(shot["job"])
            intervals.append((datetime.fromisoformat(shot["start"]), datetime.fromisoformat(shot["end"])))
    intervals.sort()
    assert len(intervals) == len(jobs) == 80 and all(a < b for a, b in intervals)
    assert all(a[1] <= b[0] for a, b in zip(intervals, intervals[1:]))
