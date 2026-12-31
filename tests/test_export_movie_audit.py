"""Offline audit and regression tests for Q09 movie entrypoints.

Covers state intervals, step/stride handling, first/last static frame checks,
and error handling when source or decoded frames are missing or insufficient.
No LS-PrePost executable, GUI session, or network download is invoked.
"""

import copy
import hashlib
import json
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from ls_prepost_mcp import gui_field_movie, movie_media
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import Artifact, CheckResult, JobResult
from ls_prepost_mcp.fringe_validation import digest
from ls_prepost_mcp.jobs import atomic_json
from ls_prepost_mcp.service import Service
from tools.verify_movie_endpoints import _compare, _scope, _timing

BASE_REQUEST = dict(
    path="d3plot",
    family="shell",
    quantity="von_mises",
    units="MPa",
    time_units="ms",
    stored_point="auto",
    layer="mid",
    averaging="none",
    first_state=2,
    last_state=6,
    step=2,
    width=160,
    height=80,
    fps=20,
    format="gif",
)


def _make_movie_env(tmp_path, monkeypatch, axis, *, overview_override=None, capture_hook=None):
    service = Service(Settings(tmp_path))
    exe = tmp_path / "mock-lspp"
    exe.write_bytes(b"mock executable")
    monkeypatch.setattr(Settings, "native_executable", lambda *_: exe)
    source = tmp_path / "d3plot"
    source.write_bytes(b"mock d3plot family")
    snapshot = service._result_plan("d3plot").capture()
    family_sha = hashlib.sha256(f"d3plot\t{digest(source)}\n".encode()).hexdigest()
    calls = []

    def overview(path):
        folder, job = service.jobs.create("result_info", {"path": path})
        payload = dict(
            operation="result_info",
            status="succeeded",
            job_id=folder.name,
            data=dict(state_index_base=1, times=list(axis), states=len(axis)),
            checks=(),
            warnings=(),
        )
        if overview_override is not None:
            overview_override(payload)
        result = JobResult.model_validate(payload)
        atomic_json(folder / "job.json", dict(job, inputs=list(snapshot.records)))
        return result.model_dump(mode="json")

    def capture(**args):
        calls.append(args)
        state = args["state"]
        folder, job = service.jobs.create("render_fringe", args)
        png = folder / "fringe.png"
        image = Image.new("RGB", (160, 90), "white")
        color = ((state * 47) % 256, (state * 89) % 256, (state * 131) % 256)
        image.paste(color, (12, 8, 148, 82))
        image.save(png)
        artifacts = [
            Artifact(
                path=str(png),
                kind="png",
                verification="verified",
                sha256=digest(png),
                size_bytes=png.stat().st_size,
            )
        ]
        if args["family"] == "node":
            csv_path = folder / "nodes.csv"
            csv_path.write_text("id,value\n1,0.0\n", encoding="utf8")
            artifacts.append(
                Artifact(
                    path=str(csv_path),
                    kind="csv",
                    verification="verified",
                    sha256=digest(csv_path),
                    size_bytes=csv_path.stat().st_size,
                )
            )
        if args["quantity"] == "thickness":
            csv_path = folder / "thickness.csv"
            csv_path.write_text("id,value\n1,0.1\n", encoding="utf8")
            artifacts.append(
                Artifact(
                    path=str(csv_path),
                    kind="csv",
                    verification="verified",
                    sha256=digest(csv_path),
                    size_bytes=csv_path.stat().st_size,
                )
            )
        data = dict(
            status="succeeded",
            state=state,
            requested_state=state,
            stored_point=1 if args["stored_point"] == "auto" else args["stored_point"],
            time=axis[state - 1],
            native_selector="0",
            stored_points=3,
            requested_stored_point=args["stored_point"],
            family_sha256=family_sha,
            file_version="4.13.0.1",
            reader_backend="lasso",
            conversion="none",
            mask="stored_alive",
            units_source="caller",
            zoom=1.0 if args["zoom"] is None else args["zoom"],
            extrema={"count": 2, "min": state * 1.0, "max": state * 10.0},
            sha256={"fringe.png": artifacts[0].sha256},
            **{
                key: args[key]
                for key in (
                    "family",
                    "quantity",
                    "part_id",
                    "view",
                    "layer",
                    "units",
                    "time_units",
                    "averaging",
                )
            },
        )
        checks = [
            "native_time_axis",
            "stored_population",
            "field_values_by_user_id",
            "image_titles",
            "legend_and_extrema",
            "input_and_output_identity",
        ]
        if args["stored_point"] == "auto":
            checks.append("unique_shell_tensor_match")
        if data["averaging"] != "none":
            checks.append("display_averaging")
        if "render_mode" in args:
            data.update(render_mode=args["render_mode"], file_version="4.14.0.1")
            checks.append("private_desktop_process")
        state_box = dict(
            folder=folder,
            job=job,
            png=png,
            artifacts=artifacts,
            data=data,
            checks=checks,
            reply=None,
        )
        if capture_hook is not None:
            early = capture_hook("before", state, state_box)
            if early is not None:
                return early
        result = JobResult(
            operation="render_fringe",
            status="succeeded",
            job_id=folder.name,
            backend="lsprepost",
            data=state_box["data"],
            artifacts=tuple(state_box["artifacts"]),
            checks=tuple(CheckResult(name=name, status="passed") for name in state_box["checks"]),
        )
        reply = result.model_dump(mode="json")
        job.update(
            result=reply,
            inputs=list(snapshot.records),
            executable_sha256=digest(exe),
            status="succeeded",
        )
        atomic_json(folder / "job.json", job)
        state_box["reply"] = reply
        if capture_hook is not None:
            capture_hook("after", state, state_box)
        return reply

    monkeypatch.setattr(service, "result_info", overview)
    monkeypatch.setattr(service, "render_fringe", capture)
    return SimpleNamespace(service=service, calls=calls, axis=axis, family_sha=family_sha)


