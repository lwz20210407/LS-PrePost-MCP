"""Check the two host snapshots of the F-250, wall control and fault injection."""
import hashlib
import json
import re
from pathlib import Path

REPORT = Path(__file__).parents[1] / "docs/decisions/evidence/p12-f250/observations.json"


def test_independent_f250_geometry_and_both_host_replays():
    raw = REPORT.read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == "5afd06835a14fd32745c713c9c42b0747ca3075e2765496683cd0ffa2aa73fab"
    data = json.loads(raw)
    assert data["archive"] == "5cab905ed3f82d6236a881c37a9b5b6ce5b195c587b468a7efe705c2069ccf70"
    base = data["baseline"]
    assert base["classes"] == {
        "SPHERICAL-part-part": 7, "REVOLUTE-part-part": 34, "CYLINDRICAL-cnrb-cnrb": 2, "SPHERICAL-cnrb-cnrb": 2,
    }
    assert sum(base["classes"].values()) == base["count"] == base["unique_pairs"] == 45
    assert base["anchors"] == 2 * base["pair_count"] == 162
    assert base["positive_axes"] == 36 and base["max_gap"] == 0
    files = {}
    for stage, revision in (("before", "648be4db083f78f8b7304190093100e4593787ae"),
                            ("after", "426616d8770b2c9db0ccd2f9e13104891230b436")):
        capture = data["observations"][stage]
        assert capture["head"] == revision
        by_key = {(q["case"], q["profile"]): q for q in capture["requests"]}
        assert len(by_key) == len(capture["requests"]) == 6
        for case in ("vehicle", "wall", "injected"):
            full, compact = (by_key[case, tag] for tag in ("full", "compact"))
            assert full["receipt_sha256"] == compact["receipt_sha256"]
            assert re.fullmatch("[a-f0-9]{64}", full["receipt_sha256"])
            for row in (full, compact):
                assert row["input_sha256"] == files.setdefault(case, row["input_sha256"])
                assert row["seconds"] > 0
                if case != "injected":
                    assert not row["errors"] and not row["warnings"]
                    assert row["summary_count"] == (45 if case == "vehicle" else 0)
                    if case == "vehicle":
                        assert row["compared"] == 45
                    continue
                assert row["errors"] == ["joint_nodes_not_coincident", "joint_side_split"]
                assert row["warnings"] == ["joint_same_body", "joint_overconstrained"]
                assert row["gap"] == 200 and row["summary_count"] == 44 and row["unchanged"] == 42
                assert row["unrelated_merge"] is row["empty_location"] is (stage == "before")
                assert row["ids_reported"] == (3 if stage == "after" else 0)
    assert files["vehicle"] == "288d251343d6fa367f42b26e46e028e3093f8a540f2c59c337b347a0ac758752"
    assert files["injected"] == "7ab23e79b1eae85c347fe9917fab62c5e60958605a52dd48cdeccac230ffa1fe"
    assert len(set(files.values())) == 3
