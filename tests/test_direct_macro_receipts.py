"""Real stdio run_script(language="macro") in the two execution contexts."""

import hashlib
import json
import math
import subprocess
from datetime import datetime
from pathlib import Path

import pytest

from examples.workflows.macro_panel import _mesh
from examples.workflows.measure_mesh import reference
from examples.workflows.record_to_recipe import measurement_log
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.native.commands import bind_output_paths
from ls_prepost_mcp.service import Service
from tests.node_history_macro_checks import check_compiler_extension
from tests.version_policy_evidence import before_binout_policy

ROOT = Path(__file__).resolve().parents[1]
HERE = ROOT / "docs/decisions/evidence/a05-direct-macro"
RAW = (HERE / "observations.json").read_bytes().replace(b"\r\n", b"\n")
RUN = json.loads(RAW)
BATCH, SESSION = RUN["runs"]
CURRENT = HERE.parent / "a05-compact-session"
SESSION_RAW = (CURRENT / "observations.json").read_bytes().replace(b"\r\n", b"\n")
REFRESH = json.loads(SESSION_RAW)
MEASUREMENTS = pytest.mark.parametrize(
    "row", [*RUN["runs"], *REFRESH["runs"]],
    ids=["batch", "session", "full-batch", "compact-gui"],
)
MAC = ROOT / "examples/native/part_sets/panel.mac"
MODEL = MAC.with_name("panels.k")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def test_two_serial_mcp_macro_requests_enter_bound_cfiles():
    assert digest(RAW) == "417ff4f80ceee56d55f39651c12c2a609a83b6482ded287ebdff688aa0ab1a8e"
    assert RUN["actual_git_revision"] == "c7e5663c553718f81328e42108cf388ac7cf07bf"
    assert RUN["source_files"] == 1180 and RUN["raw"]["n01"]["file_count"] == 157
    assert RUN["file_version"] == "4.13.0.1" and RUN["version_source"] == "file_version_resource"
    assert RUN["private_desktops"] == 1 and RUN["serial_processes"] == 2
    assert RUN["protected_user_settings_unchanged"] and not RUN["automatic_task_promotion"]
    assert RUN["dispatch"] == "run_script macro" and not RUN["native_macro_exec"]
    assert not RUN["whole_file_dispatched"]
    assert [(x["profile"], x["context"], x["transport"], x["status"], x["verified_artifacts"])
            for x in RUN["runs"]] == [
        ("full", "batch", "compiled_cfile", "succeeded", 1),
        ("compact", "session", "compiled_cfile", "succeeded", 1),
    ]
    assert BATCH["launch_mode"] == "c" and not BATCH["graphics"] and BATCH["returncode"] == 0
    assert BATCH["engine_status"] == "unverified"  # Generic engine checks precede MCP output verification.
    assert BATCH["bindings"] == {"mstart": 11, "mend": 37, "dst": "selected.k"}
    assert not BATCH["overrides"]
    assert SESSION["overrides"] == SESSION["bindings"] == {"mstart": 53, "mend": 41, "dst": "diagonal.k"}
    assert SESSION["session_closed"] and SESSION["input_identity_verified"]
    assert SESSION["output_adopted"] and SESSION["active_directory"] == "output_job"
    assert len({x[key] for x in RUN["runs"] for key in ("job", "actual_preparation", "prepared_macro")}) == 6
    timeline = [datetime.fromisoformat(x[k]) for x in RUN["runs"] for k in ("started_at", "finished_at")]
    assert all(a < b for a, b in zip(timeline, timeline[1:]))
    assert all(x["error"] is None and x["counts"] == dict(nodes=6, elements=2, states=1) for x in RUN["runs"])
    assert BATCH["output_sha256"] != SESSION["output_sha256"]  # Generated timestamps differ.


def test_explicit_compact_gui_session_uses_the_same_macro_and_geometry():
    assert digest(SESSION_RAW) == "b3db2bcb9c302f61e166194e1428a05232f51d153da836ac8c1a030b294b6fa4"
    assert REFRESH["actual_git_revision"] == "89cbcc18cd8690277f0d57c24bec17aa853609e3"
    assert REFRESH["tree"] == "83e8b5b0697af9f41b461cd89900068ebf8a78fd"
    assert REFRESH["source_snapshot_sha256"] == "62c3ea926a2637c7e0d4c541c610a42b81ba338dadf4a2bab0dc4bbed359e109"
    assert REFRESH["source_files"] == 1344 and REFRESH["raw"]["n01"]["file_count"] == 161
    assert REFRESH["private_desktops"] == 1 and REFRESH["serial_processes"] == 2
    assert REFRESH["fixed_file_version"] == REFRESH["file_version"] == "4.13.0.1"
    for key in ("source_macro_sha256", "source_model_sha256", "geometry", "output_body_lf_sha256", "selection",
                "dispatch", "native_macro_exec", "whole_file_dispatched", "automatic_task_promotion",
                "protected_user_settings_unchanged", "version_source", "exe_sha256", "config_sha256"):
        assert REFRESH[key] == RUN[key]
    batch, session = REFRESH["runs"]
    assert batch["route"] == {"tool": "run_script", "execution": "batch"}
    assert batch["engine_status"] == "unverified" and batch["returncode"] == 0 and not batch["graphics"]
    assert session["route"]["tool"] == "lspp_run_operation" and session["route"]["execution"] == "gui"
    assert session["route"]["route"] == "session" and session["route"]["rejected"] == "context"
    assert session["session_closed"] and session["input_identity_verified"] and session["output_adopted"]
    assert session["active_directory"] == "output_job"
    assert datetime.fromisoformat(batch["finished_at"]) < datetime.fromisoformat(session["started_at"])
    assert len({x[key] for x in (*RUN["runs"], *REFRESH["runs"])
                for key in ("job", "actual_preparation", "prepared_macro")}) == 12
    for old, current in zip(RUN["runs"], REFRESH["runs"], strict=True):
        assert datetime.fromisoformat(current["started_at"]) < datetime.fromisoformat(current["finished_at"])
        for key in ("context", "profile", "bindings", "overrides", "bound", "bound_sha256", "bundle_sha256",
                    "status", "error", "verified_artifacts", "counts", "program_sha256", "native_trace",
                    "distance_printed", "distance_reference", "delta", "transport"):
            assert old[key] == current[key]


