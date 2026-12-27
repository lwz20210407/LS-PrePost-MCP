"""Audit inventory series across five builds, including failed jobs and title probes."""

import hashlib
import json
import re
import subprocess
from collections import Counter
from datetime import datetime
from pathlib import Path

from ls_prepost_mcp import inventory_program, inventory_titles
from ls_prepost_mcp.native.versions import requires_scl_part_titles
from tests.version_policy_evidence import assert_version_extension

FOLDER = Path(__file__).resolve().parents[1] / "docs/decisions/evidence/q01-inventory"
CASES = {"b": "bolt", "c": "synthetic", "s": "shell", "i": "solid-int", "p": "projectile"}
VERSIONS = {str(i) for i in range(410, 415)}
LEGACY = {"410", "411", "412"}


def load(filename, digest):
    raw = (FOLDER / filename).read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == digest
    return json.loads(raw)


FIRST = load("d27-first.json", "473f3904e3a98427c26613420e1ec1b28d1f5cc90b9df0ed916caf4d61a4d960")
PROBES = load("d27-probes.json", "d82a9098b7310e8f54ea05777b878d8d8f1efdd5bc9f95505bb19d45457e9450")
OLDER = load("mcp413.json", "64f9a0cc8b8d847e4bb1b9aaf46e8e039d80cb13f890e6ad24acba161f7597f6")["runs"]
DIRECT = load("direct.json", "81d3e28251e5f6bf4388353f993265c279497245500af37731a2b72cce057a03")
CENTRAL = load("d32.json", "6e14af9aca0445ba1030987ad232b6d7536daa7c9736fee9b3b48010b7eec48c")
SHARDS = load("d33.json", "1eb8a4ec2305ff700f30878dfef7a6bc8cf41622403b750937989dd65b9193bd")
FILES = load("d34.json", "5d03eb34daac0b2ab92cf6f1c03a3b8b74f6c6159184ec626ac7c689bcfe16dd")
CURRENT = load("current.json", "78f8811cd988461bd29b6147c72b72e05aa4453efd514b876b3a86522d916c1e")
STORED = load("d35b.json", "5f521fafa17abdf549f3602e2bf792927add7a26fefb37856c71f2feebfee7a1")


def check_jobs(runs):
    assert set(runs) == {label + version for label in CASES for version in VERSIONS}
    slots = sorted((datetime.fromisoformat(r["started"]), datetime.fromisoformat(r["finished"]))
                   for r in runs.values())
    assert all(start < end for start, end in slots)
    assert all(later[0] > earlier[1] for earlier, later in zip(slots, slots[1:]))
    ids = set()
    for code, record in runs.items():
        assert record["case"] == CASES[code[0]] and record["profile"] in ("compact", "full")
        assert record["returncode"] == 0 and not record["graphics"] and record["pid"] > 0
        for role in ("host", "reader", "native", "prepared"):
            assert re.fullmatch("[0-9a-f]{32}", record[role]) and record[role] not in ids
            ids.add(record[role])
        assert {"host", "reader", "prepared", "mcp", "job.json", "engine-result.json", "commands.cfile",
                "program.py", "contract.json", "script-result.json", "native-echo.log"} <= record["sha256"].keys()
        assert all(re.fullmatch("[0-9a-f]{64}", h) for h in record["sha256"].values())
    assert len(ids) == 100
    assert len({r["sha256"]["engine-result.json"] for r in runs.values()}) == 25
    return ids


def test_initial_file_resources_and_concurrency_are_identifiable():
    capture = FIRST["capture"]
    assert capture["head"] == PROBES["head"] == "20131ff2fbde4a017b1e871f561f9405f9fcb234"
    assert capture["tree"] == "134eed201210514fd38c40a680d7151122ea70fd"
    assert capture["source_snapshot_sha256"] == PROBES["snapshot"]
    assert capture["source_count"] == 1101 and capture["dirty"] is False
    assert FIRST["script_sha256_lf"] == hashlib.sha256(inventory_program.SCRIPT.encode()).hexdigest()
    assert set(FIRST["profiles"]) == VERSIONS
    assert len({p["exe_sha256"] for p in FIRST["profiles"].values()}) == 5
    for version, profile in FIRST["profiles"].items():
        assert profile["version"] == profile["product_version"] == "4." + version[1:] + ".0.1"
        assert profile["version_source"] == "file_version_resource"
        assert not profile["resource_string_conflict"] and not profile["configured_label_conflict"]
        assert profile["resource_conflict"] == (version in {"410", "411"})
        assert profile["fixed_file_version"] == ("4.9.0.1" if profile["resource_conflict"] else profile["version"])
    ids = check_jobs(FIRST["runs"] | FIRST["failed"])
    assert ids.isdisjoint({j for r in OLDER.values() for j in (r["reader_job"], r["native"]["job_id"])})


