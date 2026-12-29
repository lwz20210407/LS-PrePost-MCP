"""Q09 checks for new inner-shell movies and the independent first/last Q02 images."""

import hashlib
import json
import re
import subprocess
from fractions import Fraction
from pathlib import Path

from ls_prepost_mcp.fringe_image import compare
from tests.fringe_archive_evidence import assert_archive_module
from tests.server_policy_evidence import assert_server_extension
from tests.version_policy_evidence import assert_version_extension

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / "docs/decisions/evidence/q09-field-movie"
FILE = FOLDER / "von-mises-d14.json"
DATA = json.loads(FILE.read_bytes())
BUILDS = DATA["verified_builds"]
TIMES = {37: 35.99999237060547, 38: 36.999202728271484, 39: 37.99950408935547}
SELECTORS = {
    "gif": dict(format="gif", first_state=37, last_state=39, step=1, fps=25, width=960, height=540),
    "mp4": dict(format="mp4", start_time=36., end_time=38., step=2, fps=20, width=1280, height=720),
}


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def test_inputs_and_observations_are_distinct_from_the_rejected_mid_layer():
    assert digest(FILE) == "fb347b73df80a7dc9e266260cae3cad489342b31adbc2c205d269636c03b4ffc"
    assert DATA["actual_git_revision"] == "96193f8e751803798e18cda395880a4608af084b"
    assert DATA["source_tree"] == "58ea13abfe8f2a3662adea94f87533da366a322d"
    assert digest(ROOT / "tools/verify_movie_endpoints.py") == DATA["verifier_sha256_lf"]
    assert DATA["prior_sha256_lf"] == {n: digest(FOLDER / n) for n in ("observations.json", "standalone.json")}
    source = json.loads((FOLDER.parent / "q02-fringe-display/titles.json").read_bytes())["sources"]["uqpy"]
    files = DATA["source_files"]
    assert set(files) == {"d3plot", "d3plot01", "d3plot02"}
    assert source["d3plot_sha256"] == files["d3plot"]
    combined = "".join(f"{name}\t{value}\n" for name, value in sorted(files.items()))
    assert hashlib.sha256(combined.encode()).hexdigest() == DATA["family_sha256"] == source["family_sha256"]
    assert DATA["request"] == dict(family="shell", layer="inner", averaging="none", quantity="von_mises",
                                   stored_point="auto", view="isometric", time_units="as_stored", units="as_stored")
    assert DATA["times"] == list(TIMES.values())
    prior = json.loads((FOLDER / "observations.json").read_bytes())
    rejected = [x for x in prior["refused"] if x["parameters"]["quantity"] == "von_mises"]
    assert len(rejected) == 4 and len(prior["refused"]) == 6
    for job in rejected:
        assert job["parameters"]["layer"] == "mid" and job["status"] == "failed"
        assert job["error"]["message"] == "Image disagrees with reader: ['min']"
        assert job["first_frame"]["state"] == 38 and job["first_frame"]["min_id"] == 8


def test_independent_endpoints_match_numerically_and_byte_for_byte_across_both_requests():
    assert [build["version"] for build in BUILDS] == [f"4.{i}.0.1" for i in range(10, 15)]
    assert len({build["executable_sha256"] for build in BUILDS}) == 5
    jobs, csvs = [], {}
    for build in BUILDS:
        assert build["mode"] == ("private_desktop" if build["version"] == "4.14.0.1" else "headless")
        assert (build["config_sha256"] != build["original_config_sha256"]) == (build["version"] == "4.11.0.1")
        static = build["static"]
        assert [s["state"] for s in static] == [37, 39]
        assert [v["request"]["format"] for v in build["videos"]] == ["gif", "mp4"]
        frames = list(static)
        for video in build["videos"]:
            jobs.append(video["job"])
            frames.extend(video["frames"])
            for original, encoded in zip(static, (video["frames"][0], video["frames"][-1]), strict=True):
                for key in original.keys() - {"job", "render", "tensor"}:
                    assert original[key] == encoded[key]
        for frame in frames:
            jobs.extend(frame[key] for key in ("job", "render", "tensor"))
            state = frame["state"]
            assert frame["time"] == TIMES[state]
            assert frame["point"] == 2 and frame["mismatched"] == [75, 0, 75]
            assert 0 < frame["max_abs_error"] < 4e-8
            extrema = frame["extrema"]
            assert extrema["count"] == 75 and frame["legend"]["region_pixels"] > 0
            assert extrema["min"]["state"] == extrema["max"]["state"] == state
            values = {extrema[key]["id"]: extrema[key]["value"] for key in ("min", "max")}
            assert not compare(frame["legend"], time=TIMES[state], values=values, quantity="von_mises")
            if state == 38:
                assert set(values) == {4, 68}
            fields = tuple(frame[k] for k in ("reader_csv", "tensor_csv", "native_csv"))
            assert fields == csvs.setdefault(state, fields)
    assert len(set(csvs.values())) == len(csvs) == 3
    assert len(set(jobs)) == len(jobs) == 115 and all(re.fullmatch("[0-9a-f]{32}", j) for j in jobs)


