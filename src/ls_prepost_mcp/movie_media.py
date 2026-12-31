"""Q09 silent movie encoding and frame-by-frame verification of Q02 images."""

import hashlib
import io
import json
import subprocess
import tempfile
from fractions import Fraction
from pathlib import Path

from PIL import GifImagePlugin, Image, ImageChops, ImageOps, ImageStat

from .fringe_validation import digest, require


def validate_size(count, width, height, fps, format):
    require(2 <= count <= 1800, "Select 2 to 1800 frames")
    require(64 <= width <= 3840 and 64 <= height <= 2160, "Movie size must be 64x64 to 3840x2160")
    require(count * width * height <= 600_000_000, "At most 600 million pixel-frames per movie")
    require(1 <= fps <= 60, "Use 1 to 60 fps")
    if format == "gif":
        # GIF stores integer hundredths of a second. Never silently round a requested rate.
        require(fps <= 50 and 100 % fps == 0, "GIF requires exactly 1, 2, 4, 5, 10, 20, 25 or 50 fps")


def _pixels(image):
    return hashlib.sha256(image.tobytes()).hexdigest()


def _dhash(image):
    values = image.convert("L").resize((9, 8), Image.Resampling.LANCZOS).tobytes()
    return sum((values[i] > values[i + 1]) << i for i in range(71) if (i + 1) % 9)


def _source(frame, size):
    content = Path(frame["png"]).read_bytes()
    require(hashlib.sha256(content).hexdigest() == frame["png_sha256"], "Changed Q02 PNG")
    with Image.open(io.BytesIO(content), formats=["PNG"]) as image:
        require(image.n_frames == 1 and max(image.size) <= 8192, "Unexpected Q02 image")
        frame["source_size"] = list(image.size)
        return ImageOps.pad(image.convert("RGB"), size, Image.Resampling.LANCZOS, color="white")


def _gif(path, frames, size, fps):
    """Write full frames with independent palettes, including consecutive identical images."""
    duration = 1000 // fps
    with path.open("xb") as stream:
        for index, frame in enumerate(frames):
            image = _source(frame, size)
            palette = image.quantize(colors=256, method=Image.Quantize.MEDIANCUT)
            reference = palette.convert("RGB")
            # Bound both spatial change and color error from the 256-color GIF approximation.
            distance = (_dhash(image) ^ _dhash(reference)).bit_count()
            error = max(ImageStat.Stat(ImageChops.difference(image, reference)).mean)
            require(distance <= 8 and error <= 2.5, "GIF lost Q02 color or spatial detail")
            frame.update(rgb_sha256=_pixels(reference), dhash_distance=distance, max_channel_mae=error)
            if not index:
                header, _ = GifImagePlugin.getheader(palette, info={"loop": 0, "optimize": False})
                stream.writelines(header)
            stream.writelines(GifImagePlugin.getdata(palette, duration=duration, disposal=1,
                                                     include_color_table=bool(index), optimize=False))
        stream.write(b";")


def _verify_gif(path, frames, size, fps):
    with Image.open(path, formats=["GIF"]) as animation:
        require(animation.n_frames == len(frames) and animation.info.get("loop") == 0, "GIF frame count or loop")
        for index, frame in enumerate(frames):
            animation.seek(index)
            require(animation.size == size and animation.info.get("duration") == 1000 // fps,
                    "GIF dimensions or delay changed")
            require(_pixels(animation.convert("RGB")) == frame["rgb_sha256"], f"GIF frame {index + 1} differs")


def _run(directory, timeout, executable, *args):
    result = subprocess.run([executable, "-v", "error", *args], cwd=directory, stdin=subprocess.DEVNULL,
                            capture_output=True, timeout=timeout)
    if result.returncode or result.stderr.strip():
        raise ValueError(f"{Path(executable).name} failed: " + result.stderr[:1000].decode(errors="replace"))
    return result.stdout


def _mp4(path, frames, size, fps, tools, timeout):
    # RGB lossless encoding preserves small legend glyphs and makes exact all-frame checks possible.
    with tempfile.TemporaryDirectory(dir=path.parent) as staging:
        for index, frame in enumerate(frames):
            image = _source(frame, size)
            frame.update(rgb_sha256=_pixels(image), dhash_distance=0, max_channel_mae=0.0)
            image.save(Path(staging) / f"frame-{index:06d}.png", format="PNG")
        _run(staging, timeout, tools["ffmpeg"], "-nostdin", "-n", "-xerror", "-framerate", str(fps),
             "-start_number", "0", "-i", "frame-%06d.png", "-frames:v", str(len(frames)), "-an",
             "-c:v", "libx264rgb", "-threads", "1", "-crf", "0", "-preset", "fast", str(path))


def _verify_mp4(path, frames, size, fps, tools, timeout):
    metadata = json.loads(_run(
        path.parent, timeout, tools["ffprobe"], "-show_entries",
        "stream=codec_type,codec_name,width,height,r_frame_rate,time_base,duration_ts:frame=pts",
        "-of", "json", path.name))
    streams = metadata["streams"]
    require(len(streams) == 1, "Expected a single silent video stream")
    video = streams[0]
    require(video["codec_type"] == "video" and video["codec_name"] == "h264"
            and (video["width"], video["height"]) == size and Fraction(video["r_frame_rate"]) == fps,
            "MP4 codec, dimensions or frame rate changed")
    clock = Fraction(video["time_base"])
    require(len(metadata["frames"]) == len(frames) and video["duration_ts"] * clock * fps == len(frames)
            and all(row["pts"] * clock * fps == i for i, row in enumerate(metadata["frames"])),
            "MP4 frame count or presentation timing changed")
    # Send only per-frame checksums to Python. Do not retain an unbounded RGB decode in memory.
    decoded = _run(path.parent, timeout, tools["ffmpeg"], "-nostdin", "-xerror", "-i", path.name,
                   "-map", "0:v:0", "-pix_fmt", "rgb24", "-fps_mode", "passthrough", "-f", "framehash",
                   "-hash", "sha256", "pipe:1")
    actual = [line.rsplit(",", 1)[-1].strip() for line in decoded.decode("ascii").splitlines()
              if line and not line.startswith("#")]
    require(actual == [frame["rgb_sha256"] for frame in frames], "Decoded MP4 frame content or order changed")


def encode_verified(directory, frames, format, size, fps, tools, timeout):
    path = directory / ("animation." + format)
    if format == "gif":
        _gif(path, frames, size, fps)
    else:
        _mp4(path, frames, size, fps, tools, timeout)
    require(path.resolve(strict=True) == path and path.stat().st_size, "Invalid movie output")
    checksum = digest(path)
    if format == "gif":
        _verify_gif(path, frames, size, fps)
    else:
        _verify_mp4(path, frames, size, fps, tools, timeout)
    require(digest(path) == checksum, "Movie changed during verification")
    return path, checksum