def test_initial_title_failures_stay_failed_even_when_the_native_process_exited_normally():
    assert set(FIRST["failed"]) == {k + v for k in "bcis" for v in LEGACY}
    assert Counter(r["reason"] for r in FIRST["failed"].values()) == {
        "empty_title": 2, "duplicate_invalid_title": 2, "part_name_utf8_error": 8}
    for run in FIRST["failed"].values():
        assert run["status"] == "failed" and run["published_values"] == run["artifacts"] == 0
        decoding = run["reason"] == "part_name_utf8_error"
        assert run["failure_stage"] == ("native" if decoding else "comparison")
        assert ("inventory.json" not in run["sha256"]) == decoding
    assert FIRST["unconfirmed_duplicate_titles"] == ["p410", "p411", "p412"]
    assert len(FIRST["runs"]) == 13
    for key, run in FIRST["runs"].items():
        assert run["status"] == ("partial" if key[0] == "p" else "succeeded")
        assert run["checks"]["part_identity"] == ("missing" if key[0] == "p" else "passed")
        assert FIRST["samples"][run["case"]]["parts"]["confirmed"] == (key[0] != "p")
        assert FIRST["samples"][run["case"]]["source_family_sha256"] == OLDER[run["case"]]["family_sha256"]


def test_legacy_title_probe_and_missing_entry_point_are_not_direct_inventory_results():
    probes = PROBES["records"]
    parts = {"b410": 7, "p410": 2, "c411": 2, "s412": 4}
    ids = check_jobs(FIRST["runs"] | FIRST["failed"])
    assert len(probes) == 8
    assert {(r["probe"], r["group"]) for r in probes} == {(p, k) for p in ("ta", "tb") for k in parts}
    for row in probes:
        assert row["family_sha256"] == OLDER[row["file"]]["family_sha256"]
        assert row["pid"] > 0 and row["returncode"] == 0 and row["graphics"] is False
        for key in ("prepared", "native"):
            assert row[key] not in ids
            ids.add(row[key])
        if row["probe"] == "ta":
            assert row["status"] == "failed" and row["reason"] == "probe_missing_main_call"
            assert "titles.tsv" not in row["sha256"]
        else:
            assert row["status"] == "succeeded" and row["round_trip"] and row["title_match_413"]
            assert row["checked_parts"] == parts[row["group"]]
            assert "titles.tsv" in row["sha256"]
    assert len(ids) == 116


def test_direct_capture_is_separate_and_uses_the_recorded_inventory_sources():
    assert DIRECT["capture"] == {
        "head": "deaef99a682c7651efaa8f4e4de002248aa2d487",
        "tree": "8ecbe4314c94ec60f701ddddaa307dddd5cf58b1",
        "source_snapshot_sha256": "532aae9f53c17ed591fba30477e39aabe790ff95a7b5965ea950cf0bedba0011",
        "source_count": 1110, "dirty": False,
    }
    assert DIRECT["d27_initial_sha256_lf"] == "473f3904e3a98427c26613420e1ec1b28d1f5cc90b9df0ed916caf4d61a4d960"
    assert DIRECT["profiles"] == FIRST["profiles"] and DIRECT["samples"] == FIRST["samples"]
    assert len(DIRECT["source_sha256_lf"]) == 10
    # The archived run used the exact pre-G01 policy. Validate both the old bytes and the current addition.
    policy = "src/ls_prepost_mcp/native/versions.py"
    assert_version_extension(FOLDER.parents[3] / policy, STORED["source_sha256_lf"][policy])
    for name, digest in STORED["source_sha256_lf"].items():
        if digest != CURRENT["source_sha256_lf"][name]:
            blob = subprocess.check_output(["git", "show", STORED["capture"]["head"] + ":" + name], cwd=FOLDER.parents[3])
            assert hashlib.sha256(blob.replace(b"\r\n", b"\n")).hexdigest() == digest
    for name, digest in CURRENT["source_sha256_lf"].items():
        assert hashlib.sha256((FOLDER.parents[3] / name).read_bytes().replace(b"\r\n", b"\n")).hexdigest() == digest
    for version, profile in DIRECT["profiles"].items():
        program = inventory_program.for_version(profile["version"])
        assert hashlib.sha256(program.encode()).hexdigest() == DIRECT["script_sha256_lf"][version]
    ids = check_jobs(DIRECT["runs"])
    assert ids.isdisjoint(check_jobs(FIRST["runs"] | FIRST["failed"]))
    assert ids.isdisjoint({r[k] for r in PROBES["records"] for k in ("prepared", "native")})
    assert ids.isdisjoint({j for r in OLDER.values() for j in (r["reader_job"], r["native"]["job_id"])})


