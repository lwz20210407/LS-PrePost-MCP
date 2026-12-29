"""Keep the failed D70 native requests separate from subsequent offline verification."""

import hashlib
import json
from pathlib import Path

import numpy as np
import pytest

from tests.export_notice_evidence import SERVICE_NAME, check_nonexport_service
from tests.fringe_archive_evidence import assert_current_sampling, assert_current_window_reader
from tests.history_columns_evidence import check_history_source
from tests.version_policy_evidence import before_binout_policy

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / "docs/decisions/evidence/q02-part-averaging"
MODES = ("none", "nodal", "minmax")


def checked(name, stamp):
    raw = (FOLDER / name).read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == stamp
    return raw


D70 = json.loads(checked("native-d70.json", "d98ded8c341f80a2309bc8e8dc5be37aa81258d600d08f0110a5da1e8064def8"))
WINDOW = D70["window_attempt"]["measurements"]
PAIRED = json.loads(checked("dense-offline-d70.json", "6d8b5e5666a5519630cb545d9b077a7a5a5311ef5db7cc3c02fdc9881957165b"))
NEGATIVE = json.loads(checked("dense-mutations.json", "778a423500f12b2e166b0ae6823a4ed5f4d3718d0b7de83c4dc8e8efa40ac238"))


def counts(a):
    return dict(zip(MODES, a.tolist(), strict=True))


def verify_owners(table, proof, mode):
    assert len(table) == len({row[0] for row in table}) == proof["elements"] == 556
    assert all(len(r) == 14 and 0 <= r[4] <= r[3] <= r[2] <= r[1] and 0 <= r[5] <= 9 for r in table)
    assert proof["colored_pixels"] == sum(r[1] for r in table) == 83863
    assert proof["min_face_pixels"] == min(r[1] for r in table) == 83
    assert proof["patches"] == sum(r[3] for r in table) == 8749
    assert proof["distinct"] == sum(r[4] for r in table) == 7
    assert proof["mesh_pixels"] == 14951 and proof["nodes"] == 617
    assert proof["status"] == "succeeded" and proof["observed"] == proof["requested"] == mode
    assert proof["method"] == "paired_thickness_exact_mesh"
    offset = {"minmax": 6, "nodal": 10}[mode]
    # Count separately for unambiguous sites, whole faces, deep pixels, and
    # tests that require one consistent triangulation on each face.
    mismatch, whole, deep, coherent = (np.array([r[offset + k] for r in table]) for k in range(4))
    assert (deep <= whole).all() and (whole <= coherent).all() and (coherent >= 0).all()
    assert (mismatch >= 0).all() and (deep >= 0).all()
    assert (mismatch <= np.array([r[3] for r in table])[:, None]).all()
    assert (deep <= np.array([r[2] for r in table])[:, None]).all()
    assert (coherent <= np.array([r[1] for r in table])[:, None]).all()
    for key, matrix in (("mismatches", mismatch), ("incompatible_pixels", whole),
                        ("incompatible_interior_pixels", deep), ("coherent_diagonal_conflicts", coherent)):
        assert proof[key] == counts(matrix.sum(axis=0))
        assert [k for k in MODES if proof[key][k] == 0] == [mode]
    assert proof["multi_pixel_elements"] == counts((deep >= 2).sum(axis=0))
    assert all(proof["multi_pixel_elements"][k] >= 2 for k in MODES if k != mode)


def faces():
    raw = checked("dense-faces.jsonl", PAIRED["table_sha256"])
    return [json.loads(line) for line in raw.splitlines()]


