"""Check archived 4.14 counterexamples against the independent 4.13 receipts."""

import hashlib
import json
from pathlib import Path

EVIDENCE = Path(__file__).resolve().parents[1] / "docs/decisions/evidence"
RAW = (EVIDENCE / "q02-414-diagnostics/observations.json").read_bytes()
RUN = json.loads(RAW)
BASE = json.loads((EVIDENCE / "q02-auto-point/observations.json").read_bytes())
REFERENCE = {r["name"]: r for r in BASE["rows"] if r["file_version"] == "4.13.0.1"}
CASES = {r["name"]: r for r in RUN["cases"]}
BANDS = "Expected 10 discrete color bands"


def test_414_diagnostic_stages_retain_all_rejections():
    assert hashlib.sha256(RAW.replace(b"\r\n", b"\n")).hexdigest() == (
        "8878226f4d79319b03ce819318d6a5f04763bd0f156e1fd71e5c1e8af2a82a58"
    )
    assert RUN["source_trees"] == {
        "live414": BASE["tree"],
        "mapped414": "809a4d8455ea50447fa90b55256bbc2421683d10",
        "echo414": "a0c289d81adecc2520103d7ea507419c348629cb",
    }
    assert RUN["reference_tree"] == BASE["tree"]
    assert RUN["version"] == "4.14.0.1"
    assert (RUN["reference_profile"], RUN["diagnostic_profile"]) == ("compact", "full")
    assert RUN["live414"]["stage"] == "preparation" and RUN["live414"]["jobs"] == 0
    assert RUN["mapped414"]["error"] == "Native command echo differs from the staged program"
    assert RUN["mapped414"]["images"] == 0
    assert RUN["auto_ac_after_open"] == {"live413": True, "mapped414": False, "echo414": False}
    assert all(RUN[key]["requests"] == 6 for key in RUN["source_trees"])
    assert RUN["echo414"]["images"] == 5 and RUN["echo414"]["published"] == 0
    jobs = [
        job for row in CASES.values() for field in ("job_ids", "tensor_jobs") for job in row[field].values()
    ]
    jobs.extend(row["png"]["job"] for row in CASES.values() if row["png"])
    jobs.extend(control["job"] for control in RUN["controls"].values())
    assert len(set(jobs)) == len(jobs) == 6 * 2 * 3 + 5 + 4


def test_414_tensor_results_bind_the_same_ids_layers_and_stored_points():
    assert len(REFERENCE) == len(RUN["cases"]) == 6 and CASES.keys() == REFERENCE.keys()
    assert sum(row["rows"] for row in CASES.values()) * 6 == 1896
    for name, row in CASES.items():
        old = REFERENCE[name]
        assert old["profile"] == RUN["reference_profile"]
        assert old["executable_sha256"] == RUN["executable_sha256"]["4.13.0.1"]
        assert RUN["source_files_sha256"][row["source"]]["d3plot"] == old["source_sha256"]
        assert row["job_ids"]["live413"] == old["job_id"]
        assert row["tensor_jobs"]["live413"] == old["tensor_job"]
        assert row["tensor_csv_sha256"] == old["tensor_sha256"]
        assert (row["state"], row["time"], row["layer"]) == (
            old["state"],
            old["time"],
            old["request"]["layer"],
        )
        assert row["rows"] == old["active"]
        misses = row["mismatched_entities"]
        assert row["point_count"] == old["candidates"] == len(misses)
        assert (
            row["matches"] == old["exact_matches"] == [i for i, count in enumerate(misses, 1) if count == 0]
        )
        if name == "s-zero":
            assert row["matches"] == [1, 2, 3, 4, 5]
            assert row["png"] is None and row["echo414_failure"] == old["error"]
        else:
            assert [old["resolved"]] == row["matches"] and old["mismatched"] == misses
            assert row["png"]["plot_csv_sha256"] == old["plot_csv_sha256"]
            assert row["echo414_failure"] == BANDS


def test_414_mesh_ink_does_not_substitute_for_a_legend():
    images = {k: r["png"] for k, r in CASES.items() if r["png"] is not None}
    assert len(images) == 5
    for name, img in images.items():
        assert (img["width"], img["height"]) == (3300, 2550)
        assert img["exit_code"] == 0 and img["region"] > 0
        assert img["sha256"] != REFERENCE[name]["image_sha256"]
        for key in ("title", "header", "bar_72", "bar_60"):
            assert img[key] == 0 < img["baseline_ink"][key]
        uq = name.startswith("uq-")
        assert img["first_nonwhite_y"] == img["nonwhite_bounds_xyxy"][1] == (998 if uq else 63)
        assert img["mesh_probes"] == (638 if uq else None)


def test_414_controls_and_redraw_are_not_successful_captures():
    controls = RUN["controls"]
    assert {(c["setting"], c["requested"], c["persisted"]) for c in controls.values()} == {
        ("new_render", "2", "2"),
        ("printopt_printmode", "RGB", "RGB"),
        ("new_render", "0", "0"),
        ("printopt_hd", "0", "1"),
    }
    digest = CASES["uq-mid"]["png"]["sha256"]
    assert all(c["sha256"] == digest and c["error"] == BANDS for c in controls.values())
    redraw = RUN["redraw"]
    assert redraw["status"] == "unverified" and redraw["exit_code"] == 0
    assert redraw["png_sha256"] == dict.fromkeys(
        ["baseline", "redraw", "labels", "palette", "nogamma"], digest
    )
