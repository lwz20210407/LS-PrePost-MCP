"""D90. Independent topology, input, card and native identity checks for four isolated runs."""
import hashlib
import json
import re
from pathlib import Path
from struct import pack

from tests.test_assembly_sets import fixture

ROOT = Path(__file__).resolve().parents[1]
OBS = ROOT / "docs/decisions/evidence/p04-assembly-sets/observations.json"
EXAMPLE = ROOT / "examples/native/include_transform"


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def integers(*values):
    return pack("!" + "q" * len(values), *values)


def verify_mesh(case, solid):
    offsets = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)]
    if solid:
        offsets += [(x, y, 1) for x, y, _ in offsets]
    expected = [[100+i, 10+x, -2+y, 3+z] for i, (x, y, z) in enumerate(offsets, 1)]
    expected += [[200+i, -y, x, z] for i, (x, y, z) in enumerate(offsets, 1)]
    actual = case["rows"]
    assert [row[0] for row in actual] == [row[0] for row in expected]
    difference = max(abs(a-b) for row, ref in zip(actual, expected, strict=True)
                     for a, b in zip(row[1:], ref[1:], strict=True))
    assert difference == case["maximum_coordinate_difference"] < 2e-7
    coords = b"".join(pack("!d", row[i]) for i in (1, 2, 3) for row in actual)
    n = len(offsets)
    cells = integers(2, 201, n, *range(101, 101+n), 401, n, *range(201, 201+n))
    registry = b"shell" + (integers(0) if solid else cells) + b"solid" + (cells if solid else integers(0))
    assert case["identity"] == dict(
        node_ids=sha(integers(*(row[0] for row in actual))), coordinates=sha(coords),
        connectivity=sha(registry+b"beam"+integers(0)), part_membership=sha(integers(301, 1, 201, 601, 1, 401)))
    assert case["inventory"] == dict(counts=dict(nodes=2*n, elements=2), part_ids=[301, 601])


def test_native_instance_selections_are_bound_to_the_complete_reopened_assembly(tmp_path):
    raw = OBS.read_bytes().replace(b"\r\n", b"\n")
    assert sha(raw) == "4ee10b8c3ddf8252e5ff10d9e2d21b99b8fdd7f57ff72f5f4ebea52c2a7f7d88"
    proof = json.loads(raw)
    assert proof["head"] == "7fd277db18e96c12f0dc126fcb75edd2b3420b36"
    assert proof["snapshot"] == "be8531ddaadf3848329302e54a9d13321ccef4f9097d6e57372187a9532b24cc"
    assert proof["version"] == "4.13" and proof["count"] == 1459
    assert proof["executable"] == "ce76fdf75a2f14c0a3e94964809ddd178934d04381f7f31e1e1eb05592bd5414"
    assert not proof["native_set_slots_checked"] and not proof["solver_executed"]
    for name, token in proof["files_lf"].items():
        assert sha((ROOT / name).read_bytes().replace(b"\r\n", b"\n")) == token
    # The shell example was checked out on Windows. Generated cell and set cards use LF.
    shells = {f.name: f.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n") for f in EXAMPLE.glob("*.k")}
    model, _, _ = fixture(tmp_path / "cells", solid=True)
    cells = {f.name: f.read_bytes() for f in model.parent.glob("*.k")}
    expected = [
        ("shell", "full", "*SET_SHELL_LIST", [201], [201]),
        ("segment", "compact", "*SET_SEGMENT", [401], [201, 202, 203, 204]),
        ("part", "full", "*SET_PART_LIST", [601], [601]),
        ("solid", "compact", "*SET_SOLID", [201], [201]),
    ]
    jobs = set()
    for record, (kind, profile, keyword, ids, values) in zip(proof["cases"], expected, strict=True):
        assert record["kind"] == kind and record["profile"] == profile and record["sid"] == 902
        assert record["selected"] == ids and record["members"] == ([values] if kind == "segment" else values)
        verify_mesh(record, kind == "solid")
        before = cells if kind == "solid" else shells
        assert record["inputs"] == {k: sha(b) for k, b in before.items()}
        main = before["main.k"].replace(b"*END", b"*INCLUDE\nassembly-sets.k\n*END")
        card = (keyword + "\n       902\n" + "".join(f"{v:10d}" for v in values) + "\n").encode("ascii")
        assert record["outputs"] == {"main.k": sha(main), "plate.k": sha(before["plate.k"]), "assembly-sets.k": sha(card)}
        actions = ["inspect_model", "inspect_model", "list_nodes", "inspect_model", "inspect_model"]
        assert [x["action"] for x in record["native"]] == actions
        assert [x["input"] for x in record["native"]] == [sha(before["main.k"])] * 3 + [sha(main)] * 2
        assert [(x["action"], x["status"]) for x in record["operations"]] == [
            ("save_model", "succeeded"), ("query_entities", "partial"), ("create_entities", "succeeded"),
            ("save_model", "succeeded"), ("query_entities", "partial")]
        for job in record["native"] + record["operations"]:
            assert re.fullmatch("[a-f0-9]{32}", job["job"]) and job["job"] not in jobs
            assert re.fullmatch("[a-f0-9]{64}", job["manifest"])
            jobs.add(job["job"])
    assert len(jobs) == 40
