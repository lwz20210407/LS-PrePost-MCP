"""Compare G03 membership across both MCP profiles and both reference-mesh sources."""

import hashlib
import json
import re
import struct
from collections import Counter
from itertools import product
from pathlib import Path

from tests.mixed_pick_evidence import before_mixed_picks

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "docs/decisions/evidence"
COUNTS = dict(beam=2, part_set=2, part=2, ids=2, part_id=2, orientation=1, shell=6,
              shell_element=2, solid=8, solid_element=1, segment=4, sphere=27, plane=17,
              box=1, outer=984, both=1, feature=556, node_set=17)
SUPPLEMENT = {"shell", "shell_element", "solid", "solid_element", "segment"}


def digest(b):
    return hashlib.sha256(b).hexdigest()


def members(ids):
    return digest(struct.pack(f"<{len(ids)}q", *ids))


def reference():
    raw = (BASE / "g03-paired-sets/typed-75.json").read_bytes().replace(b"\r\n", b"\n")
    assert digest(raw) == "a477654cb1f1644e49d15816f227c20d6d14cf090fa9b8a2c8514349a6fe03d4"
    return json.loads(raw)


def test_sources_and_typed_sets_are_bound_to_the_original_public_mesh():
    data = reference()
    assert data["head"] == "a6dde2a55e0040b92b77af25596cbc47468134ff"
    assert data["tree"] == "be2ab9229f102e3fc7f9c220a7ad6f9c835c8a5b"
    assert data["snapshot"] == "29726996091591bd0f262cab244e1126d9ae3facea7c022f40c761a635c75734"
    assert data["count"] == 1381 and len(data["code"]) == 12
    source = json.loads((BASE / "i01-result-family/evidence.json").read_bytes())
    matches = [c for r in source["title_runs"] for c in r["cases"] if c["source_id"] == data["source_id"]]
    assert len(matches) == 2 and data["source_id"].endswith(".Bolt_B_Explicit")
    assert data["supplemented"] != data["source_files"]["mainboltbexpl.k"]
    for item in matches:
        assert sorted(item["keyword_input_sha256"]) == sorted(data["source_files"].values())
        family = item["result_family_sha256"]
        assert len(family) == 103
        assert digest(json.dumps(family, sort_keys=True, separators=(",", ":")).encode()) == data["family"]
    cases = data["cases"]
    assert {name for name, c in cases.items() if c["source"] == "supplement"} == SUPPLEMENT
    assert "4700000" in data["supplement"]
    assert cases["part_id"]["members"] == [100, 310]
    for name in ("beam", "part", "part_set", "ids"):
        assert cases[name]["members"] == [1100002, 1200000]
        assert cases[name]["geometry"] == cases["beam"]["geometry"]
    assert cases["orientation"]["members"] == [1200057]
    assert cases["box"]["members"] == cases["both"]["members"] == [100284]
    assert cases["plane"]["members"] == cases["node_set"]["members"]
    assert cases["feature"]["selector"]["predicate"]["seed_shell_ids"] == [200000]
    assert cases["shell_element"]["members"] == [200000, 200002]
    assert cases["solid_element"]["members"] == [100000]
    assert cases["segment"]["members"] == sorted([200004, 200002, 200003, 200006])


