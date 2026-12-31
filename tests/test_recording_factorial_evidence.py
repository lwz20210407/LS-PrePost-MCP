"""Use the same GUI recording for four independent reference/target settings."""

import hashlib
import json
import math
import re
import subprocess
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID

import pytest

from ls_prepost_mcp.automation.recipes import load_recipe, validate_parameters
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.script_parameters import render_cfile
from ls_prepost_mcp.service import Service
from tests.mixed_pick_evidence import before_mixed_picks
from tests.recorded_history_checks import RECORDER, check_recorder_extension

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/decisions/evidence"
SOURCE = EVIDENCE / "a07-recording-review/panels.json"
HERE = EVIDENCE / "a07-reference-target"
MODEL = ROOT / "examples/native/part_sets/panels.k"
PAIRS = ((11, 23), (11, 53), (41, 53), (41, 23))


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def host_checks():
    raw = (HERE / "host-validation.json").read_bytes().replace(b"\r\n", b"\n")
    assert digest(raw) == "6a71b354139c2bc44668036210ef45798fe9d186c2cb67fbada73eb90252188b"
    assert not re.search(rb"(?i)pythonwoking|appdata|[a-z]:[\/]|native-config", raw)
    record = json.loads(raw)
    assert record["task"] == "A07.3" and not record["native_executed"] and not record["formal_acceptance"]
    assert record["head"] == "a6dde2a55e0040b92b77af25596cbc47468134ff"
    assert record["tree"] == "be2ab9229f102e3fc7f9c220a7ad6f9c835c8a5b"
    assert record["snapshot"] == "29726996091591bd0f262cab244e1126d9ae3facea7c022f40c761a635c75734"
    assert record["source_files"] == 1381
    return record


def checked():
    raw = (HERE / "observations.json").read_bytes().replace(b"\r\n", b"\n")
    assert digest(raw) == "7d2f3f8b5924d8d6ac9ebbe3b2a834566fda7239c51a2dbf5aa7b1cc358a27ac"
    data = json.loads(raw)
    prior = SOURCE.read_bytes().replace(b"\r\n", b"\n")
    assert digest(prior) == data["gui_capture_sha256_lf"]
    capture = json.loads(prior)
    assert data["gui_source"] == capture["capture"]["source"]
    assert data["model"] == capture["model"] and data["bindings"] == capture["bindings"]
    assert data["exe"] == capture["exe"] and data["versions"] == ["4.13.0.1"]
    assert data["gui_rerecorded"] is False and data["formal_acceptance"] is False
    assert data["head"] == "e6194e778015aba076377fa80adf6890ace4756a"
    assert data["protected_preferences_unchanged"] and data["private_desktops"] == 1
    assert (data["profile"], data["operation"], data["execution"]) == ("compact", "run_recipe", "direct")
    assert data["batch"] == "c_nographics" and data["serial_processes"] == len(data["runs"]) == 4
    assert len(data["source_lf"]) == 13
    host = host_checks()
    assert host["baseline"] == digest(raw) and host["source_sha256"] == data["gui_source"]
    assert host["source_lf"].keys() == data["source_lf"].keys()
    changed = {path: v for path, v in host["source_lf"].items() if v != data["source_lf"][path]}
    assert changed == {
        "src/ls_prepost_mcp/automation/recipes.py": "36614cecc5be83e1d190cf8bfc196ebfe51f120c74769915a442fbb05fa53383",
    }
    assert RECORDER in host["source_lf"]
    for name, checksum in host["source_lf"].items():
        if name == RECORDER:
            check_recorder_extension(name, checksum)
            continue
        assert digest(before_mixed_picks(ROOT / name)) == checksum, name
    return data, capture


def test_changed_recipe_code_is_pinned_to_both_recorded_trees():
    def git(*args):
        return subprocess.check_output(["git", "--no-optional-locks", *args], cwd=ROOT, timeout=35)

    if git("rev-parse", "--is-shallow-repository").strip() == b"true":
        pytest.skip("Both historical revisions require full history")
    original, _ = checked()
    for record in (original, host_checks()):
        assert git("rev-parse", record["head"] + "^{tree}").decode().strip() == record["tree"]
        for path in ("src/ls_prepost_mcp/automation/recipes.py", RECORDER):
            assert digest(git("show", record["head"] + ":" + path)) == record["source_lf"][path]


def test_prelaunch_guard_preserves_the_rejected_attempt_without_counting_it_as_native():
    host = host_checks()
    historical, _ = checked()
    check, blocked = host["checks"]["c01"], host["checks"]["n01"]
    assert check["files"] == blocked["files"] == 15 and check["inventory_sha256"] != blocked["inventory_sha256"]
    assert len({check["job"], blocked["job"], historical["conversion"]}) == 3
    assert len({check["review"], blocked["review"], historical["review"]}) == 3
    guard = host["prelaunch_guard"]
    assert guard["label"] == "n01" and guard["reason"] == "Another native process is active"
    assert guard["count"] == 8 and re.fullmatch("[a-f0-9]{64}", guard["sha256"])
    assert check["programs"] == blocked["programs"] == [
        {"params": r["parameters"], "rendered": r["rendered"], "commands": r["commands"]} for r in historical["runs"]
    ]


