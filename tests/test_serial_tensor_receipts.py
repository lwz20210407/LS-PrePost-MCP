"""Q03 native multi-batch field extraction on original public d3plot families."""
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/decisions/evidence"
RECEIPT = EVIDENCE / "q03-serial-tensors/observations.json"
DATA = json.loads(RECEIPT.read_bytes())
PRIOR = json.loads((EVIDENCE / "q03-automatic-layer/observations-d23.json").read_bytes())
RUNS = DATA["runs"]
VERSIONS = [f"4.{n}.0.1" for n in range(10, 15)]


def digest(p):
    return hashlib.sha256(p.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def test_native_series_binds_clean_snapshot_and_unchanged_model_families():
    assert digest(RECEIPT) == "13ed8a608a0d54ec9c11142da23cf6cd6a17af557dcbce9bdea49238c2892188"
    for k in ("source_snapshot_sha256", "head", "tree", "source_files", "plan_sha256", "reviewer_sha256"):
        assert DATA[k] == PRIOR[k]
    assert DATA["modules_sha256_lf"] == {"src/ls_prepost_mcp/"+k: v for k, v in PRIOR["modules_sha256_lf"].items()}
    for name, checksum in DATA["modules_sha256_lf"].items():
        assert digest(ROOT / name) == checksum
    wide = json.loads((EVIDENCE / "q03-wide-shell/observations.json").read_bytes())["sources"]
    projectile = json.loads((EVIDENCE / "q02-solid-fringe/checks.json").read_bytes())["sources"]["projectile"]
    assert set(DATA["sources"]) == {"hc", "qd", "solid"}
    for k, v in wide.items():
        assert DATA["sources"][k] == v
    assert DATA["sources"]["solid"]["url"] == projectile["source"]
    assert len(RUNS) == 15
    jobs = [r[k] for r in PRIOR["runs"] for k in ("job", "native_job")]
    for row in RUNS:
        files = DATA["sources"][row["case"]]["files"]
        family = "".join(f"{k}\t{v}\n" for k, v in sorted(files.items()))
        assert len(files) == row["volumes"]
        assert hashlib.sha256(family.encode()).hexdigest() == row["family_sha256"]
        if row["case"] == "solid":
            assert row["family_sha256"] == projectile["family_sha256"]
        jobs.extend([row["job"], *[batch["job"] for batch in row["batches"]]])
    assert len(jobs) == len(set(jobs)) == 117
    assert all(re.fullmatch("[0-9a-f]{32}", j) for j in jobs)


def test_five_versions_have_identical_results_and_tightly_bounded_batches():
    builds = {r["version"]: r["executable_sha256"] for r in PRIOR["runs"]}
    groups = {"hc": (10200, 11, 333504512), "solid": (5050, 6, 92282880), "qd": (4696, 5, 11530240)}
    for case, (total, planned, size) in groups.items():
        rows = [r for r in RUNS if r["case"] == case]
        assert [r["version"] for r in rows] == VERSIONS
        for row in rows:
            assert row["executable_sha256"] == builds[row["version"]]
            assert row["active"] == total
            assert row["budget"] == dict(batch_limit=1000, entities=total, planned=planned,
                                          staged_bytes=size, staged_files=row["volumes"]*planned)
            assert row["parameters"]["native_check"] is True
            assert row["parameters"]["quantity"] == "stress" and row["parameters"]["mask"] == "alive"
            assert row["parameters"]["native_sampling"] == "mid"
            for k in ("parameters", "ordered_ids_i64le_sha256", "native_tensor_f64le_sha256", "observed_subset"):
                assert row[k] == rows[0][k]
            batches = row["batches"]
            assert len(batches) == (1 if case == "qd" else planned)
            assert len({b["ordered_ids_i64le_sha256"] for b in batches}) == len(batches)
            assert sum(b["rows"] for b in batches) == row["reviewed_native_rows"]
            for i, b in enumerate(batches):
                assert b["rows"] == min(total-1000*i, 1000)
                for k in ("ordered_ids_i64le_sha256", "ordered_tensor_f64le_sha256", "native_csv_sha256",
                          "normalized_csv_sha256", "native_source_sha256"):
                    assert b[k] == rows[0]["batches"][i][k]
            if case == "qd":
                assert row["status"] == "failed" and row["reviewed_native_rows"] == 1000
                assert row["failure"] == dict(stage="comparison", completed=0, planned=5, published=False,
                                              batch=1, first_row=1, last_row=1000, first_id=1, last_id=1000,
                                              job_id=batches[0]["job"])
                assert row["observed_subset"]["matches"] == batches[0]["matches"] == [1, 2, 3]
                assert not {"csv_sha256", "npz_sha256", "sampling", "reader_tensor_f64le_sha256"}.intersection(row)
                continue
            assert row["status"] == "succeeded" and row["reviewed_native_rows"] == total
            for k in ("csv_sha256", "npz_sha256", "reader_tensor_f64le_sha256"):
                assert re.fullmatch("[0-9a-f]{64}", row[k]) and row[k] == rows[0][k]
            assert row["reader_tensor_f64le_sha256"] != row["native_tensor_f64le_sha256"]
            assert row["mask_policy"]["rows"] == total
            assert row["mask_policy"]["deletion_status"] == "stored"
            assert row["sampling"]["index"] == 1
            assert row["coordinate_system"] == "as stored"
            assert row["components"] == ["sxx", "syy", "szz", "sxy", "syz", "szx"]
            for item in [*batches, row["observed_subset"]]:
                assert item["matches"] == [1]
                assert 0 < item["max_error_fraction"] <= 1
                assert item["different_components"] == item.get("rows", total)*6
                assert item["mismatched"] == ([0] if case == "solid" else [0, item.get("rows", total), item.get("rows", total)])
            if case == "hc":
                assert row["parameters"]["part_ids"] == [1] and row["parameters"]["state"] == 7
                assert row["parameters"]["stored_point"] == "auto" and row["sampling"]["count"] == 3
                assert row["mask_policy"]["excluded"] == 0 and row["original_count"] == 10200
                assert row["observed_subset"]["max_abs_error"] == 7.961053565144539
            else:
                assert row["parameters"]["part_ids"] is None and row["parameters"]["state"] == 16
                assert row["parameters"]["stored_point"] == row["sampling"]["count"] == 1
                assert row["mask_policy"]["excluded"] == 614 and row["original_count"] == 5664
                assert row["observed_subset"]["max_abs_error"] == 1.7748099517822524e-09


def test_undecodable_secondary_title_does_not_certify_any_title_rendering():
    issue = DATA["title_warning"]
    assert issue["case"] == "hc" and issue["source_record"] == 90000 and issue["record_offset"] == 1012632
    assert issue["title_sha256"] == "9bee7249f291dad1bfe83ffec56c2e12723cbfef668f51abf4bcec522637cfe6"
    assert issue["byte_index"] == 34 and issue["byte_hex"] == "bf"
    assert issue["utf8_decode"] == "failed" and issue["presentation_verified"] is False
    assert issue["part_record"] == 90001 and issue["part_title_bytes_equal"] is True
    assert issue["numeric_user_part_ids"] == [1, 3] and issue["shell_counts"] == [10200, 1443]
    assert issue["stored_tensor_shape"] == [7, 11643, 3, 6]
    assert issue["warning_count"] == {f"h4{i}": 28 for i in range(10, 15)}


def test_documented_full_and_compact_requests_match_the_native_runs():
    blocks = RECEIPT.with_name("report.md").read_text(encoding="utf8").split("~~~json")[1:]
    direct, compact = (json.loads(block.split("~~~")[0]) for block in blocks)
    assert compact["operation"] == "extract_field" and compact["execution"] == "direct"
    for case, profile, request in (("hc", "full", direct), ("solid", "compact", compact["arguments"])):
        assert request.pop("path") == ("honeycomb/d3plot" if case == "hc" else "d3plot_projectile/d3plot")
        observed = [row for row in RUNS if row["case"] == case and row["profile"] == profile]
        assert observed
        for row in observed:
            assert request == {k: value for k, value in row["parameters"].items() if value is not None}
