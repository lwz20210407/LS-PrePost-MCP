"""A07 and A09 host wire checks. No native, solver or parallel dispatch."""

import hashlib
import json
import re
import subprocess
from pathlib import Path

import pytest

from ls_prepost_mcp.automation.recipes import validate_parameters
from ls_prepost_mcp.automation.recorded_recipes import _convert
from ls_prepost_mcp.core.script_parameters import render_cfile

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / "docs/decisions/evidence"
RAW = (FOLDER / "a07-a09-source-replay/observations.json").read_bytes().replace(b"\r\n", b"\n")
PROOF = json.loads(RAW)
CALLS = {v["label"]: v for v in PROOF["calls"]}


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def stable(body):
    return sha(json.dumps(body, sort_keys=True, allow_nan=False).encode())


def test_serial_host_scope_and_unchanged_retry_arguments():
    assert sha(RAW) == "7ced0059618f2070dcc296578c42d80022a0b05a72cf7ae928ea38dc5ef80d6a"
    assert not re.search(rb"(?i)pythonwoking|appdata|[a-z]:[\\/]", RAW)
    assert PROOF["workers"] == 1 and PROOF["private_files"] == 164
    assert not PROOF["native"] and not PROOF["solver"] and not PROOF["formal_acceptance"]
    assert PROOF["pin"] == dict(
        head="6532411de3e17d30b90b076a23459323bff0e3fe", tree="19a87413c51835f44cfe535880047ee735ebde49",
        snapshot="1393d1750c35617d66e92f61ae9dafca262246d905a074e42438c7035c5f693f", count=1433,
    )
    assert list(CALLS) == ["record1", "nodes1", "velocity1", "record2", "changedmodel", "changedmain",
                           "changedinclude", "nodes2", "velocity2", "nodes3", "velocity3"]
    # The three source refusals must use the exact same compact request as the later successful resume.
    assert len(PROOF["calls"]) == 11 and len({item["request"] for item in CALLS.values()}) == 8
    assert CALLS["changedmodel"]["request"] == CALLS["nodes2"]["request"]
    assert CALLS["changedmain"]["request"] == CALLS["changedinclude"]["request"] == CALLS["velocity2"]["request"]
    assert len({CALLS[k]["response"] for k in ("changedmodel", "changedmain", "changedinclude")}) == 1
    assert CALLS["nodes2"]["response"] == CALLS["nodes3"]["response"] != CALLS["changedmodel"]["response"]
    assert CALLS["velocity2"]["response"] == CALLS["velocity3"]["response"] != CALLS["changedmain"]["response"]
    assert len({item["job"] for item in CALLS.values() if not item["error"]}) == 4
    for label, item in CALLS.items():
        assert item["operation"] == ("record_to_recipe" if label.startswith("record") else "run_sweep")
        assert item["profile"] == ("compact" if label.startswith("changed") or label.endswith("2") else "full")
        assert item["error"] == label.startswith("changed")
        if item["error"]:
            assert item["reason"] == "Sweep inputs or engine changed" and "job" not in item


def test_both_products_and_their_counterexamples_belong_to_the_captured_tree():
    def git(*args):
        return subprocess.check_output(["git", "--no-optional-locks", *args], cwd=ROOT, timeout=30)

    if git("rev-parse", "--is-shallow-repository").strip() == b"true":
        pytest.skip("Source identities require the recorded tree")
    ref = PROOF["pin"]["head"]
    assert git("rev-parse", ref + "^{tree}").decode().strip() == PROOF["pin"]["tree"]
    assert len(PROOF["observed_lf"]) == 4
    for name, value in PROOF["observed_lf"].items():
        assert sha(git("show", ref + ":" + name).replace(b"\r\n", b"\n")) == value


def test_two_node_bindings_generate_the_same_four_commands_for_both_recordings():
    def commands(a, b):
        return (f"genselect node add node {a}/0\r\ngenselect node add node {b}/0\r\n"
                f"measure dist N{a} N{b}\r\nunknown 161/0 N164\r\n").encode()

    bindings = [dict(line=n, name=key, field=field) for n, key, field in (
        (1, "anchor", "entity_id"), (2, "probe", "entity_id"), (3, "anchor", "start_id"), (3, "probe", "end_id"),
    )]
    template, schema, audit = _convert(commands(161, 164), bindings, "d3plot")
    runs = PROOF["results"]["recording"]
    assert runs["full"]["review"] != runs["compact"]["review"]
    for profile in ("full", "compact"):
        row = runs[profile]
        assert sha(template.encode()) == row["template"]
        assert audit["source_sha256"] == row["source"] and audit["unverified_lines"] == row["unverified"] == [4]
        for a in (161, 1):
            for b in (164, 324):
                raw = render_cfile(template, validate_parameters(schema, dict(anchor=a, probe=b))).encode()
                assert raw == commands(a, b) and sha(raw) == row["variants"][f"{a}/{b}"]


@pytest.mark.parametrize("study,first,last,files", [
    ("nodes", dict(succeeded=13, pending=37), dict(succeeded=49, failed=1), 26),
    ("velocity", dict(succeeded=1, pending=1), dict(succeeded=2), 4),
])
def test_resume_and_repeat_preserve_the_job_and_prior_files(study, first, last, files):
    start, resume, repeat = (CALLS[study + k] for k in "123")
    assert start["job"] == resume["job"] == repeat["job"]
    assert start["counts"] == first and resume["counts"] == repeat["counts"] == last
    row = PROOF["results"][study]
    assert row["points"] == last["succeeded"] and row["rows"] == row["receipts"] == sum(last.values())
    assert PROOF["checks"][study]["prior_files"] == files


def test_grid_matches_the_previous_study_including_its_gap():
    raw = (FOLDER / "a09-host-grid/validation-observations.json").read_bytes().replace(b"\r\n", b"\n")
    previous = json.loads(raw)
    nodes = PROOF["checks"]["nodes"]
    assert previous["workers"] == 2 and sha(raw) == nodes["prior_lf"]
    assert previous["source"]["cases"] == nodes["grid_cases"] and previous["source"]["model"] == nodes["example14"]
    files = {key: value[1] for key, value in previous["stamps"].items()}
    assert len(files) == 99 and "c24/distance.csv" not in files
    assert stable(files) == nodes["case_files"] and previous["svg_lf"] == PROOF["results"]["nodes"]["sha_chart"]


def test_nested_cards_only_change_the_fixed_width_velocity():
    def card(value):
        row = "".join(f"{v:>10}" for v in (7, 2, 0, 0, 0, value, 0, 0))
        return ("*INITIAL_VELOCITY_GENERATION\r\n$ original velocity\r\n" + row + "\r\n" + "         0" * 8 + "\r\n").encode()

    velocity = PROOF["checks"]["velocity"]
    main = b"*KEYWORD\r\n*PART\r\nProjectile\r\n         7         0         0\r\n*INCLUDE\r\ncards/impact.k\r\n*END\r\n"
    assert sha(main) == velocity["main"] and sha(card(-10.0)) == velocity["include"]
    assert len({item["job"] for item in velocity["edits"]}) == 2
    for item, expected in zip(velocity["edits"], (-100.0, -200.0), strict=True):
        assert item["velocity"] == expected and sha(card(expected)) == item["edit"]
