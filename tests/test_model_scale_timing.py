"""Generated P01.4 controls only. No corpus discovery or native program."""

import asyncio
import json
from contextlib import asynccontextmanager
from types import SimpleNamespace

import pytest

from examples.workflows import model_scale_timing as timing
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.domain.model.operations import inspect_deck


@pytest.fixture()
def case(tmp_path, monkeypatch):
    root = tmp_path / "input"
    child = root / "parts" / "mesh.k"
    child.parent.mkdir(parents=True)
    model = root / "main.k"
    model.write_text("*KEYWORD\n*INCLUDE\nparts/mesh.k\n*END\n", encoding="ascii")
    child.write_text(
        "*KEYWORD\n*PART\nplate\n1,2,3\n*MAT_ELASTIC\n3,1,100,.3\n*SECTION_SHELL\n2,16\n1,1,1,1\n"
        "*NODE\n1,0,0,0\n2,1,0,0\n3,1,1,0\n4,0,1,0\n*ELEMENT_SHELL\n41,1,1,2,3,4\n*END\n",
        encoding="ascii",
    )
    monkeypatch.setenv("LSPP_ALLOWED_ROOTS", str(root))
    config = tmp_path / "config.json"
    files = {p.relative_to(root).as_posix(): timing._sha(p) for p in (model, child)}
    config.write_text(json.dumps(dict(corpus="large_private", model=str(model), files=files)))
    return SimpleNamespace(model=model, child=child, config=config, out=tmp_path / "out", files=files)


@pytest.mark.parametrize("profile", ["full", "compact"])
def test_generated_real_stdio(case, profile, capsys):
    pytest.importorskip("ansys.dyna.core")
    args = ["--output", str(case.out), "--profile", profile]
    bound = profile == "compact"
    args += ["--private-config", str(case.config)] if bound else ["--rehearsal", str(case.model)]
    assert timing.main(args) == (2 if bound else 0)
    captured = capsys.readouterr()
    for secret in (str(case.model), "large_private", *case.files.values()):
        assert secret not in captured.out + captured.err
    data = json.loads((case.out / "timing.json").read_bytes())
    assert not (case.out / "timing.partial").exists()
    assert data["profile"] == profile
    assert data["elements"] == 1 and data["over_300000"] is False
    assert data["reference_issues"] == []
    assert data["before"] == data["after"] == timing.mi.snapshot(case.model)
    assert {f["file"]: f["sha256"] for f in data["after"]} == case.files
    assert data["response"]["data"]["elements"] == {"*ELEMENT_SHELL": 1}
    assert data["response"]["status"] == "succeeded"
    assert 0 < data["setup_ns"] < data["elapsed_to_first_response_ns"] <= data["elapsed_through_checks_ns"]
    assert 0 < data["model_info"]["seconds"] <= data["elapsed_to_first_response_ns"] / 1e9
    assert data["within_60s"] == (data["elapsed_to_first_response_ns"] <= 60_000_000_000)
    params = dict(model=str(case.model))
    if bound:
        assert data["binding"]["config_sha256"] == timing._sha(case.config)
        assert data["disposition"] == "outside_criteria"
        assert data["request"] == dict(
            tool="lspp_run_operation",
            arguments=dict(operation="model_info", arguments=params, execution="direct"),
        )
    else:
        assert data["binding"] is None and data["disposition"] == "rehearsal"
        assert data["request"] == dict(tool="model_info", arguments=params)


def test_thresholds_are_exact_and_never_accept():
    label = timing.disposition
    assert label(True, 300_001, 60_000_000_000, []) == "needs_independent_review"
    assert label(True, 300_000, 59_999_999_999, []) == "outside_criteria"
    assert label(True, 300_001, 60_000_000_001, []) == "outside_criteria"
    assert label(True, 300_001, 1, ["unchecked_blocks"]) == "check_diagnostics"
    assert label(False, 300_001, 1, []) == "rehearsal"
    for value in (True, 0.5, "300001", -1, None):
        with pytest.raises(ValueError):
            label(True, value, 1, [])
        with pytest.raises(ValueError):
            label(True, 300_001, value, [])


