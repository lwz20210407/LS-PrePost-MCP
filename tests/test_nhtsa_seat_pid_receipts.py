"""The five-file NHTSA seat contains a shared PID range, not repeated structural parts."""

import hashlib
import json
import re
from pathlib import Path


def test_seat_source_and_mcp_checks_preserve_ambiguous_identifiers():
    path = Path(__file__).resolve().parents[1] / "docs/decisions/evidence/p09-nhtsa-seat/observations.json"
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == "5d85140216df714c2973042e3913baa79b9bbf37c52e994f1373e92b2d011786"
    data = json.loads(raw)
    assert data["native"] is False and data["solver"] is False
    files = data["files"]
    assert len(files) == 5 and len(set(data["includes"])) == 4
    assert set(data["includes"]) | {"Rearward_Pull_explicit.key"} == {r["filename"] for r in files}
    prefix = ("https://static.nhtsa.gov/nhtsa/downloads/NRD/Research/Crash-Simulation-Vehicle-Models/"
              "ISS_Seat_Simulation_Models/2023-Release/02_Rearward_Pull_PHASE1/")
    for item in files:
        assert item["url"] == prefix + item["filename"]
        assert item["size"] > 0 and re.fullmatch(r"[0-9a-f]{64}", item["sha256"])
    assert data["nodes"] == 34867 and data["coincident_pairs"] == 105
    assert data["parts"] == 87 and data["nodal_bodies"] == 758
    assert len(set(data["shared_pid"])) == len(data["shared_pid"]) == 73
    assert data["joint_ids"] == [11000005, 20000057, 20000178, 20035550, 20035551]
    assert data["element_counts"] == {"*ELEMENT_SHELL": 24460, "*ELEMENT_SOLID": 10417,
                                      "*ELEMENT_BEAM": 4, "*ELEMENT_BEAM_ORIENTATION": 396}
    before, after = data["runs"]
    assert before["revision"] == "4e7a4e8ba98d64876c0c11e548e514cc426f6dab"
    assert after["revision"] == "2b639fafde8049342b796d389fd52a68b3f0bb22"
    for record in data["runs"]:
        assert record["sample"] == 50 and record["reported_duplicate_count"] == 73
        assert record["checks"]["defect:duplicate_ids"] == "failed"
        assert record["checks"]["coincident_nodes"] == "failed"
        assert record["checks"]["quality_coverage"] == "missing"
        assert set(record["responses"]) == {"model_info", "check_model"}
        for profiles in record["responses"].values():
            assert profiles["full"] == profiles["compact"]
    assert before["checks"]["objective_defects"] == "failed" and before["confirmed_count"] is None
    assert after["checks"]["objective_defects"] == after["checks"]["part_cnrb_pid_binding"] == "missing"
    assert after["confirmed_count"] == 0 and after["classified"] is True
