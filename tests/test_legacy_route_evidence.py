"""Verify both archived aliases and the three migration routes. No native dispatch."""

import hashlib
import json
import os
import re
import subprocess
from pathlib import Path

import pytest

from examples.workflows import bundle_scale as bundle
from examples.workflows import legacy_box
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.program_bundle import checked_dependencies, identity
from ls_prepost_mcp.service import Service
from tools.migrate_legacy_recipe import migrate

ROOT = Path(__file__).resolve().parents[1]
HERE = ROOT / "docs/decisions/evidence"
RAW = (HERE / "a08-legacy-routes/observations.json").read_bytes().replace(b"\r\n", b"\n")
OBSERVED = json.loads(RAW)
WIDTH = json.loads((HERE / "a08-legacy-width/observations.json").read_bytes())
YAML = json.loads((HERE / "a08-legacy-yaml/observations.json").read_bytes())
BUNDLE = json.loads((HERE / "a08-bundle-live/native.json").read_bytes())
OLDER = json.loads((HERE / "a08-legacy-generators/observations.json").read_bytes())
OVERRIDES = {"width": {"width": 5}, "box": {"width": 7}, "scale": {"factor": 4}}
PROFILES = ("full", "compact")
ROUTES = (("run_native_macro", "json"), ("run_recipe", "json"), ("run_recipe", "yaml"))


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def test_archived_job_identity_and_preparation_boundary():
    assert digest(RAW) == "573607df471fac1fc265bc75ef422af8d4b5ae7a74c616eb19f7b2464761d118"
    assert not re.search(rb"(?i)[a-z]:[\\/]|\\\\|pythonwoking|appdata", RAW)
    assert OBSERVED["schema"] == 1 and OBSERVED["task"] == "A08"
    assert OBSERVED["head"] == "9eb73cf856ccc0a8441763a24fc0b84b3db5443e"
    assert OBSERVED["tree"] == "38f765457a4c8e6e49ad6bfd34b09345543d6a8d"
    assert OBSERVED["snapshot"] == "2201175cff5b49d977fbfee05728334346943a9d95998b8072c12f05574a4a9e"
    assert OBSERVED["snapshot_files"] == 1197 and OBSERVED["private_files"] == 186
    assert OBSERVED["native_executions"] == 0 and OBSERVED["scope"] == "MCP stdio host staging only"
    assert OBSERVED["driver"] == "35f6af8457ab85fe0d556a59c2e10bad731a5cdfc8e4608a1d802b19df8520a7"
    assert OBSERVED["auditor"] == "225dd2fbafc5f571dea78bb1b70aed494b96da4b4c9ef47dcc418ef20e9f239f"
    assert len(OBSERVED["archives_lf"]) == 4
    for name, signature in OBSERVED["archives_lf"].items():
        assert digest((HERE / name).read_bytes().replace(b"\r\n", b"\n")) == signature
    jobs = [row for profile in PROFILES for row in OBSERVED["profiles"][profile]["preparations"]]
    assert len(jobs) == len({row["prepared"] for row in jobs}) == 36
    assert all(re.fullmatch("[0-9a-f]{32}", row["prepared"]) for row in jobs)
    assert len({row["job_sha256"] for row in jobs}) == 36
    assert OBSERVED["unknown_parameter_rejections"] == len(OVERRIDES) * len(PROFILES) * len(ROUTES) == 18
    assert OBSERVED["changed_asset_rejections"] == len(PROFILES) * len(ROUTES) == 6
    # 24 discovery calls plus three compact descriptions and the requested preparations.
    assert OBSERVED["tool_calls"] == 24 + 3 + len(jobs) + 18 + 6
    assert WIDTH["file_version"] == YAML["file_version"] == "4.13.0.1"


def test_measured_producer_and_two_example_clients_match_git_objects():
    def git(*args, data=None):
        return subprocess.check_output(["git", *args], cwd=ROOT, timeout=40, input=data)

    if git("rev-parse", "--is-shallow-repository").strip() == b"true":
        pytest.skip("Original D37 objects require complete Git history")
    assert git("rev-parse", OBSERVED["head"] + "^{tree}").decode().strip() == OBSERVED["tree"]
    expected = OBSERVED["source_lf"]
    assert len(expected) == 17
    assert {"tools/migrate_legacy_recipe.py", "src/ls_prepost_mcp/automation/recipes.py",
            "src/ls_prepost_mcp/core/script_parameters.py", "examples/workflows/bundle_scale.py",
            "examples/workflows/engineering_request.py"} <= expected.keys()
    batch = "".join(f"{OBSERVED['head']}:{name}\n" for name in expected)
    output = git("cat-file", "--batch", data=batch.encode())
    for name, value in expected.items():
        line, output = output.split(b"\n", 1)
        _, kind, size = line.split()
        assert kind == b"blob" and output[int(size):int(size) + 1] == b"\n"
        assert digest(output[:int(size)].replace(b"\r\n", b"\n")) == value, name
        output = output[int(size) + 1:]
    assert not output


