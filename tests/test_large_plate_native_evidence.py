"""Retained evidence for the public plate array. No native process or external data needed."""

import json
from pathlib import Path

from examples.workflows import large_plate_readback as plate


def test_large_mesh_evidence_distinguishes_memory_and_text_precision():
    root = Path(__file__).parents[1] / "docs/decisions/evidence/p08-large-native"
    data = json.loads((root / "observations.json").read_bytes())
    assert not data["private_source"] and not data["solver_run"]
    assert data["edited_sha256"] == plate.EDITED and data["generated_sha256"] == plate.SPLIT
    host, exported = data["host"], data["native_export"]
    assert host["nodes"] == exported["nodes"] == 318987
    assert host["shells"] == exported["shells"] == 301392
    assert exported["checked_corners"] == exported["shells"] * 4
    merged, renumbered = data["host_job"]["summaries"]
    assert merged["merged"] == 5150 and 324137 - merged["merged"] == exported["nodes"]
    assert renumbered["renumbered"] == 317446 and renumbered["renumbered"] + 1541 == host["nodes"]
    for field in ("shell_ownership_and_connectivity_sha256", "references", "node_set", "shell_set"):
        assert host[field] == exported[field]
    assert host["node_coordinates_sha256"] != exported["node_coordinates_sha256"]
    assert host["changed_coordinates"] == host["changed_binary32_components"] == 0
    assert exported["changed_coordinates"] == 2551 * 207
    assert exported["changed_binary32_components"] == 1660 * 207
    assert 5e-7 <= exported["max_coordinate_error"] < 5.000001e-7
    earlier = data["earlier_probe"]
    assert earlier["status"] == "strict_comparison_rejected"
    assert len(earlier["typed_match"]) == 4 and all(earlier["typed_match"].values())
    assert earlier["typed_match"].keys() == data["data_center_expected"].keys()
    jobs = set()
    assert len(data["runs"]) == 2
    for idx, run in enumerate(data["runs"]):
        native = run["native"]
        assert run["status"] == "native_export_with_precision_change"
        assert run["profile"] == ("full", "compact")[idx]
        assert native["file_version"] == ("4.13.0.1", "4.14.0.1")[idx]
        assert native["raw_reopen"] and native["saved_sha256"] == plate.EDITED
        assert native["counts"] == dict(nodes=318987, elements=301392, states=1)
        assert native["part_ids"] == [1, 2]
        assert [p["phase"] for p in native["processes"]] == ["before_save", "after_reopen", "export"]
        for process in [run["data_center"], *native["processes"]]:
            assert process["input_sha256"] == plate.EDITED and process["exit"] == 0
            assert process["status"] == "succeeded" and process["engine_status"] == "unverified"
            assert not process["timed_out"] and not process["input_config_modified"]
            assert not process["graphics"] and not process["diagnostics"]
            jobs.add(process["job_id"])
    assert len(jobs) == 8
