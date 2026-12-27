"""Offline I03 installation metadata and flat shell checks. No native process."""

import asyncio
import json

import numpy as np
import pytest

from examples.workflows import keyword_compatibility as compat


@pytest.mark.parametrize("profile", ["compact", "full"])
def test_metadata_cannot_certify_a_binary_named_like_a_supported_installation(tmp_path, monkeypatch, profile):
    pytest.importorskip("ansys.dyna.core")
    fake = tmp_path / "example" / "lsprepost4.14.exe"
    fake.parent.mkdir()
    fake.write_bytes(b"Deliberately not an executable")
    cfg = fake.parent / "lsppconf"
    cfg.write_bytes(b"example")
    monkeypatch.setenv("LSPP_EXECUTABLE", "wrong")
    monkeypatch.setenv("LSPP_EXECUTABLES", "not inherited")
    dest = tmp_path / "out"
    result = asyncio.run(compat.run(fake, dest, profile=profile, config_source=cfg))
    assert result == json.loads((dest / "compatibility.json").read_bytes())
    assert result["runtime"]["version_source"] == "path_hint" and not result["file_resource_verified"]
    assert result["headless_status"] == "unverified"
    assert result["session_requested"] is False and not result["jobs"]
    assert result["reference"]["counts"] == dict(nodes=4, elements=1, states=1)
    assert result["reference"]["part_ids"] == [7]
    assert not list(dest.rglob("job.json")) and cfg.read_bytes() == b"example"


@pytest.mark.parametrize(
    ("text", "version", "build"),
    [
        ("LS-PrePost(R) 2027 R1 (v4.14) - 06Nov2026", "4.14", "4.14"),
        ("LS-PrePost(R) 2026 R1 (v4.13.4) - 17Dec2025", "4.13", "4.13.4"),
        ("LS-PrePost(R) V4.10.11-27Mar2024", "4.10", "4.10.11"),
    ],
)
def test_runtime_version_is_independent_of_path(text, version, build):
    assert compat.banner(text, version) == build
    for unexpected in ("other application", text + "\n" + text, "LS-PrePost(R) 4.9.0"):
        with pytest.raises(ValueError):
            compat.banner(unexpected, version)


@pytest.fixture
def sample():
    return (
        np.array([44, 52, 10_005, 86_000]),
        np.array([[0, 0, 0], [0, 1, 0], [1, 0, 0], [1, 1, 0]], dtype=float),
        np.array([[334, 7, 52, 44, 10_005, 86_000]]),
    )


def test_mesh_hash_distinguishes_part_or_connectivity_changes_with_equal_counts(sample):
    original = compat.describe(sample)
    for col in (0, 1, 2):
        changed = sample[-1].copy()
        changed[0, col] += 1
        altered = compat.describe((*sample[:2], changed))
        assert altered["counts"] == original["counts"]
        assert altered["topology_sha256"] != original["topology_sha256"]


def test_query_is_joined_by_reference_node_id(sample):
    ids, xyz, _ = sample
    rows = [[int(k), *pos.tolist()] for k, pos in zip(ids, xyz, strict=True)][::-1]
    native = dict(
        coordinate_configuration="reference", columns=["node_id", "x", "y", "z"], total=len(ids), rows=rows
    )
    assert compat.check_nodes(native, sample) == 0
    for changes in (
        dict(total=3),
        dict(rows=rows[:3]),
        dict(rows=rows[:3] + rows[:1]),
        dict(coordinate_configuration="deformed"),
        dict(columns=["node_id", "y", "x", "z"]),
    ):
        with pytest.raises(ValueError):
            compat.check_nodes(dict(native, **changes), sample)
    for bad in (float("inf"), 0.1, float("nan"), True, "1"):
        with pytest.raises(ValueError):
            compat.check_nodes(dict(native, rows=rows[:3] + [[44, 0, 0, bad]]), sample)


def test_include_belongs_to_tree_verification(tmp_path):
    source = tmp_path / "input.k"
    source.write_text("*KEYWORD\n*INCLUDE\nnext.k\n*END\n", encoding="ascii")
    with pytest.raises((ValueError, RuntimeError, OSError)):
        compat.mesh(source)
