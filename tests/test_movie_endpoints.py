"""Independent Q02/Q09 static endpoints, timing, image and identity failures."""

import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from tools.verify_movie_endpoints import _compare, _independent, _scope, _timing

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / "docs/decisions/evidence/q09-field-movie"


def sha(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def test_standalone_results_reproduce_actual_endpoint_pixels_and_fields():
    path = FOLDER / "standalone.json"
    assert sha(path) == "9a8b1fa2fd4ca3951b08228a4aa5a6da6742e052fe60889556dafb120065b6cc"
    proof = json.loads(path.read_bytes())
    assert sha(ROOT / "tools/verify_movie_endpoints.py") == proof["verifier_sha256_lf"]
    movies = json.loads((FOLDER / "observations.json").read_bytes())["published"]
    independent = {static["version"]: static for static in proof["independent"]}
    assert set(independent) == {"4.13.0.1", "4.14.0.1"}
    assert len(proof["videos"]) == len(movies) == 4
    assert {v["movie"] for v in proof["videos"]} == {v["job"] for v in movies}
    old_jobs = {job for m in movies for f in m["frames"] for job in (f["job"], *f["children"].values())}
    seen = {job for s in independent.values() for f in s["frames"] for job in (f["job"], *f["children"].values())}
    assert not old_jobs & seen and len(seen) == 24
    for row in proof["videos"]:
        (movie,) = [m for m in movies if m["job"] == row["movie"]]
        static = independent[row["version"]]
        assert static["tree"] == "ac92dd13c20b6a5953b8113d013ecfabf7b23490"
        for key in ("format", "movie_sha256", "fps", "version", "family_sha256", "executable_sha256"):
            assert movie[key] == row[key]
            if key in static:
                assert row[key] == static[key]
        assert row["frames"] == len(movie["frames"])
        for end, old, new in zip(row["endpoints"], movie["frames"][::row["frames"] - 1],
                                 static["frames"], strict=True):
            assert end["state"] == old["state"] == new["state"]
            assert end["time"] == old["time"] == new["time"]
            assert end["static"] == new["job"] != old["job"] == end["frame"]
            assert end["render"] == new["children"]["render"]
            assert end["static_png_sha256"] == new["png_sha256"] == old["png_sha256"]
            assert old["tensor_sha256"] == new["tensor_sha256"]
            assert old["scalar_sha256"] == new["scalar_sha256"]
            assert end["rgb_sha256"] == old["rgb_sha256"]
            assert end["dhash_distance"] == 0
            assert 0 <= end["max_channel_mae"] < 0.056
            if row["format"] == "mp4":
                assert end["max_channel_mae"] == 0


@pytest.mark.parametrize("job,render", [("source", "other"), ("other", "source-render")])
def test_child_or_reused_native_process_cannot_be_claimed_as_independent(job, render):
    source = SimpleNamespace(job_id="source", data={"jobs": {"render": "source-render"}})
    static = SimpleNamespace(job_id=job, data={"jobs": {"render": render}})
    with pytest.raises(ValueError, match="independent"):
        _independent({"job_id": "source"}, {"source"}, static, source)


def test_lossless_pixels_and_gif_color_are_checked_even_if_hash_matches(tmp_path):
    png = tmp_path / "image.png"
    size = 64, 64
    Image.new("RGB", size, "white").save(png)
    original = bytes([255, 255, 255]) * 4096
    assert _compare(png, original, size, True) == {"dhash_distance": 0, "max_channel_mae": 0}
    with pytest.raises(ValueError, match="byte count"):
        _compare(png, original[:-1], size, False)
    with pytest.raises(ValueError, match="independent"):
        _compare(png, b"\xfe" + original[1:], size, True)
    with pytest.raises(ValueError, match="independent"):
        _compare(png, bytes([251, 255, 255]) * 4096, size, False)


def test_out_of_order_model_states_or_playback_and_wrong_requested_limits_are_distinct():
    metadata = dict(streams=[dict(codec_type="video", codec_name="gif", width=100, height=100,
                                  time_base="1/100", duration_ts=10)], frames=[dict(pts=0), dict(pts=5)])
    data = dict(format="gif", width=100, height=100, fps=20, frame_count=2, first_state=38, last_state=40,
                step=2, frames=[dict(state=38, time=0.38), dict(state=40, time=0.4)])
    _timing(metadata, data)
    with pytest.raises(ValueError, match="presentation"):
        _timing(dict(metadata, frames=[dict(pts=0), dict(pts=4)]), data)
    with pytest.raises(ValueError, match="order"):
        _timing(metadata, dict(data, frames=list(reversed(data["frames"]))))
    with pytest.raises(ValueError, match="limits"):
        _timing(metadata, dict(data, first_state=37))


@pytest.mark.parametrize("key,value", [("layer", "outer"), ("state", 39), ("time", 0.4), ("part_id", 2),
                                      ("averaging", "nodal"), ("quantity", "stress_x"), ("file_version", "other"),
                                      ("units", "MPa"), ("time_units", "ms")])
def test_changed_static_field_cannot_pass_by_a_matching_image_alone(key, value):
    common = dict(family_sha256="source", family="shell", quantity="stress_y", part_id=None, units="N",
                  time_units="s", layer="mid", view="right")
    resolved = dict(file_version="4.13.0.1", averaging="none")
    frame = dict(state=38, time=0.38, extrema={"min": -1})
    movie = dict(**common, render_mode="headless", resolved=resolved)
    static = dict(**common, **frame, **resolved, requested_state=38)
    _scope(movie, frame, static)
    with pytest.raises(ValueError, match="Static field"):
        _scope(movie, frame, {**static, key: value})
