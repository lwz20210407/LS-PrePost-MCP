"""Verify the original public multivolume THOR model, with no native claim."""

import hashlib
import json
import re
import subprocess
from pathlib import Path

from tests.compact_policy_evidence import assert_compact_direct_extension
from tests.history_columns_evidence import check_history_source, check_tensor_batches
from tests.server_policy_evidence import assert_server_extension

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
    path = DATA.with_name("measurements-d58.json")
    assert sha(path) == "850e32cf658c12440687c0f546543e3af818d2132235f6570d4a1100ec15e267"
    replay = json.loads(path.read_bytes())
    assert replay["previous_sha256_lf"] == sha(DATA)
    assert replay["head"] == "a443cb2110d84ec6e51b8ea3cbd551f17d9368cd"
    assert replay["tree"] == "44c2ceabddab922de1da85e5093cf109f612443e"
    assert replay["source_count"] == 1282
    assert replay["snapshot"] == "c1d1535d233ce516cdb6c4f7da41403715ca8322be6e16b8d8b1044e1c5c260e"
    assert replay["native_executed"] is replay["solver_executed"] is False
    assert replay["direct"] == report["direct"]
    assert replay["erode"] == report["erosion"]["script"]
    assert replay["raw_check"] == report["erosion"]["source"]
    assert replay["eroded_check"] == "5749e4273d5a499d1cb5cf3267653f124010cd515675e5c7710ac8e5a8c17a8a"
    current = replay["modules"]
    assert len(current) == 18 and set(current) - report["modules"].keys() == {
        f"src/ls_prepost_mcp/{k}.py" for k in (
            "domain/results/physical", "tensor_field", "tensor_batches",
            "field_publication", "result_selector", "field_contracts",
        )
    }
    assert {k for k, v in report["modules"].items() if current[k] != v} == {
        "src/ls_prepost_mcp/domain/results/lasso_backend.py", "src/ls_prepost_mcp/history_tools.py",
        "src/ls_prepost_mcp/field_metrics_tools.py", "src/ls_prepost_mcp/server.py",
    }
    for rel, digest in report["modules"].items():
        if current[rel] != digest:
            blob = subprocess.check_output(["git", "show", report["head"] + ":" + rel], cwd=BASE)
            assert hashlib.sha256(blob.replace(b"\r\n", b"\n")).hexdigest() == digest
    for rel, digest in current.items():
        if rel == "src/ls_prepost_mcp/server.py":
            # Canonical result_info, extract_field, extract_history avoids the legacy parser.
            assert_server_extension(BASE / rel, digest)
        else:
            blob = subprocess.check_output(["git", "show", replay["head"] + ":" + rel], cwd=BASE)
            assert hashlib.sha256(blob.replace(b"\r\n", b"\n")).hexdigest() == digest
    assert len(replay["collections"]) == 4
    names = [case for item in replay["collections"] for case in item["cases"]]
    assert len(names) == len(set(names)) == 13
    assert set(names) == replay["jobs"].keys() == report["jobs"].keys()
    for name, result in replay["jobs"].items():
        prior = report["jobs"][name]
        assert result.keys() == prior.keys()
        assert result["peak"] > 0 and result["seconds"] > 0
        for key in result.keys() - {"job", "manifest", "reply", "peak", "seconds"}:
            assert result[key] == prior[key]
    path = BASE / "docs/decisions/evidence/q03-vtti-d3plot/measurements-d68.json"
    assert sha(path) == "f442bcbda4fb905cd0292d60f710f66bddfc57e88914d08131d5f7142ed6e0fe"
    fresh = json.loads(path.read_bytes())
    assert fresh["previous_sha256_lf"] == sha(path.with_name("measurements-d58.json"))
    assert fresh["head"] == "ee5d35c810e1eec60c47a9795940f082dfe33741"
    assert fresh["tree"] == "887b47436ef1bd6127a2e9150dc469e8d9575bd4" and fresh["source_count"] == 1333
    assert fresh["snapshot"] == "ed28089a392dc5788946f3130206c792a36ac8d4b289a4563983f5d060fa86e1"
    for field in ("native_executed", "solver_executed", "sources", "direct", "raw_check", "erode", "eroded_check"):
        assert fresh[field] == replay[field]
    assert fresh["modules"].keys() == current.keys()
    for rel, token in fresh["modules"].items():
        if rel == "src/ls_prepost_mcp/compact_server.py":
            # The compact field and history requests used direct dispatch.
            assert_compact_direct_extension(BASE / rel, token)
        elif rel == "src/ls_prepost_mcp/history_tools.py":
            check_history_source(BASE / rel, token)
        elif rel == "src/ls_prepost_mcp/tensor_batches.py":
            check_tensor_batches(fresh["head"], token)
        else:
            assert sha(BASE / rel) == token, rel
    assert len(fresh["collections"]) == 4 and fresh["jobs"].keys() == replay["jobs"].keys()
    assert [v["cases"] for v in fresh["collections"]] == [v["cases"] for v in replay["collections"]]
    assert fresh["max_rss"] == max(c["peak"] for c in fresh["jobs"].values()) < 12 * 1024**3
    assert fresh["min_free"] > 2 * 1024**3
    assert fresh["arrays"].keys() == {"shellS", "solidS", "aliveS", "deadS"}
    for name, result in fresh["jobs"].items():
        prior = replay["jobs"][name]
        assert result.keys() == prior.keys() and result["seconds"] > 0 and result["peak"] > 0
        changed = {k for k in prior if prior[k] != result[k]} - {"manifest", "reply", "job", "seconds", "peak"}
        if name not in fresh["arrays"]:
            assert not changed
            continue
        proof = fresh["arrays"][name]
        assert changed == {"file_sha256"} and proof["old_file"] == prior["file_sha256"]
        assert proof["new_file"] == result["file_sha256"]
        assert sorted(proof["metadata_order_now"]) == sorted(proof["metadata_order_before"])
        assert proof["metadata_order_now"] != proof["metadata_order_before"]
        assert set(proof["contents"]) == {"ids", "values", "alive"}
        assert re.fullmatch("[0-9a-f]{64}", proof["sorted_metadata_utf8_sha256"])
        assert all(re.fullmatch("[0-9a-f]{64}", item["bytes_sha256"]) for item in proof["contents"].values())
    for field, size in (("job", 32), ("reply", 64), ("manifest", 64)):
        hashes = {r[field] for capture in (report, replay, fresh) for r in capture["jobs"].values()}
        assert len(hashes) == 39
        assert all(re.fullmatch("[0-9a-f]{%d}" % size, h) for h in hashes)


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
