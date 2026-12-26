"""Offline checks. The unit fixture is synthetic and deliberately tiny."""

import importlib.metadata
from pathlib import Path

import numpy as np
import pytest

from examples.workflows import large_plate_mesh as plates
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.service import Service


@pytest.fixture
def pair(monkeypatch):
    monkeypatch.setattr(plates, "NN", 6)
    monkeypatch.setattr(plates, "NE", 2)
    monkeypatch.setattr(plates, "SEAM", 2)
    return (
        np.array(
            [
                [0.0, 0.0, 0.0],
                [1.0, 0.0, 0.0],
                [2.0, 0.0, 0.0],
                [0.0, 1.0, 0.0],
                [1.0, 1.0, 0.0],
                [2.0, 1.0, 0.0],
            ]
        ),
        np.array([1, 2]),
        np.array([[1, 2, 5, 4], [2, 3, 6, 5]]),
        np.array([2, 5]),
    )


def arrays(pair):
    xyz = pair[0]
    return [
        np.array([1, 2, 3, 4, 5, 6, *range(500001, 500007)]),
        np.vstack((xyz, xyz + [0, 0, 1])),
        np.arange(1, 5),
        np.array([1, 2, 1, 2]),
        np.array(
            [
                [1, 2, 5, 4, 0, 0, 0, 0],
                [2, 3, 6, 5, 0, 0, 0, 0],
                [500001, 500002, 500005, 500004, 0, 0, 0, 0],
                [500002, 500003, 500006, 500005, 0, 0, 0, 0],
            ]
        ),
    ]


def test_range_and_totals_use_the_real_interface(pair):
    assert plates.operations(2) == [
        dict(op="merge_duplicate_nodes", tolerance=1e-8),
        dict(op="renumber", kind="node", first=7, last=12, start=500001),
    ]
    assert plates.expected_checks(pair, 2) == [
        dict(
            edit=0,
            op="merge_duplicate_nodes",
            merged=2,
            groups=2,
            max_distance=0.0,
            references_changed=4,
            collapsed_elements=0,
        ),
        dict(edit=1, op="renumber", kind="node", renumbered=6, cells_changed=17, blocks_changed=3),
    ]
    plates.check_arrays(*arrays(pair), pair, 2, True)


@pytest.mark.parametrize(
    "field,index",
    [(0, 1), (0, 8), (1, (0, 0)), (1, (6, 2)), (2, 3), (3, 2), (4, (0, 2)), (4, (3, 0)), (4, (3, 5))],
)
def test_require_all_coordinates_ids_owners_and_corners(pair, field, index):
    observed = arrays(pair)
    observed[field][index] += 1
    with pytest.raises(ValueError):
        plates.check_arrays(*observed, pair, 2, True)


def test_require_actual_splits_and_correct_pid_ownership(pair):
    observed = arrays(pair)
    observed[0] = np.array([*range(1, 13), 1_000_001, 1_000_002])
    observed[1] = np.vstack((observed[1], observed[1][[7, 10]]))
    observed[4][2:, :4] = [[7, 8, 11, 10], [1_000_001, 9, 12, 1_000_002]]
    plates.check_arrays(*observed, pair, 2, False)
    observed[4][3, 0] = 8
    with pytest.raises(ValueError, match="connectivity"):
        plates.check_arrays(*observed, pair, 2, False)


@pytest.mark.parametrize("clash", [True, False])
def test_small_real_service_batch_and_atomic_rejection(tmp_path, pair, clash):
    model = tmp_path / "case.k"
    plates.generate(model, pair, 2)
    baseline = model.read_bytes()
    try:
        importlib.metadata.version("ansys-dyna-core")
    except importlib.metadata.PackageNotFoundError:
        from ls_prepost_mcp.domain.model.layouts import Unsupported

        with pytest.raises(Unsupported, match="PyDYNA"):
            plates.inspect_tree(model, pair, 2, False)
        return
    original = plates.inspect_tree(model, pair, 2, False)
    assert original["node_set"] == [2, 1000001, 1000002, 12]
    work = tmp_path / "work"
    service = Service(Settings(work, allowed_roots=(tmp_path,)))
    result = JobResult.model_validate(service.mesh_ops(str(model), plates.operations(2, clash)))
    verified = plates.validate_result(work, model, result, pair, 2, clash)
    assert model.read_bytes() == baseline
    if clash:
        assert verified == dict(verdict="expected_collision", failed_edit=1, applied_before_failure=3)
        assert not result.artifacts and not list(work.rglob("case.k"))
    else:
        assert verified["after"]["node_set"] == [2, 500002, 500005, 500006]
        assert verified["after"]["shell_set"] == [1, 4]
        assert verified["summaries"] == plates.expected_checks(pair, 2)