def test_direct_macro_products_belong_to_the_observed_revision():
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=ROOT, timeout=25)

    assert len(RUN["source_lf"]) == 15
    for path in (MAC, MODEL):
        assert digest(path.read_bytes().replace(b"\r\n", b"\n")) == RUN["source_lf"][path.relative_to(ROOT).as_posix()]
    assert len(REFRESH["source_lf"]) == 18
    assert REFRESH["source_lf"].keys() == RUN["source_lf"].keys() | {
        "src/ls_prepost_mcp/operation_registry.py", "src/ls_prepost_mcp/data/operations.json",
        "src/ls_prepost_mcp/native/versions.py",
    }
    for path, expected in REFRESH["source_lf"].items():
        if path == "src/ls_prepost_mcp/native_macros.py":
            check_compiler_extension(path, expected)
            continue
        assert digest(before_binout_policy(ROOT / path)) == expected, path
    if git("rev-parse", "--is-shallow-repository").strip() == b"true":
        pytest.skip("Historical source verification needs a complete checkout")
    for record in (RUN, REFRESH):
        revision = record["actual_git_revision"]
        assert git("rev-parse", revision + "^{tree}").decode().strip() == record["tree"]
        for path, expected in record["source_lf"].items():
            assert digest(git("show", revision + ":" + path).replace(b"\r\n", b"\n")) == expected


@MEASUREMENTS
def test_prepare_macro_and_reconstruct_both_expanded_output_lines(tmp_path, row):
    service = Service(Settings(tmp_path))
    target = row["bindings"]["dst"]
    prep = service.prepare_native_program(
        "macro", code=MAC.read_text(encoding="ascii"), parameters=row["overrides"], macro_name="Inspect",
        outputs=[dict(name=target, kind="keyword")], expected_counts=row["counts"],
    )
    data = prep["data"]
    info = data["native_macro"]
    assert info["available_macros"] == ["AUnused", "Inspect"] and info["parameters"] == row["bindings"]
    assert (info["first_line"], info["last_line"]) == (7, 15) and not info["pick_domains"]
    folder = Path(prep["job_directory"])
    block = (folder / "bound.mac").read_text(encoding="ascii")
    assert block == row["bound"] and "AUnused" not in block and "other.k" not in block
    assert "N&mstart N&{mend}" in block and 'save keyword "&dst"' in block
    assert digest(block.replace("\n", "\r\n").encode()) == row["bound_sha256"]
    assert data["source_sha256"] == row["program_sha256"] == data["sha256"] == row["bundle_sha256"]
    commands = (folder / "program.cfile").read_text(encoding="ascii").splitlines()
    if row["context"] == "session":
        commands = [bind_output_paths(line, [target], "$JOB") for line in commands]
        assert commands[0] == 'parameter dst "$JOB/diagonal.k"'
        assert commands[-1] == 'save keyword "$JOB/diagonal.k"'
    assert commands == row["native_trace"][:6] + row["native_trace"][-1:]


@MEASUREMENTS
def test_direct_macro_measurements_match_the_source_and_exported_geometry(tmp_path, row):
    nodes, shells = _mesh(MODEL)
    mesh = RUN["geometry"]
    assert mesh["nodes"] == {str(k): v for k, v in nodes.items()}
    assert mesh["shells"] == {str(k): list(v) for k, v in shells.items()}
    assert mesh["sets"] == {"NODE:31": [11, 23, 37, 41], "NODE:35": [23, 53, 67, 37],
                            "SHELL:31": [105, 207], "PART:31": [7, 9]}
    assert mesh["parts"] == [["Left", [7, 1, 1]], ["Right", [9, 1, 1]]]
    assert mesh["section"] == [1, 2, 0.1] and mesh["elastic"] == [1, 1, 100, 0.3]
    assert row["output_bytes"] == 3302
    start, end = (row["bindings"][key] for key in ("mstart", "mend"))
    pair = dict(start_id=start, end_id=end)
    expected = math.dist(nodes[start], nodes[end])
    assert row["distance_reference"] == pytest.approx(expected, abs=1e-14)
    assert [b - a for a, b in zip(nodes[start], nodes[end], strict=True)] == row["delta"]
    path = tmp_path / "echo.log"
    path.write_text("\n".join(row["native_trace"]) + "\n", encoding="ascii")
    measured, = measurement_log(path, [dict(parameters=pair)], [reference(MODEL, **pair)])
    assert measured["distance"] == row["distance_printed"]
    assert abs(expected - measured["distance"]) <= 5e-6
    assert [measured[key] for key in ("dx", "dy", "dz")] == row["delta"]
