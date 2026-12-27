"""Offline A05 checks of native observations. No native process is created."""

import hashlib
import json
from pathlib import Path

import pytest

from examples.workflows import macro_panel as panel
from examples.workflows.measure_mesh import reference
from examples.workflows.record_to_recipe import measurement_log, pair

ROOT = Path(__file__).resolve().parents[1]
MACRO = ROOT / "examples/native/part_sets/panel.mac"
MODEL = ROOT / "examples/native/part_sets/panels.k"
REPORT = ROOT / "docs/decisions/evidence/a05-panel/observations.json"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def test_observations_and_counterexample(tmp_path):
    raw = REPORT.read_bytes().replace(b"\r\n", b"\n")
    assert sha(raw) == "0e388aeea0cdf670f866c54cb8e162b364f458d3f8cf2d9a2bf93d647ae86328"
    data = json.loads(raw)
    assert data["source_commit"] == "07e1cc39759244079ce434c89bea0019f9c13cb5"
    assert data["version"] == "4.13.0.1"
    assert data["executable_sha256"] == "ce76fdf75a2f14c0a3e94964809ddd178934d04381f7f31e1e1eb05592bd5414"
    model, macro = (p.read_bytes().replace(b"\r\n", b"\n") for p in (MODEL, MACRO))
    assert sha(model) == data["model_lf_sha256"] and sha(macro) == data["macro_lf_sha256"]
    runs = data["runs"]
    assert set(runs) == {"absolute_probe", "relative_probe", "default", "override"}
    assert len({r["nonce"] for r in runs.values()}) == 4
    assert len({r["native_log_sha256"] for r in runs.values()}) == 4
    assert len({r["body_sha256"] for r in runs.values() if r["exported"]}) == 1
    nodes, shells = panel._mesh(MODEL)
    for key, row in runs.items():
        a, b, output = (53, 41, "diagonal.k") if key == "override" else (11, 37, "selected.k")
        assert row["model_sha256"] == sha(model.replace(b"\n", b"\r\n"))
        assert row["parameters"] == pair(a, b)
        path = tmp_path / "echo.log"
        path.write_text("\n".join(row["echo"]) + "\n")
        assert row["measurements"] == measurement_log(path, [row], [reference(MODEL, a, b)])
        nonce = row["nonce"]
        if key.endswith("_probe"):
            assert row["exec_control"] == 10615 and row["selected"] == "M0Export"
            assert row["receipt_sha256"] == sha(f"{nonce} 6\r\n".encode())
        else:
            trigger = row["trigger"]
            assert trigger["list_control"] == 10609 and trigger["exec_control"] == 10615
            assert trigger["menu_dispatch"] == trigger["exec_dispatch"] == "sent"
            assert trigger["labels"] == ["AUnused", "Inspect"] and trigger["index"] == 1
            assert trigger["selected"] == "Inspect"
            assert row["source_sha256"] == sha(macro.replace(b"\n", b"\r\n"))
            params = dict(mstart=a, mend=b, dst=output) if key == "override" else {}
            raw, plan = panel.bind(macro.decode(), "Inspect", params, Path("receipt.scl"))
            assert raw.index("runscript") > raw.index("begin Inspect")
            assert plan["calls"]["Inspect"] == dict(
                parameters=pair(a, b), output=output, bindings=dict(mstart=a, mend=b, dst=output)
            )
            assert row["receipts"] == {k: sha(f"{nonce}{k} 6\r\n".encode()) for k in ("ready", "receipt")}
        if key == "absolute_probe":
            assert not row["exported"] and "output" not in row and "mesh" not in row
            assert row["error"] == "Output file templsppfile_<absolute destination> not open"
        else:
            assert row["exported"] and row["output"] == output
            assert {int(k): v for k, v in row["mesh"]["nodes"].items()} == nodes
            assert {int(k): v for k, v in row["mesh"]["shells"].items()} == shells


@pytest.mark.parametrize(
    ("before", "after", "line"),
    [
        ("measure axes set 0", "interactive", 2),
        ("measure scalefactor 1", "runscript other.scl", 3),
        ("parameter mstart 11", "parameter mstart 1+2", 8),
        ("measure dist N23 N37", "exit", 4),
    ],
)
def test_rejections_include_the_original_line(before, after, line):
    with pytest.raises(ValueError, match=f"line {line}:"):
        panel.bind(MACRO.read_text().replace(before, after, 1), "Inspect", {}, Path("receipt.scl"))