# ---------------------------------------------------------------------------
# 1. State interval validation (状态间隔)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "changes",
    [
        dict(first_state=None, last_state=None),
        dict(first_state=2, last_state=None),
        dict(first_state=None, last_state=6),
        dict(first_state=2, last_state=6, start_time=0.0),
        dict(first_state=2, last_state=6, start_time=0.0, end_time=5.0),
        dict(first_state=None, last_state=None, start_time=1.0),
        dict(first_state=None, last_state=None, end_time=5.0),
        dict(first_state=None, last_state=None, start_time=3.0, end_time=3.0),
        dict(first_state=None, last_state=None, start_time=4.0, end_time=2.0),
        dict(first_state=None, last_state=None, start_time=float("nan"), end_time=2.0),
        dict(first_state=None, last_state=None, start_time=float("-inf"), end_time=2.0),
        dict(first_state=None, last_state=None, start_time=0.0, end_time=float("inf")),
        dict(first_state=None, last_state=None, start_time=False, end_time=2.0),
        dict(first_state=None, last_state=None, start_time=0.0, end_time=True),
        dict(first_state=3, last_state=3, step=1),
        dict(first_state=5, last_state=2, step=1),
        dict(first_state=-1, last_state=5, step=1),
        dict(first_state=1.0, last_state=5, step=1),
        dict(first_state=1, last_state=True, step=1),
        dict(first_state=1, last_state=1801, step=1),
        dict(first_state=1, last_state=3601, step=2),
    ],
)
def test_state_interval_rejects_invalid_requests_before_render(tmp_path, monkeypatch, changes):
    env = _make_movie_env(tmp_path, monkeypatch, [0.0, 1.0, 2.0, 3.0, 4.0, 5.0])
    with pytest.raises(ValueError):
        env.service.export_movie(**(BASE_REQUEST | changes))
    assert env.calls == []


def test_export_movie_rejects_gui_session_context(tmp_path, monkeypatch):
    env = _make_movie_env(tmp_path, monkeypatch, [0.0, 1.0, 2.0, 3.0, 4.0, 5.0])
    monkeypatch.setattr(env.service, "_native_context", SimpleNamespace(executor=object()))
    with pytest.raises(ValueError, match="direct execution"):
        env.service.export_movie(**BASE_REQUEST)
    assert env.calls == []


