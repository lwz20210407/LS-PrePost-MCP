"""Recheck the per-version Q03 tensor extrema against independent Q02 native PNG readings."""
import hashlib
import json
from pathlib import Path

from ls_prepost_mcp.fringe_image import compare

E = Path(__file__).resolve().parents[1] / "docs/decisions/evidence"
PREVIOUS = E / "q03-serial-tensors/images.json"
LAST = PREVIOUS.with_name("images-d34b.json")
RECEIPT = PREVIOUS.with_name("images-d35b.json")


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def test_displayed_stress_components_and_mises_follow_the_same_live_ids_and_state():
    assert digest(RECEIPT) == "ced0d2a71d7cb8d803f748d2523085e4442145380d0f805036506cd86226788d"
    assert digest(LAST) == "61aeb81b7b83220ead186c6d5ec3efd44ef342056369189cffa0b229e61523d9"
    assert digest(PREVIOUS) == "2514736cf85b93fc240de660010032dc5abacb24269f4d2a6846ac809b23c240"
    proof = read(RECEIPT)
    large = read(E / "q03-serial-tensors/observations-d35b.json")
    small = read(E / "q03-automatic-layer/observations-d35b.json")
    assert proof["readback_head"] == large["head"] == small["head"]
    rows = proof["runs"]
    for old, new in zip(read(PREVIOUS)["runs"], rows, strict=True):
        assert old["tensor_job"] != new["tensor_job"]
        assert dict(old, tensor_job=new["tensor_job"]) == new
    for old, new in zip(read(LAST)["runs"], rows, strict=True):
        assert old["tensor_job"] != new["tensor_job"]
        assert dict(old, tensor_job=new["tensor_job"]) == new
    assert len(rows) == 10
    assert {r["group"] for r in rows} == {f"{kind}4{v}" for v in range(10, 15) for kind in ("a", "p")}
    assert len({r[k] for r in rows for k in ("render_job", "tensor_job")}) == 20
    for item in rows:
        key = item["group"]
        solid = key.startswith("p")
        source = large if solid else small
        tensor, = [r for r in source["runs"] if r["job"] == item["tensor_job"]]
        assert tensor["npz_sha256"] == item["tensor_npz_sha256"]
        assert tensor["ordered_ids_i64le_sha256"] == item["ids_i64le_sha256"]
        assert tensor["mask_policy"]["excluded"] == item["excluded"] == (614 if solid else 0)
        assert item["active"] == tensor["active"] == (5050 if solid else 75)
        assert item["averaging"] == "none" and item["layer"] == (None if solid else tensor["parameters"]["native_sampling"])
        assert item["quantity"] == ("von_mises" if solid or key == "a414" else "stress_x")
        assert item["version"] == tensor["version"] == "4." + key[2:] + ".0.1"
        if key.endswith("414"):
            # The clean replay changed job IDs. The earlier independent 4.14 PNG and tables were byte-identical.
            assert item["source_receipt"] == "q02-window-fringe/observations-d14.json"
            assert item["source_receipt_sha256_lf"] == "94f0044b1d01d15f65a0abeab1df35a71139eef47552e8c826b8617dc97f203e"
            prior = E / "q02-window-fringe/observations.json"
            assert digest(prior) == proof["references"]["historical_window"]
            frame = read(prior)["cases"]["solid" if solid else "uq-out"]
            assert item["render_job"] != frame["runs"]["compact"]["render"]
            assert item["png_sha256"] == frame["png"] and item["native_csv_sha256"] == frame["native_csv"]
            assert item["readback"] == frame["legend"]
        else:
            record = E / item["source_receipt"]
            assert digest(record) == item["source_receipt_sha256_lf"]
            frame, = [r for r in read(record)["runs"] if r["jobs"]["render"] == item["render_job"]]
            assert frame["file_version"] == item["version"]
            assert item["png_sha256"] == frame["sha256"]["fringe.png"]
            assert item["native_csv_sha256"] == frame["sha256"]["native.csv"]
            assert item["readback"] == frame["image"]
        assert frame["family_sha256"] == item["family_sha256"] == tensor["family_sha256"]
        assert frame["state"] == item["state"] == tensor["parameters"]["state"]
        assert frame["time"] == item["time"] == tensor["time"]
        reading, values = item["readback"], item["extrema"]
        limits = {reading["min_id"]: values["low"], reading["max_id"]: values["high"]}
        assert len(reading["ticks"]) == 11
        assert not compare(reading, time=item["time"], values=limits, quantity=item["quantity"])
        if solid:
            assert (reading["min_id"], reading["max_id"]) == (305, 1722)
            assert item["max_abs_error"] == 2.5787504284724427e-09
        elif key == "a414":
            assert item["max_abs_error"] == 2.745618105093328e-08
        else:
            assert item["q03_scalar_f64le_sha256"] == item["q02_scalar_f64le_sha256"]
            assert item["max_abs_error"] == 0
