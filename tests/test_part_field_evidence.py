"""Bounded node and thickness observations, including all failed requests."""

import hashlib
import json
import re
from collections import Counter
from pathlib import Path
from uuid import UUID

from tests.fringe_archive_evidence import assert_archive_module

ROOT = Path(__file__).resolve().parents[1]
DIRECTORY = ROOT / "docs/decisions/evidence/q02-part-fields"
ORIGINAL = DIRECTORY / "receipts.json"
PATH = DIRECTORY / "receipts-416606b28ef3.json"
AUDIT = DIRECTORY / "audit-416606b28ef3.json"
RECEIPTS = json.loads(PATH.read_bytes())
ROWS = RECEIPTS["rows"]
REPLAY = DIRECTORY / "receipts-96193f8e7518.json"
REPLAY_AUDIT = DIRECTORY / "audit-96193f8e7518.json"
CURRENT = json.loads(REPLAY.read_bytes())


def lf_sha(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def test_part_receipts_bind_both_channels_and_current_examples():
    assert lf_sha(ORIGINAL) == "12bc76987e94244a54a992c6b7b9ba1018834512334e21e805c15e75943f0a84"
    assert lf_sha(PATH) == "37cf31148280eb8f74469a21bcbfc6ce46cf785e48046fc7b7dd15b6360cd09e"
    assert lf_sha(AUDIT) == "2bb6076bde6af6f0835b1468670c36cf5a2cf338491de1691889a7a78566a61e"
    assert RECEIPTS["task"] == "Q02"
    assert len(RECEIPTS["module_sha256_lf"]) == 5
    assert set(CURRENT["module_sha256_lf"]) == set(RECEIPTS["module_sha256_lf"])
    for source, sha in CURRENT["module_sha256_lf"].items():
        assert_archive_module(ROOT / source, sha)
    for name, expected in {
        "diagnostics": "87f37c608886ec34dbbcd608fc5279bbe396be8016f615cb4c19f633afd5eb1c",
        "image": "8207c4e8c7a324bc40a29182a24de49b100da54a179d7d94dee671288c0425a6",
        "node_precision": "8d03a888fecb9356202c49362c1985e92202293c862703401e669681853ed967",
        "presentation": "eff5919cafebe0f58a72fbe9b303c716f54d1488f298275f55e5adbb98276473",
    }.items():
        assert_archive_module(ROOT / "src/ls_prepost_mcp" / f"fringe_{name}.py", expected)
    assert len({UUID(r["job_id"]) for r in ROWS}) == len(ROWS) == 41
    assert {r["profile"] for r in ROWS} == {"compact", "full"}
    assert len({r["family_sha256"] for r in ROWS}) == 2
    assert Counter(r["status"] for r in ROWS) == {"succeeded": 27, "failed": 14}
    assert sum(r.get("native_rows", 0) for r in ROWS) == 6622


def test_verified_fields_have_both_outputs_and_unambiguous_selection():
    for row in ROWS + CURRENT["rows"]:
        args = row["request"]
        assert args["averaging"] == "none" and args["layer"] is args["stored_point"] is None
        assert (args["state"] is None) != (args["time"] is None)
        if row["status"] == "failed":
            assert row["error"] and not {"hashes", "image", "extrema"}.intersection(row)
            continue
        assert all(re.fullmatch("[0-9a-f]{64}", value) for value in row["hashes"].values())
        assert "fringe.png" in row["hashes"]
        assert row["image"]["quantity"] == args["quantity"] and len(row["image"]["ticks"]) == 11
        assert row["max_abs_error"] < 4.77e-7
        assert row["extrema"]["count"] == row["native_rows"]
        if args["family"] == "node":
            assert "nodes.csv" in row["hashes"] and "nodal.csv" in row["hashes"]
            assert row["connected"]["family"] == ("shell" if args["part_id"] == 3000 else "solid")
            assert row["native_rows"] == {10: 1326, 3000: 15, 1000: 30, 2000: 30}[args["part_id"]]
        else:
            assert args["part_id"] == 20 and args["quantity"] == "thickness"
            assert "thickness.csv" in row["hashes"] and row["native_table_rows"] == 1112
            assert args["time"] == 5 and row["state"] == 102 and row["native_rows"] == 556
            assert row["thinning"]["thinner"] == 518 and row["thinning"]["thicker"] == 38


def test_current_replay_binds_sources_and_all_fresh_jobs():
    assert lf_sha(REPLAY) == "d2addabd89c0cb73273839b02c3fc2985b0ac60162348c8e1cee6bd8bcf6143f"
    assert lf_sha(REPLAY_AUDIT) == "78c67360f6949da4698cc75e86a74b78fc1f7cbb0014f5f26dc24b57d6da320a"
    audit = json.loads(REPLAY_AUDIT.read_bytes())
    assert CURRENT["base_commit"] == audit["actual_git_head"] == "96193f8e751803798e18cda395880a4608af084b"
    assert audit["previous_sha256_lf"] == CURRENT["previous_sha256_lf"] == lf_sha(ORIGINAL)
    assert audit["source_snapshot_sha256"] == CURRENT["source_snapshot_sha256"] == (
        "ed08ff321a57eb7c93a89650eaaa1a4977bca536499a5934aacf1e2fb02b2327"
    )
    rows = CURRENT["rows"]
    assert CURRENT["task"] == "Q02"
    assert audit["summary"] == {
        "cases": 41, "outcomes": {"succeeded": 32, "failed": 9}, "native_rows": 6712,
        "jobs": 162, "processes": 44, "by_role": {"render": 40, "history": 4},
    }
    assert len(rows) == 41
    assert Counter(row["status"] for row in rows) == audit["summary"]["outcomes"]
    assert sum(row.get("native_rows", 0) for row in rows) == 6712

    def ids(records):
        return [job for row in records for job in (row["job_id"], *row["jobs"].values())]

    fresh = ids(rows)
    assert len(fresh) == len(set(fresh)) == 162
    assert set(fresh).isdisjoint(ids(ROWS) + ids(json.loads(ORIGINAL.read_bytes())["rows"]))
    children = audit["nested_jobs"]
    assert Counter(r["action"] for r in children) == {"prepare_native_program": 40, "inspect_model": 41}
    nested = {row["job_id"] for row in children}
    assert len(nested) == 81 and nested.isdisjoint(fresh)
    assert all(UUID(job).hex == job for job in set(fresh) | nested)
    for child in children:
        parent = "render" if child["action"] == "prepare_native_program" else "overview"
        assert child["parent"] in {row["jobs"].get(parent) for row in rows}
        assert re.fullmatch("[a-f0-9]{64}", child["manifest"])
    roles = {
        r["jobs"][role]: (role, r["file_version"]) for r in rows
        for role in ("render", "history") if role in r["jobs"]
    }
    assert len(roles) == len(audit["processes"]) == 44
    for process in audit["processes"]:
        assert roles.pop(process["job_id"]) == (process["role"], process["file_version"])
        assert all(re.fullmatch("[0-9a-f]{64}", process[k]) for k in ("manifest", "command", "stdout"))
    assert not roles


def test_current_replay_checks_exact_labels_and_preserves_every_rejection():
    recovered, rejected, relabelled = [], [], []
    for index, (old, new) in enumerate(zip(ROWS, CURRENT["rows"], strict=True), 1):
        for key in ("file_version", "executable_sha256", "profile", "name", "request", "family_sha256", "volumes"):
            assert old[key] == new[key]
        if new["status"] == "failed":
            rejected.append(index)
            assert old["status"] == "failed"
            if new["name"] == "1000disp_magnitude":
                assert "max displayed ID 5, exact reader IDs [8], exact native IDs [8]" in new["error"]
                assert "Verification denied" in new["error"]
            else:
                assert new["error"] == old["error"]
            continue
        image = new["image"]
        for key in ("min", "max"):
            assert image[key + "_id"] == new["extrema"][key]["id"]
        if old["status"] == "failed":
            recovered.append(index)
            assert "tick[0]" in old["error"] and image["quantity"] == "disp_z"
            assert new["hashes"]["native.txt"] == old["diagnostic_table_sha256"]
            assert image["ticks"] == [f"{-1.5 * i if i else 0:.3e}" for i in range(11)]
            assert new["extrema"]["max"]["value"] == float(image["max"]) == 0
            assert float(image["min"]) == -15
            assert new["state"] == 22
            continue
        assert new["image"] == old["image"]
        assert old["hashes"].keys() == new["hashes"].keys()
        for path, value in old["hashes"].items():
            if path != "fringe.png" or new["file_version"] != "4.11.0.1":
                assert new["hashes"][path] == value
        for key in ("min", "max"):
            before, after = old["extrema"][key], new["extrema"][key]
            if before != after:
                relabelled.append(index)
                assert before["state"] == after["state"]
                assert before["value"] == after["value"] == 0
                assert (before["id"], after["id"]) in {(31, 57), (61, 87), (100062, 100154)}
    assert recovered == [5, 13, 21, 26, 33]
    assert rejected == [1, 9, 17, 25, 28, 34, 35, 36, 37]
    assert relabelled == [3, 4, 6, 11, 12, 14, 19, 20, 22, 29, 32, 38, 39]


def test_each_build_and_the_disagreement_cases_remain_visible():
    for minor in range(10, 14):
        group = [r for r in ROWS if r["file_version"] == f"4.{minor}.0.1"]
        assert len({r["executable_sha256"] for r in group}) == 1
        by_name = {r["name"]: r for r in group}
        assert all(by_name[key]["status"] == "succeeded" for key in
                   ("shell19", "velo_z", "disp_magnitude", "1000velo_z", "thickness"))
        assert "max_id" in by_name["1000disp_magnitude"]["error"]
        assert "tick[0]" in by_name["disp_z"]["error"]
        fits = {r["request"]["zoom"]: r["status"] for r in group if r["request"]["part_id"] == 2000}
        if minor == 13:
            assert fits == {0.6: "failed", 0.75: "failed", 1.: "failed", 1.2: "failed", 1.5: "succeeded"}
            assert "later state" in by_name["first"]["error"]
        else:
            assert fits == {1.2: "succeeded"}


def test_replay_matches_all_prior_details_with_new_jobs():
    prior = json.loads(ORIGINAL.read_bytes())
    audit = json.loads(AUDIT.read_bytes())
    assert audit["actual_git_head"] == RECEIPTS["base_commit"] == "416606b28ef3892ebc00dad7c7cb814077178f52"
    assert audit["source_snapshot_sha256"] == RECEIPTS["source_snapshot_sha256"] == "ba45c443e8e8ec36b676b7aa91ea3e40841928330bac2a2bd6c92b2047701856"
    assert audit["previous_sha256_lf"] == RECEIPTS["previous_sha256_lf"] == lf_sha(ORIGINAL)
    assert prior["module_sha256_lf"].keys() == RECEIPTS["module_sha256_lf"].keys()
    assert prior["module_sha256_lf"] != RECEIPTS["module_sha256_lf"]
    drift = audit["changes"]
    assert [v["index"] for v in drift] == list(range(9, 17))
    assert all(v["group"] == "411f" and v["before"] == v["after"] for v in drift)
    assert all(v["changed"] == (["hashes"] if v["after"] == "succeeded" else ["diagnostic_png_sha256"])
               for v in drift)
    pixels = {entry["index"]: entry for entry in audit["raster_changes"]}
    assert sorted(pixels) == list(range(9, 17))
    nested = audit["nested_jobs"]
    assert Counter(r["action"] for r in nested) == {"prepare_native_program": 40, "inspect_model": 41}
    assert len({r["job_id"] for r in nested}) == 81
    for row in nested:
        assert UUID(row["job_id"]).hex == row["job_id"]
        assert row["parent"] in {r["jobs"][key] for r in ROWS for key in ("overview", "render") if key in r["jobs"]}
        assert all(row["job_id"] not in [r["job_id"], *r["jobs"].values()] for r in ROWS)
        assert re.fullmatch("[0-9a-f]{64}", row["manifest"])
        if row["action"] == "inspect_model":
            assert row["pid"] > 0
            assert all(re.fullmatch("[0-9a-f]{64}", row[k]) for k in ("command","stdout"))
        else:
            assert re.fullmatch("[0-9a-f]{64}", row["program"])
    assert audit["summary"] == {
        "cases": 41, "outcomes": {"succeeded": 27, "failed": 14}, "native_rows": 6622,
        "jobs": 162, "processes": 44, "by_role": {"render": 40, "history": 4},
    }

    def stable(row):
        keep = {key: value for key, value in row.items() if key not in ("job_id", "jobs")}
        return json.dumps(keep, sort_keys=True, allow_nan=False)

    unique, native = set(), {}
    for i, (old, new) in enumerate(zip(prior["rows"], ROWS, strict=True), 1):
        if i in pixels:
            assert old["file_version"] == new["file_version"] == "4.11.0.1"
            region = pixels[i]
            x0, y0, x1, y1 = region["rectangle_inclusive"]
            assert 27 <= x0 <= x1 <= 108 and 2517 <= y0 <= y1 <= 2543
            assert 0 < region["changed_pixels"] <= (x1 + 1 - x0) * (y1 + 1 - y0)
            assert re.fullmatch("[a-f0-9]{64}", region["unchanged_rgba_outside_sha256"])
            assert region["prior"] != region["current"]
            def except_image(row, expected):
                record = json.loads(stable(row))
                if row["status"] == "succeeded":
                    assert record["hashes"].pop("fringe.png") == expected
                else:
                    assert record.pop("diagnostic_png_sha256") == expected
                return record
            assert except_image(old, region["prior"]) == except_image(new, region["current"])
        else:
            assert stable(new) == stable(old)
        assert old["jobs"].keys() == new["jobs"].keys()
        for item in (old, new):
            for job in (item["job_id"], *item["jobs"].values()):
                assert job not in unique and UUID(job).hex == job
                unique.add(job)
        for role in ("history", "render"):
            if role in new["jobs"]:
                native[new["jobs"][role]] = role, new["file_version"]
    assert len(unique) == 324 and len(native) == len(audit["processes"]) == 44
    assert Counter(p["role"] for p in audit["processes"]) == {"render": 40, "history": 4}
    for process in audit["processes"]:
        assert native.pop(process["job_id"]) == (process["role"], process["file_version"])
        assert all(re.fullmatch("[0-9a-f]{64}", process[key]) for key in ("manifest", "command", "stdout"))
    assert not native
