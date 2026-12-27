"""A05 historical 4.13 MCP capture. Rebuild selected blocks, contracts and numerical checks offline."""

import hashlib
import json
import subprocess
from datetime import datetime
from pathlib import Path

import pytest

from examples.workflows.macro_panel import _mesh
from examples.workflows.measure_mesh import reference
from examples.workflows.record_to_recipe import measurement_log
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.model_context import verify_loaded_model
from ls_prepost_mcp.native import commands as nc
from ls_prepost_mcp.service import Service

ROOT = Path(__file__).resolve().parents[1]
HERE = ROOT / "docs/decisions/evidence/a05-mcp-contexts"
MAC = ROOT / "examples/native/part_sets/panel.mac"
MESH = MAC.with_name("panels.k")
RAW = (HERE / "observations.json").read_bytes().replace(b"\r\n", b"\n")
RUN = json.loads(RAW)
BATCH, REFUSED, SESSION = RUN["runs"]


def sha(data):
    return hashlib.sha256(data).hexdigest()


def test_context_receipts_keep_the_rejection_and_two_distinct_successes():
    assert sha(RAW) == "80e783434fb2812465afc3aae9788a2733e77b65997992f3d32fde1d760b2139"
    assert RUN["actual_git_revision"] == "28a911eff61df31a071fc56dd2dd4b21bf409e97"
    assert RUN["file_version"] == "4.13.0.1" and RUN["version_source"] == "file_version_resource"
    assert RUN["private_desktops"] == 2 and RUN["serial_processes"] == 3
    assert RUN["protected_user_settings_unchanged"] and not RUN["automatic_task_promotion"]
    assert not RUN["native_macro_exec"] and not RUN["whole_file_dispatched"]
    assert [RUN["raw"][key]["file_count"] for key in ("n01", "n02")] == [160, 116]
    assert [(row["profile"], row["transport"], row["status"], row["verified_artifacts"])
            for row in RUN["runs"]] == [
        ("full", "batch_mac_dependency", "succeeded", 1),
        ("compact", "session_mac_dependency", "failed", 0),
        ("compact", "session_cfile", "succeeded", 1),
    ]
    assert BATCH["launch_mode"] == "c" and not BATCH["graphics"] and BATCH["returncode"] == 0
    assert BATCH["engine_status"] == "unverified"  # Generic engine level. MCP checks declared artifacts.
    assert REFUSED["session"] != SESSION["session"]
    assert REFUSED["bound_sha256"] == SESSION["bound_sha256"] != BATCH["bound_sha256"]
    assert REFUSED["overrides"] == SESSION["overrides"] == SESSION["bindings"]
    assert not BATCH["overrides"]
    assert all(row["session_closed"] and row["input_identity_verified"] for row in [REFUSED, SESSION])
    assert "Native active model does not match" in REFUSED["error"]["message"]
    assert not REFUSED["output_adopted"] and REFUSED["active_directory"] == "session_root"
    assert SESSION["output_adopted"] and SESSION["active_directory"] == "output_job"
    for key in ("job", "response_sha256", "log_sha256", "bundle_sha256", "output_sha256"):
        assert len({row[key] for row in RUN["runs"]}) == 3
    timeline = [datetime.fromisoformat(row[key]) for row in RUN["runs"] for key in ("started_at", "finished_at")]
    assert all(start < end for start, end in zip(timeline, timeline[1:]))


def test_context_inputs_and_historical_products_match_git():
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=ROOT, timeout=25)

    assert len(RUN["source_lf"]) == 17
    for path in (MAC, MESH):
        assert sha(path.read_bytes().replace(b"\r\n", b"\n")) == RUN["source_lf"][path.relative_to(ROOT).as_posix()]
    if git("rev-parse", "--is-shallow-repository").strip() == b"true":
        pytest.skip("Historical source verification needs a complete checkout")
    revision = RUN["actual_git_revision"]
    assert git("rev-parse", revision + "^{tree}").decode().strip() == RUN["tree"]
    for path, digest in RUN["source_lf"].items():
        assert sha(git("show", revision + ":" + path).replace(b"\r\n", b"\n")) == digest


