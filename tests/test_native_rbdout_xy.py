"""RBDOUT binary XY comparison. All runs here use an offline, isolated stub."""

from types import SimpleNamespace

import numpy as np
import pytest

from ls_prepost_mcp import native_binout_database as database
from ls_prepost_mcp import native_binout_xy as xy
from ls_prepost_mcp import native_rbdout_xy as rbd
from ls_prepost_mcp import native_results
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.domain.results import lasso_backend
from ls_prepost_mcp.native.versions import (
    has_exact_version_resource,
    rbdout_xy_layout,
    require_rbdout_xy,
    uses_binout_xy,
)
from ls_prepost_mcp.service import Service

TITLE = "LS-DYNA keyword deck by LS-PrePost".ljust(80)


@pytest.mark.parametrize("version", ["4.10.0.1", "4.11.0.1", "4.12.0.1", "4.13.0.1", "4.14.0.1"])
def test_stored_columns_are_distinct_from_body_ids(tmp_path, version):
    plan = SimpleNamespace(file_version=version, owner=tmp_path / "binout", symbol=rbd.SYMBOL)
    data = dict(database="rbdout", branch=None, component="global_dy", ids=[3], stored_columns=[1])
    assert rbd.select(plan, data) == rbd.Request(3, 1, version)
    assert uses_binout_xy(version) == (version != "4.14.0.1")
    assert rbdout_xy_layout(version) == ("component_only" if version == "4.14.0.1" else "empty_title")
    for change in (
        {"component": "global_dz"}, {"component": "local_dy"}, {"branch": "global"},
        {"ids": [1, 2]}, {"ids": [True]}, {"stored_columns": [True]}, {"stored_columns": [-1]},
        {"stored_columns": [0, 1]}, {"ids": ["3"]}, {"ids": [2_000_000_001]},
    ):
        with pytest.raises(ValueError):
            rbd.select(plan, data | change)
    for change in (
        {"file_version": "4.14.0.2"}, {"file_version": "4.11.0.2"}, {"file_version": None},
        {"owner": tmp_path / "binout0000"}, {"symbol": "rbdout/global_dz"},
    ):
        with pytest.raises(ValueError):
            rbd.select(SimpleNamespace(**(vars(plan) | change)), data)


