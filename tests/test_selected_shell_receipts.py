"""Keep direct mode failures distinct from paired-image and raw-field comparisons."""

import hashlib
import json
import re
from pathlib import Path

import numpy as np
import pytest

from examples.workflows.paired_shell_colors import measure_pair
from ls_prepost_mcp import fringe_shell as shell
from ls_prepost_mcp.fringe_image import _RGB, compare
from tests.export_notice_evidence import SERVICE_NAME, check_nonexport_service
from tests.fringe_archive_evidence import (
    assert_current_render,
    assert_current_sampling,
    assert_current_window_reader,
)
from tests.history_columns_evidence import check_history_source
from tests.version_policy_evidence import before_binout_policy

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/decisions/evidence"
FOLDER = EVIDENCE / "q02-part-averaging"
BUILDS = ["4.10.0.1", "4.11.0.1", "4.12.0.1", "4.13.0.1"]
REPORT = "d98ded8c341f80a2309bc8e8dc5be37aa81258d600d08f0110a5da1e8064def8"


def sha(blob):
    return hashlib.sha256(blob).hexdigest()


def stamp(obj):
    return sha((json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n").encode())


def _proof():
    raw = (FOLDER / "native-d70.json").read_bytes().replace(b"\r\n", b"\n")
    assert sha(raw) == REPORT
    return json.loads(raw)


def _rows(pair, name, checksum):
    path = FOLDER / pair[name]
    assert path.parent == FOLDER and re.fullmatch(name + r"-41[02]\.jsonl", path.name)
    items = [json.loads(row) for row in path.read_text(encoding="utf8").splitlines()]
    assert stamp(items) == pair[checksum]
    return items


def _record(name):
    return json.loads((EVIDENCE / (name + ".json")).read_bytes())


def test_capture_and_additional_reader_sources_are_bound():
    data = _proof()
    source = data["source"]
    assert source["head"] == "bb06f980b681093288a4f177687020adc46d2e6e"
    assert source["tree"] == "6657a4e2bf9e59e4cb1b16e3365ae791750c5a1b"
    assert source["snapshot"] == "1d3cf75304e0f5cd9f8030685cff6a614ba02eef74d0e57c513261851974d9af"
    assert not source["candidate"] and len(source["pins"]) == 38
    assert data["plan_sha256"] == "ee826084dcb8482896c4aea84859bfb097a7911cf70ea461d0797f40d1137881"
    assert data["input_data"] == _record("q02-fringe-display/titles")["sources"]["bolt"]
    assert data["input_data"]["files"] == 103
    assert data["input_sha256"] == "bf4a1d170c679d151964725e5e9433b225dc65b40bd74cb13d54b521bb0a5359"
    assert len(data["additional_checks"]) == 5
    pins = source["pins"] | data["additional_checks"]
    assert len(pins) == 43 and "src/ls_prepost_mcp/domain/results/export.py" in pins
    pins["examples/workflows/paired_shell_colors.py"] = data["offline_example_sha256"]
    for name, expected in pins.items():
        if name == "src/ls_prepost_mcp/fringe_render.py":
            assert_current_render(ROOT / name, expected)
        elif name == "src/ls_prepost_mcp/fringe_sampling.py":
            assert_current_sampling(ROOT / name, expected)
        elif name == "src/ls_prepost_mcp/fringe_window_image.py":
            assert_current_window_reader(ROOT / name, expected)
        elif name in {"src/ls_prepost_mcp/native_results.py", "src/ls_prepost_mcp/history_tools.py"}:
            check_history_source(ROOT / name, expected)
        elif name == SERVICE_NAME:
            check_nonexport_service(ROOT / name, expected)
        else:
            assert sha(before_binout_policy(ROOT / name)) == expected, name
    layers = _record("q02-shell-layer/verified-d14")["layer_selection"]
    assert data["part_layer"] in layers
    assert len(layers) == 12
    for minor in range(10, 14):
        observations = [row for row in layers if row["version"] == f"4.{minor}.0.1"]
        assert {row["selector"]: row["point"] for row in observations} == {"mid": 1, "inner": 2, "outer": 3}
        for row in observations:
            assert row["count"] == 556 and row["max_abs"] == 0
            assert row["mismatched_components"].count(0) == 1
            assert row["mismatched_components"][row["point"] - 1] == 0


def test_every_mode_uses_independent_jobs_and_the_same_time_axis():
    data = _proof()
    assert list(data["versions"]) == BUILDS
    times = data["times"]
    shape = data["geometry"]
    assert len(times) == 102 and np.all(np.diff(times) > 0) and times[-2] < 5 < times[-1]
    assert np.argmin(np.abs(np.array(times) - 5.0)) + 1 == 102
    assert times[-2:] == [shape["prior_time"], shape["time"]]
    assert (shape["elements"], shape["nodes"], shape["differing_nodes"]) == (556, 617, 495)
    seen = set()
    for version, attempt in data["versions"].items():
        rows = attempt["measurements"]
        assert rows.keys() == attempt["field_checks"].keys() == {"default", "nodal", "none"}
        archived = dict(source=data["source"], input_sha256=data["input_sha256"], geometry=shape,
                        plan_sha256=data["plan_sha256"], measurements=rows,
                        readback_sha256=data["audit_sha256"], attempt=attempt["attempt"])
        assert stamp(archived) == attempt["audit_result_sha256"]
        assert len({x["image_sha256"] for x in rows.values()}) == 3
        for key in ("native_csv_sha256", "live_csv_sha256", "all_csv_sha256", "script_sha256"):
            assert len({x[key] for x in rows.values()}) == 1
        for key, row in rows.items():
            jobs = [row["job"], row["overview_native"], row["prepared"], *row["jobs"].values()]
            assert set(row["jobs"]) == {"overview", "reader", "population", "render"}
            assert all(re.fullmatch("[a-f0-9]{32}", job) for job in jobs)
            assert len(set(jobs)) == 7 and seen.isdisjoint(jobs)
            seen.update(jobs)
            assert row["version"] == version and row["private_desktop"] == (version == "4.14.0.1")
            assert row["profile"] == ("compact" if version in {"4.11.0.1", "4.13.0.1"} else "full")
            assert row["state_times_sha256"] == stamp(times)
            assert row["state"] == 102 and row["matched_time"] == times[-1]
            assert row["requested_time"] == (5.0 if key == "nodal" else None)
            assert row["time_offset"] == (times[-1] - 5.0 if key == "nodal" else None)
            args = dict(family="shell", quantity="stress_y", part_id=20, stored_point=1, layer="mid",
                        units="as_stored", time_units="as_stored")
            changes = dict(default=dict(state=102), nodal=dict(time=5., averaging="nodal"),
                           none=dict(state=102, averaging="none", zoom=1.2))
            assert row["args"] == args | changes[key]
            assert row["mode"] == ("minmax" if key == "default" else key)
            assert row["stored_point"] == 1
            scl, commands = shell.averaging_program(
                102, times[-1], [shape["low"], shape["high"]], "stress_y", "mid", 1, row["mode"],
                part_id=20, zoom=1.2,
            )
            assert sha(scl.encode()) == row["script_sha256"]
            assert sha(commands.encode()) == row["program_sha256"]
    assert len(seen) == 21 * len(BUILDS)


@pytest.mark.parametrize("version", BUILDS)
def test_reader_and_population_match_the_native_legend_and_stored_y_stress(version):
    data = _proof()
    case = data["versions"][version]
    baseline = data["versions"][BUILDS[0]]["paired"]
    centers = _rows(baseline, "centers", "center_table_sha256")
    values = {uid: y for uid, _, _, _, y, *_ in centers}
    assert len(values) == len(centers) == 556
    assert stamp(sorted(values.items())) == data["geometry"]["values_sha256"]
    assert stamp(sorted(values)) == data["geometry"]["ids_sha256"]
    for key, mode in case["measurements"].items():
        assert mode["maximum_error"] == 0
        assert mode["titles"]["result_label_kind"] == "native"
        assert mode["titles"]["source"] == mode["titles"]["observed"] == "Bolted Connection Type b"
        assert mode["titles"]["result_name"] == "y-stress"
        assert not compare(mode["image"], time=mode["matched_time"], values=values, quantity="stress_y")
        scans = case["field_checks"][key]
        assert scans.keys() == {"reader", "population"}
        assert scans["reader"]["metadata_sha256"] != scans["population"]["metadata_sha256"]
        for field in scans.values():
            assert field["value_sha256"] == stamp(sorted(values.items()))
            assert field["rows"] == 556 and field["extrema"] == {
                "min": {"id": 200306, "state": 102, "value": min(values.values())},
                "max": {"id": 200350, "state": 102, "value": max(values.values())},
                "count": 556,
            }
        if key != "none":
            result = mode["proof"]
            assert result["status"] == "succeeded" and result["requested"] == result["observed"] == mode["mode"]
            assert result["elements"] == 556 and result["nodes"] == 617
            assert result["mismatches"][mode["mode"]] == 0 and result["patches"] > 0


@pytest.mark.parametrize("version", BUILDS[:4])
def test_paired_observation_is_reproducible_without_overriding_the_single_png_failure(version):
    case = _proof()["versions"][version]
    pair = case["paired"]
    ix = BUILDS.index(version)
    baseline = _record("q02-variable-matrix/replay-d56")["matrix"]["shell-thickness"]
    older = _record("q02-variable-matrix/five-builds-d56")[ix]
    replay = _record("q02-variable-matrix/reader-d65")["profiles"][ix]
    row = baseline | older["changes"]["shell-thickness"] | replay["changes"]["shell-thickness"]
    assert replay["archive_sha256"] == pair["control_archive_sha256"]
    assert row["job"] == pair["control_job"] and row["jobs"]["render"] == pair["control_render"]
    assert row["png_sha256"] == pair["control_image_sha256"]
    assert row["native_sha256"] == pair["control_native_sha256"]
    assert row["version"] == version and row["state"] == 102 and row["arguments"]["part_id"] == 20
    for record in case["measurements"].values():
        for key in ("exe_sha256", "config_sha256"):
            assert older["profile_hashes"][key] == record[key]
    centers = _rows(pair, "centers", "center_table_sha256")
    samples = _rows(pair, "samples", "samples_count_sha256")
    ids = np.array([r[0] for r in centers])
    assert len(ids) == len(set(ids)) == 556
    assert np.array_equal(ids, np.arange(200000, 200556))
    assert len(samples) == len(set(tuple(r[:4]) for r in samples))
    assert all(uid in ids and min(a, b, c) >= 0 and max(a, b, c) <= 9 and n > 0 for uid, a, b, c, n in samples)
    expanded = np.repeat(np.array(samples)[:, :4], [r[-1] for r in samples], axis=0)
    site_ids = expanded[:, 0] - ids[0]
    keys = np.r_[np.arange(len(ids)), site_ids]
    a = np.array([r[5:8] for r in centers], dtype=np.uint8)[keys]
    b = np.array([r[8:] for r in centers], dtype=np.uint8)[keys]
    palette = np.array(_RGB, dtype=np.uint8)
    thickness, observed, stats = measure_pair(a, b, palette)
    shell.check_bands(ids, np.array([r[3] for r in centers]), thickness[:len(ids)])
    shell.check_bands(ids, np.array([r[4] for r in centers]), observed[:len(ids)])
    classification = shell.classify(expanded[:, 1:], observed[len(ids):], "none")
    proof = pair["certification"]
    assert proof["status"] == "succeeded" and proof["method"] == "paired_thickness"
    assert proof["colors"] == stats and proof["matched_intensity_pixels"] == pair["matched_intensity_pixels"]
    assert proof["matched_intensity_pixels"] > 1_000_000
    for key, expected in classification.items():
        assert proof[key] == expected
    assert proof["distinct"] > 0 and proof["mismatches"]["minmax"] > proof["mismatches"]["nodal"] > 0
    # Replay the original single-image criterion separately. Keep every failing site.
    single = case["measurements"]["none"]["proof"]
    assert single["status"] == "failed" and single["observed"] is None
    rgb = b[len(ids):]
    error = np.abs((rgb.astype(float) * 255 / rgb.max(axis=1, keepdims=True))[:, None] - palette).max(axis=2)
    failed = (error.min(axis=1) > 3) | (np.sort(error, axis=1)[:, 1] <= 20)
    assert int(failed.sum()) == single["failed_patches"] == 15
    assert np.unique(expanded[failed, 0]).tolist() == single["offending_elements"] == [200329]
    assert np.unique(rgb[failed], axis=0).tolist() == single["rgb"] == [[195, 89, 4]]
    assert single["max_color_error"] == error.min(axis=1).max()


def test_window_mode_retains_both_rejections_and_the_unaveraged_publication():
    data = _proof()
    window = data["window_attempt"]
    assert window["version"] == "4.14.0.1" and window["attempt"] == "fe"
    assert set(window["measurements"]) == {"default", "nodal", "none"}
    base = data["versions"][BUILDS[0]]
    pts = _rows(base["paired"], "centers", "center_table_sha256")
    values = {uid: y for uid, _, _, _, y, *_ in pts}
    seen = set()
    for key, row in window["measurements"].items():
        assert row["version"] == window["version"] and row["private_desktop"] is True
        assert row["profile"] == "full" and row["state"] == 102 and row["matched_time"] == data["times"][-1]
        assert row["state_times_sha256"] == stamp(data["times"])
        earlier = base["measurements"][key]
        for name in ("args", "mode", "script_sha256", "program_sha256", "native_csv_sha256",
                     "live_csv_sha256", "all_csv_sha256", "titles"):
            assert row[name] == earlier[name], name
        assert row["maximum_error"] == 0
        assert not compare(row["image"], time=row["matched_time"], values=values, quantity="stress_y")
        for which in ("reader", "population"):
            field = row["field_checks"][which]
            reference = base["field_checks"][key][which]
            assert field["manifest_sha256"] != reference["manifest_sha256"]
            assert field == reference | {"manifest_sha256": field["manifest_sha256"]}
        jobs = [row["job"], row["overview_native"], row["prepared"], *row["jobs"].values()]
        assert len(set(jobs)) == 7 and seen.isdisjoint(jobs)
        seen.update(jobs)
        proof = row["proof"]
        assert proof == dict(status="failed", observed=None, requested=row["mode"], code="unreadable",
                             error="Inconsistent projected mesh strokes")
        if key == "none":
            assert row["status"] == "succeeded" and row["published"] and row["error"] is None
        else:
            assert row["status"] == "failed" and not row["published"]
            assert row["error"] == {"type": "PatchError", "message": proof["error"]}
    assert len(seen) == 21


def test_window_unaveraged_time_matches_state_without_promoting_either_failed_mode():
    # Keep this separate from the initial series and its two public failures.
    blob = (FOLDER / "window-time-d70.json").read_bytes().replace(b"\r\n", b"\n")
    assert sha(blob) == "a970fa522258af0141da30885802996422064af2687fd998873e949f6fc6b222"
    trace = json.loads(blob)
    assert trace["attempt"] == "ft" and trace["version"] == "4.14.0.1"
    assert trace["plan_sha256"] == "d7c92e30ba0ed6ca1c5a7e72df9ad2bb5eb67ce7083eafa3a778e1444e9c3991"
    assert trace["measurements"].keys() == {"none_time"}
    measured = trace["measurements"]["none_time"]
    data = _proof()
    prior = data["window_attempt"]["measurements"]["none"]
    assert trace["requested_time"] == 5.0 and trace["time_offset"] == data["times"][-1] - 5.0
    assert measured["state"] == 102 and measured["matched_time"] == data["times"][-1]
    assert measured["args"] == {k: v for k, v in prior["args"].items() if k != "state"} | {"time": 5.0}
    assert measured.keys() == prior.keys()
    assert {k for k in measured if measured[k] != prior[k]} == {
        "args", "engine_sha256", "field_checks", "job", "jobs", "overview_native", "prepared", "receipt_sha256"
    }
    for key, field in prior["field_checks"].items():
        fresh = measured["field_checks"][key]
        assert {k for k in field if field[k] != fresh[k]} == {"manifest_sha256"}
    assert measured["published"] and measured["status"] == "succeeded"
    assert measured["proof"]["status"] == "failed"
    assert all(data["window_attempt"]["measurements"][key]["published"] is False for key in ("default", "nodal"))

    def jobs(record):
        return {record["job"], record["overview_native"], record["prepared"], *record["jobs"].values()}

    old = [r for capture in [*data["versions"].values(), data["window_attempt"]]
           for r in capture["measurements"].values()]
    assert len(set.union(*(jobs(row) for row in old), jobs(measured))) == 16 * 7
