"""A05, A07, A08. Offline integrity and numerical checks of owned 4.13 native jobs."""

import ast
import hashlib
import json
import math
import subprocess
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID

import pytest
from recording_replay_identity import CURRENT_KEYWORD_L2, OLD_D3PLOT_L2, OLD_KEYWORD_L2

from ls_prepost_mcp.automation.recipes import validate_parameters
from ls_prepost_mcp.automation.recorded_recipes import _convert
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.script_parameters import render_cfile
from ls_prepost_mcp.native_macros import compile_macro
from ls_prepost_mcp.service import Service
from tests.node_history_macro_checks import check_compiler_extension
from tests.recorded_history_checks import check_recorder_extension

ROOT = Path(__file__).resolve().parents[1]
RAW = (ROOT / "docs/decisions/evidence/a07-panel-recording/observations.json").read_bytes()
DATA = json.loads(RAW)
RECORDER = "src/ls_prepost_mcp/automation/recorded_recipes.py"
COMPILER = "src/ls_prepost_mcp/native_macros.py"
NUMBERS = "src/ls_prepost_mcp/core/script_parameters.py"
ORIGINAL = "574292bc612c9e4a9bc1a85d593f9ff3cf5f8b60"
ORIGINAL_L2 = (ROOT / "tests/data/recording_l2_v1.py.txt").read_bytes().replace(b"\r\n", b"\n")
# The historical GUI runs exercised the original generator. Only host conversion
# and dispatch are tested against this revision of the generator here.
BEFORE_HISTORY_PICK = "9717863c0ab4dc4b6be0be9a2449d92558e21a8e915f1c9d3351cb2c5e78ee9e"
BEFORE_NODE_SUFFIX = "4ad155641335cce11ad7493f8c1b9ef44871b9e6a146dc135d07899e98f35140"
CURRENT_COMPILER = "e8ecf63b59fd4af765a3cf0c30c7f2a40fbb0da8ae2528423f2eaa293d58009e"
CURRENT_NUMBERS = "3cb4a172552eb983c7fce26012d0a4840501ff97606346cde81e3a3758361639"
MODEL = (ROOT / "examples/native/part_sets/panels.k").read_bytes().replace(b"\r\n", b"\n")
RECORDING = (
    b"top\r\nshad\r\nmeasure axes set 0\r\nmeasure scalefactor 1\r\n"
    b"measure dist N11 N23\r\nmeasure dist N37 N11\r\n"
)
SOURCE = """*lsprepost macro command file
*macro begin unused
measure dist N23 N37
*macro end
*macro begin inspect
parameter mstart 11
parameter mend 23
parameter mlabel "panel original"
measure axes set 0
measure scalefactor 1
measure dist N&mstart N&{mend}
*macro end
"""


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def assert_distance(row, start, end):
    # Independent six-node fixture, without reading stored expected values from the job.
    points = {11: (-1, 0, 2), 23: (0, 0, 2), 37: (0, 1, 2), 41: (-1, 1, 2), 53: (1, 0, 2), 67: (1, 1, 2)}
    delta = [b - a for a, b in zip(points[start], points[end], strict=True)]
    assert [row[k] for k in ("dx", "dy", "dz")] == delta
    assert math.isclose(row["distance"], math.dist(points[start], points[end]), rel_tol=1e-5)