def test_direct_titles_fix_only_the_confirmed_parts():
    runs = DIRECT["runs"]
    scl = hashlib.sha256(inventory_titles.SCL.encode("ascii")).hexdigest()
    assert Counter(r["status"] for r in runs.values()) == {"succeeded": 20, "partial": 5}
    for key, run in runs.items():
        legacy = key[1:] in LEGACY
        confirmed = key[0] != "p"
        assert run["group"] == key and run["raw_title_match_413"]
        assert run["profile"] == ("compact" if ("cisbp".index(key[0]) + int(key[1:])) % 2 else "full")
        assert run["process_isolation"] == "windows_job" and run["python"] == [3, 10]
        assert run["status"] == ("succeeded" if confirmed else "partial")
        checks = dict.fromkeys(("backends_agree", "input_identity", "lasso_overview", "last_state_active_ids",
                                "native_inventory", "requested_values"), "passed")
        assert run["checks"] == {**checks, "part_identity": "passed" if confirmed else "missing"}
        if legacy:
            assert run["title_source"] == "SCLGetDataCenterString.internal_id_round_trip"
            assert run["sha256"]["titles.scl"] == scl and "titles.tsv" in run["sha256"]
        else:
            assert run["title_source"] == "DataCenter.part_name_by_user_id"
            assert run["sha256"].keys().isdisjoint({"titles.scl", "titles.tsv"})
    for label in CASES:
        for versions in (LEGACY, VERSIONS - LEGACY):
            assert len({runs[label + v]["sha256"]["inventory.json"] for v in versions}) == 1


def test_direct_live_values_reconcile_counts_selectors_and_history_candidates():
    assert DIRECT["tolerance"] == {"native_peak_scale": 1e-6, "reference_relative": 2e-5, "time_scale": 1e-6}
    stress = {"stress_x", "stress_y", "stress_z", "stress_xy", "stress_yz", "stress_zx"}
    selectors = {"shell": {"MIDDLE", "LOWER", "UPPER"}, "solid": {"1"}, "beam": set()}
    verified = {}
    for case, sample in DIRECT["samples"].items():
        confirmed = case != "projectile"
        assert sample["parts"]["confirmed"] == confirmed
        assert sample["part_id_scope"] == ("stored_user_ids" if confirmed else "unconfirmed_title_ids")
        assert 0 <= sample["max_abs_time_difference"] <= sample["time_tolerance"]
        assert 0 <= sample["largest_matched_error_ratio"] <= 1
        ambiguous = count = 0
        for family, element in sample["elements"].items():
            assert element["count"] == element["active"] + element["deleted"]
            assert element["deleted"] == (0 if confirmed else 614)
            assert set(element["selectors"]) == selectors[family]
            channels = range(1, element["history_variables"] + 1)
            names = stress | {"effective_plastic_strain"} | {f"historyvar {i}" for i in channels}
            for label, values in element["selectors"].items():
                fields = values["fields"]
                assert set(fields) == names
                common = set.intersection(*(set(fields[k]["matches"]) for k in stress))
                assert values["common_stress_points"] == sorted(common)
                for field in fields.values():
                    matches = field["matches"]
                    assert matches and sorted(set(matches)) == matches and matches[0] >= 1
                    assert len(matches) == len(field["max_abs_error"]) and min(field["max_abs_error"]) >= 0
                    ambiguous += int(len(matches) > 1)
                for i in channels:
                    old = OLDER[case]["comparison"]["elements"][family]["channels"][f"{i}.{label}"]
                    assert old == {"checked": element["active"], **fields[f"historyvar {i}"]}
            assert element["compared_values"] == len(names) * len(selectors[family]) * element["active"]
            count += element["compared_values"]
        assert ambiguous == sample["nonunique_channels"]
        assert count == sample["verified_live_scalars"]
        verified[case] = count
    assert verified == {"bolt": 19096, "synthetic": 120, "shell": 512, "solid-int": 512, "projectile": 35350}
    assert sum(verified[r["case"]] for r in DIRECT["runs"].values()) == 277950