@pytest.mark.parametrize("version", ["4.13.0.1", "4.14.0.1"])
@pytest.mark.parametrize("fault", [
    None, "float_id", "duplicate", "reordered", "other_column", "state_count", "no_title", "title_size",
    "changed_title", "changed_command", "missing_replay", "changed_replay", "extra_replay",
    "title_added", "other_layout", "other_build", "other_curve", "wrong_axis", "wrong_body", "extra_row", "bad_clock",
    "changed_value", "nonfinite", "underflow", "changed_owner",
])
def test_untitled_rbdout_requires_identical_source_title_registry_and_actual_commands(tmp_path, monkeypatch, fault, version):
    folder = tmp_path / "inputs"
    folder.mkdir()
    source = folder / "binout"
    source.write_bytes(b"isolated rigid-body fixture")
    exe = tmp_path / "no-executable"
    exe.touch()
    service = Service(Settings(tmp_path / "workspace", exe, (folder,)))
    monkeypatch.setattr(Settings, "native_executable", lambda _: exe)
    monkeypatch.setattr(database, "require_capability", lambda *_: {
        "file_version": version, "version_source": "file_version_resource",
        "fixed_file_version": version, "product_version": version,
        "resource_conflict": False, "resource_string_conflict": False,
    })
    monkeypatch.setattr(database.mpp_shards, "catalog", lambda _: {"entries": {"rbdout": [source.name]}})
    curve = dict(database="rbdout", branch=None, component="global_dy", backend="lasso-python", shards=[source.name],
                 repeated_times_dropped=0, ids=[2, 3, 4], entity_metadata={}, time=[0.0, 0.5, 1.0],
                 values=[[0, 0, 0], [0, -2, 0], [0, 3, 0]])
    monkeypatch.setattr(lasso_backend, "binout_curves", lambda *_: curve)

    def metadata(path, name, keys):
        assert name == "rbdout" and path.name == "binout" and path.read_bytes() == source.read_bytes()
        assert keys == ["title", "ids"]
        ids = np.array([[2, 3, 4]] * 3)
        title = TITLE
        if path != source:
            if fault == "float_id":
                ids = ids.astype(float)
            if fault == "duplicate":
                ids[:, 2] = 2
            if fault == "reordered":
                ids[2, :] = [4, 3, 2]
            if fault == "other_column":
                ids = ids[:, (0, 2, 1)]
            if fault == "state_count":
                ids = ids[:2]
            if fault == "no_title":
                title = " " * 80
            if fault == "title_size":
                title = title[:60]
            if fault == "changed_title":
                title = title.upper()
        return dict(ids=ids, title=title)

    monkeypatch.setattr(xy, "metadata", metadata)
    jobs = []

    def captured(executable, cfile, directory, *, timeout, graphics, operation):
        assert executable == exe and not graphics and operation == "verify_binout_database"
        owner = directory / source.name
        assert owner.read_bytes() == source.read_bytes() == (directory / "input_data").read_bytes()
        assert not (directory / "database.scl").exists()
        script = cfile.read_text(encoding="ascii")
        assert 'binaski plot "binout" rbdout 1 1 global 3 global_dy ;' in script
        jobs.append(directory.name)
        current = version == "4.14.0.1"
        signature = (
            "LS-PrePost(R) 2027 R1 (v4.14) - 06Nov2026 -64bit-Window"
            if current != (fault == "other_build") else "LS-PrePost(R) 2026 R1 (v4.13.4) - 17Dec2025 -64bit-Window"
        )
        replay = f"$# LS-PrePost command file created by {signature}\n$# Created on test\n" + script
        if fault == "changed_replay":
            replay = replay.replace("global 3", "global 4")
        if fault == "extra_replay":
            replay += "exit\n"
        if fault != "missing_replay":
            (directory / "lspost.cfile").write_text(replay, encoding="ascii")
        if fault == "changed_command":
            cfile.write_text("exit\n")
        if fault == "changed_owner":
            owner.write_bytes(b"changed")
        if current != (fault == "other_layout"):
            first = "global_dy"
        else:
            first = ",global_dy"
        rows = first + "\nTime,global_dy @ 3,\n0,0e-999,\n0.5,-2,\n1,3,\n"
        changes = {
            "title_added": (first, TITLE[:60] + ",global_dy"),
            "other_curve": ("global_dy", "local_dy"),
            "wrong_axis": ("Time,", "State,"),
            "wrong_body": ("@ 3,", "@ 2,"),
            "extra_row": ("1,3,\n", "1,3,\n2,4,\n"),
            "bad_clock": ("0.5,", "0.6,"),
            "changed_value": ("1,3,", "1,-3,"),
            "nonfinite": ("0e-999", "nan"),
            "underflow": ("0e-999", "1e-999"),
        }
        if fault in changes:
            old, new = changes[fault]
            rows = rows.replace(old, new, 1)
        (directory / "database-native.csv").write_text(rows, encoding="ascii")
        return JobResult(operation=operation, job_id=directory.name, status="unverified", backend="mock")

    monkeypatch.setattr(native_results, "run_batch", captured)
    result = service.extract_database(
        str(source), "rbdout", "global_dy", "model_length", entity_ids=[3], native_check=True,
    )
    assert len(jobs) == 1, result.get("error")
    child = service.jobs.get(jobs[0])
    assert child["native_channel"] == "command_file"
    if fault:
        assert result["status"] == child["status"] == "failed"
        assert not result["artifacts"] and not child["artifacts"]
        assert "native_comparison" not in (result.get("data") or {})
    else:
        assert result["status"] == child["status"] == "succeeded", result.get("error")
        proof = result["data"]["native_comparison"]
        assert proof["symbol"] == "rbdout/global_dy" and proof["body_id"] == 3
        assert proof["stored_column"] == 1 and proof["source_title"] == TITLE
        assert proof["native_title_present"] is False and len(proof["replay_sha256"]) == 64
        assert proof["native_method"] == "binaski plot" and proof["job_id"] == jobs[0]
        assert proof["series"] == 1 and proof["samples"] == proof["body_id_states"] == 3
        assert proof["max_abs_error"] == 0 and result["data"]["stored_columns"] == [1]


@pytest.mark.parametrize("change", [
    {"version_source": "path_hint"}, {"resource_conflict": True}, {"resource_string_conflict": True},
    {"product_version": "4.14.0.2"}, {"fixed_file_version": "4.14.0.0"}, {"file_version": "4.14.0.2"},
    {"product_version": None}, {"fixed_file_version": None}, {"resource_conflict": 0},
])
def test_component_only_layout_requires_complete_matching_version_resources(change):
    current = dict(file_version="4.14.0.1", product_version="4.14.0.1", fixed_file_version="4.14.0.1",
                   resource_conflict=False, resource_string_conflict=False, version_source="file_version_resource")
    assert has_exact_version_resource(current, "4.14.0.1")
    require_rbdout_xy(current)
    assert not has_exact_version_resource(current | change, "4.14.0.1")
    with pytest.raises(ValueError):
        require_rbdout_xy(current | change)
    for key in current:
        incomplete = current.copy()
        del incomplete[key]
        assert not has_exact_version_resource(incomplete, "4.14.0.1")
        with pytest.raises(ValueError):
            require_rbdout_xy(incomplete)


def test_existing_batch_resource_exception_is_separate_from_component_only_layout():
    earlier = dict(file_version="4.11.0.1", product_version="4.11.0.1", fixed_file_version="4.9.0.1",
                   resource_conflict=True, resource_string_conflict=False, version_source="file_version_resource")
    assert not has_exact_version_resource(earlier, "4.11.0.1")
    require_rbdout_xy(earlier)
    assert rbdout_xy_layout(earlier["file_version"]) == "empty_title"
