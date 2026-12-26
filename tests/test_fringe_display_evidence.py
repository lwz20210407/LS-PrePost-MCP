"""Check the portable display receipts. No renderer, model or image fixture required."""
import json
from collections import Counter
from pathlib import Path

from ls_prepost_mcp.fringe_presentation import result_name

ROOT = Path(__file__).resolve().parents[1] / "docs/decisions/evidence/q02-fringe-display"
VERSIONS = {f"4.{n}.0.1" for n in range(10, 14)}


def test_model_title_is_bound_to_the_source_and_native_caption():
    doc = json.loads((ROOT / "titles.json").read_bytes())
    names = {"bolt": "Bolted Connection Type b", "projectile": "Projectile Penetrating Plate",
             "solid-int": "50 percent rund", "uqpy": "", "ansys-solid": ""}
    assert len({r["job_id"] for r in doc["runs"]}) == len(doc["runs"]) == 85
    assert Counter(r["labels"]["status"] for r in doc["runs"]) == {
        "named": 48, "empty_source_placeholder": 37,
    }
    for r in doc["runs"]:
        caption = r["labels"]
        assert r["family_sha256"] == doc["sources"][r["case"]]["family_sha256"]
        assert r["file_version"] in VERSIONS
        assert caption["source"] == names[r["case"]]
        assert caption["observed"] == (names[r["case"]] or None)
        assert caption["status"] == ("named" if names[r["case"]] else "empty_source_placeholder")
        assert caption["result_name"] == result_name(r["quantity"])
        assert {names[other] for other in r["refused_wrong_titles"]} == set(names.values()) - {caption["source"]}


def test_averaging_requires_the_right_pixels_even_when_raw_csv_matches():
    doc = json.loads((ROOT / "averaging.json").read_bytes())
    runs = doc["runs"]
    assert len({r["job_id"] for r in runs}) == len(runs) == 23
    assert Counter(r["status"] for r in runs) == {"succeeded": 14, "observed": 4, "rejected": 5}
    assert len({r["hashes"]["native.csv"] for r in runs}) == 1
    mandatory = {(v, token) for v in VERSIONS for token in ("none", "minmax", "nodal", "node")}
    defaults = set()
    for r in runs:
        assert r["family_sha256"] == doc["source"]["family_sha256"]
        assert (r["elements"], r["nodes"], r["state"], r["stored_point"]) == (75, 104, 40, 1)
        assert r["labels"]["result_name"] == "y-stress" and r["layer"] == "mid"
        assert r["patches"] in (1294, 1298) and r["distinct"] in (33, 34)
        assert [k for k, errors in r["mismatches"].items() if not errors] == [r["observed"]]
        if r["command"] is None:
            assert (r["requested"], r["status"]) == ("default", "observed")
            assert r["avg_opt"] == 1 and r["observed"] == "nodal"
            defaults.add(r["file_version"])
            continue
        token = r["command"].split()[-1]
        assert r["command"] == f"range avgfrng {token}"
        if r["avg_opt"] == 0:
            mandatory.remove((r["file_version"], token))
        if token == "nodal":
            assert r["legacy_spelling"] and r["status"] == "rejected" and r["observed"] == "none"
            assert r["mismatches"]["nodal"] in (107, 108)
        else:
            assert not r["legacy_spelling"] and r["status"] == "succeeded"
            assert r["requested"] == r["observed"] == ("nodal" if token == "node" else token)
    assert not mandatory and defaults == VERSIONS
