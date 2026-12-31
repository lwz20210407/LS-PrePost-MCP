"""A05 user-file stdio previews and synthetic execution receipts. No LS-PrePost process."""

import asyncio
import hashlib
import json
from contextlib import asynccontextmanager

import pytest

from examples.workflows import mcp_macro_replay as replay
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.engine import BatchEngine
from ls_prepost_mcp.service import Service

DATA = replay.gate.EXAMPLE.parent
PLATE = DATA / "plate.k"


def test_user_macro_matrix_matches_template_and_public_model_hashes():
    folder = DATA.parents[2] / "docs/decisions/evidence"
    data = json.loads((folder / "a05-user-macro/runs.json").read_bytes())
    models = json.loads((folder / "a08-part-sets/models.json").read_bytes())["cases"]
    sources = {model["case"]: model["sha256"] for model in models}
    text = (DATA / "verify.mac").read_text(encoding="utf8")
    assert hashlib.sha256(text.encode()).hexdigest() == data["macro_lf_sha256"]
    counts = {"joint": 1, "panel": 670, "facet": 1, "spot": 24, "brace": 1, "big": 1}
    assert data["requests"].keys() == counts.keys()
    expected = {(k, "4.13.0.1") for k in counts}
    expected.update((k, f"4.{v}.0.1") for v in (10, 11, 12) for k in ("joint", "panel", "facet", "spot"))
    assert len(data["runs"]) == len(expected)
    jobs, selections = set(), {}
    for row in data["runs"]:
        key = row["request"]
        expected.remove((key, row["file_version"]))
        request = data["requests"][key]
        assert sources[request["case"]] == row["model_sha256"]
        assert row["status"] == "succeeded" and row["selected"] == counts[key]
        assert row["sorted_ids_sha256"] == selections.setdefault(key, row["sorted_ids_sha256"])
        spec, *_ = replay.plan(text, request["macro"], request.get("parameters", {}), request.get("selector"))
        assert bool(row["selector_jobs"]) == ("selector" in request)
        if row["selector_jobs"]:
            assert set(row["selector_jobs"]) == {spec["key"]}
        params = dict(request.get("parameters", {}))
        if "selector" in request:
            params[spec["key"]] = row["entity_id"]
        _, uid, outputs, *_ = replay.plan(text, request["macro"], params)
        assert uid == row["entity_id"] and outputs[-1]["name"] == row["export_name"]
        jobs.update(row[name] for name in ("macro_job_id", "prepared_job_id", "native_job_id"))
    assert not expected and len(jobs) == 54


SOURCE = """*lsprepost macro command file
*macro begin another
genselect clear
genselect target node
genselect node add node &other(n)
save keyword "other.k"
*macro end
*macro begin Corner
parameter Point 11
parameter File "corner.k"
genselect clear
genselect target node
genselect node add node &{Point}(n)
save keyword &File
*macro end
"""


@pytest.fixture
def source(tmp_path):
    path = tmp_path / "multiple.mac"
    path.write_text(SOURCE, encoding="utf-8-sig", newline="\r\n")
    return path


@pytest.mark.parametrize("profile", ["compact", "full"])
def test_real_stdio_user_file_preview_preserves_one_bound_block(source, tmp_path, monkeypatch, profile):
    monkeypatch.setenv("LSPP_EXECUTABLE", str(tmp_path / "not-in-use"))
    out = tmp_path / "out"
    summary = asyncio.run(
        replay.run(
            PLATE, source, "Corner", out, profile=profile, parameters={"Point": 137, "File": "reviewed.k"}
        )
    )
    assert (
        summary["profile"] == profile and summary["transport"] == "stdio" and summary["status"] == "prepared"
    )
    assert summary["source_sha256"] == replay.gate.digest(source)
    assert summary["model_sha256"] == replay.gate.digest(PLATE)
    assert summary["expected_selection"] == [137] and summary["export_name"] == "reviewed.k"
    assert summary["selector_jobs"] is None
    root = out / "work/jobs"
    assert {p.name for p in root.iterdir()} == {summary["macro_job_id"], summary["prepared_job_id"]}
    first = root / summary["macro_job_id"]
    second = root / summary["prepared_job_id"]
    bound = (first / "bound.mac").read_bytes()
    assert bound == (second / "replay.mac").read_bytes() and summary["replay_sha256"] == replay.sha(bound)
    text = (second / "replay.mac").read_text(encoding="ascii")
    assert text == summary["bound_source"] and "another" not in text and "other.k" not in text
    assert "parameter Point 137" in text and 'parameter File "reviewed.k"' in text
    assert "&{Point}(n)" in text and "save keyword &File" in text
    assert (second / "program.cfile").read_text(encoding="utf8") == replay.gate.ENTRY
    assert (out / "summary.json").is_file() and not (second / "reviewed.k").exists()


def test_real_stdio_selector_replaces_default_before_batch(source, tmp_path):
    pytest.importorskip("ansys.dyna.core")
    row = asyncio.run(
        replay.run(
            PLATE, source, "Corner", tmp_path / "query", selector=json.loads((DATA / "node.json").read_text())
        )
    )
    assert row["parameters"] == {"Point": 79, "File": "corner.k"}
    assert row["expected_selection"] == [79] and set(row["selector_jobs"]) == {"Point"}
    assert "parameter Point 79" in row["bound_source"]


