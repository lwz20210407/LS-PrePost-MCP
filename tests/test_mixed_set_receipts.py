"""Reconstruct a 24-node mixed mesh and check typed set cards in its two raw native exports."""
import hashlib
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
RECEIPTS = ROOT / "docs/decisions/evidence/p04-mixed-exports/observations.json"
NODES = [113, 17, 59, 211, 45, 612, 62, 413, 352, 74, 91, 509, 692, 198, 401, 345,
         13, 471, 104, 105, 904, 908, 621, 607]
SOLIDS = {801: [71] + NODES[:8], 303: [21] + NODES[8:16], 719: [39] + NODES[16:]}
SHELLS = {147: [95, 45, 612, 62, 413], 933: [15, 692, 198, 401, 401], 623: [85, 904, 908, 621, 607]}
PARTS = [71, 21, 39, 95, 15, 85]
KEYS = {"node": "*SET_NODE_LIST", "shell": "*SET_SHELL_LIST", "solid": "*SET_SOLID",
        "part": "*SET_PART_LIST", "segment": "*SET_SEGMENT"}
DIRECT = {111: NODES[7:21], 112: list(SHELLS), 113: list(SOLIDS), 114: PARTS,
          115: [[45, 612, 62, 413], [692, 198, 401, 401], [904, 908, 621, 607]]}
SELECTED = {211: sorted(NODES[7:21]), 212: [147, 623, 933], 213: [303, 719, 801],
            214: [15, 21, 39, 71, 85, 95],
            215: [[45, 413, 62, 612], [904, 607, 621, 908], [692, 401, 198, 198]]}
EXPECTED = {**DIRECT, **SELECTED}
EXPORTED = {**EXPECTED, 114: [15, 21, 39, 71, 85, 95]}


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def fields(items, width=10):
    return "".join(str(v).rjust(width) for v in items)


