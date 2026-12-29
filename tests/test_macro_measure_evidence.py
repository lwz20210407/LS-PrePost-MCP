"""A05. Bind the two displayed endpoints back to the checked macro and input coordinates."""

import hashlib
import json
import math
import re
import subprocess
from pathlib import Path

import pytest

from ls_prepost_mcp.native_macros import compile_macro

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "examples/native/part_sets"
RAW = (ROOT / "docs/decisions/evidence/a05-measured-picks/observations.json").read_bytes().replace(b"\r\n", b"\n")
REPORT = json.loads(RAW)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def test_distinct_preparations_and_serial_native_contracts():
    assert sha(RAW) == "05c97905466724eea3875269e4a61ac97c1ad584c77b0bf2fd67be0c97974f3b"
    assert not re.search(rb"(?i)appdata|pythonwoking|[a-z]:[\\/]", RAW)
    assert REPORT["files"] == 169 and REPORT["source_files"] == 1442
    assert REPORT["native"] and not REPORT["solver"] and not REPORT["formal_acceptance"]
    assert REPORT["private_desktop"] and REPORT["preferences_unchanged"]
    assert REPORT["version"] == "4.13.0.1"
    assert REPORT["executable"] == "ce76fdf75a2f14c0a3e94964809ddd178934d04381f7f31e1e1eb05592bd5414"
    runs = REPORT["runs"]
    assert [len(r["jobs"]) for r in runs] == [4, 4, 6, 6]
    assert len({jid for r in runs for jid in r["jobs"]}) == 20
    assert len({r["bundle"] for r in runs}) == 4
    assert runs[2]["native"]["saved"] != runs[3]["native"]["saved"]
    for trial, native in zip(runs[:2], runs[2:], strict=True):
        assert trial["phase"] == "verify" and native["phase"] == "live"
        assert all(trial[k] == native[k] for k in ("profile", "pair", "source", "delta"))
        result = native["native"]
        assert result["engine_status"] == "unverified" and result["script_status"] == "succeeded"
        assert result["config_unchanged"] and result["process_isolation"] == "windows_job"
        assert result["returncode"] == 0 and not result["timed_out"]
        assert result["counts"] == dict(nodes=6, elements=2, states=1)
        assert result["selection"] == dict(count=0, user_ids=[])


def test_measured_products_belong_to_the_frozen_macro_change():
    def git(*args):
        return subprocess.check_output(["git", "--no-optional-locks", *args], cwd=ROOT, timeout=30)

    if git("rev-parse", "--is-shallow-repository").strip() == b"true":
        pytest.skip("The exact measured tree requires full history")
    ref = REPORT["head"]
    assert ref == "ce1e633057b613a12d3e0ab4ee1a6cc82672f1cc"
    assert git("rev-parse", ref + "^{tree}").decode().strip() == REPORT["tree"]
    assert len(REPORT["source_lf"]) == 8
    for path, checksum in REPORT["source_lf"].items():
        assert sha(git("show", ref + ":" + path).replace(b"\r\n", b"\n")) == checksum


@pytest.mark.parametrize("index,profile,start,end", [(2, "full", 23, 41), (3, "compact", 53, 11)])
def test_native_coordinates_components_and_distance_match_bound_ids(index, profile, start, end):
    run = REPORT["runs"][index]
    assert run["profile"] == profile and run["pair"] == [start, end]
    raw = (FIXTURE / "panels.k").read_bytes().replace(b"\r\n", b"\n")
    actual = run["native"]
    assert actual["input"] == REPORT["input_sha256"] == sha(raw.replace(b"\n", b"\r\n"))
    nodes, shells = {}, {}
    for key, line in (("*NODE", nodes), ("*ELEMENT_SHELL", shells)):
        records = raw.decode("ascii").split(key + "\n")[1].split("*", 1)[0]
        for row in records.splitlines():
            uid, *values = map(int, row.split(","))
            assert uid not in line
            line[uid] = values
    assert len(nodes) == 6 and len(shells) == 2
    assert sha(json.dumps([{n: list(map(float, v)) for n, v in nodes.items()}, shells], sort_keys=True).encode()) == actual["mesh"]
    source = (FIXTURE / "panel.mac").read_text(encoding="utf8")
    typed = source.replace("measure dist N&mstart N&{mend}", "measure dist N&mstart(n) N&{mend}(n)")
    values = dict(mstart=start, mend=end)
    original = compile_macro(source, values, "Inspect")[0]
    bound = compile_macro(typed, values, "Inspect", bound_picks=values)[0]
    assert original == bound and sha(bound.encode()) == run["source"]
    trace = actual["trace"]
    assert trace[:6] + trace[-1:] == bound.splitlines()
    for uid, line in zip((start, end), trace[6:8], strict=True):
        match = re.fullmatch(r"Nid#\s+([0-9]+), xyz=(\S+)", line)
        assert int(match[1]) == uid and list(map(float, match[2].split(","))) == nodes[uid]
    measured = re.fullmatch(r"dx=(\S+) dy=(\S+) dz=(\S+) dist=(\S+)", trace[8])
    delta = [b - a for a, b in zip(nodes[start], nodes[end], strict=True)]
    assert list(map(float, measured.groups()[:3])) == run["delta"] == delta
    assert abs(float(measured[4]) - math.hypot(*delta)) <= 5e-6
    assert actual["measurements"] == dict(zip(("dx", "dy", "dz", "distance"), map(float, measured.groups()), strict=True))
