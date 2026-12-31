"""Verify all six directed 026 face orders without using the set writer."""
import hashlib
import json
import random
import re
import sys
from pathlib import Path

from tests.test_surface_set_sample import ARCHIVE, digest, faces_of, read_top


def verify(points):
    path = ARCHIVE.parent / "p04-026-directed/observations.json"
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == "b99e706975307ff330977f21bdab2dcf09a76e29a15521e9a8937fca19a21c41"
    proof = json.loads(raw)
    assert proof["source"] == json.loads((ARCHIVE / "observations.json").read_bytes())["original_sha256"]
    assert proof["pin"]["head"] == "76d4aff0815fcca9292c0b0eeda88cc1c5389560"
    assert not proof["solver"] and not proof["native"] and proof["unchanged"]
    assert proof["sampled"] == random.Random(proof["seed"]).sample(range(25), 20)
    assert set(proof["runs"]) == {"compact", "full"}
    assert proof["runs"]["compact"]["saved"] == proof["runs"]["full"]["saved"]
    jobs = set()
    for run in proof["runs"].values():
        rows = run["receipts"]
        assert len(rows) == 14
        assert rows["pick"]["status"] == rows["create"]["status"] == "succeeded"
        for row in rows.values():
            assert re.fullmatch("[a-f0-9]{32}", row["job"])
            jobs.add(row["job"])
            for attr in ("request", "response"):
                assert re.fullmatch("[a-f0-9]{64}", row[attr])
        assert len(proof["operations"]) == 6
        for index, op in enumerate(proof["operations"]):
            sid = index + 911
            chosen = rows[f"set-{sid}"]
            assert chosen["status"] == "succeeded" and chosen["sid"] == op["sid"] == sid
            assert op["kind"] == "segment" and op["angle"] == .001
            if sid <= 912:
                assert op["ids"] == faces_of("905")
            elif sid <= 914:
                assert op["selector"] == proof["selector"]
            else:
                assert op["select"] == dict(parts=[1], direction=[0, 0, 1], angle=.001)
            sign = 1 if sid % 2 else -1
            assert chosen["sign"] == sign and op["direction"] == [0, 0, sign]
            faces = faces_of("905" if sid <= 912 else "906")
            if sign < 0:
                faces = [[a, d, c, b] for a, b, c, d in faces]
            assert digest(faces) == chosen["ordered_faces"]
            assert digest(list(range(145, 181))) == chosen["selected_nodes"]
            sample = [faces[i] for i in proof["sampled"]]
            assert digest(sample) == chosen["sampled_rows"]
            for face in sample:
                poly = [points[n] for n in face]
                edges = list(zip(poly, poly[1:] + poly[:1], strict=True))
                nx, ny, nz = (sum(a[j]*b[k] - a[k]*b[j] for a, b in edges)
                              for j, k in ((1, 2), (2, 0), (0, 1)))
                assert nx == ny == 0 and sign * nz > 0
        for mode in ("explicit", "selector", "legacy"):
            for error, direction in (("zero", [0, 0, 0]), ("misaligned", [1, 0, 0])):
                rejected = rows[mode + "-" + error]
                assert rejected["status"] == "failed" and rejected["written"] is False
                assert rejected["direction"] == direction and "direction" in rejected["message"]
                assert rejected["failed_edit"] == rejected["applied_before_failure"] == 1
    assert len(jobs) == 28


def test_real_face_orders_match_normalized_lattice_and_keep_rollbacks():
    verify({node: ((node - 145) % 6, (node - 145) // 6, 0) for node in range(145, 181)})


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Evidence verification requires assertions")
    verify(read_top(Path(sys.argv[1])))
    print("Verified six oriented sets per MCP profile with original 026 coordinates")
