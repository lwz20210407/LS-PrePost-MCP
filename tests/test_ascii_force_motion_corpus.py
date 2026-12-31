"""Opt-in direct checks against the two unmodified honeycomb-crushing result files."""

import hashlib
import os
from pathlib import Path

import pytest

from ls_prepost_mcp.domain.results import ascii_force_motion as reader

SOURCE = "https://github.com/trailblazingfive/honeycomb-crushing/tree/4cf0fd7e07d19320a2e9023fcc1de8ab66e848cd"
SHA = {"nodfor": "ce64a583808fd57248b001449173ab6f79b18115634956e96c629959cba7aa12",
       "rbdout": "89a971f6906d5359a5763d03086d9e275689d4da6a43eb7497e51035833598a0"}


def original(name):
    parent = os.getenv("LSPP_HONEYCOMB_RESULTS")
    if not parent:
        pytest.skip("Set LSPP_HONEYCOMB_RESULTS to the public ls-dyna-model folder")
    file = Path(parent) / name
    assert file.is_file(), SOURCE
    with file.open("rb") as f:
        assert hashlib.file_digest(f, "sha256").hexdigest() == SHA[name]
    return file


def test_nodfor_overlapping_sets_and_rounded_totals_are_not_merged():
    source = original("nodfor")
    # Independent fixed-layout scan of the published specimen in source order.
    clocks, members, totals, keys = [], [], [], []
    with source.open("rb") as handle:
        for line in handle:
            if b"t=" in line and b"n o d a l" in line:
                clocks.append(float(line.split()[-1]))
                members.append([])
                totals.append([])
            elif b"nd#" in line:
                words = line.split()
                if len(clocks) == 1:
                    keys.append((int(words[1]), int(words[-1])))
                else:
                    assert keys[len(members[-1])] == (int(words[1]), int(words[-1]))
                members[-1].append(float(words[7]))
            elif b"xtotal=" in line:
                totals[-1].append(float(line.split()[5]))
    assert len(clocks) == 501 and all(len(m) == 631 for m in members)
    assert len(set(keys)) == 631 and len({n for n, group in keys}) == 317
    assert [key for key in keys if key[0] == 6335] == [(6335, 6), (6335, 7)]
    assert all(len(row) == 3 for row in totals)
    z = reader.read(source, "z_force")
    resultants = reader.read(source, "z_total")
    assert z["time"] == resultants["time"] == clocks
    assert list(zip(z["ids"], z["entity_metadata"]["set_ids"], strict=True)) == keys
    assert z["values"] == members and z["entity_metadata"]["node_rows"] == 316131
    assert resultants["ids"] == [6, 7, 5] and totals == resultants["values"]
    assert any(sum(row[:314]) != record[0] for row, record in zip(members, totals, strict=True))
    assert original("nodfor") == source


def test_all_global_and_local_rbdout_samples_are_literal():
    source = original("rbdout")
    lines = source.read_bytes().splitlines()[2:]
    assert len(lines) == 101 * 22
    blocks = [lines[i:i + 22] for i in range(0, len(lines), 22)]
    clocks = [float(block[2].split()[-1]) for block in blocks]
    assert all(int(block[4].split()[-1]) == 3 for block in blocks)
    checked = set()
    for axes, first in (("xyz", 7), ("abc", 19)):
        for i, axis in enumerate(axes):
            fields = [] if first == 19 else [(axis + "_coordinate", 6, i)]
            for j, label in enumerate(("displacement", "velocity", "acceleration")):
                fields.extend(((axis + "_" + label, first + j, i), (axis + "_rotation_" + label, first + j, i + 3)))
            for name, line, offset in fields:
                result = reader.read(source, name)
                expected = [[float(block[line].split()[offset + 1])] for block in blocks]
                assert result["time"] == clocks and result["ids"] == [3] and result["values"] == expected
                checked.add(name)
    assert len(checked) == 39 and checked == reader.MOTION.keys()
    assert original("rbdout") == source
