"""Actual old jobs re-evaluated offline. Keep the two native reorders visible."""
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

EVIDENCE = Path(__file__).resolve().parents[1] / "docs/decisions/evidence"
DIRECTORY = EVIDENCE / "p04-width-replay"


def read(path):
    return json.loads(path.read_bytes())


def history():
    raw = (DIRECTORY / "previous.json").read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == "a2ef6d947f7b94f63395756f692ec496286f07ea92f21b1aaf07e64f8f902280"
    log = json.loads(raw)
    assert log["native_rerun"] is False
    assert log["replayed_on"] == "d694781810934979c9b577628a641c2eea14635c"
    assert log["parser_sha256"] == "8e8a850f71da89542bf93f63fdb78d999c4a715d6a6419cf7765ae910246ec58"
    records = log["records"]
    assert len(records) == 50
    assert Counter(r["status"] for r in records.values()) == {"unchanged": 44, "absent": 4, "changed": 2}
    for uid, row in records.items():
        assert re.fullmatch("[0-9a-f]{32}", uid)
        for key in ("manifest", "input", "output"):
            assert re.fullmatch("[0-9a-f]{64}", row[key])
        assert (row["stage"] == "P10") == (row["status"] == "absent") == (row["sets"] == 0)
    return records


def test_previous_24_exports_match_the_initial_short_field_reports():
    old = read(EVIDENCE / "p04-checked-export/observations.json")
    current = {k: v for k, v in history().items() if v["series"] == 95}
    assert len(current) == 24
    for case in old["cases"]:
        for job in case["jobs"]:
            proof = job["set_order"]
            row = current.pop(job["job"])
            assert row["stage"] == "strict" and row["manifest"] == job["manifest"]
            assert (row["input"], row["output"]) == (proof["input_sha256"], proof["output_sha256"])
            assert row["status"] == proof["status"] and row["sets"] == proof["input_sets"] == 10
            assert row["first_change"] == proof["differences"]
            if not case["accepted"]:
                diff, = row["first_change"]
                assert (diff["sid"], diff["before"], diff["after"], diff["index"]) == (114, 71, 15, 1)
    for uid, job in old["other_exports"].items():
        row = current.pop(uid)
        proof = job["comparison"]
        assert row["stage"] == job["stage"] and row["manifest"] == job["manifest"]
        assert (row["input"], row["output"]) == (proof["input_sha256"], proof["output_sha256"])
        assert row["status"] == proof["status"] and row["sets"] == len(job["members"])
        assert not row["first_change"]
    assert not current


def test_following_26_exports_match_their_own_jobs_and_inputs():
    records = {k: v for k, v in history().items() if v["series"] == 98}
    assert len(records) == 26
    revision = "9e8f162e3f2ff48338015cde91cf2e191a518966"
    mesh = read(EVIDENCE / "card-validation-source-refresh/p08-mesh/evidence.json")
    assert mesh["actual_git_revision"] == revision and len(mesh["cases"]) == 16
    for case in mesh["cases"]:
        _, job = case["native_jobs"]
        assert job["role"] == "export_keyword"
        row = records.pop(job["job_id"])
        assert row["stage"] == "P08" and row["manifest"] == job["retained_manifest_sha256"]
        assert row["input"] == case["edited_bytes_sha256"]
        assert row["sets"] == 2 and row["status"] == "unchanged" and not row["first_change"]
    for role, name, counts in (
        ("P05", "p05-boundary", {6: 2}), ("P10", "p10-control", {0: 2}), ("P12", "p12-joint", {2: 2, 10: 2, 22: 2})
    ):
        folder = EVIDENCE / "include-transform-source-refresh" / (name + "-card-validation")
        data = read(folder / "evidence.json")
        assert data["actual_git_revision"] == revision
        runs = data["native_runs" if role == "P10" else "native_captures"]
        observed = Counter()
        for job in runs:
            export = job["processes"][-1]
            row = records.pop(export["job_id"])
            assert row["stage"] == role and row["manifest"] == export["manifest_sha256"]
            assert row["input"] == job["staged_input_sha256"] == job["saved_sha256"]
            assert row["output"] == job["readback_sha256"]
            assert row["status"] == ("absent" if role == "P10" else "unchanged")
            observed[row["sets"]] += 1
        assert observed == counts
    assert not records


