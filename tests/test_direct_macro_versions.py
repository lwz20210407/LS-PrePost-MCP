"""Reopen three measured exports and compare their exact byte identities and model contents."""

import hashlib
import json
from pathlib import Path

import pytest

from examples.workflows.macro_panel import _mesh

ROOT = Path(__file__).resolve().parents[1]
HERE = ROOT / "docs/decisions/evidence/a05-410-batch"
EARLY = json.loads((HERE / "observations.json").read_bytes())
RECENT = json.loads((HERE.parent / "a05-compact-session/observations.json").read_bytes())
EXPORTS = json.loads((HERE / "exports.json").read_bytes())


def _digest(data):
    return hashlib.sha256(data).hexdigest()


def test_410_macro_preserves_the_same_request_program_and_measured_distance():
    data = (HERE / "observations.json").read_bytes().replace(b"\r\n", b"\n")
    assert _digest(data) == "289ae9679175e973974a255f02f0472161a5b951f94931962ca6e9aa16671fdb"
    assert EARLY["file_version"] == "4.10.0.1" and EARLY["fixed_file_version"] == "4.9.0.1"
    assert EARLY["raw"]["n01"]["file_count"] == 55
    assert EARLY["serial_processes"] == EARLY["private_desktops"] == 1
    assert EARLY["exe_sha256"] != RECENT["exe_sha256"] and EARLY["config_sha256"] != RECENT["config_sha256"]
    assert EARLY["output_body_lf_sha256"] != RECENT["output_body_lf_sha256"]
    for key in ("actual_git_revision", "tree", "source_snapshot_sha256", "source_files", "source_lf",
                "version_source", "source_macro_sha256", "source_model_sha256", "geometry", "selection", "dispatch",
                "native_macro_exec", "whole_file_dispatched", "automatic_task_promotion", "protected_user_settings_unchanged"):
        assert EARLY[key] == RECENT[key]
    batch, = EARLY["runs"]
    other = RECENT["runs"][0]
    for key in ("profile", "context", "route", "request_sha256", "bindings", "overrides", "bound", "bound_sha256",
                "bundle_sha256", "status", "error", "verified_artifacts", "counts", "program_sha256", "native_trace",
                "distance_printed", "distance_reference", "delta", "transport", "launch_mode", "graphics",
                "engine_status", "returncode"):
        assert batch[key] == other[key]
    assert len({job[k] for job in [batch, *RECENT["runs"]]
                for k in ("job", "actual_preparation", "prepared_macro")}) == 9
    assert batch["engine_status"] == "unverified" and batch["status"] == "succeeded"


@pytest.mark.parametrize("label,receipt,index", [
    ("410-batch", EARLY, 0), ("413-batch", RECENT, 0), ("413-session", RECENT, 1),
], ids=["410-batch", "413-batch", "413-session"])
def test_reopen_the_original_saved_keyword_bytes(tmp_path, label, receipt, index):
    assert set(EXPORTS) == {"410-batch", "413-batch", "413-session"}
    run = receipt["runs"][index]
    data = "".join(EXPORTS[label]).encode("ascii")
    assert len(data) == run["output_bytes"] and _digest(data) == run["output_sha256"]
    assert _digest(b"\n".join(data.splitlines()[2:])) == receipt["output_body_lf_sha256"]
    assert (b"V4.10.11-27Mar2024" if receipt is EARLY else b"v4.13.4") in data.splitlines()[0]
    restored = tmp_path / run["bindings"]["dst"]
    restored.write_bytes(data)
    assert _mesh(restored) == _mesh(ROOT / "examples/native/part_sets/panels.k")
    assert restored.read_bytes() == data
