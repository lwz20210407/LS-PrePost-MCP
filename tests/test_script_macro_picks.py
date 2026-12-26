"""A05 checks before any process can start, including stale model and selector identities."""

import hashlib
import json
from pathlib import Path

import pytest

from ls_prepost_mcp import programs
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.native_macros import compile_macro
from ls_prepost_mcp.service import Service

DATA = Path(__file__).resolve().parents[1] / "examples/native/macro_pick"
CODE = (DATA / "pick.mac").read_text(encoding="utf8")
HEADER = "*lsprepost macro command file"


def test_macro_file_header_preserves_physical_lines_and_native_form():
    source = "$ comment\n\n" + CODE.replace(HEADER, HEADER.upper())
    cfile, native, info = compile_macro(source, {"N1": 79}, "pick_node")
    assert info["first_line"] == 4 and info["last_line"] == 10
    assert native.startswith(HEADER.upper() + "\n*macro begin pick_node\n")
    assert HEADER not in cfile.lower()
    assert "pick_shell" not in native and "genselect node add node 79" in cfile
    with pytest.raises(ValueError, match="line 8: Interactive"):
        compile_macro(source.replace("genselect node add node &N1(n)", "interactive"), {}, "pick_node")


@pytest.mark.parametrize("source,line", [
    (HEADER + "\n" + CODE, 2),
    (CODE.replace("genselect clear", HEADER), 4),
    (CODE.replace(HEADER, HEADER + " other"), 1),
    (CODE.rstrip() + "\n" + HEADER, 21),
])
def test_header_is_not_an_executable_or_repeatable_directive(source, line):
    with pytest.raises(ValueError, match=f"line {line}: .*header"):
        compile_macro(source, {"N1": 79}, "pick_node")


@pytest.mark.parametrize("args", [
    {"macro_pick_jobs": {}}, {"macro_name": "test"}, {"language": "macro", "initial_node_ids": [1]},
    {"language": "macro", "capture_model": True},
    {"language": "macro", "macro_pick_jobs": {"n": "1"}, "context": "session", "session_id": "existing"},
    {"language": "macro", "macro_pick_jobs": {"n": "1"}, "file_type": "d3plot", "model": "d3plot"},
])
def test_wrong_context_cannot_launch(tmp_path, args):
    with pytest.raises(ValueError):
        Service(Settings(tmp_path)).run_script(**({"language": "cfile", "code": CODE} | args))
    assert not list(tmp_path.iterdir())


@pytest.fixture
def pick(tmp_path):
    pytest.importorskip("ansys.dyna.core")
    source = tmp_path / "plate.k"
    source.write_bytes((DATA / "plate.k").read_bytes())
    service = Service(Settings(tmp_path / "work", allowed_roots=(tmp_path,)))
    job = service.query_entities(str(source), json.loads((DATA / "node.json").read_text()))
    assert job["status"] == "succeeded"
    return service, source, job["job_id"]


def prepare(service, job, **kwargs):
    return service.prepare_native_program("macro", code=CODE, macro_name="pick_node",
                                          macro_pick_jobs={"N1": job}, **kwargs)


def test_real_selector_pick_retains_source_and_execution_identity(pick):
    service, path, job = pick
    macro = path.parent / "source.mac"
    macro.write_text(CODE, encoding="utf8")
    preview = service.prepare_native_program("macro", path=str(macro), macro_name="pick_node",
                                             macro_pick_jobs={"N1": job}, parameters={"file": "my output.k"})
    info = preview["data"]
    assert info["macro_pick_binding"] == {
        "model": {"path": str(path), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()},
        "picks": {"N1": {"entity_type": "node", "entity_id": 79, "job_id": job}},
    }
    assert 'save keyword "my output.k"' in info["rendered_source"]
    assert "genselect node add node 79" in info["rendered_source"]
    assert info["sha256"] != info["source_sha256"]
    assert (Path(preview["job_directory"]) / "source.mac").read_text() == CODE
    literal = service.prepare_native_program("macro", code=CODE, macro_name="pick_node", parameters={"N1": 79})
    assert literal["data"]["sha256"] == literal["data"]["source_sha256"]


@pytest.mark.parametrize("predicate", [{"kind": "all"}, {"kind": "none"}])
def test_no_guessing_when_count_is_not_one(pick, predicate):
    service, path, _ = pick
    query = service.query_entities(str(path), {"entity_type": "node", "predicate": predicate})
    assert query["status"] == "succeeded"
    with pytest.raises(ValueError, match="exactly one"):
        prepare(service, query["job_id"])


