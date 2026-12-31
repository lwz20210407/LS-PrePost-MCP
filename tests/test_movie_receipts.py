"""Q09 full/compact movies, verified child frames, independent decode and two failure modes."""

import hashlib
import json
from decimal import Decimal
from fractions import Fraction
from itertools import product
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "docs/decisions/evidence"
FILE = EV / "q09-field-movie/observations.json"
DATA = json.loads(FILE.read_bytes())
VIDEOS = DATA["published"]
VERSIONS = {"4.13.0.1": "headless", "4.14.0.1": "private_desktop"}
AXIS = {38: 36.999202728271484, 39: 37.99950408935547, 40: 38.0006103515625}


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def test_movie_captures_bind_controller_and_encoder():
    assert digest(FILE) == "538165d9370d9f54a1e12e18bc1051edbc82755270a5a9651c834d75b84e6bc8"
    early, revised = DATA["trees"]
    assert early["tree"] == "73575498794ae08f31da0c5fe0c72db36d952e88"
    assert revised["tree"] == "b94c05f893871c58fb34f67bfba5a297eb494796"
    a, b = early["modules_sha256_lf"], revised["modules_sha256_lf"]
    assert a.keys() == b.keys() and {name for name in a if a[name] != b[name]} == {"fringe_window_shell.py"}
    for name in ("movie_tools.py", "movie_media.py"):
        assert digest(ROOT / "src/ls_prepost_mcp" / name) == a[name]
    assert all(v["tree"] == DATA["trees"][v["version"] == "4.14.0.1"]["tree"] for v in VIDEOS)


def test_published_movies_keep_q02_checks_decode_every_state_and_respect_timing():
    inputs = json.loads((EV / "q02-fringe-display/titles.json").read_bytes())["sources"]
    assert len(VIDEOS) == 4 and len({v["movie_sha256"] for v in VIDEOS}) == 4
    assert {(v["version"], v["format"]) for v in VIDEOS} == set(product(VERSIONS, ("gif", "mp4")))
    assert len({v["executable_sha256"] for v in VIDEOS}) == 2
    assert len({f["job"] for v in VIDEOS for f in v["frames"]}) == 10
    assert len({f["rgb_sha256"] for v in VIDEOS for f in v["frames"]}) == 10
    for video in VIDEOS:
        stream, options = video["stream"], video["parameters"]
        gif = video["format"] == "gif"
        assert video["status"] == "succeeded" and video["audio"] is False
        assert video["profile"] == ("full" if gif else "compact")
        assert video["family_sha256"] == inputs["uqpy"]["family_sha256"]
        assert video["render_mode"] == options["render_mode"] == VERSIONS[video["version"]]
        assert video["quantity"] == options["quantity"] == "stress_y"
        assert options["units"] == options["time_units"] == "as_stored"
        assert options["family"] == "shell" and options["stored_point"] == "auto"
        assert options["layer"] == "mid" and video["stored_point"] == 1
        assert video["fps"] == options["fps"] == Fraction(stream["r_frame_rate"]) == 20
        assert video["step"] == options["step"] == (1 if gif else 2)
        if gif:
            assert (options["first_state"], options["last_state"]) == (38, 40)
        else:
            assert (options["start_time"], options["end_time"]) == (AXIS[38], AXIS[40])
        states = list(range(38, 41, video["step"]))
        assert [f["state"] for f in video["frames"]] == video["states"] == states
        assert stream["codec_type"] == "video" and stream["codec_name"] == ("gif" if gif else "h264")
        assert stream["width"] == options["width"] == 1280 and stream["height"] == options["height"] == 720
        assert int(stream["nb_frames"]) == len(states)
        assert Fraction(stream["time_base"]) * stream["duration_ts"] == Fraction(len(states), video["fps"])
        for frame in video["frames"]:
            assert frame["time"] == AXIS[frame["state"]]
            assert frame["dhash_distance"] == 0
            assert 0 <= frame["max_channel_mae"] < 0.056
            if not gif:
                assert frame["max_channel_mae"] == 0
            if video["version"] == "4.14.0.1":
                assert frame["colored_pixels"] == {38: 18735, 39: 18369, 40: 18368}[frame["state"]]


def test_endpoints_match_separate_q02_runs_and_raw_tensors_match_between_builds():
    for version in VERSIONS:
        pair = sorted((v for v in VIDEOS if v["version"] == version), key=lambda v: v["format"])
        gif, mp4 = (v["frames"] for v in pair)
        for a, b in zip(gif[::2], mp4, strict=True):
            assert a["job"] != b["job"] and a["children"]["render"] != b["children"]["render"]
            assert a["png_sha256"] == b["png_sha256"]
    for state in AXIS:
        rows = [f for v in VIDEOS for f in v["frames"] if f["state"] == state]
        assert len({f["tensor_sha256"] for f in rows}) == 1
        assert len({f["scalar_sha256"] for f in rows}) == 1
        assert len({f["png_sha256"] for f in rows}) == 2


def test_rejections_remain_separate_from_verification():
    refused = DATA["refused"]
    assert len(refused) == 6
    assert len({r[k] for r in VIDEOS + refused for k in ("job", "overview")}) == 20
    assert all(r["tree"] == DATA["trees"][0]["tree"] and r["status"] == "failed" for r in refused)
    assert all("movie_sha256" not in r and r["first_frame"]["state"] == 38 for r in refused)
    boundary = [r for r in refused if r["parameters"]["quantity"] == "von_mises"]
    assert {(r["version"], r["profile"]) for r in boundary} == set(product(VERSIONS, ("full", "compact")))
    for row in boundary:
        frame = row["first_frame"]
        assert row["error"]["message"] == "Image disagrees with reader: ['min']" and frame["min_id"] == 8
        shown = Decimal(frame["min_label"])
        assert abs(shown - Decimal(str(frame["native"]))) < Decimal("5e-11")
        assert abs(shown - Decimal(str(frame["reader"]))) > Decimal("5e-11")
    projection = [r for r in refused if r["parameters"]["quantity"] == "stress_y"]
    assert len(projection) == 2
    for row in projection:
        assert row["version"] == "4.14.0.1" and row["error"]["message"] == "Hole in projected face"
        current, = [v for v in VIDEOS if v["parameters"] == row["parameters"]]
        assert current["frames"][0]["png_sha256"] == row["first_frame"]["png_sha256"]


def test_examples_use_the_successful_private_desktop_routes():
    blocks = FILE.with_name("report.md").read_text(encoding="utf8").split("~~~json")[1:]
    direct, compact = (json.loads(b.split("~~~")[0]) for b in blocks)
    assert compact["operation"] == "export_movie" and compact["execution"] == "direct"
    for profile, params in (("full", direct), ("compact", compact["arguments"])):
        video, = [v for v in VIDEOS if v["version"] == "4.14.0.1" and v["profile"] == profile]
        assert params.pop("path") == "uqpy/d3plot"
        assert dict(view="isometric", **params) == {k: v for k, v in video["parameters"].items() if v is not None}
