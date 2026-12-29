"""Archive bounds for the transformed plate selector and the reopened LIST bytes."""
import hashlib
import json
import re
import struct
from pathlib import Path

from tests.test_transform_roundtrip_native import expected_topology

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "docs/decisions/evidence/p04-assembly-nodes/observations.json"
FIXTURE = ROOT / "examples/native/include_transform"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def test_both_instance_selectors_use_native_coordinates_and_reopen_the_same_set():
    raw = REPORT.read_bytes().replace(b"\r\n", b"\n")
    assert sha(raw) == "e7733129dbd64a562b753bc263a90372fddec7871414cefc071941f09211ad8e"
    data = json.loads(raw)
    assert data["actual_git_revision"] == "3a93695b9f555e932be12f6c6b3823470ad19f55"
    assert data["source_snapshot_sha256"] == "fdec05de88abedde71325f2090992f614ac7f8f83a460cd6718af71996f52ab4"
    for name, token in data["source_sha256_lf"].items():
        assert sha((ROOT / name).read_bytes().replace(b"\r\n", b"\n")) == token
    assert data["version"] == "4.13" and data["sid"] == 901
    assert data["executable_sha256"] == "ce76fdf75a2f14c0a3e94964809ddd178934d04381f7f31e1e1eb05592bd5414"
    assert not data["native_set_slots_checked"] and not data["solver_executed"]

    # The measured Windows fixture has CRLF. The inserted Include and new LIST use LF.
    original = {f.name: f.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
                for f in FIXTURE.glob("*.k")}
    main = original["main.k"].replace(b"*END", b"*INCLUDE\nassembly-nodes.k\n*END")
    points = {101: [10, -2, 3], 102: [11, -2, 3], 103: [11, -1, 3], 104: [10, -1, 3],
              201: [0, 0, 0], 202: [0, 1, 0], 203: [-1, 1, 0], 204: [-1, 0, 0]}
    checks = [
        ("full", dict(kind="box", minimum=[9, -3, 2], maximum=[12, 0, 4]), [101, 102, 103, 104]),
        ("compact", dict(kind="ids", ids=[204, 202]), [202, 204]),
    ]
    jobs = set()
    for row, (profile, predicate, members) in zip(data["cases"], checks, strict=True):
        assert row["profile"] == profile and row["selector"] == dict(entity_type="node", predicate=predicate)
        assert row["inventory"] == dict(counts=dict(nodes=8, elements=2), part_ids=[301, 601])
        coords = dict(zip(points, row["reference_coordinates"], strict=True))
        error = max(abs(v - w) for i in points for v, w in zip(coords[i], points[i], strict=True))
        assert error == row["max_coordinate_error"] < 2e-7
        digest = sha(b"".join(struct.pack("!d", xyz[i]) for i in range(3) for xyz in coords.values()))
        assert row["mesh"] == dict(expected_topology(), coordinates=digest)
        assert row["members"] == members and row["coordinates"] == [coords[i] for i in members]
        card = ("*SET_NODE_LIST\n       901\n" + "".join(f"{i:10d}" for i in members) + "\n").encode()
        assert row["inputs"] == {k: sha(v) for k, v in original.items()}
        assert row["outputs"] == {"main.k": sha(main), "plate.k": sha(original["plate.k"]),
                                  "assembly-nodes.k": sha(card)}
        calls = row["calls"]
        assert [c["operation"] for c in calls] == [
            "save_model", "list_nodes", "query_entities", "create_entities", "save_model", "query_entities",
        ]
        native = row["native"]
        assert [c["job_id"] for c in native] == calls[0]["native"] + [calls[1]["job_id"]] + calls[4]["native"]
        assert [c["raw_saved_tree"] for c in native] == [False, True, False, False, True]
        assert all(c["process_exit_code"] == 0 for c in native)
        for uid in [c["job_id"] for c in calls] + calls[0]["native"] + calls[4]["native"]:
            assert re.fullmatch("[0-9a-f]{32}", uid) and uid not in jobs
            jobs.add(uid)
    assert len(jobs) == 20
