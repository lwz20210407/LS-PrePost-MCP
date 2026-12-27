"""Check real A08 MCP discovery diagnostics and replayed legacy preparation contracts."""

import hashlib
import json
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
HERE = ROOT / "docs/decisions/evidence/a08-discovery-host"
PREVIOUS = HERE.parent / "a08-legacy-routes/observations.json"
DATA = json.loads((HERE / "observations.json").read_bytes())
PROBE = json.loads((HERE / "diagnostics.json").read_bytes())
HISTORY = json.loads(PREVIOUS.read_bytes())
READER = "src/ls_prepost_mcp/automation/recipes.py"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def lf(path):
    return path.read_bytes().replace(b"\r\n", b"\n")


def test_both_runs_bind_the_candidate_reader_and_the_prior_host_observations():
    assert sha(lf(HERE / "observations.json")) == "4ad4b5cc858f322f81a5ccff6096d9b44f4e1cfec54d840dbb097ce346238923"
    assert sha(lf(HERE / "diagnostics.json")) == "9dbf0bdf9c05a6614618bdb3a055e34f3f2e28873ca4b98254131b8d3eaaab1f"
    assert sha(lf(PREVIOUS)) == PROBE["prior_lf"]
    assert DATA["head"] == PROBE["head"] == "50c24e30fc6573bd18aa3d175a760423a996d87a"
    assert DATA["snapshot"] == "f20a34e6f0bc482e945579fff77dfabaa06231a32bc1b708b1596a7f8ccc87be"
    assert DATA["snapshot_files"] == 1207 and DATA["private_files"] == 186
    assert DATA["tool_calls"] == 87 and PROBE["raw_requests"] == 16
    assert not PROBE["native_executed"] and DATA["native_executions"] == 0
    assert DATA["unknown_parameter_rejections"] == 18 and DATA["changed_asset_rejections"] == 6
    assert DATA["archives_lf"] == HISTORY["archives_lf"]
    assert DATA["source_lf"].keys() == HISTORY["source_lf"].keys()
    assert [p for p, v in DATA["source_lf"].items() if HISTORY["source_lf"][p] != v] == [READER]
    assert all(sha(lf(ROOT / p)) == v for p, v in DATA["source_lf"].items())
    assert sha(lf(ROOT / READER).replace(b"\n", b"\r\n")) == PROBE["diagnostics"]["source"]
    for path in HERE.glob("*.json"):
        assert not re.search(rb"(?i)pythonwoking|appdata|[a-z]:[\\/]|DO_NOT_ECHO", path.read_bytes())
    if subprocess.check_output(["git", "rev-parse", "--is-shallow-repository"], cwd=ROOT).strip() == b"true":
        pytest.skip("Recorded Git tree requires complete history")
    assert subprocess.check_output(["git", "rev-parse", DATA["head"] + "^{tree}"], cwd=ROOT).decode().strip() == DATA["tree"]
    files = DATA["source_lf"]
    content = subprocess.check_output(
        ["git", "cat-file", "--batch"], cwd=ROOT,
        input="".join(f"{DATA['head']}:{path}\n" for path in files).encode(),
    )
    for path, value in files.items():
        header, content = content.split(b"\n", 1)
        _, kind, size = header.split()
        assert kind == b"blob" and content[int(size):int(size) + 1] == b"\n"
        assert sha(content[:int(size)].replace(b"\r\n", b"\n")) == value, path
        content = content[int(size) + 1:]
    assert not content


def test_36_new_jobs_reproduce_the_prior_programs_and_review_tokens():
    seen, previous = set(), set()
    changes = 0
    for profile in ("full", "compact"):
        current = DATA["profiles"][profile]
        prior = HISTORY["profiles"][profile]
        assert current["inputs"] == prior["inputs"]
        assert len(current["preparations"]) == len(prior["preparations"]) == 18
        for job, old in zip(current["preparations"], prior["preparations"]):
            assert job == dict(old, prepared=job["prepared"], job_sha256=job["job_sha256"],
                               contract_sha256=job["contract_sha256"])
            assert re.fullmatch(r"[0-9a-f]{32}", job["prepared"])
            assert re.fullmatch(r"[0-9a-f]{64}", job["job_sha256"]) and job["job_sha256"] != old["job_sha256"]
            assert (job["contract_sha256"] != old["contract_sha256"]) is (job["fixture"] == "scale")
            changes += int(job["contract_sha256"] != old["contract_sha256"])
            previous.add(old["prepared"])
            seen.add(job["prepared"])
    assert seen.isdisjoint(previous) and len(seen) == len(previous) == 36
    assert changes == PROBE["only_dependency_source_directory_changed"] == 12
    assert 36 - changes == PROBE["raw_contracts_equal"] == 24


@pytest.mark.parametrize("profile,tool", (("full", "find_recipe"), ("compact", "lspp_run_operation")))
def test_stdio_clients_distinguish_empty_incomplete_and_invalid_target(profile, tool):
    current = PROBE["diagnostics"]["profiles"][profile]
    assert len(current) == 8
    prefix = f"Error executing tool {tool}: "
    bad_yaml = "jobs/failed/recipe.yaml (ParserError)"
    bad_json = "jobs/" + "f" * 32 + "/macro.json (JSONDecodeError)"
    legacy = DATA["profiles"][profile]["inputs"]["width"]["candidate"]
    assert current["bundle"][:2] == ["box_mesh", "T2"]
    assert current["legacy"][:2] == [legacy, "candidate"]
    for query, label in [("nonesuchlookupterm", "bundle"), ("legacy_" + "0" * 20, "legacy")]:
        empty = current["clean_" + query]
        assert not empty["isError"] and empty["content"] == []
        assert empty["structuredContent"] == ({"result": []} if profile == "full" else None)
        response = current["broken_" + query]
        assert response["isError"] and response["structuredContent"] is None
        text, = response["content"]
        warning = current[label][2]
        assert text["text"] == prefix + "Recipe search is incomplete. " + warning
        assert bad_yaml in warning and (bad_json in warning) is (label == "bundle")
    target = prefix + "Cannot read requested recipe candidate "
    assert current["json"] == target + bad_json
    assert current["migrated"] == target + "jobs/converted/recipe.yaml (ParserError)"