def test_version_selection_inventory_replays_the_same_titles_and_values_with_centralized_version_selection():
    assert CENTRAL["capture"] == {
        "head": "28a911eff61df31a071fc56dd2dd4b21bf409e97",
        "tree": "112f4b8a49984c8589b6c4d49172ceb75af18486",
        "source_snapshot_sha256": "e8a0121c55aeeca91a478c6f019a9cd41edbdf454276e2679780366fdef11ef6",
        "source_count": 1122, "dirty": False,
    }
    assert CENTRAL["d30_initial_sha256_lf"] == "81d3e28251e5f6bf4388353f993265c279497245500af37731a2b72cce057a03"
    for field in ("profiles", "samples", "script_sha256_lf", "scope", "tolerance", "d27_initial_sha256_lf"):
        assert CENTRAL[field] == DIRECT[field]
    initial = DIRECT["source_sha256_lf"]
    active = CENTRAL["source_sha256_lf"]
    assert set(active) == set(initial) | {"src/ls_prepost_mcp/native/versions.py"}
    assert {path for path in initial if active[path] != initial[path]} == {
        "src/ls_prepost_mcp/inventory_program.py", "src/ls_prepost_mcp/inventory_titles.py",
        "tests/test_native_inventory.py",
    }
    ids = check_jobs(CENTRAL["runs"])
    assert ids.isdisjoint(check_jobs(DIRECT["runs"]))
    assert ids.isdisjoint(check_jobs(FIRST["runs"] | FIRST["failed"]))
    assert ids.isdisjoint({r[k] for r in PROBES["records"] for k in ("prepared", "native")})
    assert ids.isdisjoint({j for r in OLDER.values() for j in (r["reader_job"], r["native"]["job_id"])})
    for key, run in CENTRAL["runs"].items():
        previous = DIRECT["runs"][key]
        version = CENTRAL["profiles"][key[1:]]["version"]
        assert requires_scl_part_titles(version) == (key[1:] in LEGACY)
        for field in ("group", "case", "profile", "title_source", "raw_title_match_413", "python", "checks",
                      "status", "process_isolation", "graphics", "returncode"):
            assert run[field] == previous[field]
        for file in ("inventory.json", "program.py", "titles.scl", "titles.tsv"):
            assert run["sha256"].get(file) == previous["sha256"].get(file)
        assert run["sha256"]["engine-result.json"] != previous["sha256"]["engine-result.json"]


def test_inventory_rechecks_the_database_family_selection_with_new_independent_receipts():
    assert SHARDS["capture"] == {'dirty': False, 'head': '8efc07c5290709cfabffbe11b0b29e7fccf75ac0', 'source_count': 1143, 'source_snapshot_sha256': '1669a0fcb2cbe0920f6168fcc19581925b271e0d70bd0d6f9d7e634be4d6423a', 'tree': '1ef73e38d2ba8f022492ed380d505181f08f9c09'}
    assert SHARDS["d32_initial_sha256_lf"] == "6e14af9aca0445ba1030987ad232b6d7536daa7c9736fee9b3b48010b7eec48c"
    for field in ("profiles", "samples", "script_sha256_lf", "scope", "tolerance", "d27_initial_sha256_lf",
                  "d30_initial_sha256_lf"):
        assert SHARDS[field] == CENTRAL[field]
    active, previous = SHARDS["source_sha256_lf"], CENTRAL["source_sha256_lf"]
    assert active.keys() == previous.keys()
    assert {k for k in active if active[k] != previous[k]} == {"src/ls_prepost_mcp/domain/results/mpp_shards.py"}
    ids = check_jobs(SHARDS["runs"])
    for earlier in (CENTRAL["runs"], DIRECT["runs"], FIRST["runs"] | FIRST["failed"]):
        assert ids.isdisjoint(check_jobs(earlier))
    assert ids.isdisjoint({r[k] for r in PROBES["records"] for k in ("prepared", "native")})
    assert ids.isdisjoint({j for r in OLDER.values() for j in (r["reader_job"], r["native"]["job_id"])})
    for key, run in SHARDS["runs"].items():
        old = CENTRAL["runs"][key]
        version = SHARDS["profiles"][key[1:]]["version"]
        assert requires_scl_part_titles(version) == (key[1:] in LEGACY)
        for field in ("group", "case", "profile", "title_source", "raw_title_match_413", "python", "checks",
                      "status", "process_isolation", "graphics", "returncode"):
            assert run[field] == old[field]
        for name in ("inventory.json", "program.py", "titles.scl", "titles.tsv"):
            assert run["sha256"].get(name) == old["sha256"].get(name)
        assert run["sha256"]["engine-result.json"] != old["sha256"]["engine-result.json"]


