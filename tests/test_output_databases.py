"""Offline coverage of all 34 registered ASCII cards, the five related controls and input guards."""

import asyncio
from copy import deepcopy

import numpy as np
import pytest

from examples.workflows import output_databases as outputs


def test_control_story_uses_explicit_time_intervals_and_does_not_mutate_the_registry():
    values = outputs.parameters("mm-t-s")
    assert values["termination"]["endtim"] == 50 / 1_000_000
    assert values["ascii"]["dt"] == 1 / 10_000_000 and values["d3plot"]["dt"] == 1 / 1_000_000
    assert len(set(values["ascii"]["names"])) == 34
    values["ascii"]["names"].clear()
    assert len(outputs.parameters("mm-t-s")["ascii"]["names"]) == 34
    assert outputs.verify_fields(outputs.expected_fields()) == 74


@pytest.mark.parametrize("name", outputs.NAMES)
def test_every_ascii_card_is_required_and_read_back_by_name(name):
    key = "*DATABASE_" + name.upper()
    fields = outputs.expected_fields()
    assert len(fields) == 39
    assert fields.pop(key) == {"dt": 1.e-7, "binary": 1}
    with pytest.raises(ValueError, match="keywords"):
        outputs.verify_fields(fields)
    for bad in ({"dt": 1e-6, "binary": 1}, {"dt": 1e-7, "binary": True}, {"dt": 1e-7, "binary": 0}):
        fields[key] = bad
        with pytest.raises(ValueError, match="fields"):
            outputs.verify_fields(fields)


@pytest.mark.parametrize("keyword", ["*CONTROL_HOURGLASS", "*CONTROL_ENERGY", "*CONTROL_TERMINATION",
                                     "*CONTROL_TIMESTEP", "*DATABASE_BINARY_D3PLOT"])
def test_control_fields_are_mandatory(keyword):
    fields = outputs.expected_fields()
    fields[keyword].clear()
    with pytest.raises(ValueError, match="fields"):
        outputs.verify_fields(fields)


def test_no_partial_list_or_unit_inference(monkeypatch):
    with pytest.raises(ValueError, match="mm-t-s"):
        outputs.parameters("mm-ms-kg")
    monkeypatch.setattr(outputs.controls, "ASCII", outputs.NAMES[:-1])
    with pytest.raises(ValueError, match="changed ASCII"):
        outputs.parameters("mm-t-s")


def test_wrong_plate_is_refused_before_workspace_creation(tmp_path):
    source = tmp_path / "frf_solid.k"
    source.write_bytes(b" " * 58799)
    with pytest.raises(ValueError, match="unmodified"):
        asyncio.run(outputs.run(source, tmp_path.parent / "unused", "mm-t-s"))


@pytest.mark.parametrize("change", ["coordinate", "node", "part", "corner", "scale"])
def test_export_comparison_only_accepts_exact_projection(monkeypatch, change):
    original = dict(node_ids=[163], xyz=np.array([[-68.7941971, 1247.9399414, 0.]]),
                    solid_rows=[[10, 4, 163, 164]], auxiliary=dict(implicit_fields_sha256="initial"))
    edited = deepcopy(original)
    edited["fields"] = outputs.expected_fields()
    monkeypatch.setattr(outputs, "snapshot", lambda _, **kwargs: edited)
    assert outputs.compare(original, None, native=False)["max_coordinate_error"] == 0.
    edited["xyz"] = np.array([[-68.7942, 1247.94, 0.]])
    assert outputs.compare(original, None, native=True)["changed_coordinates"] == 2
    if change == "coordinate":
        edited["xyz"][0, 0] += .0000001
    if change == "node":
        edited["node_ids"] = [164]
    if change == "part":
        edited["solid_rows"][0][1] = 5
    if change == "corner":
        edited["solid_rows"][0][2] = 170
    if change == "scale":
        edited["fields"]["*DATABASE_BINARY_D3PLOT"]["dt"] = .001
    with pytest.raises(ValueError):
        outputs.compare(original, None, native=True)


@pytest.mark.parametrize("tamper", ["missing", "duplicate", "form", "part", "kssize", "kind", "site", "block", "other"])
def test_only_the_recorded_section_and_implicit_layout_gets_independent_confirmation(tamper):
    sections = [[k, 18, 0, None, None, None, 0, 0] for k in (1, 2)]
    parts = [[4, 1, 1], [5, 2, 2]]
    implicit = [[0] * n for n in (8, 7, 8, 6)]
    implicit[-1].append(10)
    refs = dict(defined=dict(part=2, material=2, solid=252, node=440, node_set=2), duplicates=0, dangling=0,
                unverified_dangling=2, unverified_kinds=["section"],
                unchecked_blocks={"*CONTROL_IMPLICIT_SOLUTION": 1, "*SECTION_SOLID": 1})
    sites = [["section", k, "*PART", "secid", k+3] for k in (1, 2)]
    args = (sections, implicit, parts, refs, sites)
    observed = outputs.verify_auxiliary(*args, native=True)
    assert observed["kssize"] == 10 and observed["independently_checked_section_links"] == sites
    with pytest.raises(ValueError):
        outputs.verify_auxiliary(*args, native=False)
    if tamper == "missing":
        sections.pop()
    if tamper == "duplicate":
        sections.append(sections[1])
    if tamper == "form":
        sections[0][1] = 17
    if tamper == "part":
        parts[0][1] = 2
    if tamper == "kssize":
        implicit[-1][-1] = 9
    if tamper == "kind":
        refs["unverified_kinds"].append("material")
    if tamper == "site":
        sites[0][-1] = 5
    if tamper == "block":
        refs["unchecked_blocks"]["*DATABASE_NODOUT"] = 1
    if tamper == "other":
        refs["dangling"] = 1
    with pytest.raises(ValueError):
        outputs.verify_auxiliary(*args, native=True)


def test_implicit_solution_fixed_width_parser_keeps_touching_values_separate():
    assert outputs.fixed_fields("      0.011.00000E10", 2) == [.01, 1.e10]
    with pytest.raises(ValueError):
        outputs.fixed_fields("      0.011.00000E10         9", 2)