def test_identical_selections_preserve_missing_attribute_diagnostics_and_paired_mesh_checks():
    cases = reference()["cases"]
    assert {name: c["count"] for name, c in cases.items()} == COUNTS
    jobs, hashes, states, kinds = set(), set(), Counter(), set()
    for name, case in cases.items():
        if "members" in case:
            assert case["members"] == sorted(set(case["members"]))
            assert len(case["members"]) == COUNTS[name] and members(case["members"]) == case["ids"]
        assert all(re.fullmatch("[a-f0-9]{64}", case[k]) for k in ("geometry", "ids"))
        rows = case["runs"]
        assert len(rows) == 4
        assert {(r["profile"], r["source"]) for r in rows} == set(product(("full", "compact"), ("keyword", "d3plot")))
        pred = case["selector"]["predicate"]
        requires_sets = pred["kind"] == "sets" or name == "orientation"
        for row in rows:
            jobs.add(row["job"])
            hashes.add(row["sha"])
            states[row["status"]] += 1
            binary = row["source"] == "d3plot"
            missing = binary or name in ("feature", "shell_element", "solid_element")
            assert row["status"] == ("partial" if missing else "succeeded")
            assert row["checks"]["input_bytes_unchanged"] == "passed"
            assert row["checks"]["requested_properties"] == ("missing" if missing else "passed")
            if binary and requires_sets:
                assert row["checks"]["paired_reference_mesh"] == "passed"
                resolved, = row["sets"]
                kinds.add(resolved["set_type"])
                operand = pred["operands"][1] if name == "orientation" else pred
                assert all(resolved[k] == operand[k] for k in ("set_type", "ids"))
                if name == "part_set":
                    assert resolved["count"] == 1 and resolved["ids_sha256"] == members([100])
                else:
                    target = cases["beam"] if name == "orientation" else case
                    assert resolved["count"] == target["count"] and resolved["ids_sha256"] == target["ids"]
            else:
                assert row["sets"] is None
    assert len(jobs) == len(hashes) == 72
    assert states == {"partial": 42, "succeeded": 30}
    assert kinds == {"node", "part", "beam", "shell", "solid", "segment"}


def test_endpoint_fix_preserves_all_reference_mesh_selections():
    raw = (BASE / "g03-paired-sets/typed-79.json").read_bytes().replace(b"\r\n", b"\n")
    assert digest(raw) == "4214b4d426bc99cc5b1cb157f6f2758536693af7d2cfc2cae084674edb3969ac"
    before, after = reference(), json.loads(raw)
    assert after["head"] == "ecfc14c6f4c1d07c3f37e2a2da76cbe507d22858"
    assert after["tree"] == "92be993ce0bc340f26b38b9f4c44f9d261f8fe74"
    assert after["snapshot"] == "7b8ed58792a1c93395e10d96bca548143c7dab713da67a0e654182cceb66b039"
    assert after["count"] == 1401
    added = "src/ls_prepost_mcp/domain/model/endpoint_ownership.py"
    assert after["code"].keys() == before["code"].keys() | {added}
    assert {k for k, v in before["code"].items() if after["code"][k] != v} == {
        "src/ls_prepost_mcp/domain/model/selectors.py", "src/ls_prepost_mcp/entity_query.py",
    }
    current = (BASE / "g03-paired-sets/typed-88.json").read_bytes().replace(b"\r\n", b"\n")
    assert digest(current) == "9ce4f8d22394aef5f55764e8b32efca4ce7e99dd2cd6598abe7fc2a21b4c0115"
    replay = json.loads(current)
    assert replay["head"] == "8d347529ab5bb0f3a8c945791396e19cd263d5f5"
    assert replay["tree"] == "95ef8a989160443b20a71636855f0183eb29a328"
    assert replay["snapshot"] == "08ddb644e0b6aed8bb87dd572a314b05c06cb6b8d3d66959ebff0dbdf84b7164"
    assert replay["count"] == 1450
    assert replay["code"].keys() == after["code"].keys()
    assert {k for k, v in after["code"].items() if replay["code"][k] != v} == {
        "src/ls_prepost_mcp/domain/model/shell_propagation.py",
    }
    for name, checksum in replay["code"].items():
        assert digest(before_mixed_picks(ROOT / name)) == checksum, name
    for name in ("source_id", "family", "source_files", "supplement", "supplemented"):
        assert replay[name] == after[name] == before[name]
    for key, length in (("job", 32), ("sha", 64)):
        ids = []
        for capture in before, after, replay:
            for case in capture["cases"].values():
                for row in case["runs"]:
                    token = row.pop(key)
                    assert re.fullmatch(f"[a-f0-9]{{{length}}}", token)
                    ids.append(token)
        assert len(ids) == len(set(ids)) == 216
    assert replay["cases"] == after["cases"] == before["cases"]
