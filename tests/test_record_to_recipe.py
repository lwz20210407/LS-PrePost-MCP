"""A07 recording projection. No GUI or native process is started by this suite."""
import asyncio
import csv
import json
import shutil
from pathlib import Path

import pytest

from examples.workflows import recipe_sweep as sweep
from examples.workflows import record_to_recipe as project
from examples.workflows.engineering_request import ROOT

HEADER = '$# LS-PrePost command file\nnew\nopen keyword "panels.k"\n'
SETTINGS = "measure axes set 0\nmeasure scalefactor 1\n"
QUERIES = "measure dist N11 N23\nmeasure dist N37 N11\n"
TEXT = HEADER + "top\nshad\n" + SETTINGS + QUERIES + "exit\n"
LOG = """measure axes set 0
measure scalefactor 1
measure dist N11 N23
Nid#      11, xyz=-1,0,2
Nid#      23, xyz=0,0,2
dx=1 dy=0 dz=0 dist=1
measure dist N37 N11
Nid#      37, xyz=0,1,2
Nid#      11, xyz=-1,0,2
dx=-1 dy=-1 dz=0 dist=1.41421
"""


@pytest.fixture
def request_files(tmp_path, monkeypatch):
    monkeypatch.delenv("LSPP_ALLOWED_ROOTS", raising=False)
    recording = tmp_path / "lspost.cfile"
    recording.write_bytes(TEXT.encode())
    model = tmp_path / "panels.k"
    shutil.copyfile(ROOT / "examples/native/part_sets/panels.k", model)
    log = tmp_path / "lspost.msg"
    log.write_bytes(LOG.encode())
    return dict(recording=recording, model=model, output=tmp_path / "converted", log=log)


@pytest.mark.parametrize("profile", ["compact", "full"])
def test_parameterized_workflow_over_stdio_and_a09_table(request_files, profile, monkeypatch):
    real = project.call
    calls = []

    async def checked(session, mode, op, **kwargs):
        calls.append(op)
        assert op in {"create_workflow", "parameterize_workflow","inspect_workflow"}
        return await real(session, mode, op, **kwargs)

    monkeypatch.setattr(project,"call",checked)
    result = asyncio.run(project.run(**request_files,profile=profile,pairs=[(11,53)]))
    assert result["status"] == "checked" and result["executed"] is False
    assert calls == ["create_workflow","parameterize_workflow",*(["inspect_workflow"]*3)]
    assert result["recorded_values"][1] == dict(dx=-1,dy=-1,dz=0,distance=1.41421)
    root = request_files["output"]
    assert (root/"source.txt").read_bytes() == TEXT.encode()
    assert (root/"retained.txt").read_text() == HEADER+SETTINGS+QUERIES+"exit\n"
    assert (root/"distance.cfile").read_text() == project.TEMPLATE
    assert (root/"pair_1.cfile").read_text() == SETTINGS+"measure dist N11 N53\n"
    compile((root/"test_recording_l2.py").read_text(), "test_recording_l2.py", "exec")
    manifest = json.loads(Path(result["workflow"]).read_bytes())
    assert manifest["defaults"] == dict(start_id=11,end_id=23)
    step, = manifest["steps"]
    assert step["action"] == "run_recipe"
    assert step["arguments"]["parameters"] == {k:{"$param":k} for k in ("start_id","end_id")}
    plan = sweep.identify(request_files["model"],root/"cases.csv","node_distance",profile,None,"c")
    assert [row["parameters"] for row in plan["rows"]] == [c["parameters"] for c in result["cases"]]
    assert [r["reference"]["distance"] for r in result["cases"]] == pytest.approx([1,2**0.5,2])
    with (root/"cases.csv").open(encoding="ascii") as stream:
        assert [r["id"] for r in csv.DictReader(stream)] == ["line_8","line_9","pair_1"]


