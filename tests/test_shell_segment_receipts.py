"""P04 shell sets from both MCP profiles, with optional independent public-deck verification."""
import hashlib
import json
import math
import random
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OBS = ROOT / "docs/decisions/evidence/p04-shell-selector/observations.json"


def digest(items):
    return hashlib.sha256(json.dumps(items, separators=(",", ":")).encode()).hexdigest()


def capture():
    raw = OBS.read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == "764a9a8f07945959c4cacdf9d0ac07574e3eec26e768373e457985009e02a6e2"
    data = json.loads(raw)
    assert data["pin"]["head"] == "95f7e356d56f1896468b786e1fdaf83bcbaf603b"
    assert data["pin"]["snapshot"] == "b61f3dfbb2c0321bacc78f42577568bffd13661bd5d1119ccbca2e2c19f3bb2d"
    assert not data["native_executed"] and not data["solver_executed"]
    assert data["sample_indices"] == random.Random(726).sample(range(556), 20)
    return data


def test_real_shell_selector_winding_and_rejected_orthogonal_request():
    data = capture()
    assert data["selected"] == dict(entity_type="shell", predicate=dict(kind="parts", ids=[20]))
    assert len(set(data["orders"].values())) == 3
    assert data["node_count"] == 617
    full, compact = data["cases"]
    assert full["outputs"] == compact["outputs"] and full["outputs"].keys() == data["inputs"].keys()
    assert [k for k, sha in full["outputs"].items() if data["inputs"][k] != sha] == ["mainboltaexpl.k"]
    seen = set()
    for expected, row in zip(("full", "compact"), [full, compact], strict=True):
        assert row["profile"] == expected
        initial, create, shells, positive, negative, rejected = row["jobs"]
        for job in row["jobs"]:
            uid = job["job_id"]
            assert re.fullmatch("[0-9a-f]{32}", uid) and uid not in seen
            seen.add(uid)
            for key in ("request_sha256", "response_sha256"):
                assert re.fullmatch("[0-9a-f]{64}", job[key])
        assert create["operation"] == rejected["operation"] == "create_entities"
        assert create["status"] == "succeeded"
        assert [op["sid"] for op in create["entities"]] == [801, 802, 803]
        assert all(op["selector"] == data["selected"] for op in create["entities"])
        assert [op["direction"] for op in create["entities"][1:]] == [[0, 1, 0], [0, -1, 0]]
        assert rejected["status"] == "failed" and rejected["failed_edit"] == 1 and not rejected["written"]
        for item in (initial, shells):
            assert item["operation"] == "query_entities" and item["status"] == "partial"
            assert item["count"] == 556 and item["ignored_connectivity"] == ["*ELEMENT_BEAM"]
        for item in (positive, negative):
            assert item["operation"] == "query_entities" and item["status"] == "succeeded"
            assert item["count"] == 617 and not item["ignored_connectivity"]
    assert len(seen) == 12


def verify_mesh(path):
    """Recalculate all face and node order digests from the original fixed-width model."""
    data = capture()
    raw = path.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == data["inputs"]["bolted_connection_a.k"]

    def rows(card):
        region = raw.decode("ascii").replace("\r\n", "\n").split(card + "\n", 1)[1].split("*", 1)[0]
        return [line for line in region.splitlines() if line.strip() and not line.startswith("$")]

    points = {int(line[:8]): [float(line[k:k+16].strip() or 0) for k in (8, 24, 40)] for line in rows("*NODE")}
    faces = {int(line[:8]): [int(line[i:i+8]) for i in (16, 24, 32, 40)] for line in rows("*ELEMENT_SHELL")
             if int(line[8:16]) == 20}
    assert len(faces) == 556 and len(points) == 1946
    normal = [faces[eid] for eid in sorted(faces)]
    flipped = [[a, d, c, b] for a, b, c, d in normal]
    assert data["orders"] == {"801": digest(sorted(faces)), "802": digest(normal), "803": digest(flipped)}
    nodes = sorted({n for row in normal for n in row})
    assert digest(nodes) == data["nodes_sha256"] and len(nodes) == data["node_count"]
    for sequence, sign in [(normal, 1), (flipped, -1)]:
        for face in sequence:
            a, b, c, d = (points[n] for n in face)
            for v, w in ((b, c), (c, d)):
                cross = [(v[i]-a[i])*(w[k]-a[k]) - (v[k]-a[k])*(w[i]-a[i]) for i, k in [(1, 2), (2, 0), (0, 1)]]
                assert sign * cross[1] > math.cos(math.radians(1)) * math.hypot(*cross)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions when verifying captures")
    verify_mesh(Path(sys.argv[1]))
    print("Verified the original 556 shell faces, both directed orders and 617 nodes")