@pytest.mark.parametrize("row", RUN["runs"], ids=["batch", "rejected-relative", "session-absolute"])
def test_user_macro_block_and_native_substitution_have_distinct_identities(tmp_path, row):
    service = Service(Settings(tmp_path))
    (tmp_path / "panel.mac").write_bytes(MAC.read_bytes())
    options = dict(outputs=[dict(name=row["bindings"]["dst"], kind="keyword")], expected_counts=row["counts"])
    prep = service.prepare_native_program("macro", path="panel.mac", parameters=row["overrides"],
                                          macro_name="Inspect", **options)
    info = prep["data"]["native_macro"]
    assert info["available_macros"] == ["AUnused", "Inspect"] and info["parameters"] == row["bindings"]
    block = (Path(prep["job_directory"]) / "bound.mac").read_text(encoding="ascii")
    assert block == row["bound"] and "AUnused" not in block and "other.k" not in block
    assert "measure dist N&mstart N&{mend}" in block and 'save keyword "&dst"' in block
    original = block.replace("\n", "\r\n").encode()
    assert sha(original) == row["bound_sha256"]
    if row is SESSION:
        ready = service.prepare_native_program("cfile", code=block, **options)
        execution = [nc.bind_output_paths(line, ["diagonal.k"], "$JOB") for line in block.splitlines()]
        assert execution[1] == row["native_trace"][0] and execution[1] != block.splitlines()[1]
        assert execution[2:] == block.splitlines()[2:]
        assert row["native_trace"][-1] == 'save keyword "$JOB/diagonal.k"'
    else:
        (tmp_path / "replay.mac").write_bytes(original)
        dependency = dict(name="replay.mac", path="replay.mac", sha256=sha(original))
        ready = service.prepare_native_program("cfile", code=nc.run_script("replay.mac", "cfile") + "\n",
                                               dependencies=[dependency], **options)
        assert ready["data"]["script_references"] == {"program.cfile": ["replay.mac"], "replay.mac": []}
    assert ready["data"]["source_sha256"] == row["program_sha256"]
    assert ready["data"]["sha256"] == row["bundle_sha256"]


def test_identity_check_rejects_the_session_directory_even_after_a_correct_measurement(tmp_path):
    job = tmp_path / "jobs" / SESSION["job"]
    request = dict(model=str(job / "diagonal.k"), file_type="keyword")
    folder = tmp_path / "sessions" / REFUSED["session"]
    observed = dict(model_directory=str(folder), counts=REFUSED["counts"])
    with pytest.raises(ValueError, match="Native active model does not match"):
        verify_loaded_model(request, observed)
    report = verify_loaded_model(request, dict(observed, model_directory=str(job)))
    assert report["active_source_verified"]


def test_native_echo_uses_the_measured_endpoints_and_exported_mesh():
    mesh = RUN["geometry"]
    nodes, shells = _mesh(MESH)
    assert {str(key): value for key, value in nodes.items()} == mesh["nodes"]
    assert {str(key): list(value) for key, value in shells.items()} == mesh["shells"]
    assert mesh["sets"] == {"NODE:31": [11, 23, 37, 41], "NODE:35": [23, 53, 67, 37],
                            "SHELL:31": [105, 207], "PART:31": [7, 9]}
    assert mesh["parts"] == [["Left", [7, 1, 1]], ["Right", [9, 1, 1]]]
    assert mesh["section"] == [1, 2, 0.1] and mesh["elastic"] == [1, 1, 100, 0.3]


@pytest.mark.parametrize("row", RUN["runs"], ids=["batch", "rejected-relative", "session-absolute"])
def test_measurement_matches_all_xyz_and_axis_differences(tmp_path, row):
    parameters = row["bindings"]
    pair = dict(start_id=parameters["mstart"], end_id=parameters["mend"])
    ref = reference(MESH, **pair)
    assert row["distance_reference"] == pytest.approx(ref["distance"], abs=1e-14)
    assert ref["delta"] == row["delta"]
    assert row["counts"] == dict(nodes=6, elements=2, states=1)
    assert row["output_bytes"] == 3302
    path = tmp_path / "echo.log"
    path.write_text("\n".join(row["native_trace"]) + "\n", encoding="ascii")
    measured, = measurement_log(path, [dict(parameters=pair)], [ref])
    assert measured["distance"] == row["distance_printed"]
    assert abs(row["distance_reference"] - measured["distance"]) <= 5e-6
    assert [measured[key] for key in ("dx", "dy", "dz")] == row["delta"]
