"""Verify the original public multivolume THOR model, with no native claim."""

import hashlib
import json
import re
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
DATA = BASE / "docs/decisions/evidence/q03-vtti-d3plot/measurements.json"


def sha(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def load():
    assert sha(DATA) == "5aa25cefbb25ea014ad021fafcffa45ec49d6f6e3209b888f6295e8cf776ee70"
    return json.loads(DATA.read_bytes())


def test_thor_original_family_and_code():
    report = load()
    src = report["archive"]
    assert src["license"] == "CC0 1.0" and src["doi"] == "10.15787/VTT1/D9UA9N"
    assert src["compressed_bytes"] == 1_951_570_946 and src["compressed_blocks"] == 235
    parts = src["groups"]
    assert [g["archive_group"] for g in parts] == [17, 18, 19]
    assert [g["family_members"] for g in parts] == [25, 27, 9]
    key = "T2_Injury_Risk/TL5CMB2_last/THOR/results/d3plot"
    members = src["sources"]
    names = [key] + [f"{key}{n:02d}" for n in range(1, 61)]
    assert [s["path"] for s in members] == names
    assert sum(x["uncompressed"] for x in members) == 4_674_043_904
    assert all(x["uncompressed"] == 77_481_984 for x in members[1:])
    assert all(0 <= x["crc32"] < 2**32 and re.fullmatch("[a-f0-9]{64}", x["sha256"]) for x in members)
    assert report["head"] == "4c0127043e33faf7cd5dab0c10f45aeb9de580e9"
    assert report["tree"] == "9b52e042ae3f961409b79c5a68822c3cae0a5fd6"
    assert len(report["modules"]) == 12
    for rel, digest in report["modules"].items():
        assert sha(BASE / rel) == digest


def test_thor_host_profiles_and_ambiguous_pid_refusals():
    d = load()
    entries = d["jobs"]
    expected = {"overview", "partH", "partS", "beam", "nodes", "velocity", "solidS", "shellS", "solidH", "shellH"}
    expected.update({"deadS", "aliveS", "erodedH"})
    assert set(entries) == expected
    assert len({e["job"] for e in entries.values()}) == len(expected)
    for k, e in entries.items():
        assert re.fullmatch("[0-9a-f]{32}", e["job"])
        compact = k in {"partH", "beam", "velocity", "shellS", "solidH", "deadS"}
        assert e["profile"] == ("compact" if compact else "full")
        assert e["arguments"]["native_check"] is False
        if k in {"overview", "partH", "partS"}:
            assert e["status"] == "failed" and "Part result IDs must be unique" in e["error"]["message"]
            assert "matches" not in e and "curves" not in e
        else:
            assert e["status"] == "succeeded"
    assert entries["partH"]["arguments"]["entity_ids"] == entries["partS"]["arguments"]["part_ids"] == [29]


def test_thor_raw_point_and_history_agree_including_shared_id():
    data = load()
    jobs = data["jobs"]
    direct = data["fields"]
    for family, n in [("solid", 453094), ("shell", 105862)]:
        full = jobs[family + "S"]
        series = jobs[family + "H"]
        assert full["arguments"]["state"] == 31
        assert full["arguments"]["stored_point"] == series["arguments"]["stored_point"] == 1
        assert full["matches"] == direct[family] and full["matches"]["rows"] == n
        assert full["scalars"] == 6 * n
        assert [x["id"] for x in full["selected"]] == [x["id"] for x in series["curves"]]
        assert [x["sxx"] for x in full["selected"]] == [x["s31"] for x in series["curves"]]
        assert series["curves"][1]["id"] == 50071260
        assert all(x["domain"] == family for x in series["curves"])
    curves = [c for key in ["nodes", "velocity", "beam", "solidH", "shellH"] for c in jobs[key]["curves"]]
    assert len(curves) == 13 and all(x["rows"] == 60 for x in curves)
    assert sum(x["rows"] for x in curves) == 780
    assert jobs["beam"]["arguments"]["entity_ids"] == [50000008, 50000002, 50000000]
    assert jobs["velocity"]["arguments"]["entity_ids"] == jobs["nodes"]["arguments"]["entity_ids"]


def test_thor_deletion_events_partition_end_state():
    d = load()
    jobs = d["jobs"]
    direct = d["erosion"]
    cases = [("deadS", "deleted", 4), ("aliveS", "alive", 453090)]
    for key, mode, n in cases:
        e = jobs[key]
        assert e["arguments"]["mask"] == e["mask_policy"]["mode"] == mode
        assert e["arguments"]["state"] == 60 and e["arguments"]["stored_point"] == 1
        assert e["matches"] == direct["fields"][key]
        assert e["matches"]["rows"] == e["mask_policy"]["rows"] == n
        assert e["scalars"] == n * 6 and e["mask_policy"]["excluded"] == 453094 - n
    deleted = {row["id"]: row["values"][0] for row in direct["deleted_values"]}
    expected = {50107366: 43, 50097754: 59, 50097753: 59, 50090966: 43}
    assert set(deleted) == set(expected)
    histories = jobs["erodedH"]["curves"]
    assert {c["id"]: c["first_deleted"] for c in histories} == expected
    for c in histories:
        assert c["rows"] == 60 and c["deleted_rows"] == 61 - c["first_deleted"]
        assert c["last"] == deleted[c["id"]]


def test_thor_numbering_prefix_and_overlapping_energy_clocks():
    d = load()
    geometry = d["numbering"]
    ordered = geometry["raw_ids"]
    assert len(ordered) == 617 and len(set(ordered)) == 591 and len(set(ordered[:499])) == 499
    assert set(ordered[:499]).intersection(ordered[499:]) == {27, 28, 29, 30}
    assert len(geometry["duplicate_slots"]) == 26
    assert geometry["unordered"][499:] == geometry["reference"][499:] == [0] * 118
    physical = d["cross"]["notes"]["matsum"]
    assert physical["legend"] == ordered[:499]
    assert physical["ids"] == geometry["unordered"][:499]
    assert physical["permutation"] == geometry["reference"][:499]
    assert [ordered[i - 1] for i in physical["permutation"]] == physical["ids"]
    clocks = d["cross"]["clock"]
    common = clocks["matsum"]["exact_clock_pairs"]
    assert common == clocks["glstat"]["exact_clock_pairs"] and len(common) == 21
    for key in ("internal_energy", "kinetic_energy"):
        for domain, size in [("glstat", 1), ("matsum", 499)]:
            data = d["cross"]["series"][domain + "." + key]
            assert data["count"] == data["exact"] == size * len(common)
            assert data["max_abs"] == 0 and data["nonzero"] > 0
    x = d["cross"]["series"]
    assert x["elout.beam.axial"]["count"] == x["elout.beam.axial"]["exact"] == 12
    assert x["glstat.total_vs_d3plot_word4"]["exact"] == 1
    assert x["nodout.nodes.exact"]["exact"] == 2 and x["nodout.nodes.exact"]["count"] == 3
    assert len(clocks["nodout"]["exact_clock_pairs"]) == 1
    assert len(clocks["nodout"]["rounded_only_pairs"]) == 3
