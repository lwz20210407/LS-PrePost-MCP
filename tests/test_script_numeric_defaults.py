"""A05/A07. Rebinding a recorded default must never silently change its numeric value."""

from decimal import Decimal
from pathlib import Path

import pytest

from ls_prepost_mcp.automation.recipes import load_recipe, validate_parameters
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.script_parameters import render_cfile
from ls_prepost_mcp.native_macros import compile_macro
from ls_prepost_mcp.service import Service

LOSSY = ("1e-400", "-1e-800", "0.00000000000000001234567890123456789", "9.9999999999999999999e2",
         "1.00000000000000001", "1e-999999999999999999999999", "1e999", "9" * 360)
BINDING = [dict(line=2, field="value", name="factor")]


def macro(number):
    return ("*macro begin unused\r\nfront\r\n*macro end\r\n*macro begin scale\r\n"
            f"parameter factor {number}\r\nzoom &factor\r\n*macro end\r\n")


@pytest.mark.parametrize("number", LOSSY)
def test_macro_rejects_lossy_default_before_preparation_with_original_line(tmp_path, number):
    service = Service(Settings(tmp_path))
    path = tmp_path / "source.mac"
    raw = macro(number).encode("ascii")
    path.write_bytes(raw)
    with pytest.raises(ValueError, match=r"^line 5: .*finite|^line 5: .*precision"):
        service.prepare_native_program("macro", path=str(path), macro_name="scale")
    assert not service.jobs.root.exists() and path.read_bytes() == raw


@pytest.mark.parametrize("number", LOSSY)
def test_lossy_recorded_field_is_preserved_unverified_and_cannot_be_bound(tmp_path, number):
    service = Service(Settings(tmp_path))
    path = tmp_path / "source.cfile"
    raw = f"$ recorded\r\nparameter factor {number}\r\n".encode("ascii")
    path.write_bytes(raw)
    with pytest.raises(ValueError, match=r"^Line 2:"):
        service.record_to_recipe(str(path), bindings=BINDING)
    assert not service.jobs.root.exists() and path.read_bytes() == raw
    result = service.record_to_recipe(str(path))
    assert result["data"]["unverified_lines"] == [2] and not result["data"]["executed"]
    assert result["data"]["bindings"] == [] and result["data"]["parameters"] == {}
    assert (Path(result["data"]["recipe"]).parent / "template.cfile").read_bytes() == raw


@pytest.mark.parametrize("number", [
    "9007199254740993", "-9007199254740993", "1.2345678901234567", "3.14", "+.50",
    "0.00003", "1.2e-50", "-2.5E1", "1e-323", "0.000000", "100000000000000005",
])
def test_macro_and_recipe_round_trip_decimal_value_without_implicit_rounding(tmp_path, number):
    commands, bound, info = compile_macro(macro(number), {}, "scale")
    assert commands == compile_macro(bound, {})[0]
    expected = Decimal(number)
    assert Decimal(commands.split()[-1]) == Decimal(str(info["parameters"]["factor"])) == expected
    service = Service(Settings(tmp_path))
    path = tmp_path / "source.cfile"
    path.write_bytes(f"top\r\nparameter factor {number}\r\n".encode())
    result = service.record_to_recipe(str(path), bindings=BINDING)
    data = result["data"]
    assert data["removed_view_lines"] == [1] and not data["unverified_lines"] and not data["executed"]
    spec, template, _, _ = load_recipe(data["recipe"], review_sha256=data["review_sha256"])
    defaults = validate_parameters(spec.parameters, {})
    assert defaults == data["parameters"]
    assert Decimal(render_cfile(template, defaults).split()[-1]) == Decimal(str(defaults["factor"])) == expected
    override = validate_parameters(spec.parameters, dict(factor=1.125))
    assert render_cfile(template, override) == "parameter factor 1.125\r\n"
