"""P06. Contact surface checks and transaction results over both stdio tool profiles."""

import hashlib
import json
import re
import subprocess
from collections import Counter
from pathlib import Path

from examples.workflows.fixture_roundtrip import fixture

ROOT = Path(__file__).resolve().parents[1]
FILE = ROOT / "docs/decisions/evidence/p06-contact-creation/surface-guards.json"
DATA = json.loads(FILE.read_bytes())
HEX64 = re.compile("[a-f0-9]{64}")


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def test_contact_surface_guards_have_distinct_raw_stdio_receipts_from_a_frozen_tree():
    assert sha(FILE.read_bytes().replace(b"\r\n", b"\n")) == "6525395dd9aa80436234dc1863df8dbb02a1e948315c1816914ec52ddeb3da3b"
    assert DATA["schema"] == 1 and DATA["task"] == "P06" and DATA["transport"] == "stdio"
    assert DATA["native"] is DATA["solver"] is False
    assert not re.search(r"[a-zA-Z]:[\\/]|\\\\|/Users/|/home/|/tmp/", json.dumps(DATA))
    source = DATA["source"]
    assert source["head"] == "b01da85d37537780e38dd9ed6b0ebbef50b1a003"
    assert source["tree"] == "b6c8b9bf9fcf1ba85445f0dd9cf2046b42ec1f77"
    assert source["snapshot"] == "e8a4f69b9a48e6a93efd3c418a75587a222155c2be985eaf2e379cc3020b6938"
    assert source["count"] == 1254 and HEX64.fullmatch(source["driver"])
    assert len(source["files"]) == 13 and HEX64.fullmatch(DATA["context"])
    # Preserve the actual source of the capture, including host tool routing.
    listing = "".join(f"{source['head']}:{name}\n" for name in source["files"])
    blobs = subprocess.check_output(["git", "cat-file", "--batch"], cwd=ROOT, input=listing.encode(), timeout=30)
    for token in source["files"].values():
        head, blobs = blobs.split(b"\n", 1)
        _, kind, size = head.split()
        n = int(size)
        assert kind == b"blob" and blobs[n:n + 1] == b"\n"
        assert sha(blobs[:n].replace(b"\r\n", b"\n")) == token
        blobs = blobs[n + 1:]
    assert not blobs
    assert set(DATA["profiles"]) == {"full", "compact"}
    ids, requests, replies = set(), set(), set()
    for profile in DATA["profiles"].values():
        assert HEX64.fullmatch(profile["summary"]) and profile["runs"].keys() == DATA["cases"].keys()
        for label, row in profile["runs"].items():
            assert all(HEX64.fullmatch(row[k]) for k in ("request", "reply"))
            requests.add(row["request"])
            replies.add(row["reply"])
            if DATA["cases"][label]["operation"] == "check_model":
                assert set(row) == {"request", "reply"}
                continue
            assert HEX64.fullmatch(row["manifest"]) and re.fullmatch("[a-f0-9]{32}", row["job"])
            ids.add(row["job"])
    assert len(ids) == 20 and len(requests) == 54
    # Clean checks have no job ID or source path and may return identical
    # JSON. Their source-bound requests and manifests remain independent.
    buckets = {}
    for profile in DATA["profiles"].values():
        for label, row in profile["runs"].items():
            buckets.setdefault(row["reply"], []).append(label)
    assert len(replies) == len(buckets) == 47
    assert sorted(sorted(labels) for labels in buckets.values() if len(labels) > 1) == [
        ["branch_incomplete"] * 2,
        ["good"] * 2 + ["ignored_all"] * 2 + ["implicit_zero_single"] * 2,
        ["readback"] * 2,
    ]


def test_legal_missing_invalid_and_dangling_are_distinct_after_check_model():
    rows = DATA["cases"]
    assert len(rows) == 27 and DATA["fixture"] == sha(fixture())
    assert Counter(v["operation"] for v in rows.values()) == {
        "check_model": 17, "create_entities": 8, "edit_keywords": 2,
    }
    errors = {"negative_id": ["surfa", "surfb"], "zero_a": ["surfa"], "zero_b": ["surfb"],
              "negative_type": ["surfatyp"], "unknown_type": ["surfbtyp"], "node_set_on_b": ["surfbtyp"],
              "missing_card": ["surfa"]}
    dangling = {"param_dangling", "cid_comma", "title_comma", "title_mpp"}
    partial = {"real_continuation", "branch_incomplete"}
    for label, row in rows.items():
        if row["operation"] != "check_model":
            continue
        assert row["status"] == "succeeded" and not row["parameters"]
        if label != "readback":
            expected = fixture().replace(b"*END", (row["card"] + "\n*END").encode("ascii"))
            assert sha(expected) == row["source"]
        if label in partial:
            assert row["check_status"] == "missing" and not row["complete"]
        elif label in errors or label in dangling:
            assert row["check_status"] == "failed" and not row["ok"]
            assert row["count"] == len(row["sample"])
            if label in errors:
                assert row["error"] == "invalid_contact_surface"
                assert [i["field"] for i in row["sample"]] == errors[label]
            else:
                assert row["error"] == "dangling_references"
                assert [(i["field"], i["kind"], i["id"]) for i in row["sample"]] == [("surfb", "part", 888)]
        else:
            assert label in {"good", "ignored_all", "implicit_zero_single", "readback"}
            assert row["ok"] and row["complete"] and row["check_status"] == "passed"


def test_creation_and_generic_insert_refuse_before_publication_and_preserve_valid_output():
    rows = DATA["cases"]
    for label in ("bool_fs", "bool_box", "bool_erosop", "unknown_null", "duplicate_case",
                  "array", "not_object", "raw_zero_b", "raw_negative_type"):
        row = rows[label]
        assert row["source"] == DATA["fixture"] and row["status"] == "failed" and row["written"] is False
        if label.startswith("raw_"):
            assert row["parameters"]["allow_new_dangling"] is True
            assert "invalid contact surfaces" in row["message"]
            assert row["parameters"]["edits"] == [{"op": "insert", "text": rows[label[4:]]["card"] + "\n"}]
        else:
            item, = row["parameters"]["entities"]
            assert item["op"] == "add_contact" and item["a"] == {"parts": [2]} and item["b"] == {"parts": [1]}
            if label.startswith("bool_"):
                assert "boolean" in row["message"] and any(type(v) is bool for v in item["params"].values())
            elif label in ("array", "not_object"):
                assert "object" in row["message"]
            else:
                assert ("typo" if label == "unknown_null" else "Duplicate") in row["message"]
    good = rows["create_ok"]
    assert good["status"] == "succeeded" and good["source"] == DATA["fixture"]
    assert good["parameters"]["entities"][0]["title"] == "Plate, top, blank"
    assert good["result_sha256"] == rows["readback"]["source"] != DATA["fixture"]