@pytest.mark.parametrize(
    "needle,value,where",
    [
        ("parameter Point 11", "parameter Point 1+2", 9),
        ('parameter File "corner.k"', 'parameter File "../escape.k"', 10),
        (
            "genselect target node\ngenselect node add node &{Point}(n)",
            "interactive\ngenselect node add node &{Point}(n)",
            12,
        ),
        ("&{Point}(n)", "&{Point}(e)", 13),
        ("&{Point}(n)", "&{Point}(n) extra", 13),
        ("save keyword &File", "save keyword &File\nexit", 15),
        ("save keyword &File", "save keyword &File; exit", 14),
        ("save keyword &File", "save keyword &Point", 14),
        ("save keyword &File", 'runscript "outside.scl"', 14),
        ("save keyword &File", "save keyword &File\n$ a; exit", 15),
        ("save keyword &File", "save keyword &File\nc comment; exit", 15),
    ],
)
def test_unsupported_selected_source_reports_physical_line(needle, value, where):
    with pytest.raises(ValueError, match=rf"line {where}:"):
        replay.plan(SOURCE.replace(needle, value), "Corner", {})


@pytest.mark.parametrize(
    "params",
    [
        {"File": "NUL.k"},
        {"File": "dir/name.k"},
        {"File": "a b.k"},
        {"File": "report.txt"},
        {"File": "x.k\nexit"},
        {"File": "&alias"},
        {"File": 42},
        {"Point": True},
        {"Point": 1.1},
        {"Point": -2},
        {"Point": "137"},
        {"unused": 1},
    ],
)
def test_unsupported_override_fails_before_server(source, tmp_path, params):
    with pytest.raises(ValueError):
        asyncio.run(replay.run(PLATE, source, "Corner", tmp_path / "out", parameters=params))
    assert not (tmp_path / "out").exists()


def test_domains_and_late_duplicate_parameters_are_not_guessed():
    with pytest.raises(ValueError, match="Duplicate"):
        replay.parameter_object('{"Point":11,"Point":79}')
    chosen = {"entity_type": "shell", "predicate": {"kind": "ids", "ids": [103]}}
    with pytest.raises(ValueError, match="Selector"):
        replay.plan(SOURCE, "Corner", {}, chosen)
    chosen["entity_type"] = "node"
    with pytest.raises(ValueError, match="Selector"):
        replay.plan(SOURCE, "Corner", {"Point": 11}, chosen)
    with pytest.raises(ValueError, match="existing macro"):
        replay.plan(SOURCE, "unknown", {})


@pytest.mark.parametrize(
    "macro,parameters,expected",
    [
        ("pick_node", {"N1": 79}, "pick_node"),
        ("pick_shell", {"E1": 103}, "pick_shell"),
        ("shells_of_part", {"P1": 7}, "shells_of_part"),
    ],
)
def test_known_reference_shapes(macro, parameters, expected):
    spec, uid, outputs, _, bound, _ = replay.plan((DATA / "pick.mac").read_text(), macro, parameters)
    assert spec["kind"] == expected and uid == next(iter(parameters.values()))
    assert outputs[1]["name"] == "picked.k" and bound.count("*macro begin ") == 1


@pytest.mark.parametrize("change", ["none", "bound", "input", "selection", "export", "stale"])
def test_prepared_identity_and_execution_receipt(monkeypatch, source, tmp_path, change):
    executable = tmp_path / "lsprepost4.13.exe"
    executable.write_bytes(b"test only")
    operations = []

    @asynccontextmanager
    async def local(work, profile, exe):
        yield Service(Settings(work, executable=exe))

    async def invoke(service, profile, name, **args):
        operations.append(name)
        result = getattr(service, name)(**args)
        if len(operations) == 1 and change == "bound":
            (service.jobs.root / result["job_id"] / "bound.mac").write_text("*macro end\n")
        if len(operations) == 2 and change == "input":
            (service.settings.workspace / "model.k").write_text("*KEYWORD\n*END\n")
        return result

    def simulate(self, job):
        folder = job.directory
        assert job.graphics is False and job.launch_mode == "runc"
        script = job.cfile.read_text(encoding="utf8")
        assert replay.gate.ENTRY in script and "other.k" not in script
        assert "another" not in (folder / "replay.mac").read_text()
        (folder / "ready.txt").write_text("4 0\n")
        (folder / "complete.txt").write_text("4 1 0\n")
        (folder / "selection.txt").write_text("1\n137\n" if change == "selection" else "1\n11\n")
        (folder / "visibility.txt").write_text("1\n7 1\n")
        model = PLATE.read_text(encoding="ascii")
        if change == "export":
            model = model.replace("79,1,2,3", "79,0,2,3")
        (folder / "corner.k").write_text(model)
        return JobResult(
            job_id=folder.name,
            operation=job.operation,
            status="unverified",
            backend="lsprepost",
            data=dict(
                returncode=0,
                timed_out=False,
                graphics=False,
                launch_mode="runc",
                argv=[str(executable), "runc=" + str(job.cfile)],
                diagnostics=[],
            ),
        )

    monkeypatch.setattr(replay, "connect", local)
    monkeypatch.setattr(replay, "call", invoke)
    monkeypatch.setattr(BatchEngine, "run", simulate)
    out = tmp_path / "out"
    def before_execute(summary):
        if change == "stale":
            raise ValueError("Stale preview")

    action = replay.run(PLATE, source, "Corner", out, native_executable=executable, launch_mode="runc",
                        before_execute=before_execute)
    if change == "none":
        summary = asyncio.run(action)
        assert summary["status"] == "succeeded" and summary["export_name"] == "corner.k"
        assert summary["selection"] == {"count": 1, "user_ids": [11]}
    else:
        with pytest.raises(ValueError, match="bound file|Input changed|Selection readback|geometry|Stale preview"):
            asyncio.run(action)
        assert not (out / "summary.json").exists()
    assert operations.count("execute_native_program") == int(change not in ("bound", "input", "stale"))
