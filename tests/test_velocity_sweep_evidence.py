"""Offline review of four signed, nine-row, host-only A09 runs on a public two-file model."""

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
REFRESH = ARCHIVE / "a09-part-velocity-refresh"
ORIGINAL = json.loads((HERE / "observations.json").read_bytes())
REPLAY = json.loads((REFRESH / "observations.json").read_bytes())
RESUME = ARCHIVE / "a09-velocity-resume"
CHALLENGES = json.loads((RESUME / "observations.json").read_bytes())
RESUME_V2 = RESUME / "schema2"
LATEST = json.loads((RESUME_V2 / "observations.json").read_bytes())
CAPTURES = pytest.mark.parametrize(
    "data", [ORIGINAL, REPLAY, CHALLENGES, LATEST], ids=["original", "replay", "resume", "schema2"]
)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def lf(path):
    return path.read_bytes().replace(b"\r\n", b"\n")


@CAPTURES
def test_pinned_keyword_inputs_and_source_scope(data):
    if data is ORIGINAL:
        raw = lf(HERE / "observations.json")
        assert sha(raw) == "09c081172007515574452eb8806e963c33922b679ed10d5694723f4122918292"
        assert data["source_head"] == "28a911eff61df31a071fc56dd2dd4b21bf409e97"
        assert data["tree"] == "112f4b8a49984c8589b6c4d49172ceb75af18486"
        assert len(data["products"]) == 57
    elif data is REPLAY:
        raw = lf(REFRESH / "observations.json")
        assert sha(raw) == "fa29700ab15f90eea8c0ae0891ea6f974389414d461fac74167cd515dd303648"
        assert data["source_head"] == "426616d8770b2c9db0ccd2f9e13104891230b436"
        assert data["tree"] == "84fa9528b71db30271b98daa337c49fe61ac10dc"
        assert len(data["products"]) == 61
    elif data is CHALLENGES:
        raw = lf(RESUME / "observations.json")
        assert sha(raw) == "a5a993ff7cee2ec6254b1a2bb5aec79b10401054a259d99ccbb68cae05bd57be"
        assert data["source_head"] == "ee5d35c810e1eec60c47a9795940f082dfe33741"
        assert data["tree"] == "887b47436ef1bd6127a2e9150dc469e8d9575bd4"
        assert len(data["products"]) == 61
    else:
        raw = lf(RESUME_V2 / "observations.json")
        assert data is LATEST
        assert sha(raw) == "b057d534bd6c18ca5e3ac06f8a170a2a3e5ee38029dcb3b0f60d2ab9cd008d91"
        assert data["source_head"] == "ac0032ef9c150d93397ac839c71ffc1e3eca97bd"
        assert data["tree"] == "b77cbf08fe1f0ac16a634a42beba4bbe55911771"
        assert len(data["products"]) == 61
    assert not re.search(rb"(?i)(?:[a-z]:[\\/]|\\\\|PythonWoking|APPDATA)", raw)
    assert data["task"] == "A09" and data["source_clean"] and not data["task_status_changed"]
    assert data["backend"] == "keyword" and data["recipe"] == "part_velocity_z" and data["workers"] == 1
    assert not data["native"] and not data["solver"] and data["audit_mode"] == "isolated_stdlib"
    assert data["raw_files"] == (88 if data is CHALLENGES or data is LATEST else 57)
    prior = json.loads((ARCHIVE / "a09-tube-speed/observations.json").read_bytes())
    assert prior["case"] == data["source_model"] == "extra-keyword-014"
    assert data["original"] == {Path(item["path"]).name: item["sha256"] for item in prior["sources"]}
    assert prior["part_id"] == 1 and prior["styp"] == 2 and prior["original_vz_mm_s"] == -10000