@pytest.mark.parametrize(
    "axis,override,changes",
    [
        ([], None, dict(first_state=1, last_state=2, step=1)),
        ([0.0], None, dict(first_state=1, last_state=2, step=1)),
        ([0.0], None, dict(first_state=None, last_state=None, start_time=0.0, end_time=1.0, step=1)),
        ([0.0, 1.0, 2.0], lambda p: p["data"].update(states=5), dict(first_state=1, last_state=3, step=1)),
        ([0.0, 1.0, 2.0], lambda p: p["data"].update(state_index_base=0), dict(first_state=1, last_state=3, step=1)),
        ([0.0, True, 2.0], None, dict(first_state=1, last_state=3, step=1)),
        ([0.0, float("nan"), 2.0], None, dict(first_state=1, last_state=3, step=1)),
        ([0.0, 2.0, 1.5, 3.0], None, dict(first_state=1, last_state=4, step=1)),
        ([0.0, 1.0, 2.0], lambda p: p.update(status="partial", checks=(CheckResult(name="part_identity", status="missing"),), warnings=("missing part ids",)),
         dict(first_state=1, last_state=3, step=1, part_id=7)),
        ([0.0, 1.0, 2.0], lambda p: p.update(status="partial", checks=(CheckResult(name="other_check", status="missing"),), warnings=("missing check",)),
         dict(first_state=1, last_state=3, step=1)),
    ],
)
def test_timeline_integrity_and_bounds_fail_before_any_render(tmp_path, monkeypatch, axis, override, changes):
    env = _make_movie_env(tmp_path, monkeypatch, axis, overview_override=override)
    result = env.service.export_movie(**(BASE_REQUEST | changes))
    assert result["status"] == "failed"
    assert result["checks"][0]["name"] == "state_sequence"
    assert result["artifacts"] == []
    assert env.calls == []


def test_partial_overview_missing_part_identity_allowed_when_part_id_is_none(tmp_path, monkeypatch):
    def make_partial(payload):
        payload.update(
            status="partial",
            checks=(CheckResult(name="part_identity", status="missing"),),
            warnings=("part_ids omitted",),
        )

    env = _make_movie_env(tmp_path, monkeypatch, [0.0, 1.0, 2.0, 3.0, 4.0, 5.0], overview_override=make_partial)
    result = env.service.export_movie(**(BASE_REQUEST | dict(first_state=2, last_state=4, step=1)))
    assert result["status"] == "succeeded", result["error"]
    assert [f["state"] for f in result["data"]["frames"]] == [2, 3, 4]


def test_time_range_exceeding_frame_or_pixel_budget_fails_before_render(tmp_path, monkeypatch):
    long_axis = [float(i) for i in range(1805)]
    env = _make_movie_env(tmp_path, monkeypatch, long_axis)
    over_frames = env.service.export_movie(
        **(BASE_REQUEST | dict(first_state=None, last_state=None, start_time=0.0, end_time=1804.0, step=1))
    )
    assert over_frames["status"] == "failed"
    assert over_frames["checks"][0]["name"] == "state_sequence"
    assert "2 to 1800" in over_frames["error"]["message"]
    assert env.calls == []

    over_pixels = env.service.export_movie(
        **(
            BASE_REQUEST
            | dict(
                first_state=None,
                last_state=None,
                start_time=0.0,
                end_time=99.0,
                step=1,
                width=3840,
                height=2160,
            )
        )
    )
    assert over_pixels["status"] == "failed"
    assert over_pixels["checks"][0]["name"] == "state_sequence"
    assert "600 million" in over_pixels["error"]["message"]
    assert env.calls == []


# ---------------------------------------------------------------------------
# 2. Step / stride validation and non-divisible spans (步长)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("bad_step", [0, -1, -5, True, False, 1.5, 2.0, "2", 2_000_000_001])
def test_invalid_step_types_and_values_rejected(tmp_path, monkeypatch, bad_step):
    env = _make_movie_env(tmp_path, monkeypatch, [0.0, 1.0, 2.0, 3.0, 4.0, 5.0])
    with pytest.raises(ValueError):
        env.service.export_movie(**(BASE_REQUEST | dict(step=bad_step)))
    assert env.calls == []


