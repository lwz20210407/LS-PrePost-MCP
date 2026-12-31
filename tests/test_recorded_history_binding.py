"""Recorded node history picks keep their /0 suffix and explicit binding semantics."""

import asyncio
import hashlib
import json
from itertools import product
from pathlib import Path

import pytest

from ls_prepost_mcp.automation.recipes import load_recipe, validate_parameters
from ls_prepost_mcp.automation.recorded_recipes import _convert
from ls_prepost_mcp.core.script_parameters import render_cfile

BINDINGS = [
    dict(line=2, field="entity_id", name="anchor"),
    dict(line=3, field="entity_id", name="probe"),
    dict(line=4, field="start_id", name="anchor"),
    dict(line=4, field="end_id", name="probe"),
]


def _recording(anchor, probe):
    return (
        "genselect target node\r\n"
        f"  GenSelect\tnode ADD node {anchor}/0 \t\r\n"
        f"genselect node add node {probe}/0\r\n"
        f"measure dist N{anchor} N{probe}\r\n"
        "opaque 79/0 N11\r\n"
    ).encode()


@pytest.mark.parametrize("profile", ["full", "compact"])
def test_recorded_selection_and_measurement_share_explicit_node_bindings(tmp_path, profile):
    from examples.workflows.engineering_request import call, connect

    work = tmp_path / "work"
    work.mkdir()
    path = work / "history.cfile"
    raw = _recording(79, 11)
    path.write_bytes(raw)

    async def prepare():
        async with connect(work, profile) as client:
            return await call(client, profile, "record_to_recipe", recording=str(path),
                              bindings=BINDINGS, file_type="d3plot")

    result = asyncio.run(prepare())
    assert result["status"] == "succeeded" and result["backend"] == "host", result
    data = result["data"]
    assert data["executed"] is False and data["replay_status"] == "unverified"
    assert data["parameters"] == {"anchor": 79, "probe": 11}
    recipe = Path(data["recipe"])
    spec, template, *_ = load_recipe(recipe, review_sha256=data["review_sha256"])
    audit = json.loads(recipe.with_name("audit.json").read_bytes())
    assert audit["source_sha256"] == hashlib.sha256(raw).hexdigest()
    assert audit["bindings"] == BINDINGS
    assert data["unverified_lines"] == audit["unverified_lines"] == [1, 5]
    assert render_cfile(template, validate_parameters(spec.parameters, {})).encode() == raw
    for anchor, probe in product([79, 41], [11, 32]):
        params = validate_parameters(spec.parameters, dict(anchor=anchor, probe=probe))
        assert render_cfile(template, params).encode() == _recording(anchor, probe)
    assert path.read_bytes() == raw and not list(work.rglob("engine-result.json"))


@pytest.mark.parametrize("file_type", ["d3plot", "keyword"])
def test_history_selection_requires_explicit_binding(file_type):
    line = b"genselect node add node 79/0\n"
    template, schema, audit = _convert(line, None, file_type)
    assert template.encode() == line and schema["properties"] == {}
    assert audit["unverified_lines"] == []
    assert audit["retained"] == [dict(source_line=1, template_line=1, kind="selection", fields=["entity_id"])]
    binding = dict(line=1, field="entity_id", name="probe")
    template, schema, _ = _convert(line, [binding], file_type)
    assert template == "genselect node add node {{probe}}/0\n"
    for bad in (True, 0, 1.25, 2_000_000_001, "79/0"):
        with pytest.raises(ValueError):
            validate_parameters(schema, dict(probe=bad))


@pytest.mark.parametrize("command", [
    "genselect node add node 79/1", "genselect node add node 79/00", "genselect node add node 79 /0",
    "genselect node add node 79/0+1", "genselect node add node 79/0 extra", "genselect node add node 79/0.0",
    "genselect node add node N79/0", 'genselect node add node "79/0"', "genselect node delete node 79/0",
    "genselect node add part 79/0", "genselect shell add shell 79/0", "genselect shell add part 79/0",
    "genselect node add node 0/0", "genselect node add node 2000000001/0", "genselect node add node 079/0",
])
def test_other_slash_forms_are_retained_verbatim_and_never_rebound(command):
    template, schema, audit = _convert(command.encode(), None, "d3plot")
    assert template == command and not schema["properties"] and audit["unverified_lines"] == [1]
    with pytest.raises(ValueError, match="unknown or duplicate"):
        _convert(command.encode(), [dict(line=1, field="entity_id", name="probe")], "d3plot")


@pytest.mark.parametrize("other", ["genselect node add node 11/0", "genselect node add part 79"])
def test_link_requires_matching_namespaces_and_recorded_ids(other):
    raw = f"genselect node add node 79/0\n{other}".encode()
    bindings = [dict(line=n, field="entity_id", name="probe") for n in [1, 2]]
    with pytest.raises(ValueError, match="matching recorded value and kind"):
        _convert(raw, bindings, "d3plot")
