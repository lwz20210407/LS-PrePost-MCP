"""P06 flared punch. Native evidence is bound to its measured revision only."""
import asyncio
import hashlib
import json
import re
import subprocess
from datetime import datetime
from pathlib import Path

import pytest

from examples.workflows.engineering_request import call, connect
from ls_prepost_mcp.automation import contact_check as cc

ROOT = Path(__file__).resolve().parents[1]
MODEL = ROOT / "tests/data/p06-flared-punch.k"
ARCHIVE = ROOT / "docs/decisions/evidence/p06-flared-punch/observations.json"
D42 = "423dd785cc3643cf26fc22b4924ae9aa4aea6927"
D44 = "d51793f69de4d1d9583213d4cfa2b663af6d2208"
PROFILES = {"4.13.0.1": "full", "4.14.0.1": "compact", "4.10.0.1": "full",
            "4.11.0.1": "compact", "4.12.0.1": "full"}
EXE = [
    "ce76fdf75a2f14c0a3e94964809ddd178934d04381f7f31e1e1eb05592bd5414",
    "7d3e6c93b531e439df1514922acadfc4d410831f83faa2c5a4bef1aecc427cd2",
    "063e9ea35ae44b04ff08a03f5935fd84e9a18e030fb1145909df9a0c42891c24",
    "5d9876e5cfe48d3f8e4748e5434a9ffdcd40a400e989811f84fb109aeffc97a8",
    "9d10565d879502d312b98ab866001151ca2e918ce8d07a79cc9d3ea334fc19f6",
]
A = {10003 + 13 * i for i in range(16)}
B = {70932, 70951}
REPORT = "a01f39629930fbb945abb5b2103b4d90b1eea11966027f0c97d2424bee761172"


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def observed():
    raw = ARCHIVE.read_bytes().replace(b"\r\n", b"\n")
    assert sha(raw) == "c651217119c3a4d88c97e9356cc9164533db26b0a9e66de238789f0f04f83f79"
    data = json.loads(raw)
    assert data["schema"] == 1 and data["task"] == "P06"
    assert data["solver_run"] is data["repair_performed"] is False
    assert sha(MODEL.read_bytes().replace(b"\r\n", b"\n")) == data["model"]
    assert data["units"] == dict(length="mm", mass="tonne", time="s", force="N", stress="MPa")
    return data


def test_native_sources_are_historical_and_only_d42_has_native_jobs():
    data = observed()
    assert {(r["head"], r["profile"]) for r in data["host_runs"]} == {
        (h, p) for h in (D42, D44) for p in ("full", "compact")}
    assert all(r["head"] == D42 for r in data["native_runs"])

    def git(*args):
        return subprocess.check_output(["git", *args], cwd=ROOT, timeout=20)

    try:
        shallow = git("rev-parse", "--is-shallow-repository").strip()
    except (OSError, subprocess.CalledProcessError):
        if (ROOT / ".git").exists():
            raise
        pytest.skip("Source archive without Git metadata")
    if shallow == b"true":
        pytest.skip("Historical source checks require full Git history")
    first, second = data["measured_sources"]
    assert [first["head"], second["head"]] == [D42, D44]
    assert git("diff", "--name-only", D42, D44, "--", "src", "examples").decode().splitlines() == data["source_delta"]
    for row in (first, second):
        assert git("rev-parse", row["head"] + "^{tree}").decode().strip() == row["tree"]
        assert len(row["files_lf"]) == 12
        for path, digest in row["files_lf"].items():
            assert sha(git("show", row["head"] + ":" + path).replace(b"\r\n", b"\n")) == digest