def test_step_larger_than_span_rejected_in_state_and_time_modes(tmp_path, monkeypatch):
    env = _make_movie_env(tmp_path, monkeypatch, [0.0, 1.0, 2.0, 3.0, 4.0, 5.0])
    # State mode: fails synchronously before job creation.
    with pytest.raises(ValueError, match="2 to 1800"):
        env.service.export_movie(**(BASE_REQUEST | dict(first_state=2, last_state=5, step=4)))
    assert env.calls == []

    # Time mode: resolves first=2, last=3 -> range(2, 4, 2) has 1 frame -> fails in state_sequence.
    result = env.service.export_movie(
        **(BASE_REQUEST | dict(first_state=None, last_state=None, start_time=1.0, end_time=2.0, step=2))
    )
    assert result["status"] == "failed"
    assert result["checks"][0]["name"] == "state_sequence"
    assert "2 to 1800" in result["error"]["message"]
    assert env.calls == []


def test_step_with_large_span_respects_sampled_frame_count(tmp_path, monkeypatch):
    # 1..3600 with step=2 has exactly 1800 frames (valid); 1..3601 with step=2 has 1801 (invalid).
    movie_media.validate_size(len(range(1, 3601, 2)), 64, 64, 20, "gif")
    with pytest.raises(ValueError, match="2 to 1800"):
        movie_media.validate_size(len(range(1, 3602, 2)), 64, 64, 20, "gif")


def test_integer_start_and_end_times_accepted(tmp_path, monkeypatch):
    env = _make_movie_env(tmp_path, monkeypatch, [0.0, 1.0, 2.0, 3.0, 4.0, 5.0])
    result = env.service.export_movie(
        **(BASE_REQUEST | dict(first_state=None, last_state=None, start_time=1, end_time=5, step=2))
    )
    assert result["status"] == "succeeded", result["error"]
    assert [f["state"] for f in result["data"]["frames"]] == [2, 4, 6]


# ---------------------------------------------------------------------------
# 3. First / last static frame checks (首尾静帧校验)
# ---------------------------------------------------------------------------


def test_non_divisible_step_endpoints_match_actual_first_and_last_sampled_states(tmp_path, monkeypatch):
    axis = [0.0, 1.0, 2.0, 3.0, 4.0, 5.0]
    env = _make_movie_env(tmp_path, monkeypatch, axis)
    # first_state=2, last_state=5, step=2 => sampled states [2, 4] (last sampled is 4, not 5).
    result = env.service.export_movie(**(BASE_REQUEST | dict(first_state=2, last_state=5, step=2)))
    assert result["status"] == "succeeded", result["error"]
    data = result["data"]
    assert data["frame_count"] == 2
    assert [f["state"] for f in data["frames"]] == [2, 4]
    assert [f["time"] for f in data["frames"]] == [1.0, 3.0]
    assert data["duration_seconds"] == pytest.approx(2 / 20)

    # Verify timing contract accepts last_state=5 (since 4 <= 5 < 4 + 2) and rejects last_state=6.
    metadata = dict(
        streams=[
            dict(
                codec_type="video",
                codec_name="gif",
                width=data["width"],
                height=data["height"],
                time_base="1/100",
                duration_ts=10,
            )
        ],
        frames=[dict(pts=0), dict(pts=5)],
    )
    _timing(metadata, data)
    with pytest.raises(ValueError, match="State limits"):
        _timing(metadata, {**data, "last_state": 6})

    # Verify decoded first & last GIF frames against their static PNGs and _scope.
    gif_path = Path(result["artifacts"][0]["path"])
    with Image.open(gif_path, formats=["GIF"]) as animation:
        assert animation.n_frames == 2
        for frame_index, frame_meta in enumerate(data["frames"]):
            animation.seek(frame_index)
            rgb = animation.convert("RGB").tobytes()
            assert hashlib.sha256(rgb).hexdigest() == frame_meta["rgb_sha256"]
            metrics = _compare(Path(frame_meta["png"]), rgb, (data["width"], data["height"]), False)
            assert metrics["dhash_distance"] <= 8
            assert metrics["max_channel_mae"] <= 2.5

            # Mismatched static state (e.g., comparing last frame state 4 against un-sampled state 5) fails _scope.
            static_ok = dict(
                family_sha256=data["family_sha256"],
                family=data["family"],
                quantity=data["quantity"],
                view=data["view"],
                part_id=data["part_id"],
                layer=data["layer"],
                units=data["units"],
                time_units=data["time_units"],
                render_mode=data["render_mode"],
                state=frame_meta["state"],
                requested_state=frame_meta["state"],
                time=frame_meta["time"],
                extrema=frame_meta["extrema"],
                **data["resolved"],
            )
            _scope(data, frame_meta, static_ok)
            if frame_index == 1:
                with pytest.raises(ValueError, match="Static field"):
                    _scope(data, frame_meta, {**static_ok, "state": 5, "requested_state": 5})


