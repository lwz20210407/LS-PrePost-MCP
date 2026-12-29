"""Original LSDA input, two rejected diagnostic layouts and two independent MCP batches."""

import hashlib
import json
import re
import subprocess
from pathlib import Path

from tests.native_xy_evidence import checked_d99_source

ROOT = Path(__file__).resolve().parents[1]
RECORD = ROOT / "docs/decisions/evidence/q06-native-binout-refresh/rbdout-xy-d100.json"
OLDER = "369b4c1843ec40d8a855c62efdc2d31ca375e6aa1f0c48513d91624631a9a19d"
NEWER = "2958945efb3dc17cd704799fc1bb2c6c0bdf37980f26d85138fe52a77bdeff45"


def verified():
    raw = RECORD.read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == "ce9816c483b99df3a1a95e4d3f21bb474db4485106ef32633d44805626256789"
    return json.loads(raw)


def test_displacement_has_a_named_body_at_every_state_and_two_rejections_remain_separate():
    record = verified()
    assert record["doi"] == "10.5281/zenodo.18400421" and record["member"] == "V01-XX/V01-01/binout"
    assert record["size"] == 104315871 and record["input_crc32"] == 3990087143
    assert record["input_sha256"] == "bd61adee2b9ed07d6ed18cc192f9c7cf0234e0786aafe4d1be999d0a29523387"
    assert record["source_title"] == "LS-DYNA keyword deck by LS-PrePost".ljust(80)
    assert record["component"] == "global_dy" and record["states"] == 10001
    assert record["ids"] == [2, 3, 4] and record["nonzero"] == [0, 10000, 0]
    assert record["body_id"] == record["ids"][record["stored_column"]] == 3
    assert record["last"] == [0.0021980160000058782, 11.100000021092827]
    controls = record["controls"]
    assert set(controls) == {"rbda", "rbdb"}
    assert controls["rbda"]["failed_check"] == "expected_padded_title"
    assert controls["rbdb"]["failed_check"] == "expected_leading_comma"
    for label, value in controls.items():
        assert value["status"] == "diagnostic_rejected" and "native_job" not in value
        assert value["sha256"] == (OLDER if label == "rbda" else NEWER)
        assert value["file_version"] == ("4.13.0.1" if label == "rbda" else "4.14.0.1")
        assert all(re.fullmatch("[0-9a-f]{64}", value[key]) for key in ("engine", "log", "plan", "replay"))


def test_four_and_five_build_batches_bind_exact_sources_and_distinct_verified_jobs():
    batches = verified()["batches"]
    assert set(batches) == {"99", "100"}
    ids = set()
    for key, head in (
        ("99", "0921b3a6335e1921d3d1ad03c870603c2a3d8a10"),
        ("100", "d694781810934979c9b577628a641c2eea14635c"),
    ):
        batch = batches[key]
        assert batch["source"]["head"] == head
        tree = subprocess.check_output(["git", "rev-parse", head + "^{tree}"], cwd=ROOT, text=True).strip()
        assert batch["source"]["tree"] == tree
        assert set(batch["modules"]) == {
            "native_rbdout_xy.py", "native_binout_database.py", "native_binout_xy.py", "native/versions.py",
            "native_numbers.py", "native_energy.py", "results_target_tools.py", "domain/results/mpp_shards.py",
            "native/commands.py",
        }
        for name, digest in batch["modules"].items():
            rel = "src/ls_prepost_mcp/" + name
            source = subprocess.check_output(["git", "show", head + ":" + rel], cwd=ROOT)
            assert hashlib.sha256(source).hexdigest() == digest
            current = ROOT / rel
            raw = checked_d99_source(current) if key == "99" else current.read_bytes().replace(b"\r\n", b"\n")
            assert source == raw
        cases = batch["measurements"]
        assert set(cases) == {"410y", "411y", "412y", "413y"} | ({"414y"} if key == "100" else set())
        for label, row in cases.items():
            assert row["entry"] == ("compact" if label in {"411y", "414y"} else "full")
            version = f"4.{label[1:3]}.0.1"
            assert row["file_version"] == row["product_version"] == version
            assert row["resource_string_conflict"] is False
            legacy = label in {"410y", "411y"}
            assert row["fixed_file_version"] == ("4.9.0.1" if legacy else version)
            assert row["resource_conflict"] == legacy
            new = label == "414y"
            assert ("2027 R1 (v4.14) - 06Nov2026" in row["recorded_build"]) == new
            assert row["header"] == [["global_dy"] if new else ["", "global_dy"], ["Time", "global_dy @ 3", ""]]
            assert row["sha256"] == (NEWER if new else OLDER)
            assert row["command"] == "e20bb082f482a0467b8befe6a3eb955da5aac77edd7e855ba6e2ce8f98cbf8fb"
            assert row["host"] == "350fcf70a7b95005fd500b0681b9120972dc51cc3d46b535346c87c35fc9f38b"
            assert row["value_atol"] == 1.1100000021092827e-05
            assert 0 < row["t_max"] < 1.164e-10 and 0 < row["y_max"] < 4.765e-7
            for field in ("native_job", "reader_job"):
                assert re.fullmatch("[0-9a-f]{32}", row[field]) and row[field] not in ids
                ids.add(row[field])
            for field in ("engine", "replay", "reader_receipt", "native_receipt", "request", "config", "exe"):
                assert re.fullmatch("[0-9a-f]{64}", row[field])
    assert len(ids) == 18
