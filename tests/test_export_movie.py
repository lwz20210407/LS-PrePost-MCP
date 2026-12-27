"""Host checks use mocked Q02 evidence. No LS-PrePost executable is launched."""

import hashlib
import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from ls_prepost_mcp import movie_media, movie_tools
from ls_prepost_mcp.compact_server import CompactTools
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import Artifact, CheckResult, JobResult
from ls_prepost_mcp.fringe_validation import digest
from ls_prepost_mcp.jobs import atomic_json
from ls_prepost_mcp.service import Service

REQUEST = dict(path="d3plot", family="shell", quantity="von_mises", units="MPa", time_units="ms",
               stored_point="auto", layer="mid", averaging="none", first_state=2, last_state=6, step=2,
               width=161, height=81, fps=20, format="gif")


@pytest.fixture()
def fake(tmp_path, monkeypatch):
    fake = SimpleNamespace()
    service = Service(Settings(tmp_path))
    exe = tmp_path / "reader"
    exe.write_bytes(b"mock executable, never launched")
    monkeypatch.setattr(Settings, "native_executable", lambda *_: exe)
    source = tmp_path / "d3plot"
    source.write_bytes(b"mock family")
    snapshot = service._result_plan("d3plot").capture()
    family = hashlib.sha256(f"d3plot\t{digest(source)}\n".encode()).hexdigest()
    axis = [0., 1., 2., 3., 4., 5.]
    calls = []

    def overview(path):
        folder, job = service.jobs.create("result_info", {"path": path})
        result = JobResult(operation="result_info", status="succeeded", job_id=folder.name,
                           data=dict(state_index_base=1, times=axis, states=len(axis)))
        atomic_json(folder / "job.json", dict(job, inputs=list(snapshot.records)))
        return result.model_dump(mode="json")

    def capture(**args):
        calls.append(args)
        state = args["state"]
        folder, job = service.jobs.create("render_fringe", args)
        png = folder / "fringe.png"
        # States 2 and 4 deliberately share identical pixels. A GIF writer must retain both.
        image = Image.new("RGB", (160, 90), "white")
        image.paste("red" if state == 6 else "blue", (10, 5, 145, 85))
        image.save(png)
        artifact = Artifact(path=str(png), kind="png", verification="verified",
                            sha256=digest(png), size_bytes=png.stat().st_size)
        data = dict(status="succeeded", state=state, requested_state=state, stored_point=1,
                    time=axis[state - 1], native_selector="0", stored_points=3, requested_stored_point="auto",
                    family_sha256=family, file_version="4.13.0.1", reader_backend="lasso", conversion="none",
                    mask="stored_alive", units_source="caller", zoom=1., extrema={"count": 2},
                    sha256={"fringe.png": artifact.sha256}, **{key: args[key] for key in (
                        "family", "quantity", "part_id", "view", "layer", "units", "time_units", "averaging")})
        checks = ["native_time_axis", "stored_population", "field_values_by_user_id", "image_titles",
                  "legend_and_extrema", "input_and_output_identity", "unique_shell_tensor_match"]
        if "render_mode" in args:
            data.update(render_mode=args["render_mode"], file_version="4.14.0.1")
            checks.append("private_desktop_process")
        if state == 4:
            fake.change(data, checks)
        result = JobResult(operation="render_fringe", status="succeeded", job_id=folder.name,
                           backend="lsprepost", data=data, artifacts=(artifact,),
                           checks=tuple(CheckResult(name=c, status="passed") for c in checks))
        reply = result.model_dump(mode="json")
        job.update(result=reply, inputs=list(snapshot.records), executable_sha256=digest(exe),
                   status="succeeded")
        atomic_json(folder / "job.json", job)
        if state == 4:
            fake.after(reply, png)
        return reply

    monkeypatch.setattr(service, "result_info", overview)
    monkeypatch.setattr(service, "render_fringe", capture)
    fake.change = lambda data, checks: None
    fake.after = lambda reply, png: None
    fake.service, fake.calls, fake.axis = service, calls, axis
    return fake


