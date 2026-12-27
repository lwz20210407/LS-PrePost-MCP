"""Analytic mesh checks for the public Scordelis-Lo cylindrical roof."""

import hashlib
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROOF = ROOT / "docs/decisions/evidence/a08-roof-quality/observations.json"


def test_four_mesh_sizes_five_program_versions():
    data = PROOF.read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(data).hexdigest() == "72b2260552a41e6fb25683459ed47efad13570303feb40f93923ad35f2c5f4bd"
    evidence = json.loads(data)
    code = ROOT / "examples/workflows/shell_part_quality.py"
    assert hashlib.sha256(code.read_bytes().replace(b"\r\n", b"\n")).hexdigest() == evidence["client_sha256_lf"]
    inputs = {r["side"]: r for r in evidence["inputs"]}
    assert len(inputs) == len(evidence["inputs"]) == 4
    rows = evidence["runs"]
    assert len(rows) == 8
    assert {(row["file_version"], row["side"]) for row in rows} == {
        *((f"4.{k}.0.1", 8) for k in (10, 11, 12, 13, 14)),
        *(("4.13.0.1", n) for n in (16, 32, 64)),
    }
    assert len({r["exe_sha256"] for r in rows}) == 5
    assert len({r["table_sha256"] for r in rows if r["side"] == 8}) == 1
    assert len({job["job"] for row in rows for job in row["recipes"]}) == 32
    assert {row["profile"] for row in rows} == {"full", "compact"}
    for row in rows:
        n = row["side"]
        assert inputs[n]["url"].endswith(f"/decks/scordelis-lo-{n}x{n}.k")
        assert row["model_sha256"] == inputs[n]["sha256"]
        assert row["shells"] == n**2 and row["free_edges"] == 4 * n
        assert len(row["recipes"]) == 4
        assert {s["recipe"] for s in row["recipes"]} == {
            "shell_face_duplicates", "shell_edge_topology", "shell_corner_quality", "shell_warpage",
        }
        for job in row["recipes"]:
            assert job["rows"] == (2 * n * (n + 1) if job["recipe"] == "shell_edge_topology" else n**2)
        for field, target in (("min_angle_deg", 90), ("max_angle_deg", 90), ("min_scaled_jacobian", 1),
                              ("warpage_deg", 0)):
            observed = row["extrema"][field]
            assert math.isclose(observed["value"], target, abs_tol=2e-6 if target == 1 else 5e-5)
            assert 1 <= observed["first_id"] <= n**2 and 1 <= observed["ties"] <= n**2