@pytest.mark.parametrize("label", ["historical", "c01", "n01"])
def test_reproduce_the_one_reviewed_candidate_and_all_four_commands(tmp_path, monkeypatch, label):
    data, capture = checked()
    if label != "historical":
        attempt = host_checks()["checks"][label]
        data = dict(data, conversion=attempt["job"], artifacts=attempt["artifacts"], review=attempt["review"])
    raw = b"".join((r["command"] + "\r\n").encode() for r in capture["capture"]["lines"])
    assert digest(raw) == data["gui_source"] and len(raw) == 115
    (tmp_path / "gui.cfile").write_bytes(raw)
    monkeypatch.setattr("ls_prepost_mcp.jobs.uuid", SimpleNamespace(uuid4=lambda: UUID(hex=data["conversion"])))
    conversion = Service(Settings(tmp_path)).record_to_recipe(
        "gui.cfile", bindings=data["bindings"], expected_counts=dict(nodes=6, elements=2),
    )
    result = conversion["data"]
    assert not result["executed"] and result["replay_status"] == "unverified" and conversion["warnings"]
    assert result["review_sha256"] == data["review"] and result["parameters"] == dict(reference=11, target=23)
    assert result["removed_view_lines"] == data["removed"] == [1, 2]
    assert result["unverified_lines"] == data["unknown"] == [7]
    files = {Path(a["path"]).name: digest(Path(a["path"]).read_bytes()) for a in conversion["artifacts"]}
    assert files == data["artifacts"] and len(files) == 5
    spec, template, _, _ = load_recipe(result["recipe"], review_sha256=data["review"])
    assert spec.expected_counts == dict(nodes=6, elements=2)
    for (ref, target), row in zip(PAIRS, data["runs"], strict=True):
        assert row["parameters"] == dict(reference=ref, target=target)
        program = render_cfile(template, validate_parameters(spec.parameters, row["parameters"])).encode()
        assert program == raw[11:].replace(b"N11", f"N{ref}".encode()).replace(b"N23", f"N{target}".encode())
        assert digest(program) == row["rendered"]
        commands = b'new\nopen keyword "input_data"\n' + program + b'\nrunscript "complete.scl"\nexit\n'
        assert digest(commands) == row["commands"]
        assert [line for line in row["echo_lines"] if line.startswith(("measure ", "genselect "))] == (
            program.decode().splitlines()
        )


def test_serial_execution_and_echo_match_positions_read_from_the_input_deck():
    data, capture = checked()
    raw = MODEL.read_bytes().replace(b"\r\n", b"\n")
    assert digest(raw.replace(b"\n", b"\r\n")) == data["model"]
    nodes = raw.decode("ascii").split("*NODE\n")[1].split("*ELEMENT_SHELL")[0].splitlines()
    coords = {int(row.split(",")[0]): list(map(float, row.split(",")[1:])) for row in nodes}
    assert len(coords) == 6
    old = {r["job"] for r in capture["trials"] + capture["uncontracted"]}
    jobs = {data["conversion"]}
    previous = None
    by_pair = {}
    for (a, b), row in zip(PAIRS, data["runs"], strict=True):
        jobs.update([row["job"], row["prepared"]])
        assert row["status"] == "succeeded" and row["returncode"] == 0
        assert row["isolated"] == "windows_job" and row["engine_status"] == "unverified"
        assert row["counts"] == dict(nodes=6, elements=2, states=1)
        start, end = [datetime.fromisoformat(row[k]) for k in ("started_at", "finished_at")]
        assert start < end and (previous is None or previous < start)
        previous = end
        echo = row["echo_lines"]
        assert len(echo) == 11 and echo[-1] == "genselect clear"
        assert row["parameters"] == dict(reference=a, target=b)
        by_pair[a, b] = row["measurements"]
        for j, (item, (x, y)) in enumerate(zip(row["measurements"], ((a, b), (37, a)), strict=True)):
            assert echo[j * 4 + 2] == f"measure dist N{x} N{y}"
            for k, node in enumerate((x, y)):
                line = re.fullmatch(r"Nid#\s+(\d+), xyz=(.*)", echo[j * 4 + 3 + k])
                assert line and int(line[1]) == node and list(map(float, line[2].split(","))) == coords[node]
            values = dict(pair.split("=") for pair in echo[j * 4 + 5].split())
            assert (item["start"], item["end"]) == (x, y)
            for field, u, v in zip(("dx", "dy", "dz"), coords[x], coords[y], strict=True):
                assert item[field] == float(values[field]) == v - u
            assert item["distance"] == float(values["dist"])
            assert abs(item["distance"] - math.dist(coords[x], coords[y])) < 0.000005
    assert len(jobs) == 9 and jobs.isdisjoint(old)
    for field in ("rendered", "commands", "request", "response", "log", "receipt"):
        assert len({r[field] for r in data["runs"]}) == 4
    for ref in (11, 41):
        first, second = by_pair[ref, 23], by_pair[ref, 53]
        assert first[0]["distance"] != second[0]["distance"] and first[1] == second[1]
    for target in (23, 53):
        for left, right in zip(by_pair[11, target], by_pair[41, target], strict=True):
            assert left["distance"] != right["distance"]