@pytest.mark.parametrize("copies", [-1, 0, 1, True, 207.0, 208])
def test_reject_unreviewed_scale(tmp_path, pair, copies):
    path = tmp_path / "case.k"
    with pytest.raises(ValueError):
        plates.generate(path, pair, copies)
    assert not path.exists()


def test_wrong_source_causes_no_output(tmp_path):
    path = tmp_path / "source" / "wrong.k"
    path.parent.mkdir()
    path.write_bytes(b"x" * 185248)
    with pytest.raises(ValueError, match="Example 20"):
        plates.run(path, tmp_path / "results")
    assert not (tmp_path / "results").exists()


def test_public_scale_proof_and_collision_use_the_same_mesh():
    import json
    import re

    proof = Path(__file__).resolve().parents[1] / "docs/decisions/evidence/p08-large/host.json"
    text = proof.read_text(encoding="utf8")
    assert not re.search(r"(?<![a-zA-Z])[a-zA-Z]:[\\/]|\\\\|/Users/|/home/", text)
    record = json.loads(text)
    assert record["working_tree_dirty"] is False and record["native_processes"] == 0
    assert record["seed"]["input_sha256"] == plates.SOURCE
    good, bad = record["good"], record["collision"]
    assert good["job_id"] != bad["job_id"] and good["source_sha256"] == bad["source_sha256"]
    assert good["copies"] == bad["copies"] == 207 and good["before"] == bad["before"]
    assert (
        good["before"]["references"]["defined"]["shell"]
        == good["after"]["references"]["defined"]["shell"]
        == 301392
        > 300000
    )
    assert good["before"]["references"]["defined"]["node"] == 324137
    assert good["after"]["references"]["defined"]["node"] == 318987
    assert good["after"]["node_set"] == [1, 500001, 816236, 817446]
    assert good["after"]["shell_set"] == [1, 301392]
    for stage in ("before", "after"):
        ref = good[stage]["references"]
        assert ref["dangling"] == ref["duplicates"] == ref["unverified_dangling"] == 0
        assert not ref["unchecked_blocks"] and not ref["unverified_kinds"]
    assert good["status"] == "succeeded" and good["verdict"] == "verified"
    assert good["summaries"] == [
        dict(
            edit=0,
            op="merge_duplicate_nodes",
            merged=5150,
            groups=5150,
            max_distance=0.0,
            collapsed_elements=0,
            references_changed=9890,
        ),
        dict(edit=1, op="renumber", kind="node", renumbered=317446, blocks_changed=3, cells_changed=1517193),
    ]
    assert good["edited_sha256"] != good["source_sha256"] and good["diff_truncated"] is True
    assert re.fullmatch("[a-f0-9]{64}", good["ordered_shell_xyz_f64le_sha256"])
    assert bad["status"] == "failed" and bad["verdict"] == "expected_collision" and bad["failed_edit"] == 1
    assert "edited_sha256" not in bad and "after" not in bad
    for item in (good, bad):
        assert item["operations"] == plates.operations(207, item["clash"])
        assert item["mesh_ops_s"] > 0 and item["total_s"] >= item["mesh_ops_s"]
        limits = item["limits"]
        assert (
            limits["worker_exit"] == 0
            and 0 < limits["peak_job_commit"] < limits["commit_limit"] < 2_000_000_000
        )
        assert (
            item["final_memory"]["peak_commit"] <= limits["peak_process_commit"] <= limits["peak_job_commit"]
        )
