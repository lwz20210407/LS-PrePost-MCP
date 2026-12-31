"""Frozen results only. Rebuild synthetic native CSV bytes separately from the host example."""
import hashlib
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/decisions/evidence"
A05 = EVIDENCE / "a05-cross-plot/controls.json"
Q06 = EVIDENCE / "q06-section-relation/observations.json"
HEADERS = {
    "displacement": ["A05 synthetic diagnostic tables, no solver,Y-displacement", "Time,999999 ,"],
    "force": ["Section Force,Y-force", "Time,1:Synthetic_Section,"],
    "cross": ["Section Force,Y-force", "Y-displacement,A999999,"],
}


def _sha(content):
    return hashlib.sha256(content).hexdigest()


def _hash(text):
    assert re.fullmatch("[0-9a-f]{64}", text)


def _check_controls(record):
    assert record["schema"] == 1 and record["synthetic"] is True
    for claim in ("original_model", "named_macro_exec", "session_test", "solver_run"):
        assert record[claim] is False
    assert record["source"]["transcription"] == "f0e4784d397f2e824144e5664c53a0e2072323ce024539cb5239def5ef732fda"
    assert record["source"]["body"] == "698cadccb093111142296b53de517face213db31218fab2519a93b64fc922943"
    assert record["source"]["pdf"] == "eafe7881533504a8fe91df01c1cace9ce0a204e672367e9a7b3a432288cf8491"
    assert record["source"]["source"].endswith("/s3v1_Jilka.pdf#page=10")
    assert len({h for pair in record["inputs"] for h in pair}) == 4
    times = [0, .125, .375, .625, 1]
    motion = [0, .25, .75, 1, 1.25]
    forces = [0, 12, -3.5, 8.25, -6]
    combinations = {"axes": {"displacement": (times, motion), "force": (times, forces)},
                    "replay": {"cross": (motion, forces)}, "compiled": {"cross": (motion, forces)},
                    "alternate": {"cross": ([2*d for d in motion], [-2*f for f in forces])}, "load": {}}
    assert record["roles"].keys() == combinations.keys()
    hashes = {}
    for case, tracks in combinations.items():
        assert record["roles"][case].keys() == tracks.keys()
        hashes[case] = {}
        for name, (x, y) in tracks.items():
            observed = record["roles"][case][name]
            pairs = list(zip(x, y, strict=True))
            assert observed["pairs"] == [list(p) for p in pairs]
            assert observed["headers"][0] == HEADERS[name][0].rsplit(",", 1)
            assert observed["headers"][1] == [s.strip() for s in HEADERS[name][1].split(",")[:2]]
            content = [*HEADERS[name], *(f"{a:20.10e},{b:20.10e}," for a, b in pairs)]
            sha = _sha(("\r\n".join(content)+"\r\n").encode("ascii"))
            assert observed["sha256"] == sha
            hashes[case][name] = sha
    assert [r["version"] for r in record["runs"]] == ["4.10", "4.11", "4.12", "4.13"]
    assert len({r["engine_sha256"] for r in record["runs"]}) == 4
    assert len({c["flags_sha256"] for r in record["runs"] for c in r["cases"]}) == 20
    for run in record["runs"]:
        _hash(run["engine_sha256"])
        assert [c["case"] for c in run["cases"]] == list(combinations)
        assert len({c["config_sha256"] for c in run["cases"]}) == 1
        for c in run["cases"]:
            assert c["file_version"].startswith(run["version"]+".") and c["pid"] > 0
            for k in ("process_sha256", "flags_sha256", "messages_sha256", "config_sha256", "start_sha256"):
                _hash(c[k])
            assert c["body_lines"] == {"axes": 4, "load": 0}.get(c["case"], 8)
            assert c["closed_plot_control"] is (c["case"] == "load")
            assert c["csv"] == hashes[c["case"]]


def test_transcribed_cross_plot_observations():
    _check_controls(json.loads(A05.read_bytes()))


@pytest.mark.parametrize("change", ["missing", "input", "reversed", "swapped", "axis", "load", "named"])
def test_controls_require_an_observed_and_correctly_labelled_curve(change):
    value = json.loads(A05.read_bytes())
    curve = value["roles"]["replay"]["cross"]
    if change == "missing":
        curve["pairs"].pop()
    elif change == "input":
        value["roles"]["alternate"] = value["roles"]["replay"]
    elif change == "reversed":
        curve["pairs"].reverse()
    elif change == "swapped":
        curve["pairs"][1].reverse()
    elif change == "axis":
        curve["headers"][0][1] = "X-force"
    elif change == "load":
        value["runs"][1]["cases"][-1]["csv"] = {"cross": curve["sha256"]}
    else:
        value["named_macro_exec"] = True
    with pytest.raises(AssertionError):
        _check_controls(value)


def test_host_results_are_separate_and_require_explicit_resampling():
    record = json.loads(Q06.read_bytes())
    assert record["schema"] == 1 and record["native"] is False
    assert record["revision"] == "3dc519cb1d2976313aa48c84b034253353aded2e"
    client = ROOT / "examples/workflows/section_relation.py"
    assert _sha(client.read_bytes().replace(b"\r\n", b"\n")) == record["client_lf_sha256"]
    assert [c["input"] for c in record["cases"]] == ["run0/pendulum", "run1/pendulum", "synthetic"]
    assert len({h for c in record["cases"] for h in c["files"].values()}) == 6
    assert list(record["cases"][2]["files"].values()) == json.loads(A05.read_bytes())["inputs"][0]
    assert len({c["verified_relation"]["artifacts"]["relation.csv"] for c in record["cases"]}) == 3
    jobs = set()
    for c in record["cases"]:
        raw = c["input"] != "synthetic"
        assert (c["node"], c["section"], c["ac_id"]) == ((22626, 1, 33377) if raw else (999999, 1, 0))
        assert c["states"] == ([251, 250] if raw else [5, 5])
        assert c["matching_times"] == (1 if raw else 5)
        series = c["verified_relation"]
        assert series["rows"] == c["states"][1] and series["interpolated"] == (249 if raw else 0)
        assert series["max_interval"] == (.10049 if raw else 0.) and 0 <= series["max_abs_decimal_difference"] < 6e-15
        assert set(series["artifacts"]) == {"relation.csv", "relation.svg"}
        expected = {("exact", 2 if raw else 0)}
        if raw:
            expected.add(("section-linear", 0))
        for profile in ("full", "compact"):
            assert {(j["mode"], j["exit"]) for j in c["jobs"] if j["profile"] == profile} == expected
        for key in ("nodout", "secforc"):
            assert len({j[key]["artifact"] for j in c["jobs"]}) == 1
            for j in c["jobs"]:
                _hash(j[key]["artifact"])
                uid = j[key]["job_id"]
                assert re.fullmatch("[0-9a-f]{32}", uid) and uid not in jobs
                jobs.add(uid)
    assert len(jobs) == 20
