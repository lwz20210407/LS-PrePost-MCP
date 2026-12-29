"""A09: physical output identity, partial cases and repeated resume of signed velocity edits."""

import csv
import hashlib
import io
import json
import re
import subprocess
from pathlib import Path
from xml.etree import ElementTree

import pytest

from ls_prepost_mcp.automation.sweeps import _plot

ROOT = Path(__file__).resolve().parents[1]
DIR = ROOT / "docs/decisions/evidence/a09-signed-velocity"
DATA = json.loads((DIR / "observations.json").read_bytes())
REPO = "jesuscastellano95-max/LS-DYNA-FEM-Portfolio"
COMMIT = "5a801b05d653b88829b6921683c5ce296ddc3138"
ERROR = "ValueError: No matching part velocity card"


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def lf(path):
    return path.read_bytes().replace(b"\r\n", b"\n")


def test_host_run_inputs_and_distinct_job_receipts():
    raw = lf(DIR / "observations.json")
    assert sha(raw) == "ba553f84b47329e91bd01462175712dbdf27c5e6f3c29324f38b1b98ac9cb7e2"
    assert not re.search(rb'(?i)(?:[a-z]:\\|\\\\|PythonWoking|APPDATA)', raw)
    assert DATA["task"] == "A09" and not DATA["native"] and not DATA["solver"]
    assert DATA["backend"] == "keyword" and DATA["workers"] == 1 and DATA["recipe"] == "part_velocity_z"
    assert DATA["raw_files"] == 60 and DATA["summary_schema"] == 2 and DATA["audit_mode"] == "isolated_stdlib"
    records = DATA["records"]
    assert set(records) == {"ball", "bird"}
    ids = [r["parent"] for r in records.values()]
    ids.extend(c["job"] for r in records.values() for c in r["checks"] if c["status"] == "succeeded")
    assert len(set(ids)) == len(ids) == 10 and all(re.fullmatch("[0-9a-f]{32}", job) for job in ids)
    assert len({c["case"] for r in records.values() for c in r["checks"]}) == 10
    assert len({c["receipt"] for r in records.values() for c in r["checks"] if "receipt" in c}) == 8


def test_signed_velocity_capture_uses_the_recorded_product_and_test_blobs():
    def git(*args, stdin=None):
        return subprocess.check_output(["git", *args], cwd=ROOT, input=stdin, timeout=40)

    ref = DATA["head"]
    assert ref == "ac0032ef9c150d93397ac839c71ffc1e3eca97bd"
    assert DATA["tree"] == "b77cbf08fe1f0ac16a634a42beba4bbe55911771"
    sources = DATA["products"]
    assert len(sources) == 64
    assert {"src/ls_prepost_mcp/automation/sweeps.py", "src/ls_prepost_mcp/automation/velocity_sweep.py",
            "tests/test_sweep_csv_trace.py", "tests/test_sweep_velocity_alignment.py"} <= sources.keys()
    if git("rev-parse", "--is-shallow-repository").strip() == b"true":
        pytest.skip("The recorded tree requires a full Git checkout")
    assert git("rev-parse", ref + "^{tree}").decode().strip() == DATA["tree"]
    query = "".join(f"{ref}:{key}\n" for key in sources).encode()
    stream = io.BytesIO(git("cat-file", "--batch", stdin=query))
    for name, checksum in sources.items():
        _, kind, size = stream.readline().split()
        assert kind == b"blob" and sha(stream.read(int(size)).replace(b"\r\n", b"\n")) == checksum, name
        assert stream.read(1) == b"\n"
    assert not stream.read()


@pytest.mark.parametrize("key", ["ball", "bird"])
def test_partial_work_resumes_in_a_second_profile_without_another_edit(key):
    steps = DATA["records"][key]["steps"]
    first, resumed, repeated = steps
    assert [s["profile"] for s in steps] == ["full", "compact", "full"]
    assert [s["status"] for s in steps] == ["partial"] * 3
    assert [s["files"] for s in steps] == [12, 18, 18]
    assert [s["retained"] for s in steps] == [0, 8, 14]
    assert first["counts"] == {"succeeded": 2, "failed": 1, "pending": 2}
    assert resumed["counts"] == repeated["counts"] == {"succeeded": 4, "failed": 1}
    for field in ("request", "response", "inventory", "csv", "svg"):
        assert re.fullmatch("[a-f0-9]{64}", resumed[field])
        assert first[field] != resumed[field] == repeated[field]


