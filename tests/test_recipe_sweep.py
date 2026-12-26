"""A09. Only discovery goes over real stdio. All execution fixtures are local mocks."""
import asyncio
import csv
import json
import os
import shutil
import signal
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from xml.etree import ElementTree

import pytest

from examples.workflows import recipe_sweep as sweep
from examples.workflows.engineering_request import ROOT

MODEL = ROOT / "examples/native/part_sets/panels.k"
HEADER = "id,start_id,end_id\n"
CASES = "a,11,23\nb,11,37\nc,23,53\n"


@pytest.fixture
def study(tmp_path, monkeypatch):
    monkeypatch.delenv("LSPP_ALLOWED_ROOTS", raising=False)
    model, cases = tmp_path / "panels.k", tmp_path / "cases.csv"
    shutil.copyfile(MODEL, model)
    cases.write_text(HEADER + CASES, encoding="ascii")
    return dict(model=model, recipe="node_distance", cases=cases, output=tmp_path / "study")


def checkpoint(study):
    return json.loads((study["output"] / "state.json").read_bytes())["state"]


def run(study, **kwargs):
    return asyncio.run(sweep.run(**study, **kwargs))


@pytest.mark.parametrize("profile", ["compact", "full"])
def test_real_stdio_discovery_and_50_keyword_checks(study, profile, monkeypatch):
    monkeypatch.setattr(sweep, "call", lambda *a, **kw: pytest.fail("unexpected execution"))
    study["cases"].write_text(HEADER + "".join(f"spot_{n},11,23\n" for n in range(50)), encoding="ascii")
    result = run(study, profile=profile, stop_after=3)
    assert result["status"] == "paused" and result["counts"] == {"checked": 3, "pending": 47}
    result = run(study, profile=profile, resume=True)
    assert result["status"] == "checked" and result["counts"] == {"checked": 50}
    assert result["file_version"] is None
    assert not list((study["output"] / "work/jobs").glob("*/job.json"))


@pytest.mark.parametrize(("recipe","field","id_"), [("node_set_stats","set_id",31), ("part_bounds","part_id",7)])
def test_selection_references(study, recipe, field, id_):
    if recipe == "part_bounds":
        pytest.importorskip("ansys.dyna.core")
    study["recipe"] = recipe
    study["cases"].write_text(f"id,{field}\nL,{id_}\nBad,8062\nR,{id_}\n", encoding="ascii")
    assert run(study)["counts"] == {"checked": 2, "failed": 1}
    assert checkpoint(study)["rows"][1]["error"]


@pytest.mark.parametrize("table", [
    HEADER, HEADER+"x,1,2\nX,2,3", HEADER+"x,1,2\nx,1,3", HEADER+"../x,1,2", HEADER+"=x,1,2",
    HEADER+"x,1e2,2", HEADER+"x,0,1", HEADER+"x,1,2,3", HEADER+"x,1,2000000001",
    "id,end_id,start_id\nx,1,2", HEADER+"".join(f"x{n},1,2\n" for n in range(51)),
])
def test_reject_malformed_table_before_connect(study, table):
    study["cases"].write_text(table, encoding="ascii")
    with pytest.raises(ValueError):
        run(study)
    assert not study["output"].exists()


@pytest.mark.parametrize("key", ["model","cases","recipe"])
def test_no_unbundled_yaml(study, key):
    if key == "recipe":
        study[key] = "evil.yml"
    else:
        path = study[key].with_suffix(".yml")
        shutil.copyfile(study[key], path)
        study[key] = path
    with pytest.raises(ValueError):
        run(study)
    assert not study["output"].exists()


def test_lock_excludes_second_writer(tmp_path):
    with sweep.exclusive(tmp_path / "lock"), pytest.raises(ValueError, match="Another"):
        with sweep.exclusive(tmp_path / "lock"):
            pytest.fail("concurrent writer")