@pytest.mark.parametrize("profile", PROFILES)
@pytest.mark.parametrize("label", OVERRIDES)
def test_all_prepared_routes_correspond_to_captured_native_programs(label, profile):
    capture = OBSERVED["profiles"][profile]
    inputs = capture["inputs"][label]
    original = WIDTH["migration"] if label == "width" else YAML["migrated"]["batch"][label]["migration"]
    assert inputs["source"] == original["source_sha256"]
    assert inputs["template"] == original["template_sha256"]
    assert inputs["candidate"] == original["recipe_id"] == "legacy_" + inputs["source"][:20]
    assert inputs["converted"] == original["recipe_sha256"]
    assert original["native_status"] == "unverified" and not original["executed"]
    metadata = OLDER["profiles"][profile]["metadata"]
    assert all(metadata[op]["compatibility_alias"] for op in ("create_native_macro", "run_native_macro"))
    assert not metadata["run_recipe"]["compatibility_alias"]
    rows = [item for item in capture["preparations"] if item["fixture"] == label]
    assert len(rows) == 6
    for index, row in enumerate(rows):
        step, route = divmod(index, 3)
        assert (row["operation"], row["source"]) == ROUTES[route]
        assert row["defaults"] is (step == 0)
        assert row["dependencies"] == (3 if label == "scale" else 0)
        if label == "width":
            previous = WIDTH["rows"][step * 2 + int(route == 2)]
            assert row["parameters"] == {"width": previous["width"]}
            assert row["token"] == row["program_sha256"] == previous["program_sha256"]
        elif label == "scale" and route != 2:
            previous = BUNDLE["contracts"][step]
            assert row["parameters"] == previous["parameters"]
            assert row["token"] == previous["token"]
            assert row["program_sha256"] == previous["source_sha256"]
        else:
            previous, = [p for p in YAML["runs"] if p["context"] == "batch" and p["key"] == label + str(step)]
            assert row["parameters"] == previous["parameters"]
            assert row["token"] == previous["bundle_sha256"]
            assert row["program_sha256"] == previous["program_sha256"]
    assert rows[0]["token"] == rows[1]["token"] != rows[3]["token"] == rows[4]["token"]
    assert rows[2]["token"] != rows[5]["token"]


@pytest.mark.parametrize("label", OVERRIDES)
def test_run_three_live_preparation_paths_and_reject_replaced_assets(tmp_path, monkeypatch, label):
    """Run the current code through the final batch preparation boundary only."""
    monkeypatch.setenv("LSPP_ALLOWED_ROOTS", str(tmp_path))
    service = Service(Settings(tmp_path, allowed_roots=(tmp_path,)))
    model = {}
    if label == "width":
        # The earlier width generator wrote no optional dependencies key.
        from tests.test_legacy_width_evidence import original

        old = tmp_path / "jobs" / ("b" * 32) / "macro.json"
        old.parent.mkdir(parents=True)
        old.write_bytes(original())
    elif label == "box":
        job = service.create_native_macro(**legacy_box.archived_request())
        old = Path(job["job_directory"]) / "macro.json"
    else:
        from tests.test_migrate_legacy_recipe import make_bundle

        old = make_bundle(service, tmp_path)
        (tmp_path / "box.k").write_bytes(bundle.MODEL)
        model["model"] = str(tmp_path / "box.k")
    initial = old.read_bytes()
    dest = tmp_path / "jobs" / "converted"
    record = migrate(old, dest)
    new = dest / "recipe.yaml"
    assert digest(initial) == record["source_sha256"]
    assert record["template_sha256"] == OBSERVED["profiles"]["full"]["inputs"][label]["template"]
    assert not service.find_recipe(record["recipe_id"])
    found, = service.find_recipe(record["recipe_id"], task_id="A08", include_candidates=True)
    assert found["reference"] == str(new) and found["tier"] == "candidate"
    assert found["versions_verified"] == [] and found["l2_case"] is None

    class ReachedBoundary(Exception):
        pass

    def stopped(job, token, *args, **kwargs):
        assert service.jobs.get(job)["data"]["sha256"] == token
        raise ReachedBoundary(job)

    def invoke(index, params):
        operation, form = ROUTES[index]
        path = str(new if form == "yaml" else old)
        return getattr(service, operation)(path, parameters=params, **model)

    monkeypatch.setattr(service, "execute_native_program", stopped)
    captured = [item for item in OBSERVED["profiles"]["full"]["preparations"] if item["fixture"] == label]
    for index, item in enumerate(captured):
        override = {} if item["defaults"] else OVERRIDES[label]
        with pytest.raises(ReachedBoundary) as stopped_at:
            invoke(index % 3, override)
        folder = tmp_path / "jobs" / stopped_at.value.args[0]
        contract = json.loads((folder / "contract.json").read_bytes())
        program = (folder / contract["program"]).read_bytes()
        assert identity(program, contract) == contract["sha256"]
        if os.name == "nt" or label != "scale":
            assert digest(program) == item["program_sha256"] and contract["sha256"] == item["token"]
        files = {entry["name"]: data for entry, data in checked_dependencies(folder, contract)}
        assert files == (bundle.ASSETS if label == "scale" else {})
        if label == "scale" and item["source"] == "yaml":
            assert contract["python_parameters"] == item["parameters"]
            assert program.decode().replace("\r\n", "\n") == bundle.PROGRAM.replace("{{factor}}", "PARAMETERS['factor']")
        else:
            key, value = next(iter(item["parameters"].items()))
            expected = json.loads(initial)["code"].replace("{{" + key + "}}", str(value))
            assert program.decode().replace("\r\n", "\n") == expected
    before = {child.name for child in (tmp_path / "jobs").iterdir()}
    for index in range(3):
        with pytest.raises(ValueError, match="Recipe parameters:" if index == 2 else "Unknown macro"):
            invoke(index, {"extra": 3})
    if label == "scale":
        for path in old, new:
            target = path.parent / "assets/data/config.json"
            assert target.read_bytes() == b'{"base":5}'
            target.write_bytes(b'{"base":6}')
        for index in range(3):
            message = "Dependency digest mismatch" if index == 2 else "Dependency changed since preparation"
            with pytest.raises(ValueError, match=message):
                invoke(index, {})
    assert old.read_bytes() == initial
    assert before == {child.name for child in (tmp_path / "jobs").iterdir()}
    assert not list(tmp_path.rglob("engine-result.json"))