def test_gif_quantization_error_bound_rejects_excessive_distortion(tmp_path, monkeypatch):
    env = _make_movie_env(tmp_path, monkeypatch, [0.0, 1.0, 2.0, 3.0, 4.0, 5.0])
    # Force dHash mismatch on quantization to verify perceptual hash gate stops publication.
    counter = iter([0, 0xFFFF])
    monkeypatch.setattr(movie_media, "_dhash", lambda _img: next(counter))
    result = env.service.export_movie(**(BASE_REQUEST | dict(first_state=2, last_state=4, step=2)))
    assert result["status"] == "failed"
    assert result["checks"][0]["name"] == "encode_and_decode"
    assert "color or spatial detail" in result["error"]["message"]
    assert result["artifacts"] == []
    assert not (env.service.jobs.root / result["job_id"] / "animation.gif").exists()


def test_gif_delay_or_dimension_mismatch_on_last_frame_fails_verification(tmp_path, monkeypatch):
    env = _make_movie_env(tmp_path, monkeypatch, [0.0, 1.0, 2.0, 3.0, 4.0, 5.0])
    orig_gif = movie_media._gif

    def wrong_delay_gif(path, frames, size, fps):
        orig_gif(path, frames, size, 10)  # Encoded at 10 fps (100ms delay) instead of requested 20 fps (50ms)

    monkeypatch.setattr(movie_media, "_gif", wrong_delay_gif)
    result = env.service.export_movie(**(BASE_REQUEST | dict(first_state=2, last_state=4, step=2)))
    assert result["status"] == "failed"
    assert result["checks"][0]["name"] == "encode_and_decode"
    assert "dimensions or delay" in result["error"]["message"]
    assert result["artifacts"] == []


# ---------------------------------------------------------------------------
# 4. Error handling when source/decoded frames are insufficient (原帧不足)
# ---------------------------------------------------------------------------


def test_mid_sequence_render_failure_stops_early_and_never_publishes(tmp_path, monkeypatch):
    def fail_on_second(phase, state, _box):
        if phase == "before" and state == 4:
            return JobResult(
                operation="render_fringe",
                status="failed",
                stage="execution",
                error={"message": "native render failed at state 4"},
            ).model_dump(mode="json")
        return None

    env = _make_movie_env(tmp_path, monkeypatch, [0.0, 1.0, 2.0, 3.0, 4.0, 5.0], capture_hook=fail_on_second)
    result = env.service.export_movie(**BASE_REQUEST)
    assert result["status"] == "failed"
    assert result["checks"][0]["name"] == "verified_fringe_frames"
    assert "state 4" in result["error"]["message"]
    assert len(env.calls) == 2  # Stopped at state 4; state 6 never rendered.
    assert len(result["data"]["completed_jobs"]) == 1
    assert result["artifacts"] == []


