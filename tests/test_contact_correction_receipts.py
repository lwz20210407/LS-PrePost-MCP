"""P06.4. Check the archived explicit correction and independent A/B readbacks."""
import hashlib
import json
import math
import re
from datetime import datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PROOF = ROOT / "docs/decisions/evidence/p06-explicit-correction/observations.json"
OBS = json.loads(PROOF.read_bytes())
HASH = re.compile("[a-f0-9]{64}")
BUILD = {
    "full": ("4.13.0.1", "ce76fdf75a2f14c0a3e94964809ddd178934d04381f7f31e1e1eb05592bd5414"),
    "compact": ("4.14.0.1", "7d3e6c93b531e439df1514922acadfc4d410831f83faa2c5a4bef1aecc427cd2"),
}


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def test_recorded_sources_and_serial_order():
    assert digest(PROOF) == "fb03be209347ec9eb66e5ebdac56b087b657cad57df94d374d608dfe88efcd76"
    assert OBS["task"] == "P06.4" and OBS["schema"] == 1 and OBS["solver_executed"] is False
    assert [c["profile"] for c in OBS["cases"]] == ["full", "compact"]
    jobs = [j for c in OBS["cases"] for j in c["native"]]
    assert len({j["job_id"] for j in jobs}) == len({j["preparation"] for j in jobs}) == len(jobs) == 6
    assert all(datetime.fromisoformat(a["finished_at"]) <= datetime.fromisoformat(b["started_at"])
               for a, b in zip(jobs, jobs[1:]))
    for case in OBS["cases"]:
        source = case["source"]
        assert source["revision"] == "b2056378519bb53c635469c5363f4ce5e91d0440"
        assert source["tree"] == "0b01d8398daf52802d279c4c99ee27604e4f013f"
        assert source["source_snapshot_sha256"] == "122cea417379fb9e8df696d1cc0d27d61ade93c449a0fb8fe0b72bb984264ea8"
        assert source["source_files_count"] == 1132 and source["working_tree_dirty"] is False
        assert source["snapshot_time"] == "startup" and source["git_diff_sha256"] == hashlib.sha256(b"").hexdigest()
        assert source["pytest_case"].endswith(f"::test_explicit_correction_rechecks_native_contact[{case['profile']}]")
        assert all(HASH.fullmatch(source[k]) for k in ("context_sha256", "report_sha256"))
        # The snapshot is historical. Keep the actual user-facing workflow and its producer bound.
        for name in ("examples/workflows/contact_correction.py", "tests/test_contact_correction.py"):
            assert digest(ROOT / name) == source["source_lf_sha256"][name]


@pytest.mark.parametrize("case", OBS["cases"], ids=lambda case: case["profile"])
def test_explicit_change_on_copy_and_independent_two_sided_recheck(case):
    version, executable = BUILD[case["profile"]]
    pre, post, change = case["before"], case["after"], case["edit"]
    assert case["contact"] == dict(slave_part=2, master_part=1, recipe="contact_check_eroding",
                                  keyword="*CONTACT_ERODING_SURFACE_TO_SURFACE")
    assert pre["input_sha256"] == case["source_sha256"] == case["backup_sha256"] == (
        "b861085db240dc94558d2f0dd8df151805b3caf8106003a41a4de94dadab3ec8")
    assert post["input_sha256"] == change["sha256"] == "86762707480d87084203a559b7e126f60baeb2192ee779b91fbfc7fea34d2a30"
    assert change["candidate"] == f"work/jobs/{change['job_id']}/deck/before.k"
    assert change["operation"] == dict(op="transform_nodes", selector=dict(entity_type="node", predicate=dict(
        kind="parts", ids=[2])), translate=[0., 0., .6])
    assert change["moved_nodes"] == 27 and change["max_coordinate_error"] == 0 < change["tolerance"] == 1.e-10
    assert case["geometry"] == dict(fixed_nodes=50, moving_nodes=27, unchanged_elements=24,
                                    plate_top_z=4., block_low_z_mm=[3.6, 4.2], clearance_after_mm=.2)
    assert pre["host_a_to_b"] == 9 and pre["side_counts"] == {"A": 9, "B": 1} and pre["native_count"] == 10
    assert post["side_counts"] == {"A": 0, "B": 0} and post["host_a_to_b"] == post["native_count"] == 0
    count, dump, clear = case["native"]
    assert [r["job_id"] for r in (count, dump)] == pre["native_jobs"] and [clear["job_id"]] == post["native_jobs"]
    assert count["program_sha256"] == clear["program_sha256"] != dump["program_sha256"]
    assert "nodes" not in count and "nodes" not in clear and HASH.fullmatch(dump["vector_sha256"])
    for job in case["native"]:
        assert (job["file_version"], job["executable_sha256"]) == (version, executable)
        assert job["isolation"] == "windows_job" and job["arguments"] == ["c=commands.cfile", "-nographics"]
        assert job["returncode"] == 0 and job["graphics"] is job["timed_out"] is False and job["config_unchanged"]
        assert not job["diagnostics"] and job["pid"] > 0 and job["counts"] == dict(nodes=77, elements=24, states=1)
        assert job["program_lf_sha256"] == job["program_sha256"]
        assert all(HASH.fullmatch(job[k]) for k in ("program_sha256", "manifest_sha256", "engine_receipt_sha256",
                                                   "commands_sha256", "config_sha256", "echo_sha256"))
        phase = case[job["phase"]]
        assert (job["count"], job["input_sha256"], job["peak"]) == (
            phase["native_count"], phase["input_sha256"], phase["max_depth"])
    assert [n["node"] for n in dump["nodes"]] == [38, *range(101, 110)]
    for n in dump["nodes"]:
        assert n["side"] == ("B" if n["node"] == 38 else "A")
        assert (n["vector"][2] > 0) == (n["side"] == "B")
        assert math.hypot(*n["vector"]) == n["depth"] == pytest.approx(.4, abs=1.1e-5)
    assert max(n["depth"] for n in dump["nodes"]) == pre["max_depth"] == .399997
    assert clear["peak"] == 0
