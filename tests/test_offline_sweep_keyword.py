"""A09. Real in-memory MCP calls on generated keyword decks only."""

import csv
import json
import subprocess
from pathlib import Path
from xml.etree import ElementTree

import pytest
from mcp import ClientSession

from examples.workflows import offline_sweep as cli
from ls_prepost_mcp.automation import sweeps
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.service import Service


def forbidden(*args, **kwargs):
    pytest.fail("Unexpected dispatch")


@pytest.fixture
def inputs(tmp_path, monkeypatch):
    source = tmp_path / "source"
    source.mkdir()
    model, cases = source / "main.k", source / "table.csv"
    model.write_bytes(b"*KEYWORD\n*NODE\n11,0,0,0\n23,3,4,0\n37,3,4,-12\n*END\n")
    cases.write_bytes(b"id,start_id,end_id\nfirst,11,23\nsame,11,11\nlast,37,11\n")
    monkeypatch.setenv("LSPP_ALLOWED_ROOTS", str(source))
    monkeypatch.setattr(Settings, "native_executable", forbidden)
    monkeypatch.setattr(Service, "run_recipe", forbidden)
    monkeypatch.setattr(subprocess, "Popen", forbidden)
    args = ["keyword", "--model", str(model), "--cases", str(cases), "--workspace", str(tmp_path / "work")]
    return args, model, cases


def invoke(capsys, args, code=0):
    actual = cli.main(args)
    captured = capsys.readouterr()
    assert actual == code, captured
    if code == 1:
        assert not captured.out and "Study refused" in captured.err
        return
    result = json.loads(captured.out)
    root = Path(result["directory"])
    assert root == Path(args[args.index("--workspace") + 1]) / "jobs" / result["job_id"]
    saved = json.loads((root / "job.json").read_bytes())
    assert saved["job_id"] == result["job_id"] and saved["operation"] == "run_sweep"
    assert saved["backend"] == result["backend"] == "keyword" and not result["native_executed"]
    assert saved["data"]["plan_sha256"] == result["plan_sha256"]
    for report in saved["artifacts"]:
        assert report["verification"] == "verified"
        assert report["path"] == result[report["kind"]]
        assert cli.digest(Path(report["path"])) == report["sha256"]
    return result


DISTANCE = ["--recipe", "node_distance", "--units", "mm"]
VELOCITY = ["--recipe", "part_velocity_z", "--units", "m/s"]


def velocity_input(model, cases):
    pytest.importorskip("ansys.dyna.core")
    model.write_bytes(
        b"*KEYWORD\n*PART\nProjectile\n         7         0         0\n*INCLUDE\nshot.k\n*END\n"
    )
    card = model.parent / "shot.k"
    fields = "".join(f"{x:>10}" for x in (7, 2, 0, 0, 0, "-10.0", 0, 0))
    card.write_bytes(("*INITIAL_VELOCITY_GENERATION\n" + fields + "\n" + "         0" * 8 + "\n").encode())
    cases.write_bytes(
        b"id,part_id,vz\n" + b"".join(f"shot{v},7,-{v}\n".encode() for v in range(600, 1001, 50))
    )
    return card


def test_distance_failure_pause_resume_and_no_replay(inputs, capsys):
    args, _, _ = inputs
    args += DISTANCE
    first = invoke(capsys, [*args, "--max-cases", "2"], 2)
    assert first["status"] == "partial" and first["units"] == "mm"
    assert (first["succeeded"], first["failed"], first["pending"]) == (1, 1, 1)
    root = Path(first["directory"])
    before = {p: p.stat().st_mtime_ns for p in root.glob("c??/*")}
    assert len(before) == 3
    resume = [*args, "--resume-job-id", first["job_id"], "--profile", "full", "--workers", "2"]
    result = invoke(capsys, resume, 2)
    assert result["pending"] == 0 and first["cases"][:2] == result["cases"][:2]
    assert all(p.stat().st_mtime_ns == stamp for p, stamp in before.items())
    start, bad, end = result["cases"]
    assert start["values"]["distance"] == 5 and "job_id" not in start
    assert bad["status"] == "failed" and "distinct" in bad["error"] and "artifact" not in bad
    assert end["values"] == dict(dx=-3, dy=-4, dz=12, distance=13)
    assert Path(end["artifact"]) == root / "c02/distance.csv"
    assert len(ElementTree.parse(result["svg"]).findall(".//{*}circle")) == 2
    with open(result["csv"], newline="", encoding="utf8") as stream:
        rows = list(csv.DictReader(stream))
    assert [r["id"] for r in rows] == ["first", "same", "last"]
    assert not rows[1]["distance"] and rows[1]["error"] == bad["error"]
    assert invoke(capsys, [*args, "--resume-job-id", first["job_id"]], 2)["cases"] == result["cases"]