@pytest.mark.parametrize("case,mode", [("default", "minmax"), ("nodal", "nodal")])
def test_offline_dense_comparison_preserves_original_failure_and_all_owners(case, mode):
    table = faces()
    ids = sorted(row[0] for row in table)
    assert hashlib.sha256((json.dumps(ids, indent=2) + "\n").encode()).hexdigest() == D70["geometry"]["ids_sha256"]
    proof = PAIRED["proofs"][mode]
    verify_owners(table, proof, mode)
    assert WINDOW[case]["proof"]["status"] == "failed"
    assert WINDOW[case]["error"]["message"] == "Inconsistent projected mesh strokes"
    assert proof["projection_sha256"] == "03de0efc8bc0da82cce2882759e7312e8a8b2327c3ba8cf4bb2b33028515e7c4"
    for key in ("thickness", mode):
        quality = PAIRED["quality"][key]
        assert quality["best_maximum"] <= 3 and quality["second_minimum"] > 20
    assert NEGATIVE["native_executed"] is False
    assert NEGATIVE["reference_sha256"] == PAIRED["quality"]["thickness"]["png_sha256"]
    result = NEGATIVE["measured"][mode]
    assert result["sha256"] == WINDOW[case]["image_sha256"] == PAIRED["quality"][mode]["png_sha256"]
    rival = "minmax" if mode == "nodal" else "nodal"
    assert result["rejected"] == proof | {"status": "rejected", "requested": rival}
    errors = result["errors"]
    assert set(errors) == {
        "legacy", "control-ID", "native-ID", "both-fields", "control-target-swap",
        "vertex", "one-stroke", "one-hole", "single-band",
    }
    assert errors["native-ID"]["code"] == "id_mismatch" and errors["single-band"]["code"] == "color_mismatch"
    assert errors["legacy"]["message"] == WINDOW[case]["error"]["message"]
    assert errors["control-ID"]["message"] == errors["control-target-swap"]["message"]
    assert "Control thickness" in errors["control-ID"]["message"]
    assert "stroke mask" in errors["one-stroke"]["message"] and "Fill mask" in errors["one-hole"]["message"]


@pytest.mark.parametrize("change", ["same_id", "missing_pixel", "new_conflict", "wrong_mode", "overcount"])
def test_false_claims_never_validate(change):
    proof = PAIRED["proofs"]["minmax"].copy()
    table = faces()
    if change == "same_id":
        table[0][0] = table[1][0]
    elif change == "missing_pixel":
        table[0][1] -= 1
    elif change == "new_conflict":
        table[0][7][2] = 1
    elif change == "wrong_mode":
        proof["observed"] = "nodal"
    else:
        table[0][3] = table[0][2] + 1
    with pytest.raises(AssertionError):
        verify_owners(table, proof, "minmax")


def thickness_receipt():
    def read(name):
        return json.loads((FOLDER.parent / "q02-variable-matrix" / name).read_bytes())

    base = read("replay-d56.json")["matrix"]["shell-thickness"]
    old = read("five-builds-d56.json")[4]["changes"]["shell-thickness"]
    fresh = read("reader-d65.json")["profiles"][4]["changes"]["shell-thickness"]
    return base | old | fresh


def test_control_is_the_same_public_part_frame_and_build():
    control = thickness_receipt()
    assert control["version"] == "4.14.0.1" and control["state"] == 102 and control["window_field"] == 67
    assert control["arguments"]["part_id"] == 20 and control["rows"] == 556
    assert control["time"] == D70["geometry"]["time"]
    assert control["family_sha256"] == D70["input_data"]["family_sha256"]
    assert control["png_sha256"] == NEGATIVE["reference_sha256"]
    assert control["render_mode"] == "private_desktop" and control["image_size"] == [1657, 767]


