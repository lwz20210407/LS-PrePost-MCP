"""Keep the failed D70 native requests separate from subsequent offline verification."""

import hashlib
import json
from pathlib import Path

import numpy as np
import pytest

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
