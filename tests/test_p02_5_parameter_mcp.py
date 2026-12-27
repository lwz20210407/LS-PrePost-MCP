"""P02.5: reading cards with *PARAMETER through public MCP entry points (raw + resolved values).

Covers real card reads, undefined-parameter failures, cyclic-parameter failures,
read-only input preservation, and host-only execution (no native LS-PrePost or solver).
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from pydantic import ValidationError

from ls_prepost_mcp.compact_server import CompactTools
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.domain.model import FieldError, KeywordDeck
from ls_prepost_mcp.service import Service

ROOT = Path(__file__).resolve().parents[1]

HOST_ONLY_SERVER = """\
import os
import subprocess
from pathlib import Path
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.server import main

def forbidden_native(*args, **kwargs):
    Path(os.environ["P02_5_NATIVE_ATTEMPT"]).write_text("native/process launch attempted", encoding="utf-8")
    raise AssertionError("P02.5 parameter card read must not invoke native execution or solvers")

Settings.native_executable = forbidden_native
subprocess.Popen = forbidden_native
main()
"""


def _valid(result: dict) -> JobResult:
    return JobResult.model_validate(json.loads(json.dumps(result)), strict=False)


def _hashes(folder: Path) -> dict[str, str]:
    return {
        str(path.relative_to(folder)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(folder.rglob("*.k"))
    }


def _forbid_native(monkeypatch: pytest.MonkeyPatch) -> None:
    def _boom(*args, **kwargs):
        raise AssertionError("P02.5 card read must not invoke native LS-PrePost or subprocesses")

    monkeypatch.setattr(Settings, "native_executable", _boom)
    monkeypatch.setattr(subprocess, "Popen", _boom)


def _decoded(result) -> dict:
    assert not result.isError, result.model_dump(mode="json")
    if result.structuredContent is not None:
        return result.structuredContent
    return json.loads(next(block.text for block in result.content if block.type == "text"))


def _write_valid_deck(root: Path) -> Path:
    (root / "sub.k").write_text(
        "*PARAMETER_LOCAL\n"
        "R thick          5.0R loc_only       9.5\n"
        "*SECTION_SHELL\n"
        "         2        16\n"
        "    &thick &loc_only    &thick    &thick\n",
        encoding="ascii",
    )
    main = root / "valid.k"
    main.write_text(
        "*KEYWORD\n"
        "*PARAMETER_EXPRESSION\n"
        "R fa       fb+1\n"
        "R fb       fc+1\n"
        "*PARAMETER\n"
        "R fc             2.0\n"
        "R thick          2.0I nipp             3\n"
        "R rho        7.85e-9R ym        210000.0\n"
        "I mat_id           1\n"
        "R x0            12.5\n"
        "*PARAMETER_EXPRESSION\n"
        "R thick2   thick*2\n"
        "R tmax     0.004\n"
        "*INCLUDE\n"
        "sub.k\n"
        "*PART\n"
        "plate\n"
        "         1         1   &mat_id\n"
        "*NODE\n"
        "       1             &x0            -&x0             0.0\n"
        "*SECTION_SHELL_TITLE\n"
        "plate section\n"
        "         1        16  0.833333     &nipp\n"
        "    &thick   &thick2   -&thick <&fa+0.5>\n"
        "*MAT_ELASTIC\n"
        "1,&rho,&ym,0.3\n"
        "*CONTROL_TERMINATION\n"
        "<&tmax+1>\n"
        "*END\n",
        encoding="ascii",
    )
    return main


def _write_undefined_deck(root: Path) -> Path:
    (root / "child_local.k").write_text(
        "*PARAMETER_LOCAL\n"
        "R child_p        3.5\n",
        encoding="ascii",
    )
    main = root / "undef.k"
    main.write_text(
        "*KEYWORD\n"
        "*PARAMETER\n"
        "R thick          2.0\n"
        "*PARAMETER_EXPRESSION\n"
        "R bad_a    &missing+1\n"
        "*INCLUDE\n"
        "child_local.k\n"
        "*PART\n"
        "broken part\n"
        "         1         1  &missing\n"
        "*NODE\n"
        "       1        &missing             0.0             0.0\n"
        "*SECTION_SHELL\n"
        "         1        16\n"
        "    &thick  &missing    &thick    &thick\n"
        "*SECTION_SHELL\n"
        "         2        16\n"
        "    &thick    &thick    &thick    &thick\n"
        "*SECTION_SHELL\n"
        "         3        16\n"
        "  &child_p    &thick    &thick    &thick\n"
        "*MAT_ELASTIC\n"
        "         1    &bad_a  210000.0       0.3\n"
        "*CONTROL_TERMINATION\n"
        "<&missing+1>,0\n"
        "*END\n",
        encoding="ascii",
    )
    return main


def _write_cyclic_deck(root: Path) -> Path:
    (root / "cycle_sub.k").write_text(
        "*PARAMETER_EXPRESSION\n"
        "R g2       g1+1\n"
        "*PARAMETER_LOCAL\n"
        "R lp1           &lp2\n"
        "R lp2           &lp1\n"
        "*SECTION_SHELL\n"
        "         4        16\n"
        "      &lp1      &lp2       1.0       1.0\n",
        encoding="ascii",
    )
    main = root / "cycle.k"
    main.write_text(
        "*KEYWORD\n"
        "*PARAMETER_EXPRESSION\n"
        "R self_p   self_p+1\n"
        "R cyc_a    cyc_b+1\n"
        "R cyc_b    cyc_a+1\n"
        "R dep_cyc  cyc_a*2\n"
        "R c1       c2+1\n"
        "R c2       c3+1\n"
        "R c3       c1+1\n"
        "R g1       g2+1\n"
        "*PARAMETER\n"
        "R p1             &p2\n"
        "R p2             &p1\n"
        "*INCLUDE\n"
        "cycle_sub.k\n"
        "*PART\n"
        "cyclic part\n"
        "         1         1    &cyc_a\n"
        "*NODE\n"
        "       1         &self_p             0.0             0.0\n"
        "*SECTION_SHELL\n"
        "         1        16\n"
        "    &cyc_a    &cyc_b  &dep_cyc   &self_p\n"
        "*SECTION_SHELL\n"
        "         2        16\n"
        "       &c1       &p1       &g1       1.0\n"
        "*END\n",
        encoding="ascii",
    )
    return main


def _make_service(tmp_path: Path, source_dir: Path) -> tuple[Service, CompactTools, Path]:
    workspace = tmp_path / "work"
    service = Service(Settings(workspace, allowed_roots=(source_dir,)))
    return service, CompactTools(service), workspace


# ---------------------------------------------------------------- minimal-dep (no PyDYNA) tests
def test_builtin_part_and_node_cards_report_raw_and_resolved_values_via_mcp(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _forbid_native(monkeypatch)
    src = tmp_path / "input"
    src.mkdir()
    main = _write_valid_deck(src)
    before = _hashes(src)
    service, compact, workspace = _make_service(tmp_path, src)

    for call in (
        lambda **kw: service.model_info(str(main), **kw),
        lambda **kw: compact.lspp_run_operation("model_info", {"model": str(main), **kw}, "direct"),
    ):
        part_res = _valid(call(keyword="*PART", match={"pid": 1}, fields=["secid", "mid"]))
        assert part_res.status == "succeeded" and part_res.backend == "keyword-engine"
        assert part_res.data["read_only"] is True and part_res.data["errors"] == []
        assert part_res.data["count"] == 1
        pfields = part_res.data["results"][0]["fields"]
        assert pfields["mid"]["raw"] == "&mat_id"
        assert pfields["mid"]["value"] == 1
        assert pfields["mid"]["parameter"] == "mat_id"
        assert pfields["mid"]["definition"]["raw"] == "1"
        assert pfields["mid"]["definition"]["expression"] is False
        assert pfields["secid"]["raw"] == "1" and pfields["secid"]["value"] == 1

        node_res = _valid(call(keyword="*NODE", match={"nid": 1}, fields=["x", "y", "z"]))
        assert node_res.status == "succeeded" and node_res.data["count"] == 1
        nfields = node_res.data["results"][0]["fields"]
        assert nfields["x"]["raw"] == "&x0" and nfields["x"]["value"] == pytest.approx(12.5)
        assert nfields["y"]["raw"] == "-&x0" and nfields["y"]["value"] == pytest.approx(-12.5)
        assert nfields["y"]["parameter"] == "x0"
        assert nfields["z"]["raw"] == "0.0" and nfields["z"]["value"] == 0.0

    assert _hashes(src) == before
    assert not (workspace / "jobs").exists()


def test_builtin_cards_fail_on_undefined_and_cyclic_parameters_via_mcp(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _forbid_native(monkeypatch)
    src = tmp_path / "input"
    src.mkdir()
    undef = _write_undefined_deck(src)
    cycle = _write_cyclic_deck(src)
    before = _hashes(src)
    service, compact, workspace = _make_service(tmp_path, src)

    for call in (
        lambda path, **kw: service.model_info(str(path), **kw),
        lambda path, **kw: compact.lspp_run_operation("model_info", {"model": str(path), **kw}, "direct"),
    ):
        u_part = _valid(call(undef, keyword="*PART", match={"pid": 1}, fields=["secid", "mid"]))
        assert u_part.status == "failed" and u_part.data["read_only"] is True
        assert u_part.error["kind"] == "undefined_parameter"
        assert "missing" in u_part.error["message"]
        assert u_part.data["errors"][0]["field"] == "mid"
        assert u_part.data["errors"][0]["raw"] == "&missing"

        u_node = _valid(call(undef, keyword="*NODE", match={"nid": 1}, fields=["x", "y"]))
        assert u_node.status == "failed" and u_node.error["kind"] == "undefined_parameter"
        assert u_node.data["errors"][0]["field"] == "x" and u_node.data["errors"][0]["raw"] == "&missing"

        c_part = _valid(call(cycle, keyword="*PART", match={"pid": 1}, fields=["mid"]))
        assert c_part.status == "failed" and c_part.error["kind"] == "cyclic_parameter"
        assert "Cyclic parameter reference" in c_part.error["message"]
        assert c_part.data["errors"][0]["field"] == "mid" and c_part.data["errors"][0]["raw"] == "&cyc_a"

        c_node = _valid(call(cycle, keyword="*NODE", match={"nid": 1}, fields=["x"]))
        assert c_node.status == "failed" and c_node.error["kind"] == "cyclic_parameter"
        assert "self_p -> self_p" in c_node.error["message"]
        assert c_node.data["errors"][0]["field"] == "x" and c_node.data["errors"][0]["raw"] == "&self_p"

    assert _hashes(src) == before
    assert not (workspace / "jobs").exists()


def test_argument_validation_schema_and_default_model_info_unchanged(tmp_path: Path) -> None:
    src = tmp_path / "input"
    src.mkdir()
    deck = src / "simple.k"
    deck.write_text("*KEYWORD\n*NODE\n       1             0.0             0.0             0.0\n*END\n", encoding="ascii")
    before = _hashes(src)
    service, compact, workspace = _make_service(tmp_path, src)

    described = compact.lspp_describe_operation("model_info")
    schema = described["input_schema"]
    assert schema["additionalProperties"] is False
    assert schema["required"] == ["model"]
    assert {"model", "keyword", "match", "fields"} <= set(schema["properties"])

    overview = _valid(service.model_info(str(deck)))
    assert overview.status == "succeeded" and overview.data["read_only"] is True
    assert "summary" in overview.data and "include_tree" in overview.data

    for bad_kwargs in (
        {"match": {"nid": 1}},
        {"fields": ["x"]},
        {"keyword": ""},
        {"keyword": "   "},
        {"keyword": "*NODE", "fields": []},
    ):
        failed = _valid(service.model_info(str(deck), **bad_kwargs))
        assert failed.status == "failed" and failed.error["message"]

    for bad_compact in (
        {"model": str(deck), "keyword": 123},
        {"model": str(deck), "keyword": "*NODE", "fields": "x"},
        {"model": str(deck), "invented": True},
    ):
        with pytest.raises(ValidationError):
            compact.lspp_run_operation("model_info", bad_compact, "direct")

    assert _hashes(src) == before
    assert not (workspace / "jobs").exists()


def test_sequential_redefinition_is_not_flagged_as_cycle(tmp_path: Path) -> None:
    src = tmp_path / "input"
    src.mkdir()
    deck = src / "redef.k"
    deck.write_text(
        "*KEYWORD\n"
        "*PARAMETER\n"
        "R a              1.0\n"
        "*PARAMETER_EXPRESSION\n"
        "R a        a+1\n"
        "*NODE\n"
        "       1              &a             0.0             0.0\n"
        "*END\n",
        encoding="ascii",
    )
    service, _, workspace = _make_service(tmp_path, src)
    res = _valid(service.model_info(str(deck), keyword="*NODE", match={"nid": 1}, fields=["x"]))
    assert res.status == "succeeded"
    field = res.data["results"][0]["fields"]["x"]
    assert field["raw"] == "&a" and field["value"] == pytest.approx(2.0)
    assert not (workspace / "jobs").exists()


def test_set_parameter_rejects_and_reverts_cyclic_edit(tmp_path: Path) -> None:
    deck_path = tmp_path / "main.k"
    deck_path.write_text(
        "*KEYWORD\n"
        "*PARAMETER\n"
        "R a              2.0\n"
        "*PARAMETER_EXPRESSION\n"
        "R b        a*2\n"
        "*END\n",
        encoding="ascii",
    )
    before = deck_path.read_bytes()
    deck = KeywordDeck.load(deck_path)
    original_text = deck.main.text()
    with pytest.raises(FieldError, match="Cyclic parameter reference"):
        deck.set_parameter("a", "&b")
    assert deck.main.text() == original_text
    assert deck_path.read_bytes() == before


def test_confinement_blocks_outside_and_network_includes_in_card_read_mode(tmp_path: Path) -> None:
    src, outside = tmp_path / "allowed", tmp_path / "outside"
    src.mkdir()
    outside.mkdir()
    (outside / "secret.k").write_text("*KEYWORD\n*PARAMETER\nR x 1.0\n*END\n", encoding="ascii")
    service, _, workspace = _make_service(tmp_path, src)

    for inc, expected in (("../outside/secret.k", "outside the allowed roots"), ("//probe-host/share/x.k", "Network path")):
        deck = src / "main.k"
        deck.write_text(
            f"*KEYWORD\n*INCLUDE\n{inc}\n*NODE\n       1             0.0             0.0             0.0\n*END\n",
            encoding="ascii",
        )
        res = _valid(service.model_info(str(deck), keyword="*NODE", match={"nid": 1}, fields=["x"]))
        assert res.status == "failed" and expected in res.error["message"]
    assert not (workspace / "jobs").exists()


# ---------------------------------------------------------------- PyDYNA card tests
def test_pydyna_cards_report_raw_and_resolved_values_with_includes_and_local_scope(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pytest.importorskip("ansys.dyna.core")
    _forbid_native(monkeypatch)
    src = tmp_path / "input"
    src.mkdir()
    main = _write_valid_deck(src)
    before = _hashes(src)
    service, compact, workspace = _make_service(tmp_path, src)

    for call in (
        lambda **kw: service.model_info(str(main), **kw),
        lambda **kw: compact.lspp_run_operation("model_info", {"model": str(main), **kw}, "direct"),
    ):
        sec1 = _valid(call(keyword="*SECTION_SHELL", match={"secid": 1}, fields=["nip", "t1", "t2", "t3", "t4"]))
        assert sec1.status == "succeeded" and sec1.data["count"] == 1 and sec1.data["read_only"] is True
        f1 = sec1.data["results"][0]["fields"]
        assert f1["nip"]["raw"] == "&nipp" and f1["nip"]["value"] == 3 and f1["nip"]["parameter"] == "nipp"
        assert f1["t1"]["raw"] == "&thick" and f1["t1"]["value"] == pytest.approx(2.0)
        assert f1["t2"]["raw"] == "&thick2" and f1["t2"]["value"] == pytest.approx(4.0)
        assert f1["t2"]["definition"]["raw"] == "thick*2" and f1["t2"]["definition"]["expression"] is True
        assert f1["t3"]["raw"] == "-&thick" and f1["t3"]["value"] == pytest.approx(-2.0)
        assert f1["t4"]["raw"] == "<&fa+0.5>" and f1["t4"]["value"] == pytest.approx(4.5)

        sec2 = _valid(call(keyword="*SECTION_SHELL", match={"secid": 2}, fields=["t1", "t2"]))
        assert sec2.status == "succeeded" and sec2.data["count"] == 1
        f2 = sec2.data["results"][0]["fields"]
        assert f2["t1"]["raw"] == "&thick" and f2["t1"]["value"] == pytest.approx(5.0)
        assert f2["t1"]["definition"]["local"] is True
        assert f2["t2"]["raw"] == "&loc_only" and f2["t2"]["value"] == pytest.approx(9.5)

        mat = _valid(call(keyword="*MAT_ELASTIC", match={"mid": 1}, fields=["ro", "e", "pr"]))
        assert mat.status == "succeeded" and mat.data["count"] == 1
        fm = mat.data["results"][0]["fields"]
        assert fm["ro"]["raw"] == "&rho" and fm["ro"]["value"] == pytest.approx(7.85e-9)
        assert fm["e"]["raw"] == "&ym" and fm["e"]["value"] == pytest.approx(210000.0)
        assert fm["pr"]["raw"] == "0.3" and fm["pr"]["value"] == pytest.approx(0.3)

        term = _valid(call(keyword="*CONTROL_TERMINATION", fields=["endtim"]))
        assert term.status == "succeeded" and term.data["count"] == 1
        ft = term.data["results"][0]["fields"]["endtim"]
        assert ft["raw"] == "<&tmax+1>" and ft["value"] == pytest.approx(1.004)

    assert _hashes(src) == before
    assert not (workspace / "jobs").exists()


def test_pydyna_undefined_parameter_fails_without_silent_empty_results(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pytest.importorskip("ansys.dyna.core")
    _forbid_native(monkeypatch)
    src = tmp_path / "input"
    src.mkdir()
    undef = _write_undefined_deck(src)
    before = _hashes(src)
    service, compact, workspace = _make_service(tmp_path, src)

    for call in (
        lambda **kw: service.model_info(str(undef), **kw),
        lambda **kw: compact.lspp_run_operation("model_info", {"model": str(undef), **kw}, "direct"),
    ):
        # Direct undefined on matched PyDYNA card must fail (never silently return count=0)
        sec1 = _valid(call(keyword="*SECTION_SHELL", match={"secid": 1}, fields=["t1", "t2"]))
        assert sec1.status == "failed" and sec1.data["read_only"] is True
        assert sec1.error["kind"] == "undefined_parameter"
        assert any(e["field"] == "t2" and e["raw"] == "&missing" for e in sec1.data["errors"])

        # Sibling healthy card secid=2 still succeeds when queried explicitly
        sec2 = _valid(call(keyword="*SECTION_SHELL", match={"secid": 2}, fields=["t1", "t2"]))
        assert sec2.status == "succeeded" and sec2.data["count"] == 1
        assert sec2.data["results"][0]["fields"]["t1"]["value"] == pytest.approx(2.0)

        # Parent referencing child *PARAMETER_LOCAL fails as undefined_parameter
        sec3 = _valid(call(keyword="*SECTION_SHELL", match={"secid": 3}, fields=["t1"]))
        assert sec3.status == "failed" and sec3.error["kind"] == "undefined_parameter"
        assert any(e["raw"] == "&child_p" for e in sec3.data["errors"])

        # Unfiltered *SECTION_SHELL also fails because broken cards exist
        all_sec = _valid(call(keyword="*SECTION_SHELL"))
        assert all_sec.status == "failed" and all_sec.error["kind"] == "undefined_parameter"

        # Indirect undefined via *PARAMETER_EXPRESSION on *MAT_ELASTIC
        mat = _valid(call(keyword="*MAT_ELASTIC", match={"mid": 1}, fields=["ro"]))
        assert mat.status == "failed" and mat.error["kind"] == "undefined_parameter"
        assert any(e["field"] == "ro" and e["raw"] == "&bad_a" for e in mat.data["errors"])

        # Inline expression with undefined parameter
        term = _valid(call(keyword="*CONTROL_TERMINATION", fields=["endtim"]))
        assert term.status == "failed" and term.error["kind"] == "undefined_parameter"
        assert any(e["raw"] == "<&missing+1>" for e in term.data["errors"])

    assert _hashes(src) == before
    assert not (workspace / "jobs").exists()


def test_pydyna_cyclic_parameter_fails_for_all_cycle_shapes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pytest.importorskip("ansys.dyna.core")
    _forbid_native(monkeypatch)
    src = tmp_path / "input"
    src.mkdir()
    cycle = _write_cyclic_deck(src)
    before = _hashes(src)
    service, compact, workspace = _make_service(tmp_path, src)

    for call in (
        lambda **kw: service.model_info(str(cycle), **kw),
        lambda **kw: compact.lspp_run_operation("model_info", {"model": str(cycle), **kw}, "direct"),
    ):
        # 2-cycle, indirect dependent on cycle, and self-cycle
        sec1 = _valid(call(keyword="*SECTION_SHELL", match={"secid": 1}))
        assert sec1.status == "failed" and sec1.error["kind"] == "cyclic_parameter"
        by_field = {e["field"]: e for e in sec1.data["errors"]}
        assert set(by_field) == {"t1", "t2", "t3", "t4"}
        assert all(e["kind"] == "cyclic_parameter" for e in by_field.values())
        assert "cyc_a -> cyc_b -> cyc_a" in by_field["t1"]["message"]
        assert "cyc_b -> cyc_a -> cyc_b" in by_field["t2"]["message"]
        assert "cyc_a -> cyc_b -> cyc_a" in by_field["t3"]["message"]
        assert "self_p -> self_p" in by_field["t4"]["message"]

        # 3-cycle, plain *PARAMETER cycle, and cross-include global cycle
        sec2 = _valid(call(keyword="*SECTION_SHELL", match={"secid": 2}))
        assert sec2.status == "failed" and sec2.error["kind"] == "cyclic_parameter"
        by_field2 = {e["field"]: e for e in sec2.data["errors"]}
        assert set(by_field2) == {"t1", "t2", "t3"}
        assert "c1 -> c2 -> c3 -> c1" in by_field2["t1"]["message"]
        assert "p1 -> p2 -> p1" in by_field2["t2"]["message"]
        assert "g1 -> g2 -> g1" in by_field2["t3"]["message"]

        # *PARAMETER_LOCAL cycle inside included file
        sec4 = _valid(call(keyword="*SECTION_SHELL", match={"secid": 4}))
        assert sec4.status == "failed" and sec4.error["kind"] == "cyclic_parameter"
        assert any("lp1 -> lp2 -> lp1" in e["message"] for e in sec4.data["errors"])

    assert _hashes(src) == before
    assert not (workspace / "jobs").exists()


@pytest.mark.parametrize("profile", ["full", "compact"])
def test_real_mcp_stdio_parameter_card_reads_and_failures(tmp_path: Path, profile: str) -> None:
    pytest.importorskip("ansys.dyna.core")
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    src = tmp_path / "input"
    src.mkdir()
    valid = _write_valid_deck(src)
    undef = _write_undefined_deck(src)
    cycle = _write_cyclic_deck(src)
    before = _hashes(src)

    launcher = tmp_path / "host_only_server.py"
    launcher.write_text(HOST_ONLY_SERVER, encoding="utf-8")
    native_attempt = tmp_path / "native-attempt.txt"
    workspace = tmp_path / "work"

    async def scenario() -> None:
        env = dict(
            os.environ,
            PYTHONPATH=os.pathsep.join((str(ROOT / "src"), str(ROOT))),
            PYTHONDONTWRITEBYTECODE="1",
            LSPP_WORKSPACE=str(workspace),
            LSPP_ALLOWED_ROOTS=str(src),
            LSPP_TOOL_PROFILE=profile,
            P02_5_NATIVE_ATTEMPT=str(native_attempt),
        )
        for key in ("LSPP_EXECUTABLE", "LSPP_EXECUTABLES", "LSPP_ENGINE_EXECUTABLE"):
            env.pop(key, None)
        config = StdioServerParameters(
            command=sys.executable, args=["-B", str(launcher)], env=env, cwd=str(tmp_path)
        )
        async with stdio_client(config) as (reader, writer):
            async with ClientSession(reader, writer) as session:
                await session.initialize()
                catalog = {tool.name: tool for tool in (await session.list_tools()).tools}
                if profile == "full":
                    schema = catalog["model_info"].inputSchema
                else:
                    assert set(catalog) == {
                        "lspp_find_operations",
                        "lspp_describe_operation",
                        "lspp_run_operation",
                    }
                    described = _decoded(
                        await session.call_tool("lspp_describe_operation", {"operation": "model_info"})
                    )
                    assert described["execution"] == described["route"] == "direct"
                    schema = described["input_schema"]
                assert schema["required"] == ["model"]
                assert {"keyword", "match", "fields"} <= set(schema["properties"])

                async def call_model_info(arguments: dict) -> dict:
                    if profile == "full":
                        return _decoded(await session.call_tool("model_info", arguments))
                    return _decoded(
                        await session.call_tool(
                            "lspp_run_operation",
                            {"operation": "model_info", "execution": "direct", "arguments": arguments},
                        )
                    )

                ok = await call_model_info(
                    {
                        "model": str(valid),
                        "keyword": "*SECTION_SHELL",
                        "match": {"secid": 1},
                        "fields": ["t1", "t2", "t3", "nip"],
                    }
                )
                assert ok["status"] == "succeeded" and ok["data"]["read_only"] is True
                fields = ok["data"]["results"][0]["fields"]
                assert fields["t1"]["raw"] == "&thick" and fields["t1"]["value"] == pytest.approx(2.0)
                assert fields["t2"]["raw"] == "&thick2" and fields["t2"]["value"] == pytest.approx(4.0)
                assert fields["t2"]["definition"]["raw"] == "thick*2"
                assert fields["t3"]["raw"] == "-&thick" and fields["t3"]["value"] == pytest.approx(-2.0)
                assert fields["nip"]["raw"] == "&nipp" and fields["nip"]["value"] == 3

                bad_undef = await call_model_info(
                    {"model": str(undef), "keyword": "*SECTION_SHELL", "match": {"secid": 1}}
                )
                assert bad_undef["status"] == "failed"
                assert bad_undef["error"]["kind"] == "undefined_parameter"
                assert any(e["raw"] == "&missing" for e in bad_undef["data"]["errors"])

                bad_cycle = await call_model_info(
                    {"model": str(cycle), "keyword": "*SECTION_SHELL", "match": {"secid": 1}}
                )
                assert bad_cycle["status"] == "failed"
                assert bad_cycle["error"]["kind"] == "cyclic_parameter"
                assert "Cyclic parameter reference" in bad_cycle["error"]["message"]

        assert _hashes(src) == before
        assert not native_attempt.exists()
        assert not workspace.exists()

    asyncio.run(asyncio.wait_for(scenario(), timeout=90))