def test_decoded_pixels_timestamps_cadence_and_simulation_order_including_interior_frame():
    assert set(DATA["tool_sha256"]) == {"ffmpeg", "ffprobe"}
    media = [v for build in BUILDS for v in build["videos"]]
    assert len(media) == len({v["movie_sha256"] for v in media}) == 10
    assert len({frame["rgb"] for video in media for frame in video["frames"]}) == 25
    for video in media:
        stream, request = video["stream"], video["request"]
        gif = request["format"] == "gif"
        assert request == SELECTORS[request["format"]]
        assert video["profile"] == ("full" if gif else "compact")
        assert video["audio"] is False and stream["codec_type"] == "video"
        assert stream["codec_name"] == ("gif" if gif else "h264")
        assert (stream["width"], stream["height"]) == (request["width"], request["height"])
        frame_period = Fraction(1, request["fps"])
        assert Fraction(stream["r_frame_rate"]) * frame_period == 1
        clock = Fraction(stream["time_base"])
        states = list(range(37, 40, request["step"]))
        assert [f["state"] for f in video["frames"]] == states
        assert [tick * clock for tick in stream["pts"]] == [i * frame_period for i in range(len(states))]
        assert stream["duration_ts"] * clock == len(states) * frame_period
        for frame in video["frames"]:
            assert 0 <= frame["dhash_distance"] <= (1 if gif else 0)
            assert 0 <= frame["max_channel_mae"] <= (0.631 if gif else 0)


def test_replayed_movies_bind_rendering_sources_and_reproduce_every_frame():
    path = FOLDER / "von-mises-d35b.json"
    assert digest(path) == "d9870f310970aa9a33194678e8e8279f5428faa05d7cb294c7a44b1494d8dbc0"
    fresh = json.loads(path.read_bytes())
    assert fresh["actual_git_revision"] == "65c6664aa31bd18ea0d82a476e1b49158b7da6cd"
    assert fresh["source_tree"] == "6361b011f11d0a5d4bbb301c132638fed6a5238c"
    assert fresh["source_snapshot_sha256"] == "4fe13d201ff17c7627394d750de59fbe4b58796e8fdab86a9abd84b515731937"
    modules = fresh.pop("modules_sha256_lf")
    assert len(modules) == 24
    root = ROOT / "src/ls_prepost_mcp"
    assert_version_extension(root / "native/versions.py", modules["native/versions.py"])
    path = FOLDER / "von-mises-d56.json"
    assert digest(path) == "0a951c1dcc283fbf694bc263e762cb7e14f0be8d1e82309426d83a06c9b0a90f"
    replay = json.loads(path.read_bytes())
    assert replay["actual_git_revision"] == "9d77ff8f0070e80a7162c399969cc46dbb07ad93"
    assert replay["source_tree"] == "b039eef489d9815e59a6841618defa14799c9f98"
    assert replay["source_snapshot_sha256"] == "f1c33484e536f3b282cd8ce597a5df192b0c26d804e8509b6f742794a20d9509"
    current = replay.pop("modules_sha256_lf")
    assert current.keys() == modules.keys() | {
        "server.py", "tensor_field.py", "field_metrics_tools.py", "field_publication.py", "domain/results/physical.py",
    }
    assert {k for k in modules if current[k] != modules[k]} == {"native/versions.py", "domain/results/lasso_backend.py"}
    path = FOLDER / "von-mises-d68.json"
    assert digest(path) == "7307a27906b5b121837cd684832c475df15480beac2c4f5bb4eabe80c7f6608e"
    exact = json.loads(path.read_bytes())
    assert exact["actual_git_revision"] == "ee5d35c810e1eec60c47a9795940f082dfe33741"
    assert exact["source_tree"] == "887b47436ef1bd6127a2e9150dc469e8d9575bd4"
    assert exact["source_snapshot_sha256"] == "ed28089a392dc5788946f3130206c792a36ac8d4b289a4563983f5d060fa86e1"
    active = exact.pop("modules_sha256_lf")
    assert active.keys() == current.keys()
    assert {k for k in current if current[k] != active[k]} == {
        "server.py", "domain/results/lasso_backend.py", "field_metrics_tools.py", "field_publication.py",
        "fringe_sampling.py", "native/commands.py", "tensor_field.py",
    }
    for name, expected in current.items():
        if name == "server.py":
            assert_server_extension(root / name, expected)
        if expected != active[name]:
            previous = replay["actual_git_revision"] + ":src/ls_prepost_mcp/" + name
            blob = subprocess.check_output(["git", "show", previous], cwd=ROOT)
            assert hashlib.sha256(blob.replace(b"\r\n", b"\n")).hexdigest() == expected
        assert_archive_module(root / name, active[name])
    for record in (fresh, replay, exact):
        assert record.keys() == DATA.keys()
        for key in DATA.keys() - {"actual_git_revision", "source_tree", "source_snapshot_sha256", "verified_builds"}:
            assert record[key] == DATA[key]
    jobs = set()

    def verify(old, new, latest):
        if isinstance(old, dict):
            assert old.keys() == new.keys() == latest.keys()
            for key, value in old.items():
                if key in {"job", "render", "tensor"}:
                    for job in (value, new[key], latest[key]):
                        assert re.fullmatch("[0-9a-f]{32}", job) and job not in jobs
                        jobs.add(job)
                else:
                    verify(value, new[key], latest[key])
        elif isinstance(old, list):
            for first, second, third in zip(old, new, latest, strict=True):
                verify(first, second, third)
        else:
            assert type(old) is type(new) is type(latest) and old == new == latest

    verify(BUILDS, fresh["verified_builds"], replay["verified_builds"])
    assert len(jobs) == 345

    # Only the reader's reformatted scalar CSV is different. Compare all image,
    # time, tensor, native CSV and media bytes, including the interior GIF frame.
    reader_files = []

    def compare_exact(old, new):
        assert type(old) is type(new)
        if isinstance(old, dict):
            assert old.keys() == new.keys()
            for key, value in old.items():
                if key in {"job", "render", "tensor"}:
                    assert re.fullmatch("[0-9a-f]{32}", new[key]) and new[key] not in jobs
                    jobs.add(new[key])
                elif key == "reader_csv":
                    assert re.fullmatch("[0-9a-f]{64}", new[key]) and new[key] != value
                    reader_files.append((value, new[key]))
                else:
                    compare_exact(value, new[key])
        elif isinstance(old, list):
            for a, b in zip(old, new, strict=True):
                compare_exact(a, b)
        else:
            assert old == new

    compare_exact(replay["verified_builds"], exact["verified_builds"])
    assert len(jobs) == 460 and len(reader_files) == 35