def test_file_inventory_rechecks_files_without_treating_sibling_folders_as_data():
    assert FILES["capture"] == {'dirty': False, 'head': 'c7e5663c553718f81328e42108cf388ac7cf07bf', 'source_count': 1180, 'source_snapshot_sha256': '82ac3fe02007a027ca8170915a4d91764c22061d2d87b148f4a9a1cc0cb42067', 'tree': '6b55cee8228233ee0e76b9e879975bb0a9be640d'}
    assert FILES["d33_initial_sha256_lf"] == "1eb8a4ec2305ff700f30878dfef7a6bc8cf41622403b750937989dd65b9193bd"
    for field in ("profiles", "samples", "script_sha256_lf", "scope", "tolerance", "d27_initial_sha256_lf",
                  "d30_initial_sha256_lf"):
        assert FILES[field] == SHARDS[field]
    active, previous = FILES["source_sha256_lf"], SHARDS["source_sha256_lf"]
    assert active.keys() == previous.keys()
    assert {k for k in active if active[k] != previous[k]} == {
        "src/ls_prepost_mcp/domain/results/lasso_backend.py",
        "src/ls_prepost_mcp/domain/results/mpp_shards.py",
        "src/ls_prepost_mcp/result_overview.py",
    }
    ids = check_jobs(FILES["runs"])
    for earlier in (SHARDS["runs"], CENTRAL["runs"], DIRECT["runs"], FIRST["runs"] | FIRST["failed"]):
        assert ids.isdisjoint(check_jobs(earlier))
    assert ids.isdisjoint({r[k] for r in PROBES["records"] for k in ("prepared", "native")})
    assert ids.isdisjoint({j for r in OLDER.values() for j in (r["reader_job"], r["native"]["job_id"])})
    assert FILES["runs"].keys() == SHARDS["runs"].keys()
    for key, run in FILES["runs"].items():
        old = SHARDS["runs"][key]
        version = FILES["profiles"][key[1:]]["version"]
        assert requires_scl_part_titles(version) == (key[1:] in LEGACY)
        for field in ("group", "case", "profile", "title_source", "raw_title_match_413", "python", "checks",
                      "status", "process_isolation", "graphics", "returncode"):
            assert run[field] == old[field]
        for name in ("inventory.json", "program.py", "titles.scl", "titles.tsv"):
            assert run["sha256"].get(name) == old["sha256"].get(name)
        assert run["sha256"]["engine-result.json"] != old["sha256"]["engine-result.json"]


