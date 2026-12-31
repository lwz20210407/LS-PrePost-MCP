"""Check fresh D14 job identities, native process counts, raw CSV continuity and PNG differences."""

import hashlib
import json
import re
from pathlib import Path

EVIDENCE = Path(__file__).resolve().parents[1] / "docs/decisions/evidence"
CASES = {
    "shell": ("q02-shell-layer", "verified-window.json", "verified-d14.json", "6559c40ea44a32c78c23e31b553c527973940f6f8045b16eda8006980962eeb3"),
    "auto": ("q02-auto-point", "observations-window.json", "observations-d14.json", "9d3317dfd9a1620ba4d8c2554bd1e1c250eee783f5e94a845a1098b25e1ae93a"),
    "window": ("q02-window-fringe", "observations.json", "observations-d14.json", "94f0044b1d01d15f65a0abeab1df35a71139eef47552e8c826b8617dc97f203e"),
}
TREE = "58ea13abfe8f2a3662adea94f87533da366a322d"


def load(path, digest):
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == digest
    return json.loads(raw)


def pair(kind):
    directory, archive, fresh, expected = CASES[kind]
    data = load(EVIDENCE / directory / fresh, expected)
    previous = load(EVIDENCE / directory / archive, data["prior_sha256_lf"])
    return previous, data


def test_d14_capture_is_distinct_and_profile_counts_are_native_processes():
    groups = {}
    for kind in CASES:
        previous, current = pair(kind)
        assert current["actual_git_revision"] == "96193f8e751803798e18cda395880a4608af084b"
        assert current["source_snapshot_sha256"] == (
            "ed08ff321a57eb7c93a89650eaaa1a4977bca536499a5934aacf1e2fb02b2327"
        )
        assert current["tree" if kind == "auto" else "execution_tree"] == TREE
        assert current["module_sha256_lf"].keys() == previous["module_sha256_lf"].keys()
        for name, stats in current["verified_native_groups"].items():
            assert name not in groups
            assert re.fullmatch("[a-f0-9]{64}", stats["manifests_sha256"])
            assert re.fullmatch("[a-f0-9]{64}", stats["config_sha256"])
            groups[name] = stats
    expected = {kind + str(v): (count, 0) for v in range(410, 414) for kind, count in (("shell", 7), ("auto", 17))}
    expected.update(windowcompact=(28, 9), windowfull=(28, 9))
    assert {k: (s["native"], s["private_desktop"]) for k, s in groups.items()} == expected
    for v in range(410, 414):
        assert groups[f"auto{v}"]["config_sha256"] == groups[f"shell{v}"]["config_sha256"]
    for name in ("windowcompact", "windowfull"):
        assert groups[name]["config_sha256"] == pair("window")[1]["config_sha256"]


def test_replay_preserves_all_measurements_except_identified_fps_digits():
    old_jobs = set()
    fresh_jobs = set()

    def check(before, after, keys):
        for key in keys:
            old = before.pop(key)
            new = after.pop(key)
            assert re.fullmatch("[0-9a-f]{32}", new) and new not in fresh_jobs
            assert re.fullmatch("[0-9a-f]{32}", old) and old not in old_jobs
            old_jobs.add(old)
            fresh_jobs.add(new)

    for kind, key, count in (("shell", "renders", 8), ("auto", "rows", 20), ("window", "cases", 18)):
        previous, current = pair(kind)
        changes = set()
        if kind == "window":
            assert current["version"] == previous["version"] == "4.14.0.1"
            for k in ("config_sha256", "executable_sha256"):
                assert previous[k] == current[k]
            assert previous[key].keys() == current[key].keys()
            for name in previous[key]:
                a = previous[key][name].pop("runs")
                b = current[key][name].pop("runs")
                assert set(a) == set(b) == {"compact", "full"}
                for profile in a:
                    assert a[profile].keys() == b[profile].keys()
                    check(a[profile], b[profile], list(a[profile]))
        else:
            for a, b in zip(previous[key], current[key], strict=True):
                if kind == "auto":
                    names = ["job_id", "tensor_job"]
                    if a["status"] == "succeeded":
                        names.extend(["reader_job", "plot_job"])
                    check(a, b, names)
                else:
                    for row in (a, b):
                        assert row["tensor"].pop("job") == row["native_tensor_job"]
                    check(a, b, ["render_job", "native_tensor_job", "native_plot_job"])
                if a.get("image_sha256") != b.get("image_sha256"):
                    version = b["file_version"] if kind == "auto" else b["version"]
                    assert version == "4.11.0.1"
                    changes.add((version, b["name"] if kind == "auto" else b["case"]))
                    assert re.fullmatch("[0-9a-f]{64}", b.pop("image_sha256"))
                    assert re.fullmatch("[0-9a-f]{64}", a.pop("image_sha256"))
        assert previous[key] == current[key]
        if kind == "shell":
            for a, b in zip(previous["ambiguous"], current["ambiguous"], strict=True):
                check(a, b, ["job"])
                assert a == b
        audit = current["png_replay"]
        assert audit["checked"] == count and audit["identical"] == count - len(changes)
        assert len(changes) == len(audit["fps_only"]) == {"shell": 2, "auto": 5, "window": 0}[kind]
        assert {(row["version"], row["case"]) for row in audit["fps_only"]} == changes
        for row in audit["fps_only"]:
            left, top, right, bottom = row["bbox_xyxy_inclusive"]
            assert 4 <= left <= right < 116 and 2515 <= top <= bottom < 2546
            assert 0 < row["pixels"] <= (right - left + 1) * (bottom - top + 1)
            assert row["fps_suffix_rgba_sha256"] == "ff6ec0c4029ff628608c57a835160de46fa8aaabefb08b2bcfd0122b5dd6481e"
    assert len(fresh_jobs) == len(old_jobs) == 248 and fresh_jobs.isdisjoint(old_jobs)
    interrupted = pair("shell")[1]["interrupted_413"]
    assert interrupted["incomplete_plot"] not in fresh_jobs
    assert interrupted["prior_completed_plot"] not in fresh_jobs
    assert interrupted["incomplete_status"] == "created" and interrupted["counted"] is False


def test_offline_refusals_and_prior_calibration_do_not_inflate_replay_counts():
    old, current = pair("shell")
    assert current["historical_preflight_tree"] == old["execution_tree"]
    for key in ("layer_selection", "layer_selection_source", "host_refusals", "preflight_replays"):
        assert old[key] == current[key]
    assert len(current["host_preflight_d14"]) == 3
    for case, reference in zip(current["host_preflight_d14"], old["host_refusals"], strict=True):
        assert case["case"] == reference["case"] and case["error"] == reference["error"]
        assert case["executed_native"] is False and case["version"] is None
        assert case["state"] == 1 and case["layer"] == "mid"
        assert case["source_sha256"] == [file["sha256"] for file in reference["files"]]
