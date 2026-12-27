"""Five headless builds, independent raw-array and native CSV checks including rejected slots."""

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "docs/decisions/evidence/q05-d3plot-histories"


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def test_current_public_inputs_and_all_user_ids_are_discriminating():
    path = BASE / "observations.json"
    assert digest(path) == "b7f6b74dee1a04dc1f08ee9d51f41887af49542c7885e45aee747f495294dc43"
    record = json.loads(path.read_bytes())
    assert record["actual_git_revision"] == "8efc07c5290709cfabffbe11b0b29e7fccf75ac0"
    assert record["tree"] == "1ef73e38d2ba8f022492ed380d505181f08f9c09"
    for name, signature in record["source_identity"].items():
        assert digest(ROOT / name) == signature
    assert {k: len(r["hashes"]) for k, r in record["families"].items()} == {"projectile": 17, "shell": 8}
    assert [r["version"] for r in record["runs"]] == [f"4.{i}.0.1" for i in range(10, 15)]
    jobs, engines, passed, refused = set(), set(), [], []
    for run in record["runs"]:
        assert run["profile"] == ("compact" if run["version"] in ("4.11.0.1", "4.14.0.1") else "full")
        cases = {r["case"]: r for r in run["requests"]}
        assert len(run["requests"]) == 6
        assert set(cases) == {"node", "solid", "shell1", "shell2", "shell5", "shell3"}
        assert cases["node"]["entity_ids"] == [5004, 4643] and cases["node"]["quantity"] == "displacement_z"
        assert cases["solid"]["entity_ids"] == [973, 1343] and cases["solid"]["quantity"] == "sxx"
        for name, slot, layer in [("shell1", 1, "mid"), ("shell2", 2, "inner"),
                                  ("shell5", 5, "outer"), ("shell3", 3, "mid")]:
            r = cases[name]
            assert r["entity_ids"] == [25, 17] and r["quantity"] == "sxx"
            assert r["stored_point"] == slot and r["native_sampling"] == layer
        for name, row in cases.items():
            jobs.update([row["history_job"], row["native_job"]])
            engines.add(row["engine_sha256"])
            assert row["engine_status"] == "unverified" and row["process"]["returncode"] == 0
            assert row["process"]["graphics"] is False and row["process"]["timed_out"] is False
            assert row["process"]["process_isolation"] == "windows_job"
            ref = row["expected"]
            assert min(ref["peaks"]) > 0 and ref["separation"] > 0.001 * max(ref["peaks"])
            assert row["compared"] == 2 * ref["states"]
            assert row["units"]["time"] == "source_native_time"
            assert row["units"]["value"] == ("source_native_length" if name == "node" else "source_native_stress")
            if name == "shell3":
                assert row["status"] == "failed" and "disagreement" in row["reason"]
                assert row["history_csv_sha256"] == [] and row["mismatches"] == 12
                assert row["scl_csv_sha256"] == cases["shell1"]["scl_csv_sha256"]
                assert ref["raw_sha256"] != cases["shell1"]["expected"]["raw_sha256"]
                refused.append(row)
            else:
                assert row["status"] == "succeeded" and len(row["history_csv_sha256"]) == 2
                assert row["mismatches"] == 0 and 0 <= row["worst_ratio"] <= 1
                passed.append(row)
    assert len(jobs) == 60 and len(engines) == 30
    assert len(passed) == 25 and sum(r["compared"] for r in passed) == 530
    assert len(refused) == 5 and sum(r["compared"] for r in refused) == 70