def test_explicit_mode_external_paths_and_exact_binding(case, monkeypatch):
    for args in ((None, None), (case.model, case.config), ("relative.k", None)):
        with pytest.raises((ValueError, PermissionError)):
            timing.inputs(*args)
    original = json.loads(case.config.read_bytes())
    for change in [
        {"corpus": "public"},
        {"model": "relative.k"},
        {"files": {}},
        {"files": {"main.k": case.files["main.k"]}},
        {"files": {**case.files, "parts/mesh.k": "0" * 64}},
        {"files": {**case.files, "main.k": "0" * 64}},
        {"files": {**case.files, "extra.k": "1" * 64}},
        {"unknown": True},
    ]:
        case.config.write_text(json.dumps({**original, **change}))
        with pytest.raises((ValueError, PermissionError)):
            timing.inputs(None, case.config)
    case.config.write_text('{"corpus":"public",' + json.dumps(original)[1:])
    with pytest.raises(ValueError, match="Duplicate"):
        timing.inputs(None, case.config)
    monkeypatch.setattr(timing, "ROOT", case.out.parent)
    for path in (case.config, case.model, case.out):
        with pytest.raises(ValueError, match="external"):
            timing.external(path)


@pytest.mark.parametrize("name", ["parts/mesh.k", "alias.k", "missing.k", "../outside.k"])
def test_repeated_missing_and_escaping_include(case, name):
    if name == "alias.k":
        (case.model.parent / name).hardlink_to(case.child)
    case.model.write_text("*KEYWORD\n*INCLUDE\nparts/mesh.k\n*INCLUDE\n" + name + "\n*END\n")
    with pytest.raises((ValueError, PermissionError)):
        timing.inputs(case.model, None)


def test_no_reuse_or_output_in_model_directory(case):
    case.out.mkdir()
    stale = case.out / "timing.json"
    stale.write_bytes(b"stale")
    with pytest.raises(FileExistsError):
        asyncio.run(timing.run(case.out, "compact", rehearsal=case.model))
    assert stale.read_bytes() == b"stale"
    with pytest.raises(ValueError, match="outside"):
        asyncio.run(timing.run(case.model.parent / "out", "compact", rehearsal=case.model))


@pytest.fixture()
def reply(case, monkeypatch):
    pytest.importorskip("ansys.dyna.core")
    info = inspect_deck(str(case.model))
    payload = JobResult(operation="model_info", status="succeeded", backend="keyword-engine", data=info)
    response = SimpleNamespace(isError=False, content=[], structuredContent=payload.model_dump(mode="json"))

    class Session:
        async def call_tool(self, tool, arguments):
            return response

    @asynccontextmanager
    async def local(*args):
        yield Session()

    monkeypatch.setattr(timing, "connect_inventory", local)
    return response


def test_measurement_includes_setup_and_excludes_later_checks(case, reply, monkeypatch):
    ticks = iter([10, 60_000_000_010, 60_000_000_011, 80_000_000_010])
    monkeypatch.setattr(timing, "perf_counter_ns", lambda: next(ticks))
    data = asyncio.run(timing.run(case.out, "compact", private_config=case.config))
    assert data["setup_ns"] == 60_000_000_000
    assert data["elapsed_to_first_response_ns"] == 60_000_000_001
    assert data["elapsed_through_checks_ns"] == 80_000_000_000
    assert data["within_60s"] is False


def test_reject_wrong_actual_call_even_if_reply_matches(case):
    capture = timing.FirstRequest(None, "compact", case.model)
    with pytest.raises(ValueError, match="Unexpected MCP request"):
        asyncio.run(capture.call_tool("model_info", {"model": str(case.model)}))
    with pytest.raises(ValueError, match="Unexpected MCP request"):
        asyncio.run(
            capture.call_tool(
                "lspp_run_operation",
                {"operation": "model_info", "execution": "direct", "arguments": {"model": str(case.child)}},
            )
        )