@pytest.mark.parametrize(("key", "name", "line", "offset", "original", "fingerprint"), [
    ("ball", "ball_impact_plate.k", 17655, 1288270, -20.0,
     "8026b1db9aab4fbb8a890337e6aa64d9fce977346d428451d0ac4f57a6a8da63"),
    ("bird", "03_Bird_Strike_Simulation.k", 5846, 430182, 2.5,
     "71679533787b4631acbe1bedecf7c4cca22c3d96da6a0317fccc9c2883f7ce00"),
])
def test_manifest_csv_and_chart_keep_signed_values_and_the_failed_middle_case(
        key, name, line, offset, original, fingerprint):
    run = DATA["records"][key]
    source = run["source"]
    assert source["repo"] == REPO and source["commit"] == COMMIT and source["sha256"] == fingerprint
    assert source["url"] == f"https://github.com/{REPO}/blob/{COMMIT}/{source['path']}"
    assert Path(source["path"]).name == name and source["size"] > offset + 10
    assert run["target_line"] == line and run["target_offset"] == offset and run["original_vz"] == original
    raw = lf(DIR / (key + "-summary.csv"))
    assert sha(raw.replace(b"\n", b"\r\n")) == run["steps"][-1]["csv"]
    rows = list(csv.DictReader(io.StringIO(raw.decode()), strict=True))
    points = []
    for i, (row, measure, label, gain) in enumerate(zip(
            rows, run["checks"], ("v50", "v75", "missing", "v100", "v125"), (.5, .75, .6, 1., 1.25), strict=True)):
        value = gain * original
        assert row["id"] == measure["id"] == label and float(row["vz"]) == measure["vz"] == value
        assert row["plan_sha256"] == run["plan"] and row["model_sha256"] == fingerprint
        assert int(row["part_id"]) == measure["part_id"] == (999 if i == 2 else 2)
        assert row["status"] == measure["status"]
        points.append({"id": label, "status": measure["status"]})
        if i == 2:
            assert measure["status"] == "failed" and row["error"] == measure["error"] == ERROR
            assert "job" not in measure and "receipt" not in measure
            assert all(not row[field] for field in ("written_vz", "job_id", "line", "edited_file",
                                                    "artifact", "sha256", "edited_sha256", "files_sha256"))
            continue
        assert measure["status"] == "succeeded" and not row["error"]
        assert float(measure["text"]) == measure["written_vz"] == float(row["written_vz"]) == value
        assert len(measure["text"]) == 10 and int(row["line"]) == line
        assert row["job_id"] == measure["job"]
        assert row["artifact"] == row["edited_file"] == f"c{i:02}/jobs/{measure['job']}/deck/{name}"
        assert row["edited_sha256"] == row["sha256"] == measure["sha256"]
        assert (row["sha256"] == fingerprint) == (gain == 1.)
        files = sha(json.dumps({name: row["sha256"]}, sort_keys=True).encode())
        assert row["files_sha256"] == measure["files_sha256"] == files
        points[-1]["values"] = {"written_vz": value}
    svg = lf(DIR / (key + "-velocity.svg"))
    assert svg == _plot(points, velocity=True) and sha(svg) == run["steps"][-1]["svg"]
    image = ElementTree.fromstring(svg)
    circles = image.findall(".//{*}circle")
    assert [float(c.get("cx")) for c in circles] == [100, 295, 685, 880]
    links = [e.get("d") for e in image.findall(".//{*}path") if "L" in e.get("d")]
    xy = [c.get("cx") + " " + c.get("cy") for c in circles]
    assert links == [f"M{xy[i]}L{xy[i + 1]}" for i in (0, 2)]
