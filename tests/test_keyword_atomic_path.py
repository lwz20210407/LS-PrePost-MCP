"""An atomic deck edit must not need space for a second copy of the target filename."""

import os
from pathlib import Path

import pytest

from ls_prepost_mcp.domain.model import persist


def test_long_include_target_uses_a_short_exclusive_sibling(tmp_path, monkeypatch):
    root = tmp_path
    while len(str(root)) < 195:
        root /= "includes"
    root.mkdir(parents=True, exist_ok=True)
    target = root / "projectile_initial_velocity_model.k"
    target.write_bytes(b"old")
    unrelated = root / "another.tmp"
    unrelated.write_bytes(b"keep")
    observed = []
    replace = os.replace

    def inspect(source, destination):
        temp = Path(source)
        assert temp.parent == target.parent and Path(destination) == target
        assert len(str(temp)) < len(str(target))
        assert temp.read_bytes() == b"new" and target.read_bytes() == b"old"
        observed.append(temp)
        return replace(source, destination)

    monkeypatch.setattr(persist.os, "replace", inspect)
    persist.atomic_write(target, b"new")
    assert observed and target.read_bytes() == b"new" and unrelated.read_bytes() == b"keep"
    assert set(root.iterdir()) == {target, unrelated}


def test_write_error_keeps_original_and_discards_own_sibling(tmp_path):
    target = tmp_path / "source.k"
    target.write_bytes(b"existing")
    with pytest.raises(TypeError):
        persist.atomic_write(target, object())
    assert target.read_bytes() == b"existing" and list(tmp_path.iterdir()) == [target]