def measured_long_exports():
    raw = (DIRECTORY / "observations.json").read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == "36fc83bfbadec07f1959406efb89ce585daddad0316dbb8ef03b370a6627e4e5"
    proof = json.loads(raw)
    assert proof["head"] == "d694781810934979c9b577628a641c2eea14635c" and proof["source_count"] == 1496
    assert proof["snapshot"] == "828442cd191640049863302379cafbc2a8b9e551460b322849bf9113683279c4"
    assert proof["version"] == "4.13.4" and proof["solver"] is False
    assert proof["executable"] == read(EVIDENCE / "p04-checked-export/observations.json")["binary"]
    assert proof["sources"]["examples/workflows/checked_set_export.py"] == (
        "df97eb8819c100adefcb08e946e24ddaf7cc8ab27c06c94d8c91516e93a85c20"
    )
    assert proof["sources"]["src/ls_prepost_mcp/export_order.py"] == (
        "8e8a850f71da89542bf93f63fdb78d999c4a715d6a6419cf7765ae910246ec58"
    )
    return proof


def test_same_input_bytes_used_in_both_profiles_with_failed_jobs_preserved():
    from tests.test_long_set_selectors import HEADERS, expected

    assert expected(HEADERS[0]).partition(b"\n")[2] == expected(HEADERS[1]).partition(b"\n")[2]
    previous = read(EVIDENCE / "p04-long-selectors/observations.json")["cases"]
    original = {case["header"]: case for case in previous if case["profile"] == (
        "full" if case["header"] == HEADERS[0] else "compact"
    )}
    pairs, ids, requests = set(), set(), set()
    for case in measured_long_exports()["cases"]:
        header, profile = case["header"], case["profile"]
        pairs.add((header, profile))
        assert re.fullmatch("[a-f0-9]{64}", case["guard"]) and re.fullmatch("[a-f0-9]{64}", case["request"])
        requests.add(case["request"])
        assert case["original_job"] == original[header]["jobs"][7]["job_id"]
        source = hashlib.sha256(expected(header)).hexdigest()
        assert case["input"] == source == original[header]["output_sha256"]
        ok = header == HEADERS[1]
        assert case["accepted"] is ok and len(case["jobs"]) == (2 if ok else 1)
        assert ("completed" in case) is ok
        for index, row in enumerate(case["jobs"]):
            assert re.fullmatch("[a-f0-9]{32}", row["job"])
            ids.add(row["job"])
            assert row["input"] == source
            for key in ("manifest", "messages", "input", "output"):
                assert re.fullmatch("[a-f0-9]{64}", row[key])
            source = row["output"]
            if not ok:
                assert row["state"] == "failed" and "set_order" not in row
                assert row["error"] == "Input did not load a nonempty finite-element model"
                assert (row["node_zero"], row["part_zero"], row["size"]) == (24, 6, 253)
                continue
            assert row["state"] == "succeeded" and row["node_zero"] == row["part_zero"] == 0
            assert row["set_order"] == dict(input_sha256=row["input"], output_sha256=source, status="unchanged",
                                            input_sets=7, output_sets=7, card_order_changed=index == 0,
                                            differences=[], difference_count=0)
    assert pairs == {(header, profile) for header in HEADERS for profile in ("full", "compact")}
    assert len(ids) == 6 and len(requests) == 4


def test_exported_short_records_preserve_every_long_member_in_both_directions(tmp_path):
    from ls_prepost_mcp.export_order import compare, read_sets
    from tests.test_long_set_selectors import CATALOG, HEADERS, expected

    long, short = tmp_path / "long.k", tmp_path / "short.k"
    long.write_bytes(expected(HEADERS[1]))
    cards = measured_long_exports()["cards"]
    short.write_bytes(("\n".join(["*KEYWORD", *cards, "*END"]) + "\n").encode("ascii"))
    first, second = [hashlib.sha256(p.read_bytes()).hexdigest() for p in (long, short)]
    wanted = {(family, sid): ids for sid, (family, _, ids) in enumerate(CATALOG, 3010)}
    wanted["segment", 3016] = [(305, 308, 307, 306), (105, 108, 107, 106)]
    assert read_sets(short, second) == wanted == read_sets(long, first)
    assert compare(short, long, second, first)["status"] == compare(long, short, first, second)["status"] == "unchanged"