@pytest.mark.parametrize("target", ["child", "model", "config"])
def test_detect_changes_during_first_call(case, reply, monkeypatch, target):
    original = timing.mi.measured

    async def changed(*args, **kwargs):
        result = await original(*args, **kwargs)
        with getattr(case, target).open("ab") as stream:
            stream.write(b"\n")
        return result

    monkeypatch.setattr(timing.mi, "measured", changed)
    with pytest.raises(ValueError, match="changed"):
        asyncio.run(timing.run(case.out, "compact", private_config=case.config))
    assert not (case.out / "timing.json").exists()


@pytest.mark.parametrize("bad", [True, 1.0, 0, -1, "1", None, 300_001])
def test_ambiguous_or_forged_counts(case, reply, bad):
    reply.structuredContent["data"]["elements"]["*ELEMENT_SHELL"] = bad
    with pytest.raises(ValueError):
        asyncio.run(timing.run(case.out, "full", rehearsal=case.model))
    assert not (case.out / "timing.json").exists()


@pytest.mark.parametrize(
    "change",
    [
        lambda r: setattr(r, "isError", True),
        lambda r: r.structuredContent.update(status="failed", error={"message": "failure"}),
        lambda r: r.structuredContent.update(error={"message": "unexpected"}),
        lambda r: r.structuredContent.update(backend="other"),
        lambda r: r.structuredContent["data"].update(read_only=False),
        lambda r: r.structuredContent["data"]["summary"].update(warnings=["partial"]),
        lambda r: r.structuredContent["data"]["summary"].update(main="other.k"),
        lambda r: r.structuredContent["data"]["parts"][0].update(error="bad"),
        lambda r: r.structuredContent["data"]["include_tree"]["includes"][0].update(repeated=True),
        lambda r: r.structuredContent["data"]["elements"].update({"*ELEMENT_SOLID": 2}),
    ],
)
def test_backend_or_inventory_error(case, reply, change):
    change(reply)
    with pytest.raises(ValueError):
        asyncio.run(timing.run(case.out, "full", rehearsal=case.model))
    assert not (case.out / "timing.json").exists()


@pytest.mark.parametrize("header", ["", "*ELEMENT_SHELL\n"])
def test_duplicate_eid_even_with_consistent_row_count(case, reply, header):
    case.child.write_text(case.child.read_text().replace("*END", header + "41,1,1,2,3,4\n*END"))
    reply.structuredContent["data"] = inspect_deck(str(case.model))
    with pytest.raises(ValueError, match="element IDs"):
        asyncio.run(timing.run(case.out, "full", rehearsal=case.model))
    assert not (case.out / "timing.json").exists()


def test_interrupted_publication(case, reply, monkeypatch):
    def interrupted(path, report):
        path.write_bytes(b"{")
        raise KeyboardInterrupt

    monkeypatch.setattr(timing, "_write", interrupted)
    with pytest.raises(KeyboardInterrupt):
        asyncio.run(timing.run(case.out, "full", rehearsal=case.model))
    assert (case.out / "timing.partial").read_bytes() == b"{"
    assert not (case.out / "timing.json").exists()
    with pytest.raises(FileExistsError):
        asyncio.run(timing.run(case.out, "full", rehearsal=case.model))


def test_existing_receipt_in_new_directory_is_never_replaced(case, reply, monkeypatch):
    write = timing._write
    final = case.out / "timing.json"

    def intervening_write(path, report):
        write(path, report)
        final.write_bytes(b"stale")

    monkeypatch.setattr(timing, "_write", intervening_write)
    with pytest.raises(FileExistsError):
        asyncio.run(timing.run(case.out, "full", rehearsal=case.model))
    assert final.read_bytes() == b"stale"
