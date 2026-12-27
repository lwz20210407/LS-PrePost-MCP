"""Recheck the recorded five-run Q01 readback without opening native software."""

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILE = ROOT / "docs/decisions/evidence/q01-inventory/mcp413.json"
CAPTURE = json.loads(FILE.read_bytes())
RUNS = CAPTURE["runs"]


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def test_five_independent_native_processes_and_reader_jobs():
    assert digest(FILE) == "64f9a0cc8b8d847e4bb1b9aaf46e8e039d80cb13f890e6ad24acba161f7597f6"
    assert CAPTURE["tree"] == "ed4a3c8e4d068683ba6aedcf02f33025c361997e"
    for file in ("examples/workflows/inventory_observation.py", "examples/workflows/inventory_readback.py"):
        assert digest(ROOT / file) == CAPTURE["modules_sha256_lf"][file]
    assert {k: r["comparison"]["states"] for k, r in RUNS.items()} == {
        "bolt": 102, "projectile": 16, "synthetic": 3, "shell": 7, "solid-int": 22}
    assert len({job for r in RUNS.values() for job in (r["native"]["job_id"], r["reader_job"])}) == 10
    assert len({r["native"]["pid"] for r in RUNS.values()}) == 5
    assert len({r["executable_sha256"] for r in RUNS.values()}) == 1
    assert len({r["configuration_sha256"] for r in RUNS.values()}) == 1
    assert len({r["native"]["sha256"]["program.py"] for r in RUNS.values()}) == 1
    assert len({r["family_sha256"] for r in RUNS.values()}) == 5
    for key, run in RUNS.items():
        observed, check = run["native"], run["comparison"]
        assert observed["version"] == "4.13.0.1" and observed["returncode"] == 0
        assert observed["graphics"] is False and observed["python"] == [3, 10]
        assert run["profile"] == "compact" and run["checks"]["backends_agree"] == "not_applicable"
        assert 0 <= check["max_abs_time_difference"] <= check["time_tolerance"]
        assert (run["reader_times_sha256"] == run["observed_times_sha256"]) == (key != "projectile")
        assert (run["reader_status"] == "succeeded") == check["parts"]["confirmed"] == (key != "projectile")
        for label, family in check["elements"].items():
            reader = run["family_counts"][label]
            assert family["active"] + family["deleted"] == family["count"] == reader["count"]
            assert family["deleted"] == reader["deleted_at_last_state"]
            assert len(family["channels"]) == reader["history_variables"] * (3 if label == "shell" else 1)
            for series in family["channels"].values():
                assert series["checked"] == family["active"] and series["matches"]
                assert min(series["max_abs_error"]) == 0


def test_sibling_catalogue_part_titles_and_last_state_deletions():
    bolt = RUNS["bolt"]
    assert bolt["part_title_mapping"] == "internal_ordinal"
    assert bolt["comparison"]["parts"] == dict(confirmed=True, mapping="internal_ordinal", native_count=7)
    assert {f: row["count"] for f, row in bolt["comparison"]["elements"].items()} == {
        "solid": 784, "shell": 648, "beam": 70}
    assert bolt["binout_files"] == ["binout0000", "binout0004", "binout0005", "binout0007"]
    assert bolt["ascii_files"] == ["glstat"] and len(bolt["binout_databases"]) == 10
    assert set(bolt["siblings_sha256"]) == set(bolt["binout_files"] + bolt["ascii_files"])
    projectile = RUNS["projectile"]
    assert projectile["reader_status"] == "partial" and projectile["checks"]["part_identity"] == "missing"
    assert projectile["part_id_scope"] == "unconfirmed_title_ids"
    assert projectile["comparison"]["elements"]["solid"] == dict(
        count=5664, active=5050, deleted=614, channels={})


def test_candidates_are_state_and_quantity_specific():
    def points(case, name):
        return {k: v["matches"] for k, v in RUNS[case]["comparison"]["elements"][name]["channels"].items()}

    assert points("shell", "solid") == {"1.1": [1, 5]}
    assert points("solid-int", "solid") == {"1.1": [1]}
    for case, top in (("shell", 5), ("solid-int", 5), ("synthetic", 3)):
        for i in range(1, 4 if case == "synthetic" else 2):
            channels = points(case, "shell")
            assert channels[f"{i}.MIDDLE"] == [1]
            assert channels[f"{i}.LOWER"] == [2]
            assert channels[f"{i}.UPPER"] == [top]
