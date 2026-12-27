"""Q09 offline audit of a silent export against two independent Q02 jobs.

Pass three job.json paths, in movie / first static / last static order. Use the
original workspaces. This verifier invokes FFmpeg and ffprobe, never LS-PrePost.
"""

import argparse
import hashlib
import json
import re
import subprocess
from fractions import Fraction
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.fringe_validation import digest, require
from ls_prepost_mcp.media_validation import movie_validators
from ls_prepost_mcp.movie_media import validate_size


def _job(path, operation):
    path = Path(path).resolve(strict=True)
    entry = json.loads(path.read_bytes())
    result = JobResult.model_validate(entry["result"])
    require(path.name == "job.json" and entry["job_id"] == path.parent.name == result.job_id
            and entry["action"] == result.operation == operation and result.backend == "lsprepost"
            and entry["status"] == result.status == "succeeded" and result.stage == "execution"
            and result.check_status == "passed", "Expected a successful execution manifest")
    required = ({"state_sequence", "verified_fringe_frames", "decoded_size_rate_and_timing",
                 "all_frame_content_and_order", "first_last_q02", "input_and_output_identity"}
                if operation == "export_movie" else
                {"native_time_axis", "stored_population", "field_values_by_user_id", "image_titles",
                 "legend_and_extrema", "input_and_output_identity"})
    if operation == "render_fringe":
        if result.data.get("render_mode") == "private_desktop":
            required.add("private_desktop_process")
        if result.data.get("requested_stored_point") == "auto":
            required.add("unique_shell_tensor_match")
    require(required <= {check.name for check in result.checks if check.status == "passed"},
            "Missing execution checks")
    return path.parent, entry, result


def _file(folder, job, name, kind):
    (a,) = [item for item in job.artifacts if item.kind == kind]
    path = folder / name
    require(Path(a.path) == path == path.resolve(strict=True) and a.verification == "verified"
            and path.stat().st_size == a.size_bytes and digest(path) == a.sha256,
            "Changed or redirected artifact")
    return path, a.sha256


def _decode(path, executable, *args):
    result = subprocess.run([executable, "-v", "error", *args], cwd=path.parent, stdin=subprocess.DEVNULL,
                            capture_output=True, timeout=180)
    require(not result.returncode and not result.stderr.strip(), "FFmpeg/ffprobe decode failed")
    return result.stdout


def _timing(info, data):
    (stream,) = info["streams"]
    n, fps = data["frame_count"], data["fps"]
    clock = Fraction(stream["time_base"])
    require(stream["codec_type"] == "video" and stream["codec_name"] == ("h264" if data["format"] == "mp4" else "gif")
            and (stream["width"], stream["height"]) == (data["width"], data["height"])
            and len(info["frames"]) == n == len(data["frames"]) and stream["duration_ts"] * clock * fps == n
            and all(row["pts"] * clock * fps == i for i, row in enumerate(info["frames"])),
            "Stream codec, dimensions or presentation times differ")
    frames = data["frames"]
    require(type(data["step"]) is int and data["step"] > 0
            and all(type(f["state"]) is int and f["state"] > 0 for f in frames)
            and all(a["state"] + data["step"] == b["state"] and a["time"] < b["time"]
                for a, b in zip(frames, frames[1:], strict=False)), "Model states or times are out of order")
    if data["first_state"] is not None:
        require(frames[0]["state"] == data["first_state"]
                and frames[-1]["state"] <= data["last_state"] < frames[-1]["state"] + data["step"],
                "State limits differ")


def _dhash(image):
    y = np.asarray(image.convert("L").resize((9, 8), Image.Resampling.LANCZOS))
    return y[:, :-1] > y[:, 1:]


def _compare(png, rgb, size, lossless):
    with Image.open(png, formats=["PNG"]) as image:
        require(image.n_frames == 1 and max(image.size) <= 8192, "Unexpected static image")
        inset = ImageOps.contain(image.convert("RGB"), size, Image.Resampling.LANCZOS)
    reference = Image.new("RGB", size, "white")
    reference.paste(inset, tuple(round((a-b) / 2) for a, b in zip(size, inset.size, strict=True)))
    require(len(rgb) == 3 * size[0] * size[1], "Wrong frame byte count")
    observed = Image.frombytes("RGB", size, rgb)
    delta = np.asarray(observed, dtype=np.int16) - np.asarray(reference, dtype=np.int16)
    distance = int(np.count_nonzero(_dhash(observed) != _dhash(reference)))
    error = float(np.abs(delta).mean(axis=(0, 1)).max())
    require(distance <= 8 and error <= 2.5 and (not lossless or error == 0), "Frame differs from independent Q02 image")
    return {"dhash_distance": distance, "max_channel_mae": error}