@pytest.mark.parametrize(
    "extra_req,drop_kind",
    [
        (dict(), "png"),
        (dict(family="node", quantity="disp_z", stored_point=None, layer=None, part_id=1), "csv"),
        (dict(family="shell", quantity="thickness", stored_point=None, layer=None, part_id=1), "csv"),
    ],
)
def test_missing_required_frame_artifact_rejected(tmp_path, monkeypatch, extra_req, drop_kind):
    def drop_artifact(phase, state, box):
        if phase == "before" and state == 4:
            box["artifacts"] = [a for a in box["artifacts"] if a.kind != drop_kind]
        return None

    env = _make_movie_env(tmp_path, monkeypatch, [0.0, 1.0, 2.0, 3.0, 4.0, 5.0], capture_hook=drop_artifact)
    result = env.service.export_movie(**(BASE_REQUEST | extra_req))
    assert result["status"] == "failed"
    assert result["checks"][0]["name"] == "verified_fringe_frames"
    assert "Incomplete job outputs" in result["error"]["message"]
    assert result["artifacts"] == []


def test_deleted_source_png_before_encoding_returns_structured_failure(tmp_path, monkeypatch):
    pngs = []

    def record_png(phase, _state, box):
        if phase == "after":
            pngs.append(box["png"])
        return None

    env = _make_movie_env(tmp_path, monkeypatch, [0.0, 1.0, 2.0, 3.0, 4.0, 5.0], capture_hook=record_png)
    orig_encode = movie_media.encode_verified

    def delete_then_encode(*args, **kwargs):
        pngs[-1].unlink()
        return orig_encode(*args, **kwargs)

    monkeypatch.setattr(movie_media, "encode_verified", delete_then_encode)
    result = env.service.export_movie(**(BASE_REQUEST | dict(first_state=2, last_state=4, step=2)))
    assert result["status"] == "failed"
    assert result["checks"][0]["name"] == "encode_and_decode"
    assert result["error"]["type"] == "FileNotFoundError"
    assert result["artifacts"] == []


def test_truncated_gif_with_fewer_frames_than_requested_is_rejected(tmp_path, monkeypatch):
    env = _make_movie_env(tmp_path, monkeypatch, [0.0, 1.0, 2.0, 3.0, 4.0, 5.0])
    orig_gif = movie_media._gif

    def drop_last_frame(path, frames, size, fps):
        orig_gif(path, frames[:-1], size, fps)

    monkeypatch.setattr(movie_media, "_gif", drop_last_frame)
    result = env.service.export_movie(**BASE_REQUEST)
    assert result["status"] == "failed"
    assert result["checks"][0]["name"] == "encode_and_decode"
    assert "GIF frame count" in result["error"]["message"]
    assert result["artifacts"] == []
    assert not (env.service.jobs.root / result["job_id"] / "animation.gif").exists()


def test_truncated_mp4_metadata_or_decoded_hashes_rejected_offline(tmp_path, monkeypatch):
    movie = tmp_path / "animation.mp4"
    movie.write_bytes(b"mock mp4 bytes")
    frames = [dict(rgb_sha256="a" * 64), dict(rgb_sha256="b" * 64), dict(rgb_sha256="c" * 64)]
    tools = dict(ffmpeg="mock-ffmpeg", ffprobe="mock-ffprobe")

    # Case 1: ffprobe reports only 2 frames when 3 were requested.
    truncated_probe = json.dumps(
        dict(
            streams=[
                dict(
                    codec_type="video",
                    codec_name="h264",
                    width=160,
                    height=80,
                    r_frame_rate="20/1",
                    time_base="1/20",
                    duration_ts=2,
                )
            ],
            frames=[dict(pts=0), dict(pts=1)],
        )
    ).encode()
    monkeypatch.setattr(movie_media, "_run", lambda *a: truncated_probe)
    with pytest.raises(ValueError, match="frame count or presentation timing"):
        movie_media._verify_mp4(movie, frames, (160, 80), 20, tools, 10)

    # Case 2: ffprobe reports 3 frames, but ffmpeg framehash decode yields only 2 frames.
    full_probe = json.dumps(
        dict(
            streams=[
                dict(
                    codec_type="video",
                    codec_name="h264",
                    width=160,
                    height=80,
                    r_frame_rate="20/1",
                    time_base="1/20",
                    duration_ts=3,
                )
            ],
            frames=[dict(pts=0), dict(pts=1), dict(pts=2)],
        )
    ).encode()
    responses = iter([full_probe, f"0,0,0,1,38400,{'a' * 64}\n0,1,1,1,38400,{'b' * 64}\n".encode()])
    monkeypatch.setattr(movie_media, "_run", lambda *a: next(responses))
    with pytest.raises(ValueError, match="content or order"):
        movie_media._verify_mp4(movie, frames, (160, 80), 20, tools, 10)