def test_fifty_rows_trace_routes_and_bound_new_dispatches(inputs, capsys, monkeypatch):
    args, _, cases = inputs
    cases.write_bytes(
        b"id,start_id,end_id\n"
        + b"".join(f"pair{i},11,{999 if i == 4 else 23}\n".encode() for i in range(50))
    )
    routes, dispatched = [], []
    client_call, dispatch = ClientSession.call_tool, sweeps._case

    async def trace_route(self, name, arguments, **kwargs):
        routes.append(name)
        if name == "lspp_run_operation":
            assert arguments["operation"] == "run_sweep" and arguments["execution"] == "direct"
            request = arguments["arguments"]
        else:
            request = arguments
        assert request["backend"] == "keyword" and request["workers"] == 2
        assert "launch_mode" not in request and "session_id" not in request
        return await client_call(self, name, arguments, **kwargs)

    def trace_case(*a, **kw):
        dispatched.append(a[-1])
        return dispatch(*a, **kw)

    monkeypatch.setattr(ClientSession, "call_tool", trace_route)
    monkeypatch.setattr(sweeps, "_case", trace_case)
    args += [*DISTANCE, "--workers", "2"]
    first = invoke(capsys, [*args, "--max-cases", "7"], 2)
    assert first["pending"] == 43 and sorted(dispatched) == list(range(7))
    resume = [*args, "--profile", "full", "--resume-job-id", first["job_id"]]
    final = invoke(capsys, resume, 2)
    assert final["succeeded"] == 49 and final["failed"] == 1 and final["pending"] == 0
    assert invoke(capsys, resume, 2) == final
    assert sorted(dispatched) == list(range(50))
    assert routes == ["lspp_run_operation", "run_sweep", "run_sweep"]


def test_all_failed_still_reports_verified_aggregates(inputs, capsys):
    args, _, cases = inputs
    cases.write_bytes(b"id,start_id,end_id\nmissing,11,99\n")
    result = invoke(capsys, [*args, *DISTANCE], 2)
    assert result["status"] == "failed" and result["failed"] == 1
    assert "artifact" not in result["cases"][0]
    assert not ElementTree.parse(result["svg"]).findall(".//{*}circle")


def test_nine_signed_velocity_rows_and_cross_profile_resume(inputs, capsys, monkeypatch):
    args, model, cases = inputs
    card = velocity_input(model, cases)
    original = card.read_bytes()
    args += VELOCITY
    first = invoke(capsys, [*args, "--profile", "full", "--max-cases", "2"])
    assert first["pending"] == 7 and first["succeeded"] == 2
    assert all("artifact" not in row for row in first["cases"][2:])
    resume = [*args, "--profile", "compact", "--workers", "2", "--resume-job-id", first["job_id"]]
    result = invoke(capsys, resume)
    root = Path(result["directory"])
    assert result["status"] == "succeeded" and result["units"] == "m/s"
    assert result["cases"][:2] == first["cases"][:2]
    assert result["succeeded"] == len({row["job_id"] for row in result["cases"]}) == 9
    assert len(ElementTree.parse(result["svg"]).findall(".//{*}circle")) == 9
    with open(result["csv"], newline="", encoding="utf8") as stream:
        rows = list(csv.DictReader(stream))
    for i, (item, row) in enumerate(zip(result["cases"], rows, strict=True)):
        vz = -600 - i * 50
        assert float(row["vz"]) == float(row["written_vz"]) == item["values"]["written_vz"] == vz
        assert item["job_id"] == row["job_id"]
        child = root / f"c{i:02}" / "jobs" / row["job_id"]
        assert json.loads((child / "job.json").read_bytes())["job_id"] == row["job_id"]
        main, edited = Path(item["artifact"]), Path(item["edited_file"])
        assert main == root / row["artifact"] == child / "deck/main.k"
        assert main.read_bytes() == model.read_bytes() and cli.digest(main) == row["sha256"]
        assert edited == root / row["edited_file"] == child / "deck/shot.k"
        assert edited.read_bytes() == original.replace(b"     -10.0", f"{float(vz):>10}".encode())
        assert cli.digest(edited) == row["edited_sha256"]
    assert card.read_bytes() == original
    monkeypatch.setattr(Service, "edit_keywords", forbidden)
    assert invoke(capsys, resume) == result


@pytest.mark.parametrize(
    "change", ["csv", "units", "model", "output", "receipt", "id", "marker", "aggregate"]
)
def test_resume_refuses_changes_before_pending_work(inputs, change, capsys):
    args, model, cases = inputs
    args += DISTANCE
    first = invoke(capsys, [*args, "--max-cases", "1"])
    root = Path(first["directory"])
    job = first["job_id"]
    if change == "csv":
        cases.write_bytes(b"\xef\xbb\xbf" + cases.read_bytes())  # Same parsed cases, different input bytes.
    elif change == "units":
        args[-1] = "m"
    elif change == "id":
        job = "../" + job
    else:
        path = {
            "model": model,
            "output": Path(first["cases"][0]["artifact"]),
            "receipt": root / "c00/case.json",
            "marker": root / "offline-inputs.json",
            "aggregate": Path(first["svg"]),
        }[change]
        path.write_bytes(path.read_bytes() + b"\n")
    checkpoint = (root / "job.json").read_bytes()
    invoke(capsys, [*args, "--resume-job-id", job], 1)
    assert (root / "job.json").read_bytes() == checkpoint
    assert not (root / "c01").exists() and not (root / "c02").exists()