def test_original_generator_and_skeleton_match_the_recorded_revision():
    shallow = subprocess.run(["git", "rev-parse", "--is-shallow-repository"], cwd=ROOT,
                             capture_output=True, text=True, timeout=15)
    if shallow.returncode or shallow.stdout.strip() == "true":
        pytest.skip("Historical generator source needs complete Git history")
    original = subprocess.check_output(["git", "show", f"{ORIGINAL}:{RECORDER}"], cwd=ROOT, timeout=15)
    assert sha(original.replace(b"\r\n", b"\n")) == DATA["source_sha256_lf"][RECORDER]
    compiler = subprocess.check_output(["git", "show", f"{ORIGINAL}:{COMPILER}"], cwd=ROOT, timeout=15)
    assert sha(compiler.replace(b"\r\n", b"\n")) == DATA["source_sha256_lf"][COMPILER]
    before_selector = subprocess.check_output(
        ["git", "show", f"5dc9a4569e993ccbe74bd2fb211d608314b02b72:{COMPILER}"], cwd=ROOT, timeout=15
    )
    assert sha(before_selector.replace(b"\r\n", b"\n")) == BEFORE_NODE_SUFFIX
    previous = subprocess.check_output(
        ["git", "show", f"96193f8e751803798e18cda395880a4608af084b:{RECORDER}"], cwd=ROOT, timeout=15
    )
    assert sha(previous.replace(b"\r\n", b"\n")) == "9abafaae29eaba9dd922704ad62d5df0b571551d36f75b032d6a00e9628f094e"
    cr_fix = subprocess.check_output(
        ["git", "show", f"bc6b9683a7d497ff2f9b4b0baee64941e40468e5:{RECORDER}"], cwd=ROOT, timeout=15
    )
    assert sha(cr_fix.replace(b"\r\n", b"\n")) == "fa37534baac4a7391c18fb6da0d5e396585a88ae99e2a58ec959d3b202376053"
    before_numeric_fix = {
        RECORDER: "a1b58c14fa77b556a76b9235dcbfb43c2a261b7de833e0a24f08bca1ef7cbf6b",
        COMPILER: "cbb465c0ee290aa0b7dccf3bed6dc4d257c17f874ebc2ef55392251fd4873000",
        NUMBERS: "2eec8f194d422391b070d83fee2ef0d72c924bac87fc4b094284cc388120eeb6",
    }
    for name, expected in before_numeric_fix.items():
        previous = subprocess.check_output(
            ["git", "show", f"c40b085a20d505a2c4aff93dad832347ebdf5f73:{name}"], cwd=ROOT, timeout=15
        )
        assert sha(previous.replace(b"\r\n", b"\n")) == expected
    skeleton, = [node.value for node in ast.parse(original).body
                 if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "L2"]
    assert ast.literal_eval(skeleton).encode() == ORIGINAL_L2
    prior = subprocess.check_output(
        ["git", "show", f"97f83b905d349531c569ebd2d4477267d9933a98:{RECORDER}"], cwd=ROOT, timeout=15
    )
    assert sha(prior.replace(b"\r\n", b"\n")) == "9117297f9e59ca7751364b1b63d76becb9ae97be9b997aaf840c9b1982b05c22"
    prior_compiler = subprocess.check_output(
        ["git", "show", f"bbd99685d45173795822b1aff599f5c12858c045:{COMPILER}"], cwd=ROOT, timeout=15
    )
    assert sha(prior_compiler.replace(b"\r\n", b"\n")) == "f35c65706c60f10a682aaa38a06dfdac1671f1a472851e1d2ab4ec7b80bf0ef8"
    before, = [ast.literal_eval(node.value) for node in ast.parse(prior).body
               if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "L2_TEMPLATE"]
    assert sha(before.replace("{input_mode}", "").encode()) == OLD_KEYWORD_L2
    assert sha(before.replace("{input_mode}", 'file_type="d3plot", ').encode()) == OLD_D3PLOT_L2


def test_actual_jobs_use_one_model_and_distinct_receipts():
    assert sha(RAW.replace(b"\r\n", b"\n")) == "05dc2c12462226a6f07afb2975c82749f9103ad50ec86dc19b552440be6d856b"
    assert DATA["version"] == "4.13.0.1"
    assert DATA["executable_sha256"] == "ce76fdf75a2f14c0a3e94964809ddd178934d04381f7f31e1e1eb05592bd5414"
    assert sha(MODEL) == DATA["model_sha256_lf"]
    assert sha(MODEL.replace(b"\n", b"\r\n")) == DATA["model_sha256"]
    assert DATA["source_sha256_lf"][RECORDER] == "e7abe0e1cf80e7db906ff1f8ffea916ec799e049a987177080462b2189470a7e"
    assert DATA["source_sha256_lf"][COMPILER] == "a43735803d757b843e1929b53285acf42dd526336ed621cd1ec71b29bc022eec"
    current = {**DATA["source_sha256_lf"], RECORDER: BEFORE_HISTORY_PICK, COMPILER: CURRENT_COMPILER,
               NUMBERS: CURRENT_NUMBERS}
    for path, digest in current.items():
        if path == RECORDER:
            check_recorder_extension(path, digest)
            continue
        if path == COMPILER:
            check_compiler_extension(path, digest)
            continue
        assert sha((ROOT / path).read_bytes().replace(b"\r\n", b"\n")) == digest
    cap, session = DATA["recording"], DATA["session"]
    assert cap["session_id"] == session["session_id"]
    assert (session["engine_transport"], session["state"], session["process_alive"]) == (
        "win32",
        "closed",
        False,
    )
    jobs = DATA["macro"] + DATA["recipe"] + cap["trials"] + cap["conversions"]
    assert len(jobs) == len({row["job_id"] for row in jobs}) == 9


def test_current_compiler_prepares_exact_bytes_used_by_both_recorded_transports(tmp_path):
    prepared = Service(Settings(tmp_path)).prepare_native_program(
        "macro", code=SOURCE, macro_name="inspect", parameters=dict(mend=37, mlabel="panel bound")
    )
    assert prepared["status"] == "prepared"
    folder = Path(prepared["job_directory"])
    code = (folder / "program.cfile").read_bytes()
    assert sha(code) == prepared["data"]["sha256"] == prepared["data"]["source_sha256"]
    assert sha((folder / "bound.mac").read_bytes().replace(b"\r\n", b"\n")) == (
        "b8e2022bb0fa5e6572a9c3c3d2e5ef84173a05d3da2bdb6f4df551e2c59fd1a6"
    )
    for row in DATA["macro"]:
        assert row["source_sha256"] == sha((folder / "source.mac").read_bytes().replace(b"\r\n", b"\n"))
        assert row["contract_sha256"] == sha(code)
        assert row["parameters"] == prepared["data"]["native_macro"]["parameters"]


