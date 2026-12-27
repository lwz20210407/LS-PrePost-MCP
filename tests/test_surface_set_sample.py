"""Replay the P04 random sample without the exporter or the geometry service."""

import hashlib
import json
import random
import sys
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / "docs/decisions/evidence/p04-026-surface-sets"
SEED = 20261227


def digest(rows):
    return hashlib.sha256(json.dumps(rows, separators=(",", ":")).encode("ascii")).hexdigest()


def faces_of(sid):
    cells = [[i, i + 1, i + 7, i + 6] for i in range(145, 174) if i % 6]
    if sid == "906":
        cells[-2:] = [[178, 172, 173, 179], [179, 173, 174, 180]]
    return cells


def read_top(source):
    data = source.read_bytes()
    proof = json.loads((ARCHIVE / "observations.json").read_bytes())
    assert hashlib.sha256(data).hexdigest() == proof["original_sha256"]
    points = {}
    nodes = False
    for line in data.decode("ascii").splitlines():
        if line.startswith("*"):
            nodes = line.strip() == "*NODE"
        elif nodes and line.strip() and not line.lstrip().startswith("$"):
            ident = int(line[:8])
            if 145 <= ident <= 180:
                assert ident not in points
                points[ident] = tuple(Decimal(line[i:i + 16].strip()) for i in (8, 24, 40))
    assert set(points) == set(range(145, 181))
    assert {p[2] for p in points.values()} == {Decimal("0.16")}
    return points


def measure(points):
    proof = json.loads((ARCHIVE / "observations.json").read_bytes())
    sample = random.Random(SEED).sample(range(25), 20)
    assert len(set(sample)) == 20
    output = dict(input_sha256=proof["original_sha256"], seed=SEED, zero_based_indices=sample, sets={})
    for sid in ("905", "906"):
        rows = faces_of(sid)
        assert len(rows) == proof["sets"][sid]["count"] == 25
        assert digest(rows) == proof["sets"][sid]["ordered_sha256"]
        normals = []
        for i in sample:
            poly = [points[n] for n in rows[i]]
            # Sum consecutive cross products independently of the workflow's two-triangle check.
            edges = list(zip(poly, poly[1:] + poly[:1]))
            nx, ny, nz = (sum(a[j]*b[k] - a[k]*b[j] for a, b in edges)
                          for j, k in ((1, 2), (2, 0), (0, 1)))
            assert nx == ny == 0 and nz > 0, (sid, i, nx, ny, nz)
            normals.append([0, 0, 1])
        output["sets"][sid] = dict(ordered_sha256=digest(rows), checked_count=len(normals),
                                   normal_vectors_sha256=digest(normals), direction="+Z")
    return output


def test_random_sample_and_winding_match_archived_026_topology():
    # The mesh is external. This offline control checks corner order on its regular lattice.
    lattice = {n: ((n - 145) % 6, (n - 145) // 6, 0) for n in range(145, 181)}
    data = json.loads((ARCHIVE / "sample20.json").read_bytes())
    assert measure(lattice) == data
    assert data["zero_based_indices"] == [22, 3, 2, 18, 11, 23, 7, 8, 13, 17, 14, 1, 10, 19, 12, 4, 6, 20, 9, 15]
    assert {v["checked_count"] for v in data["sets"].values()} == {20}


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run without -O so the evidence checks are active")
    print(json.dumps(measure(read_top(Path(sys.argv[1]))), indent=2))
