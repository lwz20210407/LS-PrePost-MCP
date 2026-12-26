"""A05 checked single-block replay. Process results in these tests are synthetic."""

import csv
import hashlib
import json
from pathlib import Path

import pytest

from examples.workflows import native_macro_replay as client
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.engine import BatchEngine

PLATE = Path(__file__).resolve().parents[1] / "examples/native/macro_pick/plate.k"


@pytest.fixture(autouse=True)
def no_native(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("An offline test tried to launch LS-PrePost")

    monkeypatch.setattr(BatchEngine, "run", forbidden)


@pytest.mark.parametrize(
    "macro,uid,parameter,reference",
    [
        ("pick_node", 79, "N1", "&N1(n)"),
        ("pick_node", 137, "N1", "&N1(n)"),
        ("pick_shell", 103, "E1", "&{E1}(e)"),
        ("shells_of_part", 7, "P1", "&P1(p)"),
    ],
)
def test_one_reviewed_block_keeps_native_parameters(macro, uid, parameter, reference):
    bound = client.bind(macro, uid)
    assert bound.startswith(f"*lsprepost macro command file\n*macro begin {macro}\n")
    assert bound.endswith("*macro end\n") and bound.count("*macro begin ") == 1
    assert f"parameter {parameter} {uid}\n" in bound and reference in bound
    if macro == "pick_node":
        assert 'parameter file "picked.k"\n' in bound and "save keyword &file\n" in bound


@pytest.mark.parametrize("uid", [True, 0, -1, 2_000_000_001, 2.5, "79\nexit", None])
def test_rejects_noncanonical_ids_before_preparation(tmp_path, uid):
    with pytest.raises(ValueError, match="entity ID"):
        client.run(PLATE, "pick_node", uid, tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_refuse_modified_or_unknown_macro(tmp_path, monkeypatch):
    with pytest.raises(ValueError, match="reviewed"):
        client.bind("anything", 79)
    changed = tmp_path / "altered.mac"
    changed.write_text(
        client.EXAMPLE.read_text(encoding="utf8").replace("picked.k", "other.k"), encoding="utf8"
    )
    monkeypatch.setattr(client, "EXAMPLE", changed)
    with pytest.raises(ValueError, match="source changed"):
        client.bind("pick_node", 79)


def test_preparation_captures_replay_as_dependency_without_executing(tmp_path, monkeypatch):
    monkeypatch.setenv("LSPP_EXECUTABLE", str(tmp_path / "not-used"))
    previews = []
    for uid in (79, 137):
        output = tmp_path / str(uid)
        row = client.run(PLATE, "pick_node", uid, output)
        previews.append(row)
        assert row["status"] == "prepared" and "native_job_id" not in row
        assert row["model_sha256"] == client.digest(PLATE) and row["expected_selection"] == [uid]
        job = output / "work/jobs" / row["prepared_job_id"]
        assert client.digest(job / "replay.mac") == row["replay_sha256"]
        assert (job / "replay.mac").read_text(encoding="utf8") == row["bound_source"]
        assert (job / "program.cfile").read_text(encoding="utf8").splitlines() == [
            "genselect clear",
            'runscript "ready.scl"',
            'openc command "replay.mac" nodialog',
        ]
        assert json.loads((output / "summary.json").read_text()) == row
        assert not (job / "picked.k").exists() and not (job / "source.mac").exists()
    assert previews[0]["bundle_sha256"] != previews[1]["bundle_sha256"]


@pytest.mark.parametrize("macro,uid", [("pick_shell", 103), ("shells_of_part", 7)])
def test_shell_and_part_are_checked_against_element_membership(tmp_path, macro, uid):
    pytest.importorskip("ansys.dyna.core")
    row = client.run(PLATE, macro, uid, tmp_path / "out")
    assert row["expected_selection"] == [103]


def test_no_guess_and_no_following_includes(tmp_path):
    with pytest.raises(ValueError, match="Selection"):
        client.run(PLATE, "pick_node", 3, tmp_path / "out")
    model = tmp_path / "data" / "main.k"
    model.parent.mkdir()
    model.write_text("*KEYWORD\n*INCLUDE\nmissing.k\n*END\n")
    with pytest.raises(ValueError, match="flat keyword"):
        client.run(model, "pick_node", 79, tmp_path / "out2")


@pytest.mark.parametrize("mode", ["runc", "c"])
@pytest.mark.parametrize(
    "failure,match",
    [
        ("", None),
        ("ready", "initial model"),
        ("wrong_id", "Selection readback"),
        ("changed_input", "Model changed"),
        ("changed_export", "geometry"),
        ("bundle", "Dependency changed"),
    ],
)
def test_native_gate_requires_selection_input_and_export(monkeypatch, tmp_path, mode, failure, match):
    executable = tmp_path / "lsprepost4.13.exe"
    executable.write_bytes(b"fixture")
    jobs = []

    def simulate(self, job):
        jobs.append(job)
        assert job.graphics is False and job.launch_mode == mode and job.macro_file is None
        d = job.directory
        script = job.cfile.read_text(encoding="utf8")
        assert client.ENTRY in script and "genselect node add" not in script
        assert 'runscript "selection.scl"' in script
        assert (d / "replay.mac").read_text() == client.bind("pick_node", 79)
        (d / "complete.txt").write_text("4 1 0\n")
        (d / "ready.txt").write_text("4 1\n" if failure == "ready" else "4 0\n")
        (d / "selection.txt").write_text("1\n137\n" if failure == "wrong_id" else "1\n79\n")
        (d / "visibility.txt").write_text("1\n7 1\n")
        content = PLATE.read_text(encoding="ascii")
        if failure == "changed_export":
            content = content.replace("79,1,2,3", "79,0,2,3")
        (d / "picked.k").write_text(content, encoding="ascii")
        if failure == "changed_input":
            (d / "input_data").write_bytes(b"changed")
        if failure == "bundle":
            (d / "replay.mac").write_text("*macro end\n")
        argv = [str(executable), mode + "=" + str(job.cfile)]
        if mode == "c":
            argv.append("-nographics")
        return JobResult(
            job_id=d.name,
            operation=job.operation,
            status="unverified",
            backend="lsprepost",
            data=dict(
                returncode=0, timed_out=False, graphics=False, launch_mode=mode, argv=argv, diagnostics=[]
            ),
        )

    monkeypatch.setattr(BatchEngine, "run", simulate)
    out = tmp_path / "out"
    if match:
        with pytest.raises(ValueError, match=match):
            client.run(PLATE, "pick_node", 79, out, executable, mode)
        assert not (out / "summary.json").exists()
    else:
        row = client.run(PLATE, "pick_node", 79, out, executable, mode)
        assert row["status"] == "succeeded" and row["selection"] == {"count": 1, "user_ids": [79]}
        assert row["export_sha256"] == client.digest(Path(row["export"]))
        assert row["native_job_id"] == jobs[0].directory.name
    assert len(jobs) == 1


def test_replay_evidence_covers_each_input_in_each_mode():
    root = PLATE.parents[3] / "docs/decisions/evidence"
    cases = json.loads((root / "a08-measurements/models.json").read_bytes())["cases"]
    expected = {}
    for item in cases:
        ids = {"pick_node": item["node"]["id"]}
        if item["part_element"]["type"] == "shell":
            ids.update(pick_shell=item["part_element"]["id"], shells_of_part=item["chosen_part"])
        for version in range(10, 14):
            for mode in ("c", "runc"):
                for block, uid in ids.items():
                    expected[(f"4.{version}.0.1", item["case"], mode, block)] = uid
    jobs = set()
    with (root / "a05-replay/runs.csv").open(encoding="utf8", newline="") as stream:
        for row in csv.DictReader(stream):
            key = tuple(row[k] for k in ("version", "case", "mode", "block"))
            uid = expected.pop(key)
            assert int(row["entity_id"]) == uid
            block = client.bind(row["block"], uid)
            assert hashlib.sha256(block.encode()).hexdigest() == row["replay_sha256"]
            assert int(row["selected"]) > 0
            if row["block"] != "shells_of_part":
                assert int(row["selected"]) == 1 and int(row["first"]) == int(row["last"]) == uid
                assert hashlib.sha256(str(uid).encode()).hexdigest() == row["sorted_selection_sha256"]
            jobs.add(row["native_job_id"])
    assert not expected and len(jobs) == 96
    probes = json.loads((root / "a05-replay/controls.json").read_bytes())
    assert probes["named_macro_exec_verified"] is False
    observed = {r["case"]: r["events"] for r in probes["checks"]}
    assert observed["load-only"] == ["ready", "done"]
    assert observed["raw"] == ["ready", "alpha", "beta", "done"]
    assert observed["raw-order"] == ["ready", "beta", "alpha", "done"]
    assert observed["raw-one"] == ["ready", "alpha", "done"]
