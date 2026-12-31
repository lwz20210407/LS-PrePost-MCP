"""Exact accepted pairs and the refused missing-PID and mixed-family controls."""

import hashlib
import json
from pathlib import Path

from examples.workflows.paired_part_probe import request
from ls_prepost_mcp.native_plot_receipts import LEGACY_FIXED

BASE = Path(__file__).resolve().parents[1]
FILE = BASE / "docs/decisions/evidence/q01-native-parts/evidence.json"
DATA = json.loads(FILE.read_bytes())


def sha(data):
    return hashlib.sha256(data).hexdigest()


def test_five_native_pairs_require_matching_ownership_attributes_and_programs():
    assert sha(FILE.read_bytes().replace(b"\r\n", b"\n")) == "33f006ce54925b599ee6626329fea222583c758a3a079de66dfff15978a5e28c"
    assert DATA["actual_git_revision"] == "0c560c69f4985539f66a22ad3db11afe666f4641"
    sources = DATA["family_sha256"]
    assert len(sources["projectile"]) == 17
    assert sources["projectile"]["d3plot"] == "743d026b2b4e76830079dae0b5e65971a6e90db6254ff595eebca5902790e398"
    assert sources["keyword"] == {
        "contact.projectile.k": "1cb05cf9205f4c107d77d7bdda8d5878d5ea10deeac5aa971b413340143a4183"
    }
    rows = DATA["runs"]
    assert [row["version"] for row in rows] == [f"4.{minor}.0.1" for minor in range(10, 15)]
    assert len(set(r["exe_sha256"] for r in rows)) == 5
    seen = set()
    for row in rows:
        version = row["version"]
        assert row["reader_status"] == "partial" and row["complete"] is (version != "4.13.0.1")
        assert row["comparison"] == rows[0]["comparison"]
        seen.add(row["job"])
        for key in ("keyword", "result"):
            native = row[key]
            seen.update((native["job_id"], native["prepared"]))
            assert native["engine_status"] == "unverified" and native["process_isolation"] == "windows_job"
            assert native["version"] == version and native["returncode"] == 0
            assert native["timed_out"] is native["graphics"] is False
            assert native["sha256"]["lspost.msg"] == native["sha256"]["native-echo.log"]
            raw = request(version, key == "result")["code"].encode()
            assert native["sha256"]["program.py"] == sha(raw.replace(b"\n", b"\r\n"))
            assert ("titles.tsv" in native["sha256"]) == (version in ("4.10.0.1", "4.11.0.1", "4.12.0.1"))
            assert ("registry.k" in native["sha256"]) == (key == "keyword")
            assert native["resource_conflict"] is (version in LEGACY_FIXED)
            if version in LEGACY_FIXED:
                assert row["exe_sha256"] == LEGACY_FIXED[version] and native["fixed_file_version"] == "4.9.0.1"
            else:
                assert native["fixed_file_version"] == version
    assert len(seen) == 25
    check = rows[0]["comparison"]
    assert check["reader_pid_scope"] == "unconfirmed_title_ids"
    assert check["clock"]["states"] == 16
    assert check["clock"]["max_abs_time_difference"] < check["clock"]["time_tolerance"]
    for key in ("keyword", "result"):
        proof = check[key]
        assert (proof["nodes"], proof["coordinate_components"], proof["solids"], proof["ordered_corners"]) == (
            7668, 23004, 5664, 45312)
        assert proof["ownership_and_connectivity_sha256"] == "dd3db0736f2021e8dedc26ddf373d9afdeb9b8d7eb2cfde99b0485885121f03d"
        assert (proof["coordinate_rtol"], proof["coordinate_atol"]) == (1e-6, 0)
    assert check["export"]["differences_at_1e_6_relative"] == 3
    assert check["parts"] == [dict(pid=1, solids=1864, nodes=2586, active=1491, deleted=373),
                              dict(pid=2, solids=3800, nodes=5082, active=3559, deleted=241)]
    cards = check["declarations"]
    assert [(r["pid"], r["heading"], r["secid"], r["mid"]) for r in cards["parts"].values()] == [
        (1, "Projectile", 1, 1), (2, "Plate", 1, 2)]
    assert sum(len(r) for family in cards.values() for r in family.values()) == 45
    blanks = [tuple(item) for item in check["source_blanks_exported_as_zero"]]
    assert len(blanks) == len(set(blanks)) == 21
    assert set(blanks) == {(name, int(uid), key) for name, family in cards.items() for uid, record in family.items()
                           for key, value in record.items() if value is None}


def test_title_id_is_not_a_user_id_and_the_failed_probe_is_not_a_success():
    host = DATA["host_replays"]
    assert [h["profile"] for h in host] == ["compact", "full"]
    assert all(h["reader_status"] == "partial" and not h["native_run"] for h in host)
    negative, positive = DATA["identity_controls"]["controls"]
    assert negative["clock"] == positive["clock"] and negative["clock"]["states"] == 2001
    assert positive["reader_ids"] == negative["reader_ids"] == positive["native_ids"] == [5]
    assert negative["native_ids"] == [1]
    assert negative["status"] == "partial" and negative["registry"]["confirmed"] is False
    assert positive["status"] == "succeeded" and positive["registry"]["confirmed"] is True
    failed = DATA["mixed_failure"]
    assert failed["status"] == "failed" and failed["returncode"] == 3221226356
    assert failed["element_counts"] == dict(beam=70, solid=784, shell=648)
    assert failed["registry"] is failed["completion_marker"] is failed["timed_out"] is False
    assert failed["members"] == 103 and failed["artifacts"] == 0 and failed["pid_absent_after_exit"]
    assert failed["source_family_unchanged"] and failed["source_config_unchanged"] and failed["staged_family_matches"]
    assert failed["sha256"]["program.py"] == DATA["runs"][3]["result"]["sha256"]["program.py"]
