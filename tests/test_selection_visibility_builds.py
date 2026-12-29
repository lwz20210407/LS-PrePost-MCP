"""Compare two MCP profiles against native shell flags, selection commands and identity failures."""
import hashlib
import json
import re
import struct
from pathlib import Path

from examples.workflows.selection_visibility import fixture

ROOT = Path(__file__).resolve().parents[1]
PROOF = ROOT / "docs/decisions/evidence/g03-selection-visibility-replay/selection-d98.json"
EXECUTABLES = {
    "410": "063e9ea35ae44b04ff08a03f5935fd84e9a18e030fb1145909df9a0c42891c24",
    "412": "9d10565d879502d312b98ab866001151ca2e918ce8d07a79cc9d3ea334fc19f6",
    "413": "ce76fdf75a2f14c0a3e94964809ddd178934d04381f7f31e1e1eb05592bd5414",
    "414": "7d3e6c93b531e439df1514922acadfc4d410831f83faa2c5a4bef1aecc427cd2",
}
SOURCES = {
    "94": ("00c2391e4b2ce3ef3d72e3106aa9ded392ade36f", "3a6275efe72f2cb80d7b6f09b17504497ffff42263ef203148dc7d1c2c585df1"),
    "96": ("2ba7572ac74be016795711e78f59dadff105883f", "b2bd7c68b353f68239842d9360418c9ee5860123f230a684fc47cf8e48b8d40a"),
    "98": ("9e8f162e3f2ff48338015cde91cf2e191a518966", "5ca6b90fbbedac91621beb7ab5f05dc3d7b1b44883fc6e3e2263a44760c899fd"),
}
EXPECTED = {
    "disk": [4, 8, 12], "plane": [4, 8, 12], "part": [101, 102, 104, 105], "hidden": [103, 106],
    "active": [101, 102, 104, 105], "intersection": [102, 103], "save": [101, 105], "empty": [],
    "load": [101, 105], "set": [101, 102, 103], "topology": [101, 104, 105], "restored": [],
}


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def archive():
    body = PROOF.read_bytes().replace(b"\r\n", b"\n")
    assert digest(body) == "6d339cf6892bad2eb9f23bb3e7e6e9a3cef3b87e82697447e1a0ab4025025a73"
    assert not re.search(rb"[a-zA-Z]:[\\/]|\\\\|/Users/|/home/", body)
    return json.loads(body)


def test_actual_executables_and_failed_native_attempts():
    evidence = archive()
    bridge = (ROOT / "src/ls_prepost_mcp/embedded.py").read_bytes().replace(b"\r\n", b"\n")
    assert digest(bridge) == evidence["bridge_sha256"] == "3b8a47fef3975a0ad35f1de8abfabdb1d6b6c847b8b94af1bca75bf35701a179"
    failures = evidence["failures"]
    sessions = failures + evidence["runs"]
    for key in ("session", "desktop", "report", "closed"):
        assert len({r[key] for r in sessions}) == 8
    for record in sessions:
        version = record["version"]
        assert (record["source"], record["snapshot"]) == SOURCES[record["stage"]]
        assert record["exe"] == EXECUTABLES[version]
        resource = record["resource"]
        build = f"4.{version[1:]}.0.1"
        assert resource["file_version"] == resource["product_version"] == build
        assert resource["fixed_file_version"] == ("4.9.0.1" if version == "410" else build)
        assert resource["resource_conflict"] is (version == "410")
        assert len({r["config"] for r in sessions if r["version"] == version}) == 1
    assert [(r["version"], r["stage"]) for r in failures] == [
        ("410", "94"), ("412", "94"), ("414", "94"), ("414", "96"),
    ]
    assert all(r["status"] == "failed" and r["profile"] == "full" for r in failures)
    for r in failures[:2]:
        assert r["step"] == "open" and "does not match" in r["error"]
        assert r["returned"] == "session root" and r["expected"] == "isolated input directory"
        assert r["model"] == digest(fixture())
    for r, array in zip(failures[2:], ("element_ids", "selection_ids"), strict=True):
        assert r["step"] == "blank" and r["beam_count"] == 0
        assert "returned NULL" in r["error"] and r["array"] == array


def test_selection_preserves_blank_shell_and_hidden_part_across_builds():
    evidence = archive()
    runs = evidence["runs"]
    assert [(r["version"], r["profile"]) for r in runs] == [
        ("414", "full"), ("414", "compact"), ("413", "full"), ("413", "compact"),
    ]
    jobs = [item["job"] for item in evidence["failures"]]
    for run in runs:
        assert run["status"] == "passed" and run["stage"] == "98" and run["requests"] == 37
        assert run["geometry"] == runs[0]["geometry"] and run["geometry"][-1] == 1
        assert run["model_sha256"] == digest(fixture())
        assert [r["step"] for r in run["selections"]] == list(EXPECTED)
        previous, transcript = [], []
        jobs.append(run["disk_query"])
        for selection in run["selections"]:
            step = selection["step"]
            jobs.append(selection["job"])
            restored = step == "restored"
            assert selection["parts_before"] == selection["parts"] == {"11": True, "22": restored}
            assert selection["before_ids"] == ([] if restored else previous)
            assert selection["selected_ids"] == EXPECTED[step]
            previous = EXPECTED[step]
            hidden = set() if restored else {102, 103, 106}
            flags = b"".join(struct.pack("!BqB", 2, eid, int(eid not in hidden)) for eid in range(101, 107))
            assert selection["visibility_sha256"] == digest(flags)
            for key in ("command", "verification", "before", "after", "complete"):
                assert re.fullmatch("[0-9a-f]{64}", selection[key + "_sha256"])
            commands = selection["commands"]
            assert all(line in ("+m 22", "-m 22") or line.startswith("genselect ") for line in commands)
            assert not re.search(r"\b(pall|(?:un)?blank)\b|;", "\n".join(commands), re.I)
            if not restored:
                transcript.extend(commands)
        assert run["logged_commands"] == transcript
    assert len(jobs) == len(set(jobs)) == 56
    assert all(re.fullmatch("[0-9a-f]{32}", job) for job in jobs)
