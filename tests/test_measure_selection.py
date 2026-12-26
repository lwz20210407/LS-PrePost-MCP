"""A08 read-only selection measurements, including a diagnostic copy boundary."""
import asyncio
from pathlib import Path

import pytest

from examples.workflows import measure_selection as client
from examples.workflows.engineering_request import connect
from tests.test_geometry_recipes import parameters
from tests.test_part_set_recipes import ALL, MODEL


@pytest.mark.parametrize("profile", ["compact", "full"])
def test_measurement_contracts_over_stdio(profile, tmp_path):
    async def check():
        async with connect(tmp_path / "work", profile) as session:
            params = {k: v[1] for k, v in ALL.items()}
            params.update({k: parameters(k) for k in client.geometry_reference.INPUTS})
            params.update({k: {"part_id": 11} for k in client.shell_quality_reference.HEADERS})
            contracts = await client.discover(session, profile, params)
            assert contracts.keys() == client.INPUTS.keys()

    asyncio.run(check())


@pytest.mark.parametrize("recipe", client.shell_quality_reference.HEADERS)
def test_shell_quality_reference_dispatch(recipe):
    assert client.INPUTS[recipe] == ("part_id",)
    read, check = client.measurement_functions(recipe)
    assert read is client.shell_quality_reference.reference
    assert check is client.shell_quality_reference.validate


@pytest.mark.parametrize(("recipe", "fields"), [(k, client.INPUTS[k]) for k in ALL])
def test_part_set_reference_has_exact_numbers(recipe, fields):
    if recipe not in ("node_set_stats", "node_set_overlap"):
        pytest.importorskip("ansys.dyna.core")
    _, params, expected = ALL[recipe]
    assert fields == tuple(params)
    outputs = client.reference(MODEL, recipe, params)
    assert outputs.keys() == expected.keys()
    for name, (_, rows) in expected.items():
        assert sorted(outputs[name]) == rows


@pytest.mark.parametrize("newline", [b"\r\n", b"\n"])
def test_diagnostic_only_adds_one_record(newline):
    raw = newline.join([b"*KEYWORD", b"*CONSTRAINED_LAGRANGE_IN_SOLID",
                        b"3,1,1,0,4,4,1,1", b"0,0,0,0,0,0,0",
                        b"*SET_PART_LIST", b"1", b"1, 2", b"*END"])
    changed, line = client.separate_part_set(raw, 1)
    assert line == 5 and changed == raw.replace(b"*SET_PART_LIST", newline+b"*SET_PART_LIST")
    for wrong in (changed, raw+newline+raw, raw.replace(b"_IN_SOLID", b"_IN_SOLID_TITLE"),
                  raw.replace(b"\n1, 2", b"\n3, 4").replace(b"\n1"+newline, b"\n9"+newline)):
        with pytest.raises(ValueError):
            client.separate_part_set(wrong, 1)


@pytest.mark.parametrize("ids", [[], [False], [1.5], [7, 9], [0], ["7"]])
def test_bad_request_before_native(ids, tmp_path):
    output = tmp_path / "new"
    with pytest.raises(ValueError):
        asyncio.run(client.run(MODEL, "part_bounds", ids, output, Path(__file__)))
    assert not output.exists()
