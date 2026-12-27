"""Check ordered set fingerprints independently of the geometry engine and the original archive."""

import hashlib
import json
import re
from pathlib import Path


def digest(rows):
    return hashlib.sha256(json.dumps(rows, separators=(",", ":")).encode("ascii")).hexdigest()


def test_026_component_set_records_and_query_projections():
    proof = Path(__file__).resolve().parents[1] / "docs/decisions/evidence/p04-026-surface-sets/observations.json"
    raw = proof.read_text(encoding="utf8")
    assert not re.search(r"(?<!\w)[a-zA-Z]:[\\/]|/Users/|/home/|\\\\", raw)
    data = json.loads(raw)
    assert data["task"] == ["P04", "G03"] and data["assembly_transforms_applied"] is False
    assert data["original_sha256"] == "33973d254e72eaff84ca0ec6d5117e4f2c9697f1562d4b628d985ad04f63330c"
    assert data["checked_unique_top_faces"] == data["correct_normals"] == 25
    top = list(range(145, 181))
    quads = [[n, n+1, n+7, n+6] for n in range(145, 174) if n % 6 != 0]
    from_surface = quads[:-2] + [[178, 172, 173, 179], [179, 173, 174, 180]]
    sets = {"901": top, "902": [n for n in range(51, 99) if n % 5 in (1, 2, 3)], "903": [1],
            "904": [145, 146, 147, 151, 152, 157], "905": quads, "906": from_surface}
    assert data["set_header_order"] == [901, 902, 903, 904, 905, 906]
    assert set(data["sets"]) == set(sets)
    for sid, values in sets.items():
        row = data["sets"][sid]
        assert row["count"] == len(values) and row["ordered_sha256"] == digest(values)
    queries = {**sets, "905": top, "906": top}
    assert [(r["profile"], r["native"]["file_version"]) for r in data["runs"]] == [
        ("full", "4.13.0.1"), ("compact", "4.14.0.1")]
    jobs = []
    for run in data["runs"]:
        assert run["set_header_order"] == [901, 904, 903, 905, 906, 902]
        assert run["max_coordinate_error"] == 0 and run["order_preserved"] is True
        n = run["native"]
        assert n["counts"] == dict(nodes=180, elements=102, states=1) and n["part_ids"] == [1]
        assert n["raw_reopen"] is True
        assert [p["phase"] for p in n["processes"]] == ["before_save", "after_reopen", "export"]
        assert all(p["input_sha256"] == n["saved_sha256"] and p["status"] == "succeeded"
                   and p["exit"] == 0 and p["graphics"] is False and not p["diagnostics"] for p in n["processes"])
        jobs.extend([run["create_job"], n["save_job"], *(p["job_id"] for p in n["processes"])])
        for phase in ("selections", "created", "exported"):
            results = run[phase]
            assert set(results) == ({"901", "902", "903", "904"} if phase == "selections" else set(sets))
            for sid, result in results.items():
                assert result["count"] == len(queries[sid]) and result["ordered_sha256"] == digest(queries[sid])
                jobs.append(result["job_id"])
    assert len(set(jobs)) == len(jobs) == 42
