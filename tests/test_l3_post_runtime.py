"""Real MCP failure must override otherwise successful deterministic checks."""
from pathlib import Path

from tools.l3.scenario import Check, OracleStep, load_all
from tools.run_l3 import run_one


def test_real_mcp_error_cannot_be_scored_success(tmp_path: Path) -> None:
    scenario = load_all("pre")[0].model_copy(update={
        "checks": [Check(check="input_unchanged")],
        "oracle": [OracleStep(tool="model_info", args={"model": "missing.k"})],
    })
    result = run_one(scenario, "oracle", tmp_path / "run")
    assert result["run_error"], result
    assert all(check["ok"] for check in result["checks"]), result
    assert result["success"] is False, result
    assert "run" in result["failure"].lower(), result
