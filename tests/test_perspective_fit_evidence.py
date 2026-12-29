"""G01.1 native fit controls, request replay and the empty 4.14 perspective frames."""

import hashlib
import json
import re
from datetime import datetime
from pathlib import Path

PROOF = Path(__file__).resolve().parents[1] / "docs/decisions/evidence/g01"


def _both_parts_inside(row):
    for color in ("red", "green"):
        left, top, right, bottom, count = row[color]
        assert 0 < left < right < 3299 and 0 < top < bottom < 2549
        assert 150000 <= count <= (right - left + 1) * (bottom - top + 1)


def _perspective_pair(stages, view):
    cmd = ["front" if view == "front" else "isometric x", "perspective", "ac"]
    old, new = stages["89"]["rows"], stages["92"]["rows"]
    original, control = old[view + "0"], old[view + "1"]
    actual, parallel = new[view + "-perspective"], new[view + "-parallel"]
    assert original["commands"] == cmd and control["commands"] == actual["commands"] == cmd + ["zoom 1"]
    assert parallel["commands"] == [cmd[0], "parallel", "ac", "zoom 1"]
    assert actual["pixels"] == control["pixels"]
    assert original["status"] == control["status"] == parallel["status"] == "succeeded"
    assert original["preset"] is control["preset"] is None and parallel["preset"]
    _both_parts_inside(parallel)
    if "91" not in stages:
        assert actual["status"] == "unverified" and actual["preset"] is None
        for row in (original, control, actual):
            assert row["red"] is row["green"] is None and row["interior_nonwhite"] == 0
        return
    assert original["pixels"] != control["pixels"]
    if view == "front":
        assert original["green"] is None or original["green"][0] == 0
    else:
        assert original["green"][2:4] == [3299, 2549]
    intermediate = stages["91"]["rows"]
    fit, restored = intermediate[view + "-fit"], intermediate[view + "-restore"]
    assert fit["preset"] and fit["preset"] == restored["preset"] and actual["preset"]
    for row in (actual, fit, restored):
        assert row["commands"] == control["commands"] and row["status"] == "succeeded"
        assert row["pixels"] == control["pixels"]
        _both_parts_inside(row)


def test_fit_default_restore_and_blank_native_perspective():
    raw = (PROOF / "perspective-fit.json").read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == "5dc5e9e2f37a8688cb285e0aef3a66b9049bf78e4b88a8884eec13b6eb4b57ee"
    assert not re.search(rb"(?<!\w)[a-zA-Z]:[\\/]|/Users/|/home/|\\\\", raw)
    proof = json.loads(raw)
    reference = json.loads((PROOF / "parallel-fit.json").read_bytes())
    assert proof["model"] == reference["model"] and proof["image_size"] == [3300, 2550]
    assert list(proof["versions"]) == ["410", "411", "412", "413", "414"]
    records = []
    for build in reference["runs"]:
        version = build["build"]
        stages = proof["versions"][version]
        assert sorted(stages) == (["89", "92"] if version == "414" else ["89", "91", "92"])
        assert len({stage["config"] for stage in stages.values()}) == 1
        for stage in stages.values():
            assert stage["exe"] == build["executable_sha256"] and stage["preferences_unchanged"]
            assert stage["profile"] == ("compact" if version in ("411", "414") else "full")
            assert len(stage["rows"]) == 4
            records.extend(stage["rows"].values())
        for view in ("front", "isometric"):
            _perspective_pair(stages, view)
    diagnostic = proof["diagnostics_414"]
    assert diagnostic["preferences_unchanged"]
    rows = diagnostic["rows"]
    assert set(rows) == {"parallel", "perspfirst", "switch", "switchfit", "show", "zoom2", "reset"}
    for name, shot in rows.items():
        if name in ("parallel", "reset"):
            _both_parts_inside(shot)
            assert shot["interior_nonwhite"] == 867840
        else:
            assert shot["interior_nonwhite"] == 0 and shot["red"] is shot["green"] is None
    records.extend(rows.values())
    assert len(records) == len({row.get("native", row["job"]) for row in records}) == 63
    intervals = sorted((datetime.fromisoformat(r["start"]), datetime.fromisoformat(r["end"])) for r in records)
    assert all(a < b for a, b in intervals)
    assert all(a[1] <= b[0] for a, b in zip(intervals, intervals[1:]))
