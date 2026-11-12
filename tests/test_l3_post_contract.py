"""A real successful producer cannot override failed/missing required evidence."""
import json
from pathlib import Path

import pytest

from ls_prepost_mcp.core.contracts import JobResult
from tools.l3 import Context, grade, load_all
from tools.l3.agents import run_oracle
from tools.l3.scenario import Workspace, sha256


@pytest.mark.parametrize("verdict", ["failed", "missing", "invalid"])
def test_raw_success_with_required_negative_check_is_rejected(verdict, tmp_path):
    scenario = load_all("post")[2]
    workspace = Workspace.create(tmp_path / "workspace", scenario)
    run = run_oracle(scenario, workspace)
    assert run.error is None and run.mcp_calls == 1
    assert all(check["ok"] for check in grade(Context(workspace), scenario.checks))
    manifest, = (workspace.root / "jobs").glob("*/job.json")
    job = json.loads(manifest.read_text(encoding="utf8"))
    result = job["result"]
    original_artifacts = {artifact["path"]: sha256(Path(artifact["path"])) for artifact in result["artifacts"]}
    result["checks"].append({"name": "required_regression_evidence", "status": verdict, "required": True})
    validated = JobResult.model_validate(result)
    assert result["status"] == "succeeded" and result["error"] is None
    assert validated.status == ("unverified" if verdict == "missing" else "failed")
    manifest.write_text(json.dumps(job, indent=2), encoding="utf8")
    assert original_artifacts == {path: sha256(Path(path)) for path in original_artifacts}
    checks = grade(Context(workspace), scenario.checks)
    assert not all(check["ok"] for check in checks), checks