def test_inventory_rechecks_metadata_free_directories_and_host_routing():
    assert STORED["capture"] == {'dirty': False, 'head': '65c6664aa31bd18ea0d82a476e1b49158b7da6cd', 'source_count': 1188, 'source_snapshot_sha256': '4fe13d201ff17c7627394d750de59fbe4b58796e8fdab86a9abd84b515731937', 'tree': '6361b011f11d0a5d4bbb301c132638fed6a5238c'}
    assert STORED["d33_initial_sha256_lf"] == "1eb8a4ec2305ff700f30878dfef7a6bc8cf41622403b750937989dd65b9193bd"
    for field in ("profiles", "samples", "script_sha256_lf", "scope", "tolerance", "d27_initial_sha256_lf",
                  "d30_initial_sha256_lf"):
        assert STORED[field] == FILES[field]
    active, previous = STORED["source_sha256_lf"], FILES["source_sha256_lf"]
    assert active.keys() == previous.keys()
    assert {k for k in active if active[k] != previous[k]} == {
        "src/ls_prepost_mcp/post_tools.py",
        "src/ls_prepost_mcp/domain/results/mpp_shards.py",
    }
    ids = check_jobs(STORED["runs"])
    for earlier in (FILES["runs"], SHARDS["runs"], CENTRAL["runs"], DIRECT["runs"], FIRST["runs"] | FIRST["failed"]):
        assert ids.isdisjoint(check_jobs(earlier))
    assert ids.isdisjoint({r[k] for r in PROBES["records"] for k in ("prepared", "native")})
    assert ids.isdisjoint({j for r in OLDER.values() for j in (r["reader_job"], r["native"]["job_id"])})
    assert STORED["runs"].keys() == FILES["runs"].keys()
    for key, run in STORED["runs"].items():
        old = FILES["runs"][key]
        version = STORED["profiles"][key[1:]]["version"]
        assert requires_scl_part_titles(version) == (key[1:] in LEGACY)
        for field in ("group", "case", "profile", "title_source", "raw_title_match_413", "python", "checks",
                      "status", "process_isolation", "graphics", "returncode"):
            assert run[field] == old[field]
        for name in ("inventory.json", "program.py", "titles.scl", "titles.tsv"):
            assert run["sha256"].get(name) == old["sha256"].get(name)
        assert run["sha256"]["engine-result.json"] != old["sha256"]["engine-result.json"]


def test_current_inventory_checks_the_physical_channel_reader():
    assert CURRENT["capture"] == {'dirty': False, 'head': '9d77ff8f0070e80a7162c399969cc46dbb07ad93', 'source_count': 1276, 'source_snapshot_sha256': 'f1c33484e536f3b282cd8ce597a5df192b0c26d804e8509b6f742794a20d9509', 'tree': 'b039eef489d9815e59a6841618defa14799c9f98'}
    assert CURRENT["d33_initial_sha256_lf"] == "1eb8a4ec2305ff700f30878dfef7a6bc8cf41622403b750937989dd65b9193bd"
    for field in ("profiles", "samples", "script_sha256_lf", "scope", "tolerance", "d27_initial_sha256_lf",
                  "d30_initial_sha256_lf"):
        assert CURRENT[field] == STORED[field]
    active, previous = CURRENT["source_sha256_lf"], STORED["source_sha256_lf"]
    assert CURRENT["d35b_sha256_lf"] == "5f521fafa17abdf549f3602e2bf792927add7a26fefb37856c71f2feebfee7a1"
    assert CURRENT["plan_sha256"] == "c2db82376b0ee86fdb5ec182ae311bfb5e0a716c93520e60cd2843e4171dccba"
    assert set(active) == set(previous) | {"src/ls_prepost_mcp/domain/results/physical.py"}
    assert {k for k in previous if active[k] != previous[k]} == {
        "src/ls_prepost_mcp/native/versions.py",
        "src/ls_prepost_mcp/domain/results/lasso_backend.py",
    }
    ids = check_jobs(CURRENT["runs"])
    for earlier in (STORED["runs"], FILES["runs"], SHARDS["runs"], CENTRAL["runs"], DIRECT["runs"], FIRST["runs"] | FIRST["failed"]):
        assert ids.isdisjoint(check_jobs(earlier))
    assert ids.isdisjoint({r[k] for r in PROBES["records"] for k in ("prepared", "native")})
    assert ids.isdisjoint({j for r in OLDER.values() for j in (r["reader_job"], r["native"]["job_id"])})
    assert CURRENT["runs"].keys() == STORED["runs"].keys()
    for key, run in CURRENT["runs"].items():
        old = STORED["runs"][key]
        version = CURRENT["profiles"][key[1:]]["version"]
        assert requires_scl_part_titles(version) == (key[1:] in LEGACY)
        for field in ("group", "case", "profile", "title_source", "raw_title_match_413", "python", "checks",
                      "status", "process_isolation", "graphics", "returncode"):
            assert run[field] == old[field]
        for name in ("inventory.json", "program.py", "titles.scl", "titles.tsv"):
            assert run["sha256"].get(name) == old["sha256"].get(name)
        assert run["sha256"]["engine-result.json"] != old["sha256"]["engine-result.json"]
