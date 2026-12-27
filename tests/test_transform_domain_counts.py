"""A missing SDK array is never evidence that a transformed domain is empty."""

import hashlib
import struct
from types import SimpleNamespace

import pytest

from ls_prepost_mcp.embedded import scoped_mesh_state

TYPES = SimpleNamespace(NODE=1, PART=9, SHELL=2, SOLID=3, BEAM=4)


class Registry:
    Type = TYPES

    def __init__(self, shells, solids):
        self.ids = {TYPES.SHELL: shells, TYPES.SOLID: solids, TYPES.BEAM: []}
        self.parts = {100 + kind: list(ids) for kind, ids in self.ids.items() if ids}
        self.values = dict(
            num_shell_elements=len(shells),
            num_solid_elements=len(solids),
            num_beam_elements=0,
            num_elements=len(shells) + len(solids),
            validpart_ids=list(self.parts),
            num_nodes=8,
            node_ids=list(range(1, 9)),
            node_x=[0] * 8,
            node_y=[1] * 8,
            node_z=[2] * 8,
        )
        self.reads = []

    def get_data(self, key, type=None, id=None):
        if key == "elemofpart_ids":
            return self.parts[id]
        if key == "inquiry_part_type_u":
            assert type == TYPES.PART
            return id - 100
        if key == "element_ids":
            self.reads.append(type)
            if not self.ids[type]:
                raise SystemError("<built-in function get_data> returned NULL without setting an exception")
            return self.ids[type]
        if key == "element_connectivity":
            assert id in self.ids[type]
            return list(range(1, 5 if type == TYPES.SHELL else 9))
        return self.values[key]

    def observe(self):
        return scoped_mesh_state(self, None, {"verify_transformed_mesh": True})["mesh_digest"]


@pytest.mark.parametrize("shells, solids", [([201, 401], []), ([], [911]), ([42], [42])])
def test_reported_zero_skips_unsafe_array_but_keeps_digest_entry(shells, solids):
    dc = Registry(shells, solids)
    digest = dc.observe()
    assert dc.reads == [kind for kind, ids in dc.ids.items() if ids]
    expected = hashlib.sha256()
    for name, ids, width in [(b"shell", shells, 4), (b"solid", solids, 8), (b"beam", [], 0)]:
        expected.update(name + struct.pack("!q", len(ids)))
        for eid in ids:
            expected.update(struct.pack(f"!{width + 2}q", eid, width, *range(1, width + 1)))
    assert digest["connectivity"] == expected.hexdigest()


@pytest.mark.parametrize("failed", [TYPES.SHELL, TYPES.SOLID])
def test_positive_registry_failure_is_not_treated_as_empty(failed):
    dc = Registry([1], [2])
    dc.ids[failed] = []
    with pytest.raises(SystemError, match="NULL"):
        dc.observe()
    assert failed in dc.reads


def test_swapped_domain_counts_fail_even_when_total_and_part_membership_match():
    dc = Registry([1, 2], [3])
    dc.values.update(num_shell_elements=1, num_solid_elements=2)
    with pytest.raises(ValueError, match="shell registry differs"):
        dc.observe()


def test_incorrect_zero_cannot_hide_a_part_member():
    dc = Registry([1], [2])
    dc.values.update(num_shell_elements=0, num_elements=1)
    with pytest.raises(ValueError, match="Part references unknown"):
        dc.observe()


@pytest.mark.parametrize("value", [False, None, "0", 0.5, -1])
def test_invalid_domain_count_cannot_authorize_skipping_a_read(value):
    dc = Registry([], [1])
    dc.values.update(num_shell_elements=value)
    with pytest.raises(ValueError, match="Invalid native transformed"):
        dc.observe()
    assert not dc.reads


@pytest.mark.parametrize("beams", [0, 1])
def test_unaccounted_element_or_beam_cannot_pass(beams):
    dc = Registry([1], [])
    dc.values.update(num_elements=2, num_beam_elements=beams)
    with pytest.raises(ValueError, match="shell and solid"):
        dc.observe()
    assert not dc.reads