def test_gif_decodes_every_frame_and_keeps_repeated_states(fake, monkeypatch):
    monkeypatch.setattr(movie_tools, "movie_validators", lambda: pytest.fail("GIF invoked FFmpeg"))
    result = JobResult.model_validate(fake.service.export_movie(**REQUEST))
    assert result.status == "succeeded", result.error
    assert result.check_status == "passed" and result.data["legend"] == "per_state"
    assert [r["state"] for r in fake.calls] == [2, 4, 6]
    assert all("render_mode" not in r for r in fake.calls)
    assert [r["time"] for r in result.data["frames"]] == [1., 3., 5.]
    assert result.data["duration_seconds"] == 0.15 and result.data["audio"] is False
    artifact, = result.artifacts
    assert fake.service.jobs.get(result.job_id)["result"] == result.model_dump(mode="json")
    assert artifact.sha256 == digest(Path(artifact.path))
    with Image.open(artifact.path) as movie:
        assert movie.n_frames == 3 and movie.size == (161, 81)
        for i, expected in enumerate([(0, 0, 255), (0, 0, 255), (255, 0, 0)]):
            movie.seek(i)
            assert movie.info["duration"] == 50 and movie.convert("RGB").getpixel((80, 40)) == expected


def test_nearest_time_earlier_tie_and_explicit_private_opt_in(fake):
    request = dict(REQUEST, first_state=None, last_state=None, start_time=1.5, end_time=4.9,
                   render_mode="private_desktop")
    result = fake.service.export_movie(**request)
    assert result["status"] == "succeeded", result["error"]
    assert [r["state"] for r in fake.calls] == [2, 4, 6]
    assert all(r["render_mode"] == "private_desktop" for r in fake.calls)
    assert all(row["dhash_distance"] <= 8 for row in result["data"]["frames"])


@pytest.mark.parametrize("changes", [
    dict(first_state=0), dict(first_state=False), dict(first_state=None), dict(last_state=2), dict(last_state=1),
    dict(start_time=0.), dict(last_state=3), dict(step=0), dict(step=True), dict(fps="20"), dict(fps=30),
    dict(width=4000), dict(height=32), dict(format="avi"), dict(last_state=2_000_000_000),
    dict(render_mode="gui"), dict(session_id="x"), dict(color_range=[0, 100]), dict(layer="unknown"),
])
def test_bad_movie_request_fails_before_any_render(fake, changes):
    with pytest.raises(ValueError):
        fake.service.export_movie(**(REQUEST | changes))
    assert fake.calls == []


@pytest.mark.parametrize("changes", [
    dict(last_state=7), dict(first_state=None, last_state=None, start_time=-1., end_time=5.),
    dict(first_state=None, last_state=None, start_time=1., end_time=1.1),
])
def test_bad_timeline_does_not_start_native_render(fake, changes):
    result = fake.service.export_movie(**(REQUEST | changes))
    assert result["status"] == "failed" and result["checks"][0]["name"] == "state_sequence"
    assert not result["artifacts"] and not fake.calls


@pytest.mark.parametrize("change", [
    dict(time=3.1), dict(state=5), dict(file_version="4.10.0.1"), dict(part_id=99), dict(units="Pa"),
    dict(stored_point=2), dict(layer="inner"), dict(averaging="minmax"), dict(family_sha256="a"*64),
    dict(stored_points=5), dict(render_mode="private_desktop"), dict(native_selector="2"),
])
def test_changed_verified_frame_rejected(fake, change):
    fake.change = lambda data, checks: data.update(change)
    result = fake.service.export_movie(**REQUEST)
    assert result["status"] == "failed" and result["checks"][0]["name"] == "verified_fringe_frames"
    assert not result["artifacts"] and len(fake.calls) == 2


