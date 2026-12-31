"""Reconcile the five native renderers, including the original rejected titles."""

import hashlib
import json
import re
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from ls_prepost_mcp import fringe_image, fringe_window_title

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/decisions/evidence"
FOLDER = EVIDENCE / "q02-printed-titles"
RECORD = (FOLDER / "observations.json").read_bytes().replace(b"\r\n", b"\n")
DATA = json.loads(RECORD)
PROFILES = DATA["profiles"]
BUILDS = ("410", "411", "412", "413", "414")


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def test_capture_is_bound_to_the_published_result_family_and_decoders():
    assert digest(RECORD) == "f526f11a92b895395ec3d55bf0ed3f20c0528783e256f1f81cfcf5fd8ee0cf65"
    assert DATA["revision"] == {
        "head": "fa95be45cdcd25868549bc2e7f4ec1ce3fc82162",
        "tree": "eabaad3c5c0fd861b9dd92e71e610e5657f15f67",
        "snapshot": "b4b262112a57f4af645666f0b5c98c359f731d9c2aee7654bf27df47124a5580",
        "count": 1513,
    }
    family = json.loads((EVIDENCE / "q02-fringe-display/titles.json").read_bytes())
    assert DATA["source"] == family["sources"]["solid-int"]
    assert DATA["source"]["files"] == 23
    assert DATA["source"]["family_sha256"] == "96246de14d674002e26cc95c6be90d0cdf987c59d15a4efc4227bdfc07637fdf"
    assert len(DATA["source_files_lf"]) == 8
    for module, expected in DATA["source_files_lf"].items():
        assert re.fullmatch(r"src/ls_prepost_mcp/(native/)?fringe_\w+\.py", module)
        ref = DATA["revision"]["head"] + ":" + module
        actual = subprocess.check_output(["git", "show", ref], cwd=ROOT, timeout=20)
        assert digest(actual) == expected, module
    assert set(PROFILES) == set(BUILDS)
    assert len({x["version"]["program"] for x in PROFILES.values()}) == 5


@pytest.mark.parametrize("build", BUILDS)
def test_original_file_titles_and_result_names_survive_mcp_publication(build):
    profile = PROFILES[build]
    captures = profile["captures"]
    window = build == "414"
    assert profile["version"]["build"] == "4." + build[1:] + ".0.1"
    assert profile["profile"] == ("compact" if build in ("411", "413") else "full")
    assert len(captures) == (19 if window else 10)
    expected = "".join(chr(i) for i in range(33, 127))
    reordered = expected[::2][::-1] + expected[1::2][::-1]
    for prefix, text in (("a", expected), ("b", reordered)):
        sequence = [captures[prefix + str(i)]["title"] for i in range(3)]
        assert sequence == ["T " + text[i:i+32] + "Z" for i in range(0, len(text), 32)]
        assert set("".join(sequence)) == {chr(i) for i in range(32, 127)}
    assert [captures["z" + str(i)]["title"] for i in range(4)] == [
        "Bolt B / IMPACT 3.4 [AB] (Z-12)",
        "WELD && CORE @ N0.2 mN / X-Y:ok",
        "HEXA-08 + node 003 | Vx=-2.57e-3",
        "@M &w A@ Number_42? {case} #7.Z",
    ]
    assert len({r["png"] for r in captures.values()}) == len(captures)
    for field in ("native", "csv", "cfile", "scl"):
        assert len({r[field] for r in captures.values()}) == 1
    for key, row in captures.items():
        assert row["render_mode"] == ("private_desktop" if window else "headless")
        assert row["pixels"] == ([1657, 767] if window else [3300, 2550])
        assert row["name"] == ("Z-displacement" if window else "z-displacement")
        assert row["state"] == 22 and row["time"] == 0.10000019520521164
        assert (row["min_id"], row["minimum"]) == (29, -15.000000953674316)
        assert (row["max_id"], row["maximum"]) == (27, 0.0)
        assert 0 <= row["max_error"] <= 1e-6
        assert len(row["jobs"]) == 6 and {row["parent"], row["render"]} <= set(row["jobs"])
        for name in ("family", "header", "png", "below_title", "engine", "parent_record", "native", "csv", "cfile", "scl"):
            assert re.fullmatch("[a-f0-9]{64}", row[name])
        if key[0] in "abz":
            other = PROFILES["413"]["captures"][key]
            assert all(row[name] == other[name] for name in ("title", "family", "header", "native", "csv"))
        title = row["title"]
        header = SimpleNamespace(title=title, title2=title.ljust(72))
        decoder = fringe_window_title if window else fringe_image
        assert decoder.match_title(header, title)["source"] == title
        with pytest.raises(ValueError):
            decoder.match_title(header, title + "!")
    assert len({r["below_title"] for r in captures.values()}) == (10 if build == "411" else 1)


def test_failed_jobs_remain_failed_and_each_has_a_separate_native_rerun():
    failures = DATA["failed"]
    assert DATA["previous_head"] == "6cbe9745386fc71ff5f40dfc85f983bf87920988"
    assert len(failures) == 30 and failures.keys() == DATA["identical_previous"].keys()
    new = [row for part in PROFILES.values() for row in part["captures"].values()]
    used = {job for row in new for job in row["jobs"]}
    assert len(new) == 59 and len(used) == 354
    assert all(re.fullmatch(r"[a-f0-9]{32}", uid) for uid in used)
    for name, prior in failures.items():
        label, key = name.split("-")
        build = label[:3]
        fresh = PROFILES[build]["captures"][key]
        assert prior["status"] == "failed" and "glyph" in prior["reason"]
        assert prior["build"] == PROFILES[build]["version"]["build"]
        assert prior["parent"] not in used and prior["render"] not in used
        used.update([prior["parent"], prior["render"]])
        assert all(prior[k] == fresh[k] for k in ("title", "name", "family", "header"))
        assert (prior["png"] == fresh["png"]) == DATA["identical_previous"][name] == (build != "411")
    assert len(used) == 414


def test_frame_rate_differences_and_temporary_configuration_are_separate():
    profile = PROFILES["411"]
    for key, row in profile["captures"].items():
        if key == "a0":
            assert row["diff_to_a0_below_title"] == 0 and row["diff_rectangle"] is None
        else:
            assert 0 < row["diff_to_a0_below_title"] <= 1142
            x0, y0, x1, y1 = row["diff_rectangle"]
            assert 6 <= x0 <= x1 <= 108 and 2517 <= y0 <= y1 <= 2543
    reference = DATA["controls"]
    assert reference["config"] != profile["version"]["config"]
    assert reference["a0"] == reference["repeat"] != reference["z0"]
    assert reference["different_pixels"] > 0
    left, top, right, bottom = reference["rectangle"]
    assert 40 <= left <= right < 1552 and 6 <= top <= bottom < 46
    controls = reference["reruns"]
    assert set(controls) == {"a0y", "a0yr", "z0y"}
    assert len({row[k] for row in controls.values() for k in ("parent", "render")}) == 6
    for key, row in controls.items():
        assert row["png"] == reference[key[:2]]
