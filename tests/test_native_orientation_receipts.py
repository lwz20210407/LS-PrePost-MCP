"""G01. Distinguish the two incomplete runs, independent panel traces and registered replays."""

import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILE = ROOT / "docs/decisions/evidence/g01-native-views/observations.json"
EXE = "ce76fdf75a2f14c0a3e94964809ddd178934d04381f7f31e1e1eb05592bd5414"


def read():
    raw = FILE.read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == "c01f6cccdc3bdd572e2a7be933fde4c3243025e38552617f8c74ee73286e2b86"
    return json.loads(raw)


def test_scope_and_independent_gui_controls():
    data = read()
    assert not data["solver"] and len(data["source_lf"]) == 7
    for name, value in data["source_lf"].items():
        assert hashlib.sha256((ROOT / name).read_bytes().replace(b"\r\n", b"\n")).hexdigest() == value, name
    a, b = data["controls"]
    assert a["commands"] == ["view create ReviewAngle", "view select ReviewAngle 0 0 1"]
    assert b["commands"] == ["view create V6bd1eda462ab466790e3", "view select V6bd1eda462ab466790e3 0 0 1"]
    assert a["model"] == b["model"] and a["pid"] != b["pid"]
    for row, width, count in [(a, 1599, 1005797), (b, 1651, 1005839)]:
        assert row["exe"] == EXE and row["shape"] == [758, width, 3]
        assert row["channel_differences"] == [count, 0]
        frames = row["images"]
        assert frames["first"]["rgb"] == frames["back"]["rgb"] != frames["changed"]["rgb"]


def test_native_orientation_recall_preserves_registration_failures_and_closed_processes():
    data = read()
    first, unregistered = data["first"], data["unregistered"]
    assert first["failure"].startswith("AttributeError") and first["harness_exit"] == 1
    assert first["source"]["head"] == "e1032c955c7afa97068ec2cc00f82476f1dfd34b"
    assert unregistered["failure"] == "native case absent from summary" and not unregistered["harness_exit"]
    assert unregistered["source"]["head"] == "4d79ca460f6dce8b0ed78c5a3ecfb5897a417864"
    assert first["registered"] == unregistered["registered"] == 0
    assert [r["profile"] for r in data["passed"]] == ["full", "compact"]
    for row in data["passed"]:
        assert row["source"] == {
            "head": "66187caf135e577402a73fc7604047351cfd79d9",
            "tree": "32cab33a360551d219e8dff0511fcd43ea04da5d",
            "snapshot": "8be7f0ebe8d22ddd7327b32ab399561a5acc643172e7f3aec7124177e15ce7f8",
            "count": 1234,
        }
        assert row["registered"] == 1 and row["harness_exit"] == 0 and row["failure"] is None
    all_runs = [first, unregistered, *data["passed"]]
    # Both successful runs use one frozen binary, driver and two-profile plan.
    full, compact = data["passed"]
    assert full["binding"] == compact["binding"]
    assert len({first["binding"], unregistered["binding"], full["binding"]}) == 3
    for name in ("session", "desktop_sha256", "pid", "native_log", "report", "observations"):
        assert len({r[name] for r in all_runs}) == 4
    jobs, tokens = set(), set()
    for row in all_runs:
        assert row["model"] == "823975c683e1e2875cf72e75c0b65e2ddf2016bd6fcbf54abe958e4d1a6328f2"
        assert row["exe"] == EXE and row["version"] == "4.13.0.1" and row["scope"] == "Win32"
        assert row["closed"] == "closed" and row["process_alive"] is False and row["pid"] > 0
        replies = row["requests"]
        assert set(replies) == {"pose", "save", "move", "return"}
        token = re.fullmatch(r"view create (V[a-f0-9]{20})", replies["save"]["commands"][0])[1]
        assert replies["return"]["commands"] == [f"view select {token} 0 0 1"]
        assert replies["move"]["commands"] == ["front", "ac", "zoom 1.3500000000000001"]
        tokens.add(token)
        assert len({tuple(r["dimensions"]) for r in replies.values()}) == 1
        for phase, reply in replies.items():
            assert re.fullmatch("[0-9a-f]{32}", reply["job"])
            jobs.add(reply["job"])
            assert all(re.fullmatch("[0-9a-f]{64}", reply[k]) for k in ("reply", "png", "rgba"))
            if phase != "save":
                assert (reply["difference"] > 0) == (phase == "move")
                assert (reply["rgba"] == replies["save"]["rgba"]) == (reply["difference"] == 0)
    assert len(jobs) == 16 and len(tokens) == 4
