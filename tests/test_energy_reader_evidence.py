"""A change to any direct reader or any unrelated new line invalidates the D72 comparison."""
import json
import subprocess

import pytest

from tests.energy_reader_evidence import (
    AFTER,
    BEFORE,
    MODULE,
    ROOT,
    TIME_FIX,
    _verify_matsum_delta,
    _verify_native_request,
    _verify_time_delta,
)


def source(commit):
    return subprocess.check_output(["git", "show", commit + ":" + MODULE], cwd=ROOT).decode()


@pytest.mark.parametrize("marker", [
    "def read_ascii_glstat(path):", "def read_binout_glstat(path):", "def read_binout_matsum(path):",
    "        mat = MATERIAL.match(line)", "        if time is not None and MATERIAL_START.match(line):",
])
def test_exact_ascii_matsum_delta_rejects_changes_outside_or_inside_the_repair(marker):
    old, current = source(BEFORE), source(AFTER)
    _verify_matsum_delta(old, current)
    assert current.count(marker) == 1
    with pytest.raises(AssertionError):
        _verify_matsum_delta(old, current.replace(marker, marker + "  # unmeasured"))
    with pytest.raises(AssertionError):
        _verify_matsum_delta(old, current + "\n")


@pytest.mark.parametrize("marker", [
    "def read_ascii_glstat(path):", "def read_binout_glstat(path):", "def read_binout_matsum(path):",
    "        mat = MATERIAL.match(line)", "        if time is not None and MALFORMED_TIME.match(line):",
])
def test_time_delta_rejects_any_extra_reader_changes(marker):
    old, current = source(AFTER), source(TIME_FIX)
    _verify_time_delta(old, current)
    assert current.count(marker) == 1
    with pytest.raises(AssertionError):
        _verify_time_delta(old, current.replace(marker, marker + "  # unmeasured"))
    with pytest.raises(AssertionError):
        _verify_time_delta(old, current + "\n")


@pytest.mark.parametrize("change", [
    {"native_check": False}, {"include_parts": False}, {"input_format": "ascii"}, {"matsum_path": "matsum"},
])
def test_binout_comparison_cannot_cover_an_ascii_companion(change):
    path = ROOT / "docs/decisions/evidence/q12-sliding-ratio/binary-d72.json"
    row = json.loads(path.read_bytes())["runs"][0]
    _verify_native_request(row, "binout")
    row["parameters"].update(change)
    with pytest.raises(AssertionError):
        _verify_native_request(row, "binout")


def test_ascii_comparison_cannot_include_part_entities():
    path = ROOT / "docs/decisions/evidence/q12-sliding-ratio/direct-d72.json"
    row = json.loads(path.read_bytes())["runs"][0]
    _verify_native_request(row, "ascii")
    row["branch"]["entity_ids"] = [20]
    with pytest.raises(AssertionError):
        _verify_native_request(row, "ascii")
