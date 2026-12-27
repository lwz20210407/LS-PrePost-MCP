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


@pytest.mark.parametrize("change", ("source", "continuation", "extra", "program", "image", "mismatch", "values", None))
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
        if change == "values":
            renderer.compare_rows([(16, 70.0, 303, 1, 6.077880243537931e-7)], {303: 6.077872924921726e-7})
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
        if change == "values":
            assert result.data["field_mismatch"]["worst"]["id"] == 303
            assert manifest["result"]["data"]["field_mismatch"]["mismatches"] == 1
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


@pytest.mark.parametrize("channel", ["disp_magnitude", "thickness"])
@pytest.mark.parametrize("change", [None, "csv", "image", "family", "title", "part", "input"])
def test_part_publication_requires_matching_csv_image_and_scope(tmp_path, monkeypatch, channel, change):
    from dataclasses import replace

    from ls_prepost_mcp import fringe_nodes, fringe_thickness

    request, service = fixture(tmp_path)
    is_node = channel == "disp_magnitude"
    family = "node" if is_node else "shell"
    csv_name = "nodes.csv" if is_node else "thickness.csv"
    request = replace(request, quantity=channel, family=family, units="mm", zoom=1.2, view="isometric")
    launch = service.jobs.create("run_script", {})[0]

    def run(_service, snapshot, output, exe, state, part_id, zoom, *, jobs, requested_time, expected_version, **more):
        assert (exe, state, part_id, zoom) == (request.executable, None, 20, 1.2)
        assert requested_time == .5 and expected_version == "4.13.0.1"
        expected_options = {"render_mode": "headless"}
        if is_node:
            expected_options["quantity"] = channel
        assert more == expected_options
        jobs["render"] = launch.name
        image = launch / "fringe.png"
        csv = output / csv_name
        image.write_bytes(b"verified PNG")
        csv.write_bytes(b"verified CSV")
        hashes = {p.name: renderer.digest(p) for p in (image, csv)}
        if change in {"csv", "image", "input"}:
            {"csv": csv, "image": image, "input": snapshot.plan.source}[change].write_bytes(b"changed")
        return dict(jobs=jobs, sha256=hashes, scope="fixture", family="solid" if change == "family" else family,
                    quantity=channel, part_id=21 if change == "part" else part_id, native_rows=2, state=11,
                    titles={"quantity": "stress_x" if change == "title" else channel},
                    min=1., max=2., min_id=100, max_id=41)

    monkeypatch.setattr(fringe_nodes if is_node else fringe_thickness, "run_frame", run)
    result = renderer.render(service, request)
    stored = service.jobs.get(result.job_id)
    assert stored["result"] == result.model_dump(mode="json")
    if change:
        assert result.status == "failed" and not stored["artifacts"] and not result.artifacts
        assert not (tmp_path / "jobs" / result.job_id / "fringe.png").exists()
    else:
        assert result.execution_accepted and result.data["conversion"] == "none"
        assert result.data["extrema"]["max"] == {"id": 41, "value": 2., "state": 11}
        assert [Path(a.path).name for a in result.artifacts] == ["fringe.png", csv_name]
        for artifact in result.artifacts:
            assert artifact.verification == "verified" and artifact.sha256 == renderer.digest(Path(artifact.path))