def nodes():
    xyz = {}
    for i, uid in enumerate(NODES):
        cube, corner = divmod(i, 8)
        xyz[uid] = (4 * cube + float(corner % 4 in (1, 2)), float(corner % 4 >= 2), float(corner // 4))
    return xyz


def fixture():
    rows = ["*KEYWORD", "*MAT_ELASTIC", fields([1, 1.0, 100.0, 0.3]), "*SECTION_SOLID", fields([11, 1]),
            "*SECTION_SHELL", fields([13, 2]), fields([0.1] * 4)]
    for i, pid in enumerate(PARTS):
        rows.extend(["*PART", f"Part {pid}", fields([pid, 11 if i < 3 else 13, 1])])
    rows.append("*NODE")
    rows.extend(fields([uid], 8) + fields(xyz, 16) for uid, xyz in nodes().items())
    for keyword, cells in (("*ELEMENT_SOLID", SOLIDS), ("*ELEMENT_SHELL", SHELLS)):
        rows.append(keyword)
        for eid, members in cells.items():
            rows.append(fields([eid] + members, 8))
    return ("\n".join(rows + ["*END"]) + "\n").encode("ascii")


def entities():
    result = []
    for sid, kind in zip(DIRECT, KEYS, strict=True):
        result.append(dict(op="create_set", kind=kind, sid=sid, ids=DIRECT[sid]))
    for sid, kind in zip(SELECTED, KEYS, strict=True):
        if kind == "segment":
            query = dict(entity_type="shell", predicate=dict(kind="parts", ids=PARTS[3:]))
            result.append(dict(op="create_set", kind=kind, sid=sid, selector=query, direction=[0, 0, -1], angle=1))
        else:
            query = dict(entity_type=kind, predicate=dict(kind="ids", ids=DIRECT[sid-100]))
            result.append(dict(op="create_set", kind=kind, sid=sid, selector=query))
    return result


def cards(raw):
    groups = []
    for line in raw.decode("ascii").splitlines():
        if line.startswith("$") or not line.strip():
            continue
        if line.startswith("*"):
            groups.append((line.strip(), []))
        else:
            groups[-1][1].append(line)
    return groups


def geometry(groups):
    parts = [int(rows[1][:10]) for tag, rows in groups if tag == "*PART"]
    assert sorted(parts) == sorted(PARTS)
    coords, = [rows for tag, rows in groups if tag == "*NODE"]
    assert len(coords) == len(NODES)
    assert {int(r[:8]): tuple(float(r[j:j+16].strip() or 0) for j in (8, 24, 40)) for r in coords} == nodes()
    for tag, cells, width in [("*ELEMENT_SOLID", SOLIDS, 80), ("*ELEMENT_SHELL", SHELLS, 48)]:
        rows, = [rows for key, rows in groups if key == tag]
        assert len(rows) == len(cells)
        assert {int(r[:8]): [int(r[j:j+8]) for j in range(8, width, 8)] for r in rows} == cells


def check_member_order(raw, required=EXPECTED):
    groups = cards(raw)
    geometry(groups)
    values = {}
    for tag, rows in groups:
        if not tag.startswith("*SET_"):
            continue
        sid = int(rows[0][:10])
        assert sid in EXPECTED and sid not in values and tag == list(KEYS.values())[sid % 10 - 1]
        if tag == "*SET_SEGMENT":
            members = [[int(r[j:j+10]) for j in (0, 10, 20, 30)] for r in rows[1:]]
        else:
            members = []
            for row in rows[1:]:
                assert len(row.rstrip()) <= 80
                cells = [int(row[j:j+10].strip() or 0) for j in range(0, 80, 10)]
                while cells and cells[-1] == 0:
                    cells.pop()
                assert cells and all(v > 0 for v in cells)
                members.extend(cells)
        assert members == required[sid], (sid, members, required[sid])
        values[sid] = members
    assert values == required
    return list(values)


def test_creation_retains_unsorted_ids_and_the_selected_shell_direction(tmp_path):
    pytest.importorskip("ansys.dyna.core")
    from ls_prepost_mcp.config import Settings
    from ls_prepost_mcp.service import Service

    path = tmp_path / "fixture.k"
    path.write_bytes(fixture())
    result = Service(Settings(tmp_path)).create_entities(str(path), entities())
    assert result["status"] == "succeeded" and not result["data"]["new_dangling"]
    output = Path(result["data"]["main"]).read_bytes()
    assert fixture() == path.read_bytes()
    assert check_member_order(output) == list(EXPECTED)
    assert [g for g in cards(output) if not g[0].startswith("*SET_")] == cards(fixture())
    # Changing just one family, member sequence or winding must invalidate the observed deck.
    for good, bad in [
        (b"*SET_PART_LIST", b"*SET_NODE_LIST"),
        (fields(PARTS).encode(), fields(sorted(PARTS)).encode()),
        (fields(DIRECT[115][1]).encode(), fields(SELECTED[215][-1]).encode()),
        (fields([113]).encode() + b"\n", fields([114]).encode() + b"\n"),
    ]:
        normalized = output.replace(b"\r\n", b"\n")
        assert good in normalized
        corrupted = normalized.replace(good, bad, 1)
        with pytest.raises(AssertionError):
            check_member_order(corrupted)


def record():
    raw = RECEIPTS.read_bytes().replace(b"\r\n", b"\n")
    assert sha(raw) == "a90645b625df146d74f52d93c5c82fd0a276adec008e076b7f2c5a208b5937ba"
    return json.loads(raw)


def test_raw_save_keeps_all_sets_but_native_export_reorders_part_114():
    proof = record()
    assert proof["head"] == "c8bf3998b8ae968bae8eeb64727ed2dea5487edd"
    assert proof["snapshot"] == "1e31f71b6da8722b8af26d77302b6feed91aa3bd8bf7b7dd665cdd714db6ab9e"
    assert proof["version"] == "4.13" and not proof["solver"] and not proof["internal_slots_checked"]
    assert proof["binary"] == "ce76fdf75a2f14c0a3e94964809ddd178934d04381f7f31e1e1eb05592bd5414"
    assert proof["entities"] == entities()
    assert {int(k): v for k, v in proof["members"].items()} == EXPECTED
    assert {int(k): v for k, v in proof["exported"].items()} == EXPORTED
    assert [sid for sid in EXPECTED if EXPECTED[sid] != EXPORTED[sid]] == [114]
    assert sorted(EXPECTED[114]) == EXPORTED[114] == SELECTED[214]
    assert all(DIRECT[sid] != SELECTED[sid+100] for sid in DIRECT)
    for sid, sign in [(115, 1), (215, -1)]:
        xyz = nodes()
        for a, b, c, d in EXPECTED[sid]:
            # z component of (b-a) cross (c-a), using the supplied corner sequence.
            normal = ((xyz[b][0] - xyz[a][0]) * (xyz[c][1] - xyz[a][1])
                      - (xyz[c][0] - xyz[a][0]) * (xyz[b][1] - xyz[a][1]))
            assert normal == sign and len({a, b, c}) == 3
            assert d == c or d not in (a, b)
    jobs = set()
    for profile, case in zip(("full", "compact"), proof["cases"], strict=True):
        host = case["create"]
        assert profile == case["profile"] == host["profile"]
        assert len(case["native"]) == 2
        assert case["status"] == "failed" and case["native_status"] == "succeeded" and not case["warnings"]
        assert re.fullmatch("[0-9a-f]{64}", case["failure_log"])
        assert host["input"] == sha(fixture()) == "b77b013a280a45cc7b64dbfd081549323ee6d3dc06e7754ef191c743bfabff38"
        assert host["output"] == "60162d42e1c2b62a9af9e56854a137d4fe69ffae383fdb2dd34c5dbdb58a4e77"
        assert host["order"] == list(EXPECTED)
        previous = host["input"]
        for run in [host, *case["native"]]:
            assert re.fullmatch("[0-9a-f]{32}", run["job"]) and run["job"] not in jobs
            jobs.add(run["job"])
            assert run["input"] == previous
            assert all(re.fullmatch("[0-9a-f]{64}", run[k]) for k in ("output", "manifest", "request", "reply"))
            previous = run["output"]
        assert all(cycle["order"] == [111, 211, 114, 214, 115, 215, 112, 212, 113, 213] for cycle in case["native"])
        saved = case["save"]
        assert saved["input"] == saved["output"] == host["output"] and saved["raw_reopen"]
        assert saved["order"] == host["order"]
        assert [job["phase"] for job in saved["native"]] == ["before_save", "after_reopen"]
        for step in [saved, *saved["native"]]:
            assert re.fullmatch("[0-9a-f]{32}", step["job"]) and step["job"] not in jobs
            assert re.fullmatch("[0-9a-f]{64}", step["manifest"])
            assert step["input"] == host["output"]
            jobs.add(step["job"])
        for step in saved["native"]:
            assert step["parts"] == sorted(PARTS) and step["counts"] == dict(nodes=24, elements=6, states=1)
    assert len(jobs) == 12


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 3:
        raise SystemExit("Run with assertions enabled and two paths to compare with the original ten sets")
    for path in sys.argv[1:]:
        print(path, check_member_order(Path(path).read_bytes()))