def test_five_versions_compare_both_sides_and_keep_failed_overlap_checks():
    data = observed()
    runs = data["native_runs"]
    assert [run["build"] for run in runs] == list(PROFILES)
    assert [run["executable_sha256"] for run in runs] == EXE
    ids, intervals = [], []
    for run in data["host_runs"] + runs:
        previous = data["model"]
        assert len(run["edits"]) == 2
        for edit, stage, action in zip(run["edits"], ("gap", "overlap"), ("create_entities", "mesh_ops"), strict=True):
            assert edit["action"] == action and edit["input_sha256"] == previous
            previous = data["stages"][stage]["expected"]["sha256"]
            assert edit["output_sha256"] == previous
            ids.append(edit["job_id"])
    for run in runs:
        build = run["build"]
        assert run["profile"] == PROFILES[build]
        for stage, n in (("gap", 0), ("overlap", 18)):
            item = run["stages"][stage]
            model = data["stages"][stage]
            assert item["execution_accepted"] and item["status"] == ("failed" if n else "passed")
            assert item["units"] == "model_coordinates" and item["input_sha256"] == model["expected"]["sha256"]
            assert model["expected"]["signed_gap"] == (-.25 if n else .75)
            assert item["max_depth"] == (.249995 if n else 0.)
            assert item["report_sha256"] == (REPORT if n else None)
            assert item["counts"] == dict(A=16 if n else 0, B=2 if n else 0)
            assert len(item["nodes"]) == n and len(item["steps"]) == (2 if n else 1)
            for label, side, expected in (("A", "a_to_b", A), ("B", "b_to_a", B)):
                rows = {v["node"]: v for v in item["nodes"] if v["side"] == label}
                assert rows.keys() == (expected if n else set())
                comp = item["comparison_" + side]
                assert not comp["host_only"] and not comp["native_only"] and not comp["native_only_count"]
                assert {v["node"]: v["native_minus_host"] for v in comp["matched"]} == {
                    i: r["depth"] - .25 for i, r in rows.items()}
                for r in rows.values():
                    assert .249993 <= r["depth"] <= .249995
                    assert r["vector"] == [(-1 if label == "A" else 1) * r["depth"], 0., 0.]
            for index, step in enumerate(item["steps"]):
                assert step["file_version"] == build and step["executable_sha256"] == run["executable_sha256"]
                conflict = build in ("4.10.0.1", "4.11.0.1")
                assert step["fixed_file_version"] == ("4.9.0.1" if conflict else build)
                assert step["resource_conflict"] is conflict and not step["runtime_verified"]
                assert step["returncode"] == 0 and step["process_id"] > 0 and step["isolation"] == "windows_job"
                assert not step["graphics"] and not step["timed_out"] and not step["source_modified"]
                assert step["phase"] == ("dump" if index else "count") and step["count"] == n
                assert step["model_sha256"] == item["input_sha256"] and step["max_depth"] == item["max_depth"]
                assert step["count_line"] == f"{n} nodes to surface penetrations for contact 1(735)"
                assert step["counts"] == dict(nodes=108, elements=42, states=1)
                program = "\n".join(model["plan"]["commands"] + ([cc.DUMP] if index else [])) + "\n"
                assert sha(program.encode("ascii")) == step["program_sha256"]
                ids.extend((step["job_id"], step["prepared"]))
                intervals.append((datetime.fromisoformat(step["started_at"]), datetime.fromisoformat(step["finished_at"])))
    assert len(ids) == len(set(ids)) == 48 and all(re.fullmatch("[0-9a-f]{32}", key) for key in ids)
    intervals.sort()
    assert len(intervals) == 15 and all(x < y <= z < w for (x, y), (z, w) in zip(intervals, intervals[1:]))


@pytest.mark.parametrize("profile", ("full", "compact"))
def test_current_host_rebuilds_each_measured_input_and_the_geometric_control(tmp_path, profile):
    pytest.importorskip("ansys.dyna.core")
    from ls_prepost_mcp.automation.recipes import ROOT as RECIPES
    from ls_prepost_mcp.automation.recipes import load_recipe
    from ls_prepost_mcp.config import Settings
    from ls_prepost_mcp.core.script_parameters import render_cfile
    from ls_prepost_mcp.service import Service

    data = observed()
    service = Service(Settings(tmp_path))
    recipe = "contact_check_eroding"
    params = dict(slave_part=903, master_part=408)
    _, template, *_ = load_recipe(RECIPES / recipe / "recipe.yaml")
    code = render_cfile(template, params)

    async def replay():
        path = tmp_path / "source.k"
        path.write_bytes(MODEL.read_bytes().replace(b"\r\n", b"\n"))
        async with connect(tmp_path, profile) as session:
            for stage, op, key, edit in zip(("gap", "overlap"), ("create_entities", "mesh_ops"),
                                            ("entities", "operations"), data["edits"], strict=True):
                before = path.read_bytes()
                reply = await call(session, profile, op, model=str(path), **{key: [edit]})
                assert reply["status"] == "succeeded" and path.read_bytes() == before
                path = Path(reply["data"]["main"])
                row = data["stages"][stage]
                assert sha(path.read_bytes()) == row["expected"]["sha256"]
                plan = cc.prepare(service, recipe, str(path), params, code)
                assert plan.contact_id == 735 and plan.erosop == 1 and plan.commands == row["plan"]["commands"]
                for side, host in (("A", plan.host), ("B", plan.reverse_host)):
                    assert host["complete"]
                    assert {v["node"]: v["depth"] for v in host["candidates"]} == {
                        v["node"]: v["depth"] for v in row["expected"]["expected"] if v["side"] == side}
                result = await call(session, profile, "check_model", model=str(path), contact_geometry={})
                checked = result["data"]
                assert checked["read_only"] and not checked["errors"] and not checked["contact_geometry"]["native_verified"]
                assert checked["contact_geometry"]["coverage"]["candidate_nodes_found"] == (16 if stage == "overlap" else 0)

    asyncio.run(replay())