def test_velocity_isolates_unmatched_target_and_rejects_changed_include(inputs, capsys, monkeypatch):
    args, model, cases = inputs
    card = velocity_input(model, cases)
    cases.write_bytes(b"id,part_id,vz\nbad,8,5\nzero,7,0\nplus,7,+2.5e1\n")
    args += VELOCITY
    first = invoke(capsys, [*args, "--max-cases", "2"], 2)
    resume = [*args, "--resume-job-id", first["job_id"]]
    original = card.read_bytes()
    card.write_bytes(original + b"$ changed\n")
    with monkeypatch.context() as patch:
        patch.setattr(Service, "edit_keywords", forbidden)
        invoke(capsys, resume, 1)
    assert not (Path(first["directory"]) / "c02").exists()
    card.write_bytes(original)
    result = invoke(capsys, resume, 2)
    bad, zero, plus = result["cases"]
    assert "matching part" in bad["error"] and "job_id" not in bad and "artifact" not in bad
    assert zero["values"]["written_vz"] == 0 and plus["values"]["written_vz"] == 25
    assert result["failed"] == 1 and result["succeeded"] == 2 and result["pending"] == 0


@pytest.mark.parametrize(
    "options, table",
    [
        (DISTANCE, b"id,start_id,end_id\none,11,23\nONE,11,37\n"),
        (DISTANCE, b"id,start_id,end_id\nwrong,11,2000000001\n"),
        (DISTANCE, b"id,end_id,start_id\none,11,23\n"),
        (DISTANCE, b"id,start_id,end_id\none,11,23,37\n"),
        (DISTANCE, b"id,start_id,end_id\n" + b"".join(f"p{i},11,23\n".encode() for i in range(51))),
        (VELOCITY, b"id,part_id,vz\nx,7,NaN\n"),
        (VELOCITY, b"id,part_id,vz\nx,7,1e-999\n"),
        (VELOCITY, b"id,part_id,vz\nx,7,9007199254740993\n"),
        (VELOCITY, b"id,part_id,vz\nx,7,1e999\n"),
    ],
)
def test_malformed_tables_refused_before_creation(inputs, capsys, options, table):
    args, model, cases = inputs
    cases.write_bytes(table)
    invoke(capsys, [*args, *options], 1)
    assert not (Path(args[-1]) / "jobs").exists()


@pytest.mark.parametrize(
    "extra",
    [
        ["--backend", "lsprepost"],
        ["--native-executable", "x"],
        ["--launch-mode", "c"],
        ["--session-id", "x"],
        ["--profile", "gui"],
        ["--resume"],
        ["--recipe", "other"],
        ["--max-cases", "0"],
        ["--workers", "9"],
    ],
)
def test_only_keyword_options(inputs, extra):
    args, _, _ = inputs
    with pytest.raises(SystemExit) as exc:
        cli.main([*args, *DISTANCE, *extra])
    assert exc.value.code == 2 and not Path(args[-1]).exists()


def test_explicit_units_and_allowed_roots(inputs, capsys, monkeypatch):
    args, model, cases = inputs
    with pytest.raises(SystemExit):
        cli.main([*args, *DISTANCE[:2]])
    invoke(capsys, [*args, *DISTANCE[:2], "--units", " "], 1)
    elsewhere = model.parent.parent / "outside.csv"
    elsewhere.write_bytes(cases.read_bytes())
    invoke(capsys, [*args, *DISTANCE, "--cases", str(elsewhere)], 1)
    monkeypatch.setenv("LSPP_ALLOWED_ROOTS", str(Path(__file__).parent))
    invoke(capsys, [*args, *DISTANCE], 1)
    assert not Path(args[-1]).exists()


@pytest.mark.parametrize("change", ["job_id", "case", "verification", "csv", "svg"])
def test_never_advertise_inconsistent_mcp_response(inputs, capsys, monkeypatch, change):
    args, _, _ = inputs
    call = cli.call

    async def intercept(*a, **kw):
        response = await call(*a, **kw)
        if change == "job_id":
            response["job_id"] = "0" * 32
        elif change == "case":
            response["data"]["cases"][0]["artifact"] = "../outside.csv"
        elif change == "verification":
            response["artifacts"][0]["verification"] = "unverified"
        else:
            report = next(a for a in response["artifacts"] if a["kind"] == change)
            Path(report["path"]).write_bytes(b"changed after MCP verification")
        return response

    monkeypatch.setattr(cli, "call", intercept)
    invoke(capsys, [*args, *DISTANCE], 1)
    assert not list(Path(args[-1]).glob("jobs/*/offline-inputs.json"))
