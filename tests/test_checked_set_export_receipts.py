"""Keep the D95 order warning separate from the raw native export status and previous failures."""
import hashlib
import json
import re
import subprocess
from pathlib import Path

from ls_prepost_mcp.export_order import warning
from tests.test_mixed_set_receipts import EXPECTED, EXPORTED, record

ROOT = Path(__file__).resolve().parents[1]
FILE = ROOT / "docs/decisions/evidence/p04-checked-export/observations.json"


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def read():
    raw = FILE.read_bytes().replace(b"\r\n", b"\n")
    assert sha(raw) == "0aba9abad82a12725e3f09f6a7e7d4f40a96944b29ef28a5bc0847d7f0167681"
    proof = json.loads(raw)
    assert proof["head"] == "cf44648d60addcd9d855e334d1b8db2527072d17"
    assert proof["snapshot"] == "a7485cc9be3152055ed127f457cd25c1ec2ea2eb569b7b579b348a58fe4352ed"
    assert proof["binary"] == record()["binary"] and proof["version"] == "4.13"
    assert not proof["solver"] and not proof["internal_slots_checked"]
    # The source identity describes this run, including the exact export-only change.
    assert proof["sources"]["src/ls_prepost_mcp/service.py"] == (
        "8cd804ba8b3daedba826da1120c54fe806124b68c67afe8069bd4a15dd64be9f"
    )
    for key, expected in proof["sources"].items():
        raw = (ROOT / key).read_bytes().replace(b"\r\n", b"\n")
        if key == "src/ls_prepost_mcp/export_order.py":
            # This capture predates support for 20-column fields. Keep its measured source separate.
            assert sha(raw) == "8e8a850f71da89542bf93f63fdb78d999c4a715d6a6419cf7765ae910246ec58"
            raw = subprocess.check_output(["git", "show", proof["head"] + ":" + key], cwd=ROOT, timeout=15)
        elif key == "examples/workflows/checked_set_export.py":
            # D95 exported the unmodified working copy. Bind both versions independently.
            assert sha(raw) == "b6b462c2b13f354153431ae56f5b3c1ce585596d997ee1851727003475257899"
            raw = subprocess.check_output(["git", "show", proof["head"] + ":" + key], cwd=ROOT, timeout=15)
        assert sha(raw) == expected
    return proof


def test_strict_export_rejects_114_without_delivering_a_result_and_rechecks_a_presorted_input():
    proof = read()
    originals = {case["profile"]: case for case in record()["cases"]}
    seen = set(proof["other_exports"])
    cases = [(profile, choice) for choice in ("rejected", "ordered") for profile in ("full", "compact")]
    for row, (profile, choice) in zip(proof["cases"], cases, strict=True):
        prior = originals[profile]
        assert prior["status"] == "failed" and not prior["warnings"]
        assert row["profile"] == profile and row["case"] == choice
        rejected = choice == "rejected"
        assert row["accepted"] is (not rejected)
        assert row["input"] == (prior["create"]["output"] if rejected else prior["native"][0]["output"])
        assert len(row["jobs"]) == (1 if rejected else 2)
        previous = row["input"]
        for i, job in enumerate(row["jobs"], 1):
            assert job["cycle"] == i and job["job"] not in seen
            assert re.fullmatch("[0-9a-f]{32}", job["job"]) and re.fullmatch("[0-9a-f]{64}", job["manifest"])
            seen.add(job["job"])
            report = job["set_order"]
            assert report["input_sha256"] == previous
            previous = report["output_sha256"]
            assert report["input_sets"] == report["output_sets"] == 10
            if rejected:
                assert report["status"] == "changed" and report["difference_count"] == 1
                diff, = report["differences"]
                assert (diff["kind"], diff["sid"], diff["reason"], diff["index"]) == ("part", 114, "reordered", 1)
                assert (diff["before"], diff["after"]) == (71, 15)
                assert diff["before_count"] == diff["after_count"] == 6
                for field, members in [("before_sha256", EXPECTED[114]), ("after_sha256", EXPORTED[114])]:
                    assert sha(json.dumps(members, separators=(",", ":")).encode("ascii")) == diff[field]
                assert job["warnings"] == [warning(report)] and "part SID 114" in warning(report)
            else:
                assert report["status"] == "unchanged" and not report["differences"]
                assert not job["warnings"]
    assert len(seen) == 24


def test_mesh_and_control_runs_keep_their_actual_set_coverage():
    proof = read()
    groups = {"P08": set(), "P10": set()}
    for job, row in proof["other_exports"].items():
        groups[row["stage"]].add(job)
        report = row["comparison"]
        assert re.fullmatch("[0-9a-f]{64}", row["manifest"])
        if row["stage"] == "P08":
            assert set(row["members"]) == {"node/51", "node/52"}
            assert all(values and len(values) == len(set(values)) for values in row["members"].values())
            assert report["status"] == "unchanged" and report["input_sets"] == report["output_sets"] == 2
            assert report["difference_count"] == 0 and not report["differences"]
        else:
            assert report["status"] == "absent" and not row["members"]
    assert len(groups["P08"]) == 16 and len(groups["P10"]) == 2