def test_parallel_mock_processes_are_bounded_and_failure_is_local(tmp_path):
    rows = [{"status":"pending"} for _ in range(50)]
    active, done = [], []

    async def mock(i):
        directory = tmp_path / str(i)
        directory.mkdir()
        active.append(i)
        assert len(active) <= 3
        try:
            process = await asyncio.create_subprocess_exec(
                sys.executable, "-B", "-c",
                "import os,sys;print(os.getpid());sys.exit(int(sys.argv[1]) == 17)", str(i),
                cwd=directory, stdout=asyncio.subprocess.PIPE)
            stdout, _ = await process.communicate()
            done.append((i, len(active)))
            if process.returncode:
                raise ValueError("isolated mock error")
            return dict(status="succeeded", pid=int(stdout))
        finally:
            active.remove(i)

    asyncio.run(sweep.dispatch(rows, mock, lambda: None, parallelism=3))
    assert sorted(i for i, _ in done) == list(range(50))
    assert max(n for _, n in done) == 3
    assert rows[17] == dict(status="failed", error="isolated mock error")
    assert all(row["pid"] != os.getpid() for i, row in enumerate(rows) if i != 17)


@pytest.fixture
def mock_native(study, monkeypatch):
    """Generate small, complete SCL receipts without any native executable."""
    install = dict(version="mock", file_version="mock.1", fixed_file_version="mock.1")
    spec, template, _, source = sweep.load_recipe(sweep.RECIPES / "node_distance/recipe.yaml")
    calls = []
    executable = Path(__file__).resolve()
    study["executable"] = executable

    @asynccontextmanager
    async def connect(work, profile, executable):
        yield work

    async def discover(work, profile, parameters):
        return {spec.id: source}

    async def call(work, profile, op, *, recipe, parameters, model, file_type, launch_mode):
        assert (op, recipe, file_type) == ("run_recipe", spec.id, "keyword")
        calls.append(parameters)
        job_id = f"{len(calls):032x}"
        job = work / "jobs" / job_id
        job.mkdir(parents=True)
        snapshot = Path(model)
        shutil.copyfile(snapshot, job / "input_data")
        program = sweep.render(template, parameters)
        (job / "program.scl").write_bytes(program.encode())
        sha = sweep.digest(job / "program.scl")
        process = dict(launch_mode=launch_mode, graphics=False, timed_out=False, returncode=0,
                       diagnostics=[], argv=[str(executable)], capabilities=install)
        sweep.atomic_json(job/"job.json", dict(job_id=job_id, action="execute_native_program",
                          status="succeeded",native_channel="scl",process=process,parameters={"sha256":sha},
                          inputs=[dict(path=model,sha256=sweep.digest(snapshot))]))
        ref = sweep.mesh.reference(snapshot, **parameters)
        path = job / "distance.csv"
        with path.open("w", encoding="ascii", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow("start_id,end_id,dx,dy,dz,distance".split(","))
            writer.writerow([*parameters.values(), *ref["delta"], ref["distance"]])
        data = dict(language="scl",context="batch",counts={"nodes":ref["node_count"]},
                    declared_contract_verified=True,requested_source=program,bundle_sha256=sha,
                    recipe=dict(id=recipe,parameters=parameters,origin="bundled",installed_profile=install,
                                template_sha256=source["template"]["sha256"],source=source["definition"]))
        output = dict(path=str(path), kind="csv", verification="verified",sha256=sweep.digest(path),
                      size_bytes=path.stat().st_size)
        raw = dict(operation=op,stage="execution",status="succeeded",job_id=job_id,backend="lsprepost",
                   data=data,artifacts=[output])
        sweep.atomic_json(job / "recipe-result.json", raw)
        return raw

    monkeypatch.setattr(sweep,"connect",connect)
    monkeypatch.setattr(sweep.mesh,"discover",discover)
    monkeypatch.setattr(sweep,"call",call)
    monkeypatch.setattr(sweep,"require_capability",lambda *_: install)
    return calls


def test_graceful_ctrl_c_and_no_repeat(study, mock_native, monkeypatch):
    native = sweep.call
    original = signal.getsignal(signal.SIGINT)

    async def stop(*args, **kwargs):
        value = await native(*args,**kwargs)
        if len(mock_native) == 1:
            signal.getsignal(signal.SIGINT)(signal.SIGINT, None)
        return value

    monkeypatch.setattr(sweep,"call",stop)
    assert run(study)["counts"] == {"succeeded":1,"pending":2}
    assert signal.getsignal(signal.SIGINT) == original
    with pytest.raises(FileExistsError):
        run(study)
    assert run(study,resume=True)["counts"] == {"succeeded":3}
    summary = run(study,resume=True)
    assert len(mock_native) == 3
    root = study["output"]
    assert summary["state_sha256"] == sweep.digest(root / "state.json")
    for filename, sha in summary["files"].items():
        assert sweep.digest(root/filename) == sha
    with (root/"summary.csv").open(encoding="utf8",newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert [r["id"] for r in rows] == ["a","b","c"]
    assert len({r["job_id"] for r in rows}) == 3
    assert all(sweep.digest(root/r["artifact"]) == r["artifact_sha256"] for r in rows)
    assert [float(r["distance"]) for r in rows] == pytest.approx([1,2**0.5,1])
    plot = ElementTree.parse(root/"comparison.svg")
    assert len(plot.findall(".//{*}circle")) == 12


@pytest.mark.parametrize("receipts", [0,1,2])
def test_force_interrupt_accepts_only_one_matching_completion(study, mock_native, monkeypatch, receipts):
    native = sweep.call

    async def interrupt(*args,**kwargs):
        for _ in range(receipts):
            await native(*args,**kwargs)
        raise asyncio.CancelledError

    monkeypatch.setattr(sweep,"call",interrupt)
    with pytest.raises(asyncio.CancelledError):
        run(study)
    assert checkpoint(study)["rows"][0]["status"] == "running"
    monkeypatch.setattr(sweep,"call",native)
    if receipts == 1:
        assert run(study,resume=True)["counts"] == {"succeeded":3}
        assert mock_native == [r["parameters"] for r in checkpoint(study)["plan"]["rows"]]
    else:
        with pytest.raises(ValueError, match="no unique receipt"):
            run(study,resume=True)
        assert len(mock_native) == receipts


@pytest.mark.parametrize("target",["cases","model","state.json","input_data","job.json","distance.csv",
                                   "recipe-result.json","program.scl","profile","launch_mode","version"])
def test_drift_blocks_dispatch(study, mock_native, monkeypatch, target):
    assert run(study,stop_after=1)["status"] == "paused"
    if target in ("profile","launch_mode"):
        study[target] = "full" if target == "profile" else "runc"
    elif target == "version":
        monkeypatch.setattr(sweep,"require_capability", lambda *_: dict(
            version="changed",file_version="changed",fixed_file_version="changed"))
    elif target == "state.json":
        data = json.loads((study["output"]/target).read_bytes())
        data["state"]["rows"][0] = {"status":"pending"}
        sweep.atomic_json(study["output"]/target,data)
    else:
        path = study[target] if target in ("model","cases") else next(
            (study["output"]/"work/jobs").glob("*/"+target))
        path.write_bytes(path.read_bytes()+b"\n")
    with pytest.raises(ValueError):
        run(study,resume=True)
    assert len(mock_native) == 1


def test_failure_retained_and_chart_has_gap(study, mock_native, monkeypatch):
    native = sweep.call

    async def corrupt(*args,**kwargs):
        raw = await native(*args,**kwargs)
        if len(mock_native) == 2:
            Path(raw["artifacts"][0]["path"]).write_bytes(b"wrong")
        return raw

    monkeypatch.setattr(sweep,"call",corrupt)
    assert run(study)["counts"] == {"succeeded":2,"failed":1}
    result = run(study,resume=True)
    assert result["status"] == "failed" and len(mock_native) == 3
    assert "job_id" in checkpoint(study)["rows"][1]
    svg = (study["output"]/"comparison.svg").read_text(encoding="ascii")
    assert svg.count("<circle ") == 8 and "stroke-width" not in svg
