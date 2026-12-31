"""Evidence checks distinguish three-way native probes from the client preparation."""
import hashlib
import json
import re
from pathlib import Path

from examples.workflows.rotation_macro import FRAMES, SOURCE_SHA256

EVIDENCE = Path(__file__).resolve().parents[1] / "docs/decisions/evidence"


def test_rotation_preserves_rejection_and_sampled_rgb_failures():
    old = json.loads((EVIDENCE / "a05-public-replay/observations.json").read_bytes())
    original, = [r for r in old["original_records"] if r["macro_name"] == "rotate"]
    result = json.loads((EVIDENCE / "a05-rotation/probes.json").read_bytes())
    assert original["raw_sha256"] == SOURCE_SHA256 == result["source_sha256"]
    assert original["static_result"] == "rejected" and original["native_execution"] is False
    assert original["diagnostic_line"] == result["reference_macro_rejected_line"] == 28
    assert not result["native_macro_exec"] and result["probe_operation"] == "run_script"
    assert result["native_probe_runs"] == 12 and result["probe_images"] == 48
    assert len(result["d3plot_sha256"]) == 23
    assert [r["file_version"] for r in result["probes"]] == [f"4.{i}.0.1" for i in range(10, 14)]
    jobs = set()
    programs = set()
    for version in result["probes"]:
        routes = version["routes"]
        assert set(routes) == {"raw", "macro", "control"}
        programs.add(routes["macro"]["program_sha256"])
        for key, item in routes.items():
            assert item["engine_status"] == "unverified" and item["result_status"] == "succeeded"
            assert item["echo_quaternions"] == (3 if key == "control" else 68)
            assert [r["name"] for r in item["frames"]] == FRAMES
            assert len({f["rgb_sha256"] for f in item["frames"]}) == 4
            assert all(re.fullmatch("[0-9a-f]{64}", f[key]) for f in item["frames"]
                       for key in ("rgb_sha256", "file_sha256"))
            jobs.add(item["job_id"])
        changed = {(base["name"], key) for key in ("macro", "control")
                   for base, alternative in zip(routes["raw"]["frames"], routes[key]["frames"], strict=True)
                   if base["rgb_sha256"] != alternative["rgb_sha256"]}
        assert changed == {(r["frame"], r["versus"]) for r in version["differences"]}
        assert len(changed) == (8 if version["file_version"] == "4.11.0.1" else 0)
        assert version["all_frames_equal_rgb"] is (not changed)
    assert len(jobs) == 12 and len(programs) == 1
    clients = result["client_preparations"]
    assert len(clients) == 2 and {r["profile"] for r in clients} == {"full", "compact"}
    assert all(r["status"] == "prepared" and not r["executed"] and r["program_sha256"] in programs for r in clients)


def test_client_runs_are_distinct_from_three_route_probes():
    directory = EVIDENCE / "a05-rotation"
    path = directory / "probes.json"
    probes = json.loads(path.read_bytes())
    client = json.loads((directory / "client.json").read_bytes())
    assert client["probe_record_sha256_lf"] == hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    script = EVIDENCE.parents[2] / "examples/workflows/rotation_macro.py"
    assert client["client_sha256_lf"] == hashlib.sha256(script.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    assert not client["native_macro_exec"] and client["command"] == "execute_native_program"
    assert client["nonoverlapping_native_runs_including_controls"] == 16
    ids = {route["job_id"] for v in probes["probes"] for route in v["routes"].values()}
    for run, group, profile in zip(client["runs"], probes["probes"], ["full", "compact"] * 2, strict=True):
        for key in ("job_id", "prepared_job_id"):
            assert re.fullmatch("[a-f0-9]{32}", run[key]) and run[key] not in ids
            ids.add(run[key])
        assert run["profile"] == profile and run["file_version"] == group["file_version"]
        assert run["status"] == "succeeded" and run["executed"] and run["engine_status"] == "unverified"
        assert run["counts"] == dict(nodes=106, elements=32, states=22)
        assert run["quaternions"] == run["echoed_quaternions"] == 68
        assert run["program_sha256"] == group["routes"]["macro"]["program_sha256"]
        assert run["source_sha256"] == SOURCE_SHA256
        assert [f["name"] for f in run["frames"]] == FRAMES
        diff = [frame["name"] for frame, base in zip(run["frames"], group["routes"]["raw"]["frames"], strict=True)
                if frame["rgb_sha256"] != base["rgb_sha256"]]
        assert diff == [r["frame"] for r in run["differences"]]
        assert diff == (FRAMES if profile == "compact" and run["file_version"] == "4.11.0.1" else [])
        assert run["all_frames_equal_rgb"] is (not diff)
    assert len(ids) == 20
