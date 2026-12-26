"""Publication and source identity checks around the Q02 batch renderer."""

import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from ls_prepost_mcp import fringe_render as renderer
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.domain.model.access import root_guard
from ls_prepost_mcp.domain.results.family import plan_family
from ls_prepost_mcp.fringe_tools import FringeRequest
from ls_prepost_mcp.jobs import Jobs
from ls_prepost_mcp.service import Service


def fixture(root):
    source = root / "input"
    source.mkdir()
    model = source / "result"
    model.write_bytes(b"base")
    (source / "result01").write_bytes(b"continuation")
    program = root / "example.exe"
    program.write_bytes(b"example")
    plan = plan_family(model, guard=root_guard((source,)))
    request = FringeRequest(model, "solid", "von_mises", "MPa", "ms", None, 0.5, 20,
                            "right", "none", program, "4.13.0.1", plan)
    return request, SimpleNamespace(jobs=Jobs(root), settings=SimpleNamespace(native_executable=lambda: program))


@pytest.mark.parametrize("change", ("missing", "extra", "main", "chunk"))
def test_staged_family_must_match_by_name_and_content(tmp_path, change):
    request, _ = fixture(tmp_path)
    snapshot = request.plan.capture()
    main, chunk = tmp_path / "d3plot", tmp_path / "d3plot01"
    main.write_bytes(b"base")
    chunk.write_bytes(b"continuation")
    renderer.confirm_staging(tmp_path, snapshot)
    if change == "missing":
        chunk.rename(tmp_path / "moved")
    elif change == "extra":
        (tmp_path / "d3plot02").write_bytes(b"more")
    else:
        (main if change == "main" else chunk).write_bytes(b"replacement")
    with pytest.raises(ValueError, match="Native input"):
        renderer.confirm_staging(tmp_path, snapshot)


@pytest.mark.parametrize("change", ("source", "continuation", "extra", "program", "image", "mismatch", None))
def test_parent_only_publishes_the_checked_bytes(tmp_path, monkeypatch, change):
    request, service = fixture(tmp_path)
    launch = service.jobs.create("run_script", {})[0]

    def capture(_service, source, snapshot, output, exe, state, time, part, view, **kwargs):
        assert (state, time, part, view) == (None, 0.5, 20, "right")
        assert kwargs["expected_version"] == "4.13.0.1"
        jobs = kwargs["jobs"]
        jobs.update(render=launch.name)
        image = launch / "fringe.png"
        image.write_bytes(b"checked bytes")
        expected = renderer.digest(image)
        if change == "mismatch":
            raise ValueError("Image disagrees with reader")
        targets = {"program": exe, "source": source, "continuation": source.parent / "result01",
                   "extra": source.parent / "result02", "image": image}
        if change:
            targets[change].write_bytes(b"different bytes")
        return dict(jobs=jobs, sha256={"fringe.png": expected})

    monkeypatch.setattr(renderer, "capture", capture)
    result = renderer.render(service, request)
    manifest = service.jobs.get(result.job_id)
    assert manifest["result"] == result.model_dump(mode="json")
    assert manifest["status"] == result.status
    assert result.data["jobs"]["render"] == launch.name
    target = tmp_path / "jobs" / result.job_id / "fringe.png"
    if change:
        assert result.status == "failed" and result.error and result.checks[0].status == "failed"
        assert not target.exists() and not result.artifacts and not manifest["artifacts"]
    else:
        assert result.execution_accepted and all(c.status == "passed" for c in result.checks)
        assert result.data["units"] == "MPa" and result.data["time_units"] == "ms"
        assert result.data["conversion"] == "none"
        artifact, = result.artifacts
        assert artifact.verification == "verified" and artifact.kind == "png"
        assert Path(artifact.path) == target and renderer.digest(target) == artifact.sha256
        assert target.read_bytes() == b"checked bytes"


@pytest.mark.native
def test_external_projectile_fringe(tmp_path, pytestconfig):
    """Supply the public Ansys d3plot_projectile directory. No network access or solver."""
    if not pytestconfig.getoption("--run-native"):
        pytest.skip("Native regression requires explicit --run-native")
    folder = os.environ.get("LSPP_PROJECTILE_ROOT")
    if not folder:
        pytest.skip("Set LSPP_PROJECTILE_ROOT to the public d3plot_projectile directory")
    exe = pytestconfig.getoption("--native-executable") or os.environ.get("LSPP_ENGINE_EXECUTABLE")
    if not exe:
        pytest.fail("Use --native-executable or LSPP_ENGINE_EXECUTABLE")
    source = Path(folder).absolute() / "d3plot"
    service = Service(Settings(tmp_path, Path(exe), allowed_roots=(source.parent,)))
    result = JobResult.model_validate(service.render_fringe(
        str(source), "solid", "von_mises", "as_stored", "as_stored", time=70.02, view="right"))
    assert result.execution_accepted, result.error
    data = result.data
    assert data["family_sha256"] == "2892505469e226bce7befdbaec2de459d118d4650ae12d28a57c7bb56726a4da"
    assert (data["state"], data["alive"], data["deleted"]) == (16, 5050, 614)
    assert data["titles"]["source"] == data["titles"]["observed"] == "Projectile Penetrating Plate"
    assert data["image"]["min_id"] == 305 and data["image"]["max_id"] == 1722
    artifact, = result.artifacts
    assert renderer.digest(Path(artifact.path)) == artifact.sha256
    assert json.loads((Path(artifact.path).parent / "job.json").read_bytes())["result"] == result.model_dump(mode="json")