def _scope(movie, frame, static):
    require(frame["state"] == static["requested_state"] == static["state"]
            and frame["time"] == static["time"] and frame["extrema"] == static["extrema"]
            and movie["render_mode"] == static.get("render_mode", "headless")
            and all(movie[k] == static[k] for k in ("family_sha256", "family", "quantity", "view", "part_id",
                                                     "layer", "units", "time_units"))
            and all(static[k] == value for k, value in movie["resolved"].items()),
            "Static field, scope, model, state, extrema or units changed")


def _independent(frame, used, static, original):
    require(static.job_id not in used and static.data["jobs"]["render"] != original.data["jobs"]["render"]
            and frame["job_id"] == original.job_id, "Expected two independent render jobs")


def verify(movie, first, last):
    folder, record, export = _job(movie, "export_movie")
    data = export.data
    require(data["format"] in ("mp4", "gif") and data["audio"] is False, "Expected silent GIF or MP4")
    validate_size(data["frame_count"], data["width"], data["height"], data["fps"], data["format"])
    media, sha = _file(folder, export, "animation." + data["format"], data["format"])
    tools = movie_validators()
    probe = _decode(media, tools["ffprobe"], "-show_entries",
                    "stream=codec_type,codec_name,width,height,time_base,duration_ts:frame=pts",
                    "-of", "json", media.name)
    _timing(json.loads(probe), data)
    endpoints = []
    used = {f["job_id"] for f in data["frames"]}
    require(len(used) == data["frame_count"] and all(re.fullmatch(r"[0-9a-f]{32}", item) for item in used),
            "Invalid or repeated frame job")
    for i, path in ((0, first), (data["frame_count"] - 1, last)):
        frame = data["frames"][i]
        static_dir, static_record, static = _job(path, "render_fringe")
        child_dir = folder.parent / frame["job_id"]
        require(child_dir == child_dir.resolve(strict=True), "Redirected child job")
        _, child, original = _job(child_dir / "job.json", "render_fringe")
        _independent(frame, used, static, original)
        require(static_record["executable_sha256"] == record["executable_sha256"] == child["executable_sha256"]
                and static_record["inputs"] == record["inputs"] == child["inputs"], "Job inputs or executable changed")
        child_png, child_sha = _file(child_dir, original, "fringe.png", "png")
        require(child_sha == frame["png_sha256"] == original.data["sha256"]["fringe.png"]
                and Path(frame["png"]) == child_png, "Movie source identity mismatch")
        used.add(static.job_id)
        _scope(data, frame, original.data)
        _scope(data, frame, static.data)
        png, static_sha = _file(static_dir, static, "fringe.png", "png")
        require(static_sha == static.data["sha256"]["fringe.png"], "Static image identity mismatch")
        pixels = _decode(media, tools["ffmpeg"], "-nostdin", "-xerror", "-i", media.name, "-vf",
                         f"select=eq(n\\,{i})", "-vframes", "1", "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1")
        require(hashlib.sha256(pixels).hexdigest() == frame["rgb_sha256"], "Decoded frame differs from movie record")
        measures = _compare(png, pixels, (data["width"], data["height"]), data["format"] == "mp4")
        require(digest(png) == static_sha, "Static image changed during audit")
        endpoints.append(dict(state=frame["state"], time=frame["time"], frame=frame["job_id"], static=static.job_id,
                              render=static.data["jobs"]["render"], static_png_sha256=static_sha,
                              rgb_sha256=frame["rgb_sha256"], **measures))
    require(digest(media) == sha, "Movie changed during audit")
    return dict(movie=export.job_id, movie_sha256=sha, family_sha256=data["family_sha256"],
                executable_sha256=record["executable_sha256"], version=data["resolved"]["file_version"],
                format=data["format"], fps=data["fps"], frames=data["frame_count"], endpoints=endpoints)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("movie", "first", "last"):
        parser.add_argument(key, type=Path)
    print(json.dumps(verify(**vars(parser.parse_args())), indent=2, allow_nan=False))
