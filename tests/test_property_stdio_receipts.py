"""Read the 68 independent host responses without a local corpus or native executable."""
import hashlib
import json
import re
from pathlib import Path

EVIDENCE = Path(__file__).resolve().parents[1] / "docs/decisions/evidence/p03-stdio-units/observations.json"


def test_property_unit_requests_and_outputs_match_across_both_mcp_profiles():
    raw = EVIDENCE.read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == "23710165f83f9944722f4e731673a8168e700e58e22d384f21d68c704db5466a"
    data = json.loads(raw)
    assert data["actual_git_head"] == "b946e7b515ffe656b47f4b25f36d8f148b241640"
    assert data["source_snapshot_sha256"] == "56e84cec7e53f2d1d6753b0d173b2165d2ae8b1bf536475063dc1daefbe1212b"
    assert data["working_tree_dirty"] is False and data["git_diff_sha256"] == hashlib.sha256(b"").hexdigest()
    rows = data["cases"]
    assert len(rows) == len({r["job"] for r in rows}) == len({r["record"] for r in rows}) == 68
    assert len({r["source"] for r in rows}) == 1
    assert all(re.fullmatch("[a-f0-9]{32}", r["job"]) for r in rows)
    accepted = dict(add_material="*MAT_ELASTIC", add_eos="*EOS_GRUNEISEN", add_section="*SECTION_SOLID",
                    add_hourglass="*HOURGLASS")
    for first, second in zip(rows[:34], rows[34:], strict=True):
        assert (first["profile"], second["profile"]) == ("full", "compact")
        assert first.keys() == second.keys()
        assert {k for k in first if first[k] != second[k]} == {"job", "profile", "record"}
    for profile in ("full", "compact"):
        group = [r for r in rows if r["profile"] == profile]
        positive = {r["op"]: r for r in group if r["declared"]}
        negative = {r["case"]: r for r in group if not r["declared"]}
        assert len(negative) == 30 and set(positive) == set(accepted)
        assert sum("card" in r["request"] for r in group) == 16
        assert sum("text" in r["request"] for r in group) == 10
        for key, row in positive.items():
            assert row["request"] == dict(negative[key]["request"], units="mm-t-s")
            assert row["keyword"] == accepted[key] and row["units"] == "mm-t-s"
            assert row["status"] == "succeeded" and row["export"] != row["source"]
        for row in negative.values():
            assert row["status"] == "failed" and "units" not in row["request"] and "export" not in row
            assert row["rejection"]["failed_edit"] == 0 and "(units)" in row["rejection"]["message"]