# ---------------------------------------------------------------------------
# 5. Regressions for real bugs fixed in gui_field_movie.py
# ---------------------------------------------------------------------------


def test_gui_field_movie_validate_request_accepts_increasing_tuple_and_rejects_unsorted():
    gui_field_movie.validate_request((1, 3, 5), [0.0, 1.0], 10, 640, 480)
    with pytest.raises(ValueError, match="strictly increasing"):
        gui_field_movie.validate_request((3, 1), [0.0, 1.0], 10, 640, 480)


@pytest.mark.parametrize("bad_count", [0, -1, True, False, 1.5, "2"])
def test_gui_field_movie_encode_frames_rejects_invalid_frame_count(tmp_path, monkeypatch, bad_count):
    monkeypatch.setattr(
        "ls_prepost_mcp.gui_field_movie.subprocess.run",
        lambda *a, **kw: pytest.fail("FFmpeg must not run with invalid frame count"),
    )
    with pytest.raises(ValueError, match="positive integer"):
        gui_field_movie.encode_frames(
            tmp_path, bad_count, 10, 640, 480, dict(ffmpeg="ffmpeg", ffprobe="ffprobe"), 10
        )


@pytest.mark.parametrize(
    "timeline_patch",
    [
        dict(counts=dict(nodes=2, elements=2, states=5), state_times=[0.0, 1.0]),
        dict(counts=dict(nodes=2, elements=2, states=5), state_times=[]),
        dict(counts=dict(nodes=2, elements=2, states=5), state_times=None),
        dict(counts=dict(nodes=2, elements=2, states=5), state_times=[0.0, None, 2.0, 3.0, 4.0]),
        dict(counts=dict(nodes=2, elements=2, states=5), state_times=[0.0, True, 2.0, 3.0, 4.0]),
        dict(counts=dict(nodes=2, elements=2, states=5), state_times=[0.0, float("nan"), 2.0, 3.0, 4.0]),
        dict(counts=dict(nodes=2, elements=2, states=True), state_times=[0.0, 1.0, 2.0, 3.0, 4.0]),
    ],
)
def test_gui_field_movie_short_or_malformed_state_times_raises_value_error(
    tmp_path, monkeypatch, timeline_patch
):
    data = dict(
        counts=dict(nodes=2, elements=2, states=5),
        part_ids=[7],
        current_state=2,
        state_times=[0.0, 1.0, 2.0, 3.0, 4.0],
        part_visibility={"7": True},
        selection_ids=[],
        digest_contract="native_registry_order_sha256_v1",
        digest_node_ids=[],
        mesh_digest={
            k: "a" * 64
            for k in (
                "node_ids",
                "coordinates",
                "connectivity",
                "part_membership",
                "unselected_coordinates",
            )
        },
    )
    data.update(timeline_patch)
    definition = dict(
        domain="solid",
        field="von_mises",
        units="Pa",
        parts=[7],
        averaging="minmax",
        validity_policy="alive",
        sampling=dict(kind="native_default", value="solid_default"),
    )
    meta = dict(
        state="ready",
        model_kind="d3plot",
        process={},
        managed_fringe=dict(
            status="verified",
            definition=definition,
            color_range=[0.0, 1.0],
            frames={"2": "orig-job"},
        ),
    )

    class Manager:
        def lock(self, sid):
            return nullcontext()

        def dispatch(self, sid, action, parameters, native_commands=()):
            return dict(status="succeeded", data=copy.deepcopy(data), job_directory=str(tmp_path))

    service = Service(Settings(tmp_path))
    monkeypatch.setattr(service, "_session_manager", lambda: Manager())
    monkeypatch.setattr(service, "_visible_mesh_session", lambda *a, **kw: meta)
    monkeypatch.setattr(gui_field_movie, "movie_validators", lambda: dict(ffmpeg="ff", ffprobe="fp"))
    with pytest.raises(ValueError, match="exceed the native timeline"):
        gui_field_movie.export_field_movie(service, "s", [1, 2, 5], [0.0, 1.0], 5, 640, 480)