@pytest.mark.parametrize("unsafe", [
    'runpython "untrusted.py"', 'runscript "complete.scl"', 'open keyword "other.k"',
    "measure scalefactor 2", "measure axes set 1", "measure dist N11/2 N23", "measure dist N11 N23;exit",
    "translate_model 1 2 3", "fringe 1", "state 10", "new","  未识别指令  \t", "exit",
])
def test_preserve_unverified_verbatim_and_block_automatic_replay(request_files, unsafe, monkeypatch):
    monkeypatch.setattr(project,"connect",lambda *_: pytest.fail("must not connect"))
    raw = (HEADER+SETTINGS+unsafe+"\n"+QUERIES).replace("\n","\r\n").encode()
    request_files["recording"].write_bytes(raw)
    result = asyncio.run(project.run(**request_files, executable=Path("must-not-run")))
    assert result["status"] == "needs_review" and result["executed"] is False
    root = request_files["output"]
    assert (root/"source.txt").read_bytes() == (root/"retained.txt").read_bytes() == raw
    assert not (root/"distance.cfile").exists() and not (root/"cases.csv").exists()
    review = json.loads((root/"review.json").read_bytes())
    assert review["lines"][5]["command"] == unsafe
    assert (7 if unsafe=="exit" else 6) in review["unverified"]


@pytest.mark.parametrize("text", [
    HEADER+QUERIES, "measure axes set 0\n"+QUERIES, "measure scalefactor 1\n"+QUERIES,
    "new\n"+SETTINGS+QUERIES, "open d3plot foo\n"+SETTINGS+QUERIES,
    'open keyword "input_data"\n'+SETTINGS+QUERIES, HEADER+SETTINGS+QUERIES+'runscript "complete.scl"\n',
])
def test_refuse_ambiguous_or_missing_context(request_files, text):
    request_files["recording"].write_bytes(text.encode())
    result = asyncio.run(project.run(**request_files))
    assert result["status"] == "needs_review"


@pytest.mark.parametrize(("old","new"), [
    ("N11 N23","N11 N37"), ("Nid#      11","Nid#      12"), ("xyz=0,1,2","xyz=0,1,0"),
    ("dy=-1","dy=1"), ("dist=1.41421","dist=inf"), ("dist=1.41421","dist=1.41425"),
    ("dx=1","dx=0"), ("dz=0","dz=1e-12"),
])
def test_bad_native_echo_is_not_measurement_evidence(request_files, old, new, monkeypatch):
    monkeypatch.setattr(project,"connect",lambda *_: pytest.fail("no launch before log check"))
    request_files["log"].write_bytes(LOG.replace(old,new).encode())
    with pytest.raises(ValueError):
        asyncio.run(project.run(**request_files))


@pytest.mark.parametrize("pair", [(11,11), (False,23), (11,0), (11,"23"), (11,2_000_000_001)])
def test_strict_ids(pair):
    with pytest.raises(ValueError):
        project.pair(*pair)


def test_job_guard_rejects_a_different_workflow_before_verification(tmp_path, monkeypatch):
    params = dict(start_id=11,end_id=23)
    plan = dict(rows=[dict(parameters=params)])
    job_id = "1"*32
    job = tmp_path / "jobs" / job_id
    job.mkdir(parents=True)
    path = tmp_path / "workflow.json"
    raw = dict(job_id="a"*32)
    result = dict(job_id=job_id,status="succeeded",action="run_workflow",
                  parameters=dict(parameters=params,path=str(path)),
                  data=dict(steps=dict(distance=raw),completed_steps=1,attempted_steps=1,
                            failed_step=None,gates=dict(distance=dict(passed=True))))
    sweep.atomic_json(job/"job.json",result)
    workflow = project.definition(tmp_path/"model.k",params,True)
    sweep.atomic_json(job/"definition.json",workflow)
    monkeypatch.setattr(sweep, "verified", lambda *args: args[-1])
    assert project.check_execution(result,tmp_path,path,params,plan) == raw
    workflow["steps"][0]["arguments"]["model"] = "unrelated.k"
    sweep.atomic_json(job/"definition.json",workflow)
    with pytest.raises(ValueError,match="Unexpected workflow"):
        project.check_execution(result,tmp_path,path,params,plan)
