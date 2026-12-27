"""Check the precommitted scope and anonymous first results without loading any external sources."""

import hashlib
import json
from pathlib import Path

BASE = Path(__file__).resolve().parents[1] / "docs/decisions/evidence/a10-frozen-20"


def read(name, digest):
    data = (BASE / name).read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(data).hexdigest() == digest
    return json.loads(data)


def test_blind_twenty_first_measurement():
    summary = read("summary.json", "063bb61d5634f6a882630fc1fb4db92fa6f66ca6fce121d8a32a1848fd5d223c")
    audit = read("audit.json", "059af3d08bd84fa48cb4a471e878f8efe54a00181bcb927bda0ce1c3cf73a69e")
    protocol = (BASE / "protocol.md").read_text("utf-8")
    assert all(value in protocol for value in (summary["cases_sha256"], summary["index_sha256"], audit["software"]))
    assert audit["preflight"]["searches"] == 0 and audit["preflight"]["qualified_api_identifiers"] == 2
    assert audit["rankings_sha256"]["full"] == audit["rankings_sha256"]["compact"]
    assert summary["profiles"] == ["full", "compact"] and summary["profiles_agree"]
    assert summary["limit"] == 3 and summary["calls_per_profile"] == 40
    sizes = dict(command=3, api=4, keyword=4, user_guide=3, recipe=3, known_issue=3)
    for mode, hits, empty, english in [("public", 8, 8, 0), ("with_external", 10, 4, 2)]:
        totals = summary["modes"][mode]
        assert {key: val["queries"] for key, val in totals["categories"].items()} == sizes
        for key in ("queries", "hits_at_3", "hits_at_1", "first_at_2", "first_at_3", "no_results",
                    "references", "private_references"):
            assert totals[key] == sum(row[key] for row in totals["categories"].values())
        assert totals["queries"] == 20 and totals["no_results"] == empty and totals["unsearched"] == 0
        assert totals["hits_at_3"] == totals["hits_at_1"] + totals["first_at_2"] + totals["first_at_3"] == hits
        assert audit["language"][mode] == dict(zh=dict(queries=10, hits=8), en=dict(queries=10, hits=english))
        assert hits == 8 + english
    assert summary["modes"]["public"]["private_references"] == 0
    assert summary["modes"]["with_external"]["private_references"] == 23