def _changes(grid):
    pixels = bytes.fromhex(grid)
    assert len(pixels) == 72
    return [a > b for i, (a, b) in enumerate(zip(pixels, pixels[1:])) if i % 9 < 8]


def test_recompute_decoded_frames_against_independent_static_images_and_intermediate_state():
    path = FOLDER / "decoded-grids.json"
    assert digest(path) == "906bae94869a6b7c74a2259419048f9aaa8af7f2cb0d464d645204d29e635978"
    replay = json.loads(path.read_bytes())
    assert replay["script"] == digest(ROOT / "tools/verify_movie_replay.py")
    original = FOLDER / "von-mises-d68.json"
    assert replay["source"] == digest(original)
    movies = {v["job"]: v for v in replay["movies"]}
    assert len(movies) == len(replay["movies"]) == 10
    endpoints = 0
    for build in json.loads(original.read_bytes())["verified_builds"]:
        independent = {f["state"]: f for f in build["static"]}
        for video in build["videos"]:
            result = movies.pop(video["job"])
            assert result["profile"] == video["profile"] and result["media"] == video["movie_sha256"]
            assert result["version"] == build["version"].replace(".0.1", "").replace(".", "")
            mode = video["request"]["format"]
            settings = SELECTORS[mode]
            pixels = settings["width"] * settings["height"]
            fps = settings["fps"]
            tick = Fraction(result["tick"])
            assert result["fps"] == fps and result["duration_ticks"] * tick * fps == len(video["frames"])
            for i, (frame, ref) in enumerate(zip(result["frames"], video["frames"], strict=True)):
                assert frame["pts"] * tick * fps == i
                state = 37 + i * settings["step"]
                assert frame["state"] == state and frame["time"] == TIMES[state]
                assert all(frame[key] == ref[key] for key in ("png", "rgb", "state", "time"))
                if state in independent:
                    endpoint = independent[state]
                    assert frame["static_job"] == endpoint["job"] != ref["job"]
                    assert frame["png"] == endpoint["png"]
                    endpoints += 1
                else:
                    assert state == 38 and mode == "gif" and frame["static_job"] is None
                a, b = _changes(frame["reference"]), _changes(frame["decoded"])
                assert len(a) == len(b) == 64
                distance = sum(x != y for x, y in zip(a, b, strict=True))
                assert distance == ref["dhash_distance"] <= (1 if mode == "gif" else 0)
                totals = frame["channel_error"]
                assert len(totals) == 3 and all(type(v) is int and v >= 0 for v in totals)
                assert max(totals) / pixels == ref["max_channel_mae"] <= (0.631 if mode == "gif" else 0)
    assert not movies and endpoints == 20
