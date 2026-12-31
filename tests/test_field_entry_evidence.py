"""Real Q02 renders are checked against selected Q03 tensor rows and native display labels."""
import json
import math
from pathlib import Path

from examples.workflows import layer_evidence as layers

DATA = Path(__file__).resolve().parents[1] / "docs/decisions/evidence/q02-field-entry/receipts.json"


def test_field_entry_matrix_and_caption_identities():
    evidence = json.loads(DATA.read_bytes())
    rows = evidence["successes"]
    assert len({r["render_job_id"] for r in rows}) == len(rows) == 15
    assert sum(r["checked_count"] for r in rows) == 1920
    assert sum(r["display"]["patches"] for r in rows if r["display"]) == 7785
    for r in rows:
        caption = r["labels"]
        assert caption["observed"] == (caption["source"] or None)
        assert caption["png_sha256"] == r["fields"]["fringe.png"]
        assert caption["quantity"] == r["quantity"] == r["controls"]["quantity"]
        assert caption["state"] == r["state"] and len(r["controls"]["ticks"]) == 11
        assert 0 <= r["max_abs_error"] < 2e-8
        if r["requested_time"] is not None:
            assert math.isclose(r["time"] - r["requested_time"], r["time_offset"], abs_tol=1e-12)
        display = r["display"]
        if display:
            assert display["status"] == "succeeded" and display["distinct"] > 0
            assert display["observed"] == display["requested"] == r["averaging"]
            assert display["mismatches"][r["averaging"]] == 0
            assert display["hashes"]["fringe.png"] == r["fields"]["fringe.png"]
        else:
            assert r["averaging"] == "none"
    by_name = {r["name"]: r for r in rows}
    assert by_name["sheet-default-413"]["state"] == 39
    assert by_name["sheet-default-413"]["requested_time"] == 38
    assert by_name["sheet-nodal-413"]["averaging"] == "nodal"
    assert by_name["solid-last-413"]["part_id"] == 10
    assert by_name["thickness-413"]["part_id"] == 20
    assert by_name["velocity-413"]["checked_count"] == 15


def test_all_mapped_render_jobs_share_tensor_scope():
    evidence = json.loads(DATA.read_bytes())
    records = layers.index()
    checks = set()
    for r in evidence["successes"]:
        if not r["name"].startswith("map-"):
            continue
        caption = r["labels"]
        match = r["tensor_match"]
        key = (caption["family_sha256"], caption["file_version"], r["state"], r["part_id"], r["layer"])
        proof = records[key]
        assert match["evidence_sha256_lf"] == layers.SHA256_LF
        assert match["tensor_probe"] == proof["tensor_probe"]
        assert match["tensor_job_id"] == proof["job_id"]
        assert r["stored_point"] == match["matched_point"] == proof["stored_point"]
        assert r["checked_count"] == match["active"] == len(proof["selected_user_ids"])
        assert r["time"] == proof["time"]
        checks.add((caption["file_version"], r["layer"], r["stored_point"]))
    versions = {f"4.{n}.0.1" for n in range(10, 14)}
    assert checks == {(v, layer, point) for v in versions for layer, point in (("mid", 1), ("outer", 5))}
    rejected = evidence["known_mismatch"]
    assert len(rejected) == 4 and {r["version"] for r in rejected} == versions
    assert all(r["point"] == 3 and r["measured"] == 5 and not r["output_created"] for r in rejected)
    assert evidence["earlier_rejection"]["first_mismatch"] == 17
    assert not evidence["earlier_rejection"]["delivery"]