@pytest.mark.parametrize("replacement", ["&N1(e)", "&N1(p)", "&N1", "&N1(n)5", "2&N1(n)", '"&N1(n)"'])
def test_domain_and_token_boundaries(pick, replacement):
    service, _, job = pick
    with pytest.raises(ValueError, match="domain|unquoted"):
        service.prepare_native_program("macro", code=CODE.replace("&N1(n)", replacement),
                                       macro_name="pick_node", macro_pick_jobs={"N1": job})


@pytest.mark.parametrize("fault", ["id", "source", "job", "type", "check", "multiple", "backend", "status"])
def test_incoherent_receipts_are_rejected(pick, fault):
    service, source, job = pick
    record = service.jobs.get(job)
    row = record["result"]["data"]["entities"][0]
    if fault == "id":
        row["entity_id"] = 11
    elif fault == "source":
        source.write_bytes(source.read_bytes() + b"$ changed\n")
    elif fault == "job":
        record["result"]["job_id"] = "0" * 32
    elif fault == "type":
        row["entity_id"] = True
    elif fault == "check":
        record["result"]["checks"] = []
    elif fault == "multiple":
        record["inputs"].append(record["inputs"][0])
    elif fault == "backend":
        record["result"]["backend"] = "lasso"
    else:
        record["status"] = "partial"
    (service.jobs.root / job / "job.json").write_text(json.dumps(record), encoding="utf8")
    with pytest.raises(ValueError, match="Macro|macro|query_entities"):
        prepare(service, job)


def test_two_queries_must_belong_to_one_revision(pick):
    service, path, job = pick
    other = path.with_name("copy.k")
    other.write_bytes(path.read_bytes())
    q = service.query_entities(str(other), json.loads((DATA / "node.json").read_text()))
    with pytest.raises(ValueError, match="same keyword model"):
        service.prepare_native_program("macro", code=CODE, macro_name="pick_node",
                                       macro_pick_jobs={"N1": job, "N2": q["job_id"]})
    with pytest.raises(ValueError, match="separate"):
        prepare(service, job, parameters={"N1": 11})


@pytest.mark.parametrize("fault", ["identity", "binding", "removed", "changed", "other", "missing", "session"])
def test_no_execution_on_contract_or_model_change(pick, fault):
    service, source, job = pick
    preview = prepare(service, job)
    contract = Path(preview["job_directory"]) / "contract.json"
    data = json.loads(contract.read_text())
    options = {"model": str(source)}
    if fault == "identity":
        data["native_macro"]["parameters"]["N1"] = 11
    elif fault == "binding":
        data["macro_pick_binding"]["picks"]["N1"]["entity_id"] = 11
    elif fault == "removed":
        del data["macro_pick_binding"]
    elif fault == "changed":
        source.write_bytes(source.read_bytes() + b"$ changed\n")
    elif fault == "other":
        other = source.with_name("same_bytes.k")
        other.write_bytes(source.read_bytes())
        options["model"] = str(other)
    else:
        options = {"session_id": "abc"} if fault == "session" else {}
    contract.write_text(json.dumps(data), encoding="utf8")
    with pytest.raises(ValueError, match="Source changed|[Mm]acro pick"):
        service.execute_native_program(preview["job_id"], preview["data"]["sha256"], **options)


def test_staged_bytes_checked_before_launch(pick, monkeypatch):
    service, source, job = pick
    preview = prepare(service, job)
    stage = programs.stage

    def altered(settings, path, folder, family):
        inputs = stage(settings, path, folder, family)
        (folder / "input_data").write_bytes(b"different")
        return inputs

    monkeypatch.setattr(Settings, "native_executable", lambda self: source)
    monkeypatch.setattr(programs, "stage", altered)
    monkeypatch.setattr(programs, "run_batch", lambda *a, **kw: pytest.fail("Should not launch"))
    result = service.execute_native_program(preview["job_id"], preview["data"]["sha256"], model=str(source))
    assert result["status"] == "failed" and "Staged macro pick model changed" in result["error"]["message"]


def test_explicit_session_delegates_compiled_cfile_without_a_new_process(tmp_path, monkeypatch):
    service = Service(Settings(tmp_path))

    def session(job, token, **kwargs):
        assert kwargs["session_id"] == "owned" and kwargs["model"] is None
        assert "inspect_selection" not in kwargs and service.jobs.get(job)["data"]["language"] == "cfile"
        (tmp_path / "native-session.log").write_text("top\n")
        return dict(status="completed_unverified", job_id=job, job_directory=str(tmp_path), data={})

    monkeypatch.setattr(service, "execute_native_program", session)
    result = JobResult.model_validate(service.run_script(
        "macro", "*macro begin single\ntop\n*macro end", context="session", session_id="owned"))
    assert result.status == "unverified"
    assert result.data["transport"] == "compiled_cfile" and result.data["rendered_source"] == "top\n"
