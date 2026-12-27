"""Offline review of the signed, nine-row, host-only A09 run on a public two-file model."""

import csv
import hashlib
import io
import json
import re
import subprocess
from datetime import datetime
from pathlib import Path

import pytest

from ls_prepost_mcp.automation.sweeps import _plot

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / "docs/decisions/evidence"
HERE = ARCHIVE / "a09-part-velocity"
DATA = json.loads((HERE / "observations.json").read_bytes())


def sha(data):
    return hashlib.sha256(data).hexdigest()


def lf(path):
    return path.read_bytes().replace(b"\r\n", b"\n")


def test_pinned_keyword_inputs_and_source_scope():
    raw = lf(HERE / "observations.json")
    assert sha(raw) == "09c081172007515574452eb8806e963c33922b679ed10d5694723f4122918292"
    assert not re.search(rb"(?i)(?:[a-z]:[\\/]|\\\\|PythonWoking|APPDATA)", raw)
    assert DATA["source_head"] == "28a911eff61df31a071fc56dd2dd4b21bf409e97"
    assert DATA["tree"] == "112f4b8a49984c8589b6c4d49172ceb75af18486"
    assert DATA["task"] == "A09" and DATA["source_clean"] and not DATA["task_status_changed"]
    assert DATA["backend"] == "keyword" and DATA["recipe"] == "part_velocity_z" and DATA["workers"] == 1
    assert not DATA["native"] and not DATA["solver"] and DATA["audit_mode"] == "isolated_stdlib"
    assert DATA["raw_files"] == 57 and len(DATA["products"]) == 57
    prior = json.loads((ARCHIVE / "a09-tube-speed/observations.json").read_bytes())
    assert prior["case"] == DATA["source_model"] == "extra-keyword-014"
    assert DATA["original"] == {Path(item["path"]).name: item["sha256"] for item in prior["sources"]}
    assert prior["part_id"] == 1 and prior["styp"] == 2 and prior["original_vz_mm_s"] == -10000


def test_measurement_binds_original_source_objects():
    def git(*args, data=None):
        return subprocess.check_output(["git", *args], cwd=ROOT, input=data, timeout=35)

    if git("rev-parse", "--is-shallow-repository").strip() == b"true":
        pytest.skip("Original source objects require a full checkout")
    ref = DATA["source_head"]
    assert git("rev-parse", ref + "^{tree}").decode().strip() == DATA["tree"]
    assert {"src/ls_prepost_mcp/automation/" + name for name in
            ("sweeps.py", "velocity_sweep.py", "sweep_receipts.py")} <= DATA["products"].keys()
    request = "".join(f"{ref}:{name}\n" for name in DATA["products"]).encode("utf8")
    stream = io.BytesIO(git("cat-file", "--batch", data=request))
    for name, digest in DATA["products"].items():
        _, kind, size = stream.readline().split()
        assert kind == b"blob" and sha(stream.read(int(size)).replace(b"\r\n", b"\n")) == digest, name
        assert stream.read(1) == b"\n"
    assert not stream.read()


def test_sweep_profiles_resume_without_replacing_existing_keyword_decks():
    steps = DATA["steps"]
    assert [s["profile"] for s in steps] == ["full", "compact", "full"]
    assert [s["operation"] for s in steps] == ["run_sweep", "lspp_run_operation", "run_sweep"]
    assert [s["status"] for s in steps] == ["partial", "succeeded", "succeeded"]
    assert [s["new_edits"] for s in steps] == [3, 6, 0]
    assert [s["retained"] for s in steps] == [0, 14, 38]
    assert [s["verified_files"] for s in steps] == [14, 38, 38]
    times = [datetime.fromisoformat(s[k]) for s in steps for k in ("started", "finished")]
    assert times == sorted(times) and len(set(times)) == 6
    for key in ("files_sha256", "chart", "summary"):
        assert steps[0][key] != steps[1][key] == steps[2][key]


def test_kfile_summary_and_signed_plot_recreated_from_recovered_cases():
    raw = lf(HERE / "summary.csv")
    assert sha(raw.replace(b"\n", b"\r\n")) == DATA["steps"][-1]["summary"]
    rows = list(csv.DictReader(io.StringIO(raw.decode("utf8")), strict=True))
    assert len(rows) == len(DATA["checks"]) == len({r["job_id"] for r in rows}) == 9
    assert len({r["sha256"] for r in rows}) == 9
    inputs, points = [], []
    for i, (row, check) in enumerate(zip(rows, DATA["checks"], strict=True)):
        speed = 600 + 50 * i
        vz = -1000 * speed
        spec = dict(id=f"shot_{speed}", parameters=dict(part_id=1, vz=vz))
        inputs.append(spec)
        points.append(dict(**spec, status="succeeded", values=dict(written_vz=float(vz))))
        assert row["id"] == check["id"] == spec["id"]
        assert row["job_id"] == check["job"] and row["status"] == "succeeded"
        assert row["part_id"] == "1" and row["line"] == "102" and check["speed_m_s"] == speed
        assert int(row["vz"]) == float(row["written_vz"]) == check["vz_mm_s"] == vz
        assert row["artifact"] == row["edited_file"] == f"c{i:02}/jobs/{check['job']}/deck/crash.k"
        assert row["model_sha256"] == DATA["original"]["crash.k"] and row["plan_sha256"] == DATA["plan_sha256"]
        assert row["sha256"] == row["edited_sha256"] == check["main"]
        assert check["mesh"] == DATA["original"]["mesh_tube.k"]
        files = {"crash.k": check["main"], "mesh_tube.k": check["mesh"]}
        assert row["files_sha256"] == sha(json.dumps(files, sort_keys=True).encode("utf8"))
    assert sha((json.dumps(inputs, indent=2) + "\n").encode("utf8")) == DATA["case_table"]
    chart = lf(HERE / "velocity.svg")
    assert chart == _plot(points, velocity=True)
    assert sha(chart) == DATA["steps"][-1]["chart"]