@CAPTURES
def test_measurement_binds_original_source_objects(data):
    def git(*args, data=None):
        return subprocess.check_output(["git", *args], cwd=ROOT, input=data, timeout=35)

    if git("rev-parse", "--is-shallow-repository").strip() == b"true":
        pytest.skip("Original source objects require a full checkout")
    ref = data["source_head"]
    assert git("rev-parse", ref + "^{tree}").decode().strip() == data["tree"]
    assert {"src/ls_prepost_mcp/automation/" + name for name in
            ("sweeps.py", "velocity_sweep.py", "sweep_receipts.py")} <= data["products"].keys()
    request = "".join(f"{ref}:{name}\n" for name in data["products"]).encode("utf8")
    stream = io.BytesIO(git("cat-file", "--batch", data=request))
    for name, digest in data["products"].items():
        _, kind, size = stream.readline().split()
        assert kind == b"blob" and sha(stream.read(int(size)).replace(b"\r\n", b"\n")) == digest, name
        assert stream.read(1) == b"\n"
    assert not stream.read()


@CAPTURES
def test_sweep_profiles_resume_without_replacing_existing_keyword_decks(data):
    steps = data["steps"]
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


@CAPTURES
def test_kfile_summary_and_signed_plot_recreated_from_recovered_cases(data):
    folder = HERE if data is ORIGINAL else REFRESH if data is REPLAY else RESUME
    if data is LATEST:
        folder = RESUME_V2
    raw = lf(folder / "summary.csv")
    assert sha(raw.replace(b"\n", b"\r\n")) == data["steps"][-1]["summary"]
    rows = list(csv.DictReader(io.StringIO(raw.decode("utf8")), strict=True))
    assert len(rows) == len(data["checks"]) == len({r["job_id"] for r in rows}) == 9
    assert len({r["sha256"] for r in rows}) == 9
    inputs, points = [], []
    for i, (row, check) in enumerate(zip(rows, data["checks"], strict=True)):
        speed = 600 + 50 * i
        vz = -1000 * speed
        spec = dict(id=f"shot_{speed}", parameters=dict(part_id=1, vz=vz))
        inputs.append(spec)
        points.append(dict(**spec, status="succeeded", values=dict(written_vz=float(vz))))
        assert row["id"] == check["id"] == spec["id"]
        if data is LATEST:
            assert row["error"] == ""
        else:
            assert "error" not in row
        assert row["job_id"] == check["job"] and row["status"] == "succeeded"
        assert row["part_id"] == "1" and row["line"] == "102" and check["speed_m_s"] == speed
        assert int(row["vz"]) == float(row["written_vz"]) == check["vz_mm_s"] == vz
        assert row["artifact"] == row["edited_file"] == f"c{i:02}/jobs/{check['job']}/deck/crash.k"
        assert row["model_sha256"] == data["original"]["crash.k"] and row["plan_sha256"] == data["plan_sha256"]
        assert row["sha256"] == row["edited_sha256"] == check["main"]
        assert check["mesh"] == data["original"]["mesh_tube.k"]
        files = {"crash.k": check["main"], "mesh_tube.k": check["mesh"]}
        assert row["files_sha256"] == sha(json.dumps(files, sort_keys=True).encode("utf8"))
    assert sha((json.dumps(inputs, indent=2) + "\n").encode("utf8")) == data["case_table"]
    chart = lf(HERE / "velocity.svg")
    assert chart == _plot(points, velocity=True)
    assert sha(chart) == data["steps"][-1]["chart"]


def test_new_sweep_reproduces_each_edited_file_without_reusing_job_evidence():
    for key in ("original", "source_model", "producer", "case_table"):
        assert ORIGINAL[key] == REPLAY[key]
    for key in ("parent", "plan_sha256", "observations_sha256", "raw_inventory", "audit"):
        assert ORIGINAL[key] != REPLAY[key]
    assert ORIGINAL["products"].keys() < REPLAY["products"].keys()
    changed = {path for path, value in ORIGINAL["products"].items() if REPLAY["products"][path] != value}
    assert len(changed) == 23
    assert {"src/ls_prepost_mcp/automation/" + name for name in ("sweeps.py", "velocity_sweep.py")} <= changed
    for key in ("job", "case", "receipt"):
        assert len({row[key] for run in (ORIGINAL, REPLAY) for row in run["checks"]}) == 18
    for old, new in zip(ORIGINAL["checks"], REPLAY["checks"], strict=True):
        assert all(old[key] == new[key] for key in ("id", "speed_m_s", "vz_mm_s", "main", "mesh"))
    for old, new in zip(ORIGINAL["steps"], REPLAY["steps"], strict=True):
        assert old["chart"] == new["chart"]
        assert old["summary"] != new["summary"] and old["files_sha256"] != new["files_sha256"]


