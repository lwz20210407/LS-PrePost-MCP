"""Check the retained public plate observations without a native installation."""

import json
import struct
from pathlib import Path

from examples.workflows import plate_loads as plate


def test_public_plate_strict_rejections_and_precision_reports():
    path = Path(__file__).parents[1] / "docs/decisions/evidence/p05-plate-loads/observations.json"
    data = json.loads(path.read_bytes())
    assert data["original_sha256"] == plate.SOURCE and data["solver_run"] is False
    assert data["sets"] == plate.verify_sets(plate.TARGETS)
    assert data["ramp_points"] == plate.RAMP and data["boundaries"] == plate.BOUNDARIES
    assert data["source"]["git_tree"] != data["strict_source"]["git_tree"]
    assert len(data["runs"]) == len(data["strict_runs"]) == 2
    jobs = []
    for n, (strict, observed) in enumerate(zip(data["strict_runs"], data["runs"], strict=True)):
        assert strict["status"] == "strict_comparison_rejected"
        assert observed["profile"] == ["full", "compact"][n]
        assert observed["status"] == "native_export_with_precision_change"
        assert observed["vid"] == [None, 0]
        assert observed["host_ramp_header"] == dict.fromkeys(plate.CURVE_HEADER)
        assert observed["native_ramp_header"] == plate.CURVE_HEADER
        assert strict["damping_changes"] == observed["damping_changes"]
        for group in ("selections", "created", "exported"):
            assert sorted(observed[group]) == ["3", "4", "5"]
            for sid, item in observed[group].items():
                assert item["count"] == data["sets"][sid]["count"]
                assert item["ordered_sha256"] == data["sets"][sid]["ordered_sha256"]
                jobs.append(item["job_id"])
        assert [c["x"] for c in observed["damping_changes"]] == [13., 14.]
        for c in observed["damping_changes"]:
            encoded = struct.pack("<f", c["original"])
            assert c["binary32"] == struct.unpack("<f", encoded)[0]
            assert c["exported"] == float(format(c["binary32"], ".10e"))
            assert encoded == struct.pack("<f", c["exported"]) == bytes.fromhex(c["raw_f32_le_hex"])
            assert 0 < c["absolute_error"] == abs(c["original"] - c["exported"]) < 3e-11
        for run in (strict, observed):
            result = run["native"]
            assert result["file_version"] == ["4.13.0.1", "4.14.0.1"][n]
            assert result["saved_sha256"] == data["edited_sha256"] and result["raw_reopen"]
            assert result["counts"] == {"nodes": 651, "elements": 600, "states": 1}
            assert result["part_ids"] == [1]
            assert [p["phase"] for p in result["processes"]] == ["before_save", "after_reopen", "export"]
            jobs.extend([result["save_job"], run["create_job"]])
            for p in result["processes"]:
                assert p["status"] == "succeeded" and p["engine_status"] == "unverified" and p["exit"] == 0
                assert not p["graphics"] and not p["timed_out"] and not p["input_config_modified"]
                assert p["input_sha256"] == data["edited_sha256"] and not p["diagnostics"]
                jobs.append(p["job_id"])
    assert len(jobs) == len(set(jobs)) == 38
