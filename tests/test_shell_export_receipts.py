"""Compare Bolt A part 20 with both real LS-PrePost keyword export cycles."""
import hashlib
import json
import re
import sys
from pathlib import Path

from tests.test_shell_segment_receipts import capture, digest, verify_mesh

OBS = Path(__file__).resolve().parents[1] / "docs/decisions/evidence/p04-shell-export/observations.json"


def evidence():
    raw = OBS.read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == "3e45b11214c8ea62d230d49edbb3a507e2388b41a34452a79cd9e76f4439c7a2"
    return json.loads(raw)


def test_native_export_preserves_member_order_but_reorders_set_cards():
    prior, proof = capture(), evidence()
    assert proof["pin"] == prior["pin"] and proof["source_url"] == prior["source_url"]
    assert proof["version"] == "4.13" and not proof["solver_executed"] and not proof["internal_slots_checked"]
    assert proof["original"] == prior["inputs"]["bolted_connection_a.k"]
    assert proof["launcher"] == "b817817c31f2a887113720f72fb7ed6a87ff2f9fc70d8b9d1538246f03fab175"
    full, compact = proof["cases"]
    assert full["geometry"] == compact["geometry"]
    assert full["creation"]["output_sha256"] == compact["creation"]["output_sha256"]
    seen = {job["job_id"] for case in prior["cases"] for job in case["jobs"]}
    for profile, row in zip(("full", "compact"), proof["cases"], strict=True):
        host = row["creation"]
        assert profile == row["profile"] == host["profile"]
        assert row["source"] == host["source_sha256"] == "e4fc8b9bbacd6274836dae9709338ee63d55986603aa3f1b191872d01d5d54f0"
        assert row["card_order"] == [801, 802, 803] and host["orders"] == prior["orders"]
        assert re.fullmatch("[a-f0-9]{32}", host["job"]) and host["job"] not in seen
        seen.add(host["job"])
        previous = host["output_sha256"]
        assert len(row["native"]) == 2
        for cycle in row["native"]:
            assert (cycle["nodes"], cycle["elements"], cycle["part_ids"]) == (617, 556, [20])
            assert cycle["input"] == previous and cycle["geometry"] == row["geometry"]
            assert cycle["card_order"] == [802, 803, 801] and cycle["orders"] == prior["orders"]
            assert re.fullmatch("[a-f0-9]{32}", cycle["job"]) and cycle["job"] not in seen
            assert all(re.fullmatch("[a-f0-9]{64}", cycle[k]) for k in ("output", "request", "reply", "manifest"))
            seen.add(cycle["job"])
            previous = cycle["output"]
    assert len(seen) == 18


def cards(path):
    result = []
    for line in path.read_text(encoding="ascii").splitlines():
        if not line.strip() or line.startswith("$"):
            continue
        if line.startswith("*"):
            result.append((line.strip(), []))
        else:
            result[-1][1].append(line)
    return result


def part20(path):
    """Rebuild the exact standalone mesh input, requiring the original public file."""
    verify_mesh(path)
    groups = cards(path)
    elements, = [rows for key, rows in groups if key == "*ELEMENT_SHELL"]
    ids = {int(row[i:i+8]) for row in elements if int(row[8:16]) == 20 for i in (16, 24, 32, 40)}
    deck = ["*KEYWORD"]
    for key, rows in groups:
        if key in ("*PART", "*SECTION_SHELL", "*MAT_PLASTIC_KINEMATIC"):
            if int(rows[1 if key == "*PART" else 0][:10]) != 20:
                continue
        elif key == "*NODE":
            rows = [row for row in rows if int(row[:8]) in ids]
        elif key == "*ELEMENT_SHELL":
            rows = [row for row in rows if int(row[8:16]) == 20]
        else:
            continue
        deck.extend([key, *rows])
    rebuilt = ("\n".join([*deck, "*END"]) + "\n").encode("ascii")
    assert hashlib.sha256(rebuilt).hexdigest() == evidence()["cases"][0]["source"]
    return rebuilt


def verify_native_file(path):
    """Recompute geometry and set order from a native output in the measured fixed-width layouts."""
    prior = capture()
    groups = cards(path)
    nodes, = [rows for key, rows in groups if key == "*NODE"]
    shells, = [rows for key, rows in groups if key == "*ELEMENT_SHELL"]
    assert len(nodes) == 617 and len(shells) == 556
    xyz = {int(r[:8]): [float(r[i:i+16].strip() or 0) for i in (8, 24, 40)] for r in nodes}
    parts = {int(r[:8]): [int(r[i:i+8]) for i in (8, 16, 24, 32, 40)] for r in shells}
    geometry = {"nodes": digest(sorted(xyz.items())), "elements": digest(sorted(parts.items()))}
    assert geometry == evidence()["cases"][0]["geometry"]
    sets = {}
    for key, rows in groups:
        if not key.startswith("*SET_"):
            continue
        sid = int(rows[0][:10])
        assert sid not in sets
        if key == "*SET_SHELL_LIST":
            assert sid == 801
            members = [int(r[i:i+10]) for r in rows[1:] for i in range(0, len(r), 10)
                       if r[i:i+10].strip() and int(r[i:i+10])]
        else:
            assert key == "*SET_SEGMENT" and sid in (802, 803)
            members = [[int(r[i:i+10]) for i in (0, 10, 20, 30)] for r in rows[1:]]
        assert len(members) == 556
        sets[sid] = digest(members)
    assert list(sets) == [802, 803, 801] and {str(k): v for k, v in sets.items()} == prior["orders"]


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) < 3:
        raise SystemExit("Run with assertions enabled, bolted_connection_a.k and one or more native exports")
    part20(Path(sys.argv[1]))
    for name in sys.argv[2:]:
        verify_native_file(Path(name))
    print("Verified the public shell mesh and member order in", len(sys.argv) - 2, "native exports")