@pytest.mark.parametrize("new", [CHALLENGES, LATEST], ids=["resume", "schema2"])
def test_six_refusals_cover_request_artifacts_receipt_frozen_input_and_aggregate(new):
    shot = new["checks"][0]
    child = f"c00/jobs/{shot['job']}/"
    changes = [
        ("parameter", None, None, "inputs or engine changed"),
        ("velocity", child + "deck/crash.k", shot["main"], "artifact or untouched INCLUDE changed"),
        ("include", child + "deck/mesh_tube.k", shot["mesh"], "artifact or untouched INCLUDE changed"),
        ("child-edit", child + "job.json", shot["receipt"], "job identity mismatch"),
        ("frozen", "inputs/mesh_tube.k", shot["mesh"], "frozen INCLUDE changed"),
        ("summary", "summary.csv", new["steps"][0]["summary"], "aggregate summary.csv"),
    ]
    attempts = new["challenges"]
    assert len(attempts) == len({r["inventory"] for r in attempts}) == 6
    assert len({r["request"] for r in attempts[1:]}) == 1 and attempts[0]["request"] != attempts[1]["request"]
    for item, (label, path, original, message) in zip(attempts, changes, strict=True):
        assert (item["label"], item["path"], item["original"]) == (label, path, original)
        assert item["files"] == 18 and item["new_edits"] == 0
        assert item["inventory"] == item["before"] == item["after"]
        assert item["reason"].startswith("Error executing tool lspp_run_operation: ")
        assert item["expected"] == message and message in item["reason"]
        assert all(re.fullmatch("[0-9a-f]{64}", item[k]) for k in ("inventory", "request", "receipt"))
        if path is None:
            assert item["changed"] is None and item["inventory"] == new["paused_inventory"]
        else:
            assert re.fullmatch("[0-9a-f]{64}", item["changed"]) and item["changed"] != original
            assert item["inventory"] != new["paused_inventory"]
    assert attempts[2]["changed"] == attempts[4]["changed"]


def test_four_velocity_studies_reuse_only_the_declared_inputs_and_edits():
    runs = (ORIGINAL, REPLAY, CHALLENGES, LATEST)
    for key in ("parent", "observations_sha256", "raw_inventory", "audit", "plan_sha256"):
        assert len({record[key] for record in runs}) == 4
    for key in ("receipt", "job", "case"):
        assert len({row[key] for record in runs for row in record["checks"]}) == 36
    assert CHALLENGES["case_table"] == ORIGINAL["case_table"]
    assert CHALLENGES["original"] == ORIGINAL["original"]
    for old, new in zip(ORIGINAL["checks"], CHALLENGES["checks"], strict=True):
        assert all(old[k] == new[k] for k in ("id", "speed_m_s", "vz_mm_s", "main", "mesh"))


def test_changed_velocity_writer_round_trips_the_same_deck_and_refuses_each_corruption():
    old, current = CHALLENGES["products"], LATEST["products"]
    assert old.keys() == current.keys()
    changed = {k.removeprefix("src/ls_prepost_mcp/") for k in old if old[k] != current[k]}
    assert changed == {
        "automation/sweeps.py", "automation/velocity_sweep.py", "compact_server.py",
        "domain/model/geometry.py", "domain/model/loads.py", "domain/model/operations.py",
        "domain/model/references.py", "domain/model/sets.py", "domain/model/tables.py", "domain/model/tree.py",
    }
    for name in ("case_table", "original", "producer"):
        assert LATEST[name] == CHALLENGES[name]
    for a, b in zip(CHALLENGES["checks"], LATEST["checks"], strict=True):
        assert {key for key in a if a[key] != b[key]} == {"job", "case", "receipt"}
    for a, b in zip(CHALLENGES["challenges"], LATEST["challenges"], strict=True):
        assert a["reason"] == b["reason"] and a["request"] != b["request"]
        # Rejections contain only the tool error, with no new job ID.
        assert a["inventory"] != b["inventory"] and a["receipt"] == b["receipt"]