def test_new_desktop_runs_bind_measurements_to_the_repaired_source():
    raw = checked("dense-native-d76.json", "e9963a0ab17cf4ce946fba06e57abf56360612d001a1ceaf33a89b3806195a87")
    receipt = json.loads(raw)
    source = receipt["source"]
    assert source["head"] == "1eaed4d067d96b1bd1e193b4f7d521990288713e" and source["candidate"] is False
    assert source["tree"] == "51f8c56cac6be8cbe7407841b4ee5c80a1d28a68"
    assert source["snapshot"] == "2acd5571d228cffa8b8bce3c259ede891498a4d8141f9e54e7be4fdfc5b5c61e"
    assert receipt["plan_sha256"] == "722f8111304935e24933537e02bc9297a01cc6500fa47e552e86e784ee972214"
    assert receipt["readback_sha256"] == "b557200917894c5eac3363ecf3781bce15701628c02f03977054379fd23fbc9a"
    assert receipt["independent_sha256"] == "26d477c579a5ac8ce8ab2f77f947db5478140fa019746a2cc82acea50c6587a5"
    assert receipt["independent"] == PAIRED and receipt["geometry"] == D70["geometry"]
    assert receipt["input_sha256"] == D70["input_sha256"]
    previous = D70["source"]["pins"] | D70["additional_checks"]
    modules = source["pins"]
    assert len(modules) == 46
    assert modules.keys() - previous.keys() == {
        "src/ls_prepost_mcp/fringe_dense_control.py", "src/ls_prepost_mcp/fringe_dense_projection.py",
        "src/ls_prepost_mcp/fringe_dense_window.py",
    }
    assert {k for k in previous if previous[k] != modules[k]} == {"src/ls_prepost_mcp/fringe_render.py"}
    for name, checksum in modules.items():
        path = ROOT / name
        assert path.resolve(strict=True) == path
        if name == SERVICE_NAME:
            check_nonexport_service(path, checksum)
        elif name == "src/ls_prepost_mcp/fringe_sampling.py":
            assert_current_sampling(path, checksum)
        elif name == "src/ls_prepost_mcp/fringe_window_image.py":
            assert_current_window_reader(path, checksum)
        elif name in {"src/ls_prepost_mcp/native_results.py", "src/ls_prepost_mcp/history_tools.py"}:
            check_history_source(path, checksum)
        else:
            assert hashlib.sha256(before_binout_policy(path)).hexdigest() == checksum
    assert set(receipt["measurements"]) == {"default", "nodal"}
    old_control = thickness_receipt()
    jobs = set()
    for name, mode in (("default", "minmax"), ("nodal", "nodal")):
        before = WINDOW[name]
        now = receipt["measurements"][name]
        assert before["published"] is False and before["status"] == "failed"
        assert now["version"] == "4.14.0.1" and now["private_desktop"] is True and now["profile"] == "full"
        assert now["proof"] == PAIRED["proofs"][mode] and now["maximum_error"] == 0
        assert now["requested_time"] == (5.0 if name == "nodal" else None)
        assert now["time_offset"] == (now["matched_time"] - 5.0 if name == "nodal" else None)
        for key in ("args", "mode", "program_sha256", "script_sha256", "native_csv_sha256", "live_csv_sha256",
                    "all_csv_sha256", "image_sha256", "exe_sha256", "config_sha256", "matched_time",
                    "state_times_sha256", "state", "image", "titles"):
            assert before[key] == now[key]
        control, meta = now["control"], now["control_meta"]
        assert control["quantity"] == "thickness" and control["averaging"] == "none"
        assert control["live"] == 556 and control["max_abs_error"] == 0
        assert control["family_sha256"] == old_control["family_sha256"]
        assert control["state"] == now["state"] == 102 and control["time"] == now["matched_time"]
        assert control["part_id"] == 20 and control["zoom"] == 1.2
        assert control["sha256"]["fringe.png"] == old_control["png_sha256"]
        assert control["sha256"]["native.csv"] == old_control["native_sha256"]
        assert control["titles"] == old_control["titles"]
        for role in ("history", "overview", "render"):
            assert control["jobs"][role] == now["jobs"]["control_" + role] != old_control["jobs"][role]
        fresh = {now["job"], now["prepared"], now["overview_native"], meta["prepared"],
                 meta["overview_native"], *now["jobs"].values()}
        assert len(fresh) == 12 and fresh.isdisjoint(jobs)
        assert fresh.isdisjoint({before["job"], before["prepared"], before["overview_native"], *before["jobs"].values()})
        jobs.update(fresh)
    assert len(jobs) == 24
