"""Independently check every original Q09 movie against the Q02 static PNGs."""
import hashlib
import json
import shutil
import subprocess
import sys
from fractions import Fraction
from pathlib import Path

from PIL import Image, ImageChops, ImageOps


def digest(data):
    return hashlib.sha256(data).hexdigest()


def grid(image):
    return image.convert("L").resize((9, 8), Image.Resampling.LANCZOS).tobytes()


def fingerprint(pixels):
    bits = 0
    for row in range(8):
        for col in range(8):
            i = row * 9 + col
            bits = (bits << 1) | (pixels[i] > pixels[i + 1])
    return bits


def invoke(program, tokens):
    proc = subprocess.run([program, "-v", "error", *tokens], stdin=subprocess.DEVNULL,
                          capture_output=True, timeout=90, check=True)
    assert not proc.stderr.strip()
    return proc.stdout


def check_frame(frame, decoded, png, size):
    assert digest(png.read_bytes()) == frame["png"] and digest(decoded) == frame["rgb"]
    with Image.open(png, formats=["PNG"]) as original:
        ref = ImageOps.pad(original.convert("RGB"), size, Image.Resampling.LANCZOS, color="white")
    actual = Image.frombytes("RGB", size, decoded)
    diff = ImageChops.difference(ref, actual)
    error = [sum(i * n for i, n in enumerate(c.histogram())) for c in diff.split()]
    before, after = grid(ref), grid(actual)
    bits = (fingerprint(before) ^ fingerprint(after)).bit_count()
    assert bits == frame["dhash_distance"] and max(error) / (size[0] * size[1]) == frame["max_channel_mae"]
    return dict(reference=before.hex(), decoded=after.hex(), channel_error=error,
                rgb=frame["rgb"], png=frame["png"], state=frame["state"], time=frame["time"])


def check_movie(folder, video, times, static, tools):
    fmt = video["request"]["format"]
    gif = fmt == "gif"
    assert video["profile"] == ("full" if gif else "compact")
    expected = (960, 540, 25, 1) if gif else (1280, 720, 20, 2)
    width, height, fps, step = expected
    assert tuple(video["request"][k] for k in ("width", "height", "fps", "step")) == expected
    states = list(range(37, 40, step))
    jobs = folder / fmt / "jobs"
    path = jobs / video["job"] / ("animation." + fmt)
    assert digest(path.read_bytes()) == video["movie_sha256"]
    response = json.loads((folder / fmt / (fmt + ".json")).read_bytes())
    assert json.loads((path.parent / "job.json").read_bytes())["result"] == response
    assert response["operation"] == "export_movie" and response["data"]["audio"] is False
    assert response["job_id"] == video["job"] and response["status"] == "succeeded"
    assert all(response["data"][key] == value for key, value in video["request"].items())
    assert len(states) == response["data"]["frame_count"]
    probe = json.loads(invoke(tools["ffprobe"], ["-show_streams", "-show_frames", "-of", "json", path]))
    stream, = probe["streams"]
    assert stream["codec_type"] == "video" and stream["codec_name"] == ("gif" if gif else "h264")
    assert (stream["width"], stream["height"]) == (width, height)
    assert Fraction(stream["r_frame_rate"]) == fps
    tick = Fraction(stream["time_base"])
    pts = [f["pts"] for f in probe["frames"]]
    assert [p * tick * fps for p in pts] == list(range(len(states)))
    assert stream["duration_ts"] * tick * fps == len(states)
    assert {**{k: stream[k] for k in video["stream"] if k != "pts"}, "pts": pts} == video["stream"]
    raw = invoke(tools["ffmpeg"], ["-nostdin", "-xerror", "-i", path, "-fps_mode", "passthrough",
                                  "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1"])
    stride = width * height * 3
    assert len(raw) == len(states) * stride
    rows = []
    for i, (item, state, record) in enumerate(zip(video["frames"], states, response["data"]["frames"], strict=True)):
        assert item["state"] == state == record["state"] and item["time"] == record["time"] == times[state - 37]
        assert item["job"] == record["job_id"] and item["png"] == record["png_sha256"]
        assert item["rgb"] == record["rgb_sha256"]
        png = jobs / item["job"] / "fringe.png"
        if state in static:
            match = static[state]
            assert match["job"] != item["job"] and match["time"] == item["time"] and match["png"] == item["png"]
            ref = folder / "static" / "jobs" / match["job"] / "fringe.png"
            assert ref.read_bytes() == png.read_bytes()
            png = ref
        frame = check_frame(item, raw[i * stride:(i + 1) * stride], png, (width, height))
        rows.append(dict(frame, pts=pts[i], static_job=static[state]["job"] if state in static else None))
    return dict(job=video["job"], media=video["movie_sha256"], version=folder.name, frames=rows,
                duration_ticks=stream["duration_ts"], tick=stream["time_base"], fps=fps, profile=video["profile"])


def main():
    home, receipt, output = map(Path, sys.argv[1:])
    if sys.flags.optimize:
        raise RuntimeError("Verification requires assertions")
    source = digest(receipt.read_bytes().replace(b"\r\n", b"\n"))
    assert source == "7307a27906b5b121837cd684832c475df15480beac2c4f5bb4eabe80c7f6608e"
    evidence = json.loads(receipt.read_bytes())
    tools = {name: Path(shutil.which(name)) for name in ("ffmpeg", "ffprobe")}
    assert {k: digest(path.read_bytes()) for k, path in tools.items()} == evidence["tool_sha256"]
    rows = []
    for n, build in zip(range(10, 15), evidence["verified_builds"], strict=True):
        folder = home / f"4{n}"
        assert build["version"] == f"4.{n}.0.1"
        static = {image["state"]: image for image in build["static"]}
        assert set(static) == {37, 39}
        for video in build["videos"]:
            rows.append(check_movie(folder, video, evidence["times"], static, tools))
        print(n, "checked", flush=True)
    assert len(rows) == 10 and sum(len(v["frames"]) for v in rows) == 25
    data = dict(source=source,
                script=digest(Path(__file__).read_bytes().replace(b"\r\n", b"\n")), movies=rows)
    with output.open("x", encoding="utf8", newline="\n") as f:
        f.write(json.dumps(data, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
