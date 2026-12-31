"""A public P01 host observation cross-checked against the existing P11 count evidence."""

import json
import re
from pathlib import Path

PROOFS = Path(__file__).resolve().parents[1] / "docs/decisions/evidence"


def test_contact_inventory_observations():
    raw = (PROOFS / "p01-contact/observations.json").read_text(encoding="utf8")
    assert not re.search(r"(?<!\w)[a-zA-Z]:[\\/]|/Users/|/home/|\\\\", raw)
    proof = json.loads(raw)
    assert proof["task"] == "P01" and proof["level"] == "L1" and proof["links_only"] is True
    assert proof["native_run"] is proof["keyword_manager_verified"] is proof["geometry_verified"] is False
    assert proof["source"]["working_tree_dirty"] is True
    assert proof["corpus"] == "include_contact" and proof["sets_total"] == 8
    assert [(f["file"], f["level"]) for f in proof["inputs"]] == [
        ("mainboltaexpl.k", 0),
        ("includes.k", 1),
        ("bolted_connection_a.k", 2),
        ("control_explicit.k", 2),
    ]
    assert proof["part_sets"] == {"10001": [10, 20], "10013": [100], "10100": [100]}
    parts = proof["parts"]
    assert [(p["pid"], p["mid"], p["secid"], p["element_type"], p["elements"]) for p in parts] == [
        (10, 10, 10, "solid", 784),
        (20, 20, 20, "shell", 556),
        (100, 100, 100, "beam", 1),
    ]
    for p in parts:
        assert p["element_range"][1] - p["element_range"][0] + 1 == p["elements"]
        assert p["part_set_ids"] == sorted(
            int(sid) for sid, members in proof["part_sets"].items() if p["pid"] in members
        )
        assert p["section"] == "*SECTION_" + p["element_type"].upper()
        assert p["source"] == ("KeywordDeck.get" if p["part"] == "*PART_CONTACT" else "model_info")
    bolt = parts[-1]
    assert (bolt["part"], bolt["material"], bolt["part_line"]) == ("*PART_CONTACT", "*MAT_SPOTWELD", 181)
    assert bolt["first_eid"] == bolt["last_eid"] == 1000000

    compact, full, refused = proof["runs"]
    assert (compact["profile"], compact["filters"], compact["selected_ids"]) == ("compact", {}, [10, 20, 100])
    assert (full["profile"], full["filters"], full["selected_ids"]) == (
        "full",
        dict(pid=100, mid=100, secid=100),
        [100],
    )
    for r in (compact, full):
        assert r["status"] == "succeeded" and r["exit"] == 0
        assert re.fullmatch(r"[0-9a-f]{64}", r["inventory_sha256"])
        assert r["element_counts"] == {
            k: sum(p["elements"] for p in parts if p["pid"] in r["selected_ids"] and p["element_type"] == k)
            for k in ("shell", "solid", "beam")
        }
    assert compact["model_info"]["data_sha256"] == full["model_info"]["data_sha256"]
    assert refused["status"] == "rejected" and refused["exit"] == 1
    assert refused["filters"] == dict(pid=100, mid=10) and refused["report_created"] is False

    prior = proof["prior_counts_and_pids_only"]
    assert prior["evidence"] == "p11-cp936/native.json"
    recorded = json.loads((PROOFS / prior["evidence"]).read_bytes())
    source = recorded["cases"]["bolt"]
    assert source["archive_sha256"] == proof["archive_sha256"]
    assert source["reference"]["tree_sha256"] == proof["tree_sha256"]
    assert source["reference"]["part_ids"] == prior["part_ids"] == compact["selected_ids"]
    assert (
        source["reference"]["counts"]["elements"]
        == prior["element_total"]
        == sum(compact["element_counts"].values())
    )
    checks = [r for r in recorded["runs"] if r["case"] == "bolt"]
    assert sorted(r["version"] for r in checks) == prior["versions"] == ["4.10", "4.11", "4.12", "4.13"]
    assert all(
        r["status"] == "succeeded"
        and r["check_status"] == "passed"
        and r["response_ok"]
        and "counts_and_parts" in r["checks"]
        and r["named_tree_sha256"] == proof["tree_sha256"]
        for r in checks
    )


def test_contact_geometry_keeps_beam_endpoints_and_original_set_links_separate():
    folder = PROOFS / "p01-contact"
    links = json.loads((folder / "observations.json").read_bytes())
    raw = (folder / "geometry.json").read_text(encoding="utf8")
    assert not re.search(r"(?<!\w)[a-zA-Z]:[\\/]|/Users/|/home/|\\\\", raw)
    data = json.loads(raw)
    assert data["inputs"] == links["inputs"] and data["corpus"] == links["corpus"]
    assert data["native_run"] is data["keyword_manager_verified"] is data["links_only"] is False
    assert data["level"] == "L1" and data["runs"].keys() == {"compact", "full"}
    compact, full = (data["runs"][k] for k in ("compact", "full"))
    assert compact["receipt"]["job_id"] != full["receipt"]["job_id"]
    assert compact["model_info"]["data_sha256"] == full["model_info"]["data_sha256"]
    assert all(run["query_entities"]["seconds"] > 0 for run in (compact, full))
    selection = data["selection"]
    assert "N1/N2" in selection["beam_scope"] and selection["all_parts_selected"]
    assert selection["element_counts"] == {"shell": 556, "solid": 784, "beam": 1}
    assert [p["node_count"] for p in selection["parts"]] == [1326, 617, 2]
    assert selection["parts"][-1]["bounds"] == [[0, -2.2, 0], [2.058975e-7, 0, 0]]
    for src, part, prior in zip(selection["source_links"]["parts"], selection["parts"], links["parts"], strict=True):
        for key, field in (("entity_id", "pid"), ("section_id", "secid"), ("material_id", "mid")):
            assert src[key] == part[key] == prior[field]
        assert src["element_counts"] == part["element_counts"]
        assert part["element_counts"][prior["element_type"]] == prior["elements"]