def test_compiled_and_real_panel_paths_remain_distinct():
    for key, end in [("macro", 37), ("recipe", 53)]:
        batch, session = DATA[key]
        assert (batch["context"], session["context"]) == ("batch", "session")
        assert batch["contract_sha256"] == session["contract_sha256"]
        assert batch["measurements"] == session["measurements"]
        assert_distance(*batch["measurements"], 11, end)
    for row in DATA["macro"]:
        assert row["transport"] == "compiled_cfile" and row["source_sha256"] == sha(SOURCE.encode())
        assert row["parameters"] == dict(mstart=11, mend=37, mlabel="panel bound")
        code, _, meta = compile_macro(SOURCE, dict(mend=37, mlabel="panel bound"), "inspect")
        assert row["parameters"] == meta["parameters"] and row["selected"] == meta["name"] == "inspect"
        assert row["blocks"] == meta["available_macros"] == ["unused", "inspect"]
        assert "measure dist N11 N37" in code and "measure dist N23 N37" not in code
    failed, passed = DATA["panel"]["e1"], DATA["panel"]["e2"]
    assert failed["status"] == "rejected" and "not open" in failed["reason"]
    assert "output_sha256" not in failed and failed["output"] == "absolute"
    assert passed["status"] == "succeeded" and passed["output"] == "selected.k"
    assert (passed["checked_nodes"], passed["checked_shells"]) == (6, 2)
    assert failed["correlated_receipt_sha256"] != passed["correlated_receipt_sha256"]
    for row in (failed, passed):
        assert row["model_sha256"] == DATA["model_sha256"]
        assert row["source_sha256"] != row["instrumented_mac_sha256"]
        assert row["controls"] == dict(listbox=10609, exec_button=10615)
        assert row["blocks"] == ["M0Export", "ZUnused"] and row["selected"] == "M0Export"
        assert_distance(*row["measurements"], 11, 37)


def test_reconstruct_recording_and_reviewed_candidates_without_native(tmp_path, monkeypatch):
    cap = DATA["recording"]
    assert cap["managed_steps"] == 0 and cap["native_bytes"] == len(RECORDING) == 98
    assert cap["source_sha256"] == sha(RECORDING)
    service = Service(Settings(tmp_path))
    for expected in cap["conversions"]:
        extra = expected["label"] == "unknown"
        raw = RECORDING + (b"genselect clear\r\n" if extra else b"")
        template, schema, audit = _convert(raw, None)
        assert audit["removed_view_lines"] == expected["removed_view_lines"] == [1, 2]
        assert audit["unverified_lines"] == expected["unverified_lines"] == ([7] if extra else [])
        assert audit["bindings"] == expected["bindings"] == [
            dict(line=5, field=k, name=k) for k in ("start_id", "end_id")
        ]
        assert render_cfile(template, validate_parameters(schema, {})).encode() == raw[11:]
        # The candidate name and ID are part of both the frozen YAML and review digest.
        fixed = UUID(hex=expected["job_id"])
        monkeypatch.setattr("ls_prepost_mcp.jobs.uuid", SimpleNamespace(uuid4=lambda: fixed))
        path = tmp_path / ("unknown.cfile" if extra else "native.cfile")
        path.write_bytes(raw)
        result = service.record_to_recipe(str(path), expected_counts={"nodes": 6, "elements": 2})
        assert result["data"]["executed"] is False and result["data"]["replay_status"] == "unverified"
        assert result["data"]["review_sha256"] == expected["review_sha256"]
        artifacts = {Path(a["path"]).name: a["sha256"] for a in result["artifacts"]}
        assert len(artifacts) == len(result["artifacts"]) == 5
        assert artifacts["test_recording_l2.py"] == CURRENT_KEYWORD_L2
        assert {**artifacts, "test_recording_l2.py": sha(ORIGINAL_L2)} == expected["artifact_sha256"]


def test_raw_command_replay_uses_the_recorded_parameters_and_second_control():
    cap = DATA["recording"]
    trials = cap["trials"]
    reviews = {c["label"]: c["review_sha256"] for c in cap["conversions"]}
    assert set(reviews) == {"captured", "unknown"}
    assert len({t["process_id"] for t in trials}) == len({t["contract_sha256"] for t in trials}) == 3
    for row, (a, b), unknown in zip(trials, [(11, 23), (37, 53), (53, 41)], [False, False, True], strict=True):
        assert row["parameters"] == dict(start_id=a, end_id=b)
        assert row["context"] == "batch" and row["native_returncode"] == 0
        assert row["review_sha256"] == reviews["unknown" if unknown else "captured"]
        assert row["unknown_echoed"] is unknown
        measured, fixed = row["measurements"]
        assert_distance(measured, a, b)
        assert_distance(fixed, 37, 11)