def test_gui_field_movie_missing_rendered_png_restores_session_and_fails(tmp_path, monkeypatch):
    original = {("solid", 10): False, ("solid", 20): True}
    data = dict(
        counts=dict(nodes=2, elements=2, states=2),
        part_ids=[7],
        current_state=2,
        state_times=[0.0, 1.0],
        part_visibility={"7": True},
        selection_ids=[],
        digest_contract="native_registry_order_sha256_v1",
        digest_node_ids=[],
        mesh_digest={
            k: "a" * 64
            for k in (
                "node_ids",
                "coordinates",
                "connectivity",
                "part_membership",
                "unselected_coordinates",
            )
        },
    )
    definition = dict(
        domain="solid",
        field="von_mises",
        units="Pa",
        parts=[7],
        averaging="minmax",
        validity_policy="alive",
        sampling=dict(kind="native_default", value="solid_default"),
    )
    meta = dict(
        state="ready",
        model_kind="d3plot",
        process={},
        managed_fringe=dict(
            status="verified",
            definition=definition,
            color_range=[0.0, 1.0],
            frames={"2": "original-job"},
        ),
    )

    class Manager:
        def __init__(self):
            self.data = copy.deepcopy(data)
            self.flags = dict(original)
            self.entries = []

        def lock(self, sid):
            return nullcontext()

        def read(self, sid):
            return meta

        def dispatch(self, sid, action, parameters, native_commands=()):
            for command in native_commands:
                if command.startswith("state "):
                    self.data["current_state"] = int(command.split()[1])
                if command.startswith("unblank all"):
                    self.flags = {key: True for key in original}
                if command == "restore_exact_flags":
                    self.flags = dict(original)
            return dict(status="succeeded", data=copy.deepcopy(self.data), job_directory=str(tmp_path))

        def journal(self, sid, entry):
            self.entries.append(entry)

    manager = Manager()
    service = Service(Settings(tmp_path))
    monkeypatch.setattr(service, "_session_manager", lambda: manager)
    monkeypatch.setattr(service, "_visible_mesh_session", lambda *a, **kw: meta)
    monkeypatch.setattr(gui_field_movie, "movie_validators", lambda: dict(ffmpeg="ff", ffprobe="fp"))
    monkeypatch.setattr(gui_field_movie, "flags", lambda *a: dict(manager.flags))
    monkeypatch.setattr(gui_field_movie, "transitions", lambda *a: ["restore_exact_flags"])
    monkeypatch.setattr(
        gui_field_movie,
        "wait_for_gui_state",
        lambda m, s, state, timeout, native_commands: (m.dispatch(s, "inspect_model", {}, native_commands), []),
    )

    def render(*args, **kwargs):
        state = args[4]
        job_dir = tmp_path / f"render-{state}"
        job_dir.mkdir(exist_ok=True)
        if state == 1:
            img = Image.new("RGB", (64, 64), "white")
            img.paste("blue", (8, 8, 56, 56))
            img.save(job_dir / "fringe.png")
        # State 2 intentionally omits fringe.png during sequence capture.
        return dict(
            status="succeeded",
            job_directory=str(job_dir),
            data=dict(
                rendered_entity_count=2,
                validity=dict(backend="lasso", states=[dict(domain_deleted_count=0)]),
                color_range=[0.0, 2.0],
            ),
        )

    monkeypatch.setattr(gui_field_movie, "render_field", render)
    monkeypatch.setattr(
        gui_field_movie,
        "encode_frames",
        lambda *a: pytest.fail("Missing source PNG must prevent FFmpeg encoding"),
    )
    result = service.export_gui_field_animation("s", [1, 2], [0.0, 2.0], 5, 640, 480)
    assert result["status"] == "failed"
    assert result["error"]["type"] == "FileNotFoundError"
    assert result["restoration"]["verified"]
    assert manager.data["current_state"] == 2
    assert manager.flags == original
    assert result["artifacts"] == []
