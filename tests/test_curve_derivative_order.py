"""Q07: the formula in a saved result must describe the actual edge stencil."""
import json

import numpy as np
import pytest

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.domain.results.curves import differentiate
from ls_prepost_mcp.service import Service


@pytest.mark.parametrize(
    "times, values, expected, order",
    [
        ([0, 2], [0, 4], [2, 2], 1),
        ([0, 1, 3, 6], [0, 1, 9, 36], [0, 2, 6, 12], 2),
    ],
)
def test_endpoint_order_in_result_and_job_record(tmp_path, times, values, expected, order):
    curve = differentiate(times, values, t_unit="s", y_unit="mm")
    np.testing.assert_allclose(curve.y, expected, atol=1e-14, rtol=1e-14)
    assert curve.meta["parameters"]["edge_order"] == order
    if order == 1:
        assert "(y1 - y0) / (t1 - t0)" in curve.meta["formula"]
    else:
        assert "2nd order" in curve.meta["formula"]

    csv = "time,value\n" + "".join(f"{t},{y}\n" for t, y in zip(times, values, strict=True))
    (tmp_path / "history.csv").write_text(csv, encoding="utf-8")
    result = Service(Settings(tmp_path)).curve_ops(
        [{"name": "u", "path": "history.csv", "time_unit": "s", "value_unit": "mm"}],
        [{"op": "differentiate", "input": "u", "output": "velocity"}],
    )
    assert result["status"] == "succeeded", result
    record = json.loads((tmp_path / "jobs" / result["job_id"] / "job.json").read_bytes())
    history, step = record["result"]["data"]["steps"]
    assert history["operation"] == "history"
    assert step["operation"] == "differentiate" and step["output"] == "velocity"
    assert step["parameters"]["edge_order"] == order
    assert step["formula"] == curve.meta["formula"]