def test_missing_check_or_changed_artifact_rejected(fake):
    fake.change = lambda data, checks: checks.remove("image_titles")
    assert "Missing Q02" in fake.service.export_movie(**REQUEST)["error"]["message"]
    fake.change = lambda data, checks: None
    fake.after = lambda reply, png: png.write_bytes(b"replaced")
    assert "artifact identity" in fake.service.export_movie(**REQUEST)["error"]["message"]
    fake.after = lambda reply, png: reply["data"].update(zoom=1.2)
    assert "identity changed" in fake.service.export_movie(**REQUEST)["error"]["message"]


def test_tampered_media_fails_and_never_publishes(fake, monkeypatch):
    original = movie_media._gif

    def altered(path, frames, size, fps):
        original(path, frames[::-1], size, fps)

    monkeypatch.setattr(movie_media, "_gif", altered)
    result = fake.service.export_movie(**REQUEST)
    assert result["status"] == "failed" and not result["artifacts"]
    assert "GIF frame" in result["error"]["message"]


def test_missing_ffmpeg_rejected_before_capture(fake, monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda _: None)
    result = fake.service.export_movie(**dict(REQUEST, format="mp4"))
    assert result["status"] == "failed" and "ffmpeg" in result["error"]["message"] and not fake.calls


@pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="Optional FFmpeg")
def test_mp4_rgb_content_timing_and_reordering(fake):
    result = fake.service.export_movie(**dict(REQUEST, format="mp4", fps=24))
    assert result["status"] == "succeeded", result["error"]
    data = result["data"]
    assert data["duration_seconds"] == 0.125 and len(data["frames"]) == 3
    path = Path(result["artifacts"][0]["path"])
    with pytest.raises(ValueError, match="content or order"):
        movie_media._verify_mp4(path, data["frames"][::-1], (161, 81), 24, movie_tools.movie_validators(), 20)


def test_compact_preview_direct_only(fake):
    compact = CompactTools(fake.service)
    assert compact.lspp_run_operation("export_movie", REQUEST, "direct", preview=True)["executed"] is False
    with pytest.raises(ValueError):
        compact.lspp_run_operation("export_movie", dict(REQUEST, session_id="x"), "direct", preview=True)
    with pytest.raises(ValueError):
        compact.lspp_run_operation("export_movie", REQUEST, "gui", "fake", preview=True)
    assert not fake.calls


def test_changed_input_between_frames_is_never_published(fake):
    fake.after = lambda reply, png: (fake.service.settings.workspace / "d3plot").write_bytes(b"changed")
    result = fake.service.export_movie(**REQUEST)
    assert result["status"] == "failed" and result["checks"][0]["name"] == "output_identity"
    assert not result["artifacts"]
    assert not (fake.service.jobs.root / result["job_id"] / "animation.gif").exists()


def test_invalid_render_stops_without_fallback(fake, monkeypatch):
    def refuse(**params):
        fake.calls.append(params)
        return JobResult(operation="render_fringe", status="failed", stage="preparation",
                         error={"message": "unsupported mode"}).model_dump(mode="json")

    monkeypatch.setattr(fake.service, "render_fringe", refuse)
    result = fake.service.export_movie(**dict(REQUEST, render_mode="private_desktop"))
    assert result["status"] == "failed" and "unsupported mode" in result["error"]["message"]
    assert len(fake.calls) == 1 and fake.calls[0]["render_mode"] == "private_desktop"


def test_full_server_rejects_extra_fields_and_null_string(tmp_path):
    from ls_prepost_mcp.server import build_server

    tool = build_server(Settings(tmp_path), tool_profile="full")._tool_manager.get_tool("export_movie")
    assert tool.parameters["additionalProperties"] is False
    for extra in (dict(part_id="null"), dict(step="2"), dict(no_render=True), dict(color_range=[1, 2])):
        with pytest.raises(ValueError):
            tool.fn_metadata.arg_model.model_validate(tool.fn_metadata.pre_parse_json(REQUEST | extra))
