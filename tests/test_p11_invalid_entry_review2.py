"""Independent offline invalid-input entry tests for P11 ``save_model`` (Review 2).

Every test in this module is strictly offline: any attempt to launch a native
LS-PrePost batch process, GUI session action, or subprocess immediately fails
with ``AssertionError``.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

import ls_prepost_mcp.model_save as model_save_module
import ls_prepost_mcp.runner as runner_module
import ls_prepost_mcp.service as service_module
from ls_prepost_mcp.compact_server import CompactTools
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.domain.model.deck import KeywordDeck
from ls_prepost_mcp.server import build_server
from ls_prepost_mcp.service import Service


def _make_sample_deck(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "nodes.k").write_bytes(
        b"*NODE\n1,0,0,0\n2,1,0,0\n3,1,1,0\n4,0,1,0\n"
    )
    main = root / "main.k"
    main.write_bytes(b"*KEYWORD\n*INCLUDE\nnodes.k\n*END\n")
    return main


def _forbid(label: str):
    def _fail(*args, **kwargs):
        raise AssertionError(f"Offline guard triggered: {label} must never be invoked")

    return _fail


@pytest.fixture
def strict_offline(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Build a Service + CompactTools pair that fails loudly on any real execution."""
    source_root = tmp_path / "source"
    work_root = tmp_path / "work"
    work_root.mkdir()
    main = _make_sample_deck(source_root)

    monkeypatch.setattr(service_module, "run_batch", _forbid("service.run_batch"))
    monkeypatch.setattr(runner_module, "run_batch", _forbid("runner.run_batch"))
    monkeypatch.setattr(subprocess, "run", _forbid("subprocess.run"))
    monkeypatch.setattr(subprocess, "Popen", _forbid("subprocess.Popen"))

    settings = Settings(work_root, allowed_roots=(source_root,))
    service = Service(settings)
    monkeypatch.setattr(service, "_native", _forbid("service._native"))
    monkeypatch.setattr(service, "gui_session_action", _forbid("service.gui_session_action"))

    session_reads: list[str] = []

    def _ready_session_manager():
        def _read(sid: str) -> dict:
            session_reads.append(sid)
            return {"process_alive": True, "state": "ready", "active_request": None}

        return SimpleNamespace(read=_read)

    monkeypatch.setattr(service, "_session_manager", _ready_session_manager)
    compact = CompactTools(service)
    return SimpleNamespace(
        service=service,
        compact=compact,
        main=main,
        source_root=source_root,
        work_root=work_root,
        tmp_path=tmp_path,
        session_reads=session_reads,
    )


def _block_model_save(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ensure ``model_save.save_model`` is never entered during pre-dispatch rejections."""
    monkeypatch.setattr(
        model_save_module,
        "save_model",
        _forbid("model_save.save_model"),
    )


def _validate_failed_job_result(raw: dict) -> JobResult:
    result = JobResult.model_validate_json(json.dumps(raw, allow_nan=False))
    assert result.operation == "save_model"
    assert result.status == "failed"
    assert not result.artifacts
    assert result.error and result.error.get("message")
    return result


# ---------------------------------------------------------------------------
# 1. Compact execution="gui" must explicitly refuse save_model before execution
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("operation", ["save_model", "model.save_model"])
@pytest.mark.parametrize("session_id", ["sess-ready", None, "", "   "])
def test_compact_save_model_gui_describe_rejected(
    strict_offline, monkeypatch: pytest.MonkeyPatch, operation: str, session_id: str | None
):
    _block_model_save(monkeypatch)
    with pytest.raises(ValueError):
        strict_offline.compact.lspp_describe_operation(
            operation, execution="gui", session_id=session_id
        )
    assert not strict_offline.session_reads
    assert not list(strict_offline.work_root.iterdir())


@pytest.mark.parametrize("operation", ["save_model", "model.save_model"])
@pytest.mark.parametrize("preview", [False, True])
def test_compact_save_model_gui_run_with_ready_session_rejected(
    strict_offline, monkeypatch: pytest.MonkeyPatch, operation: str, preview: bool
):
    _block_model_save(monkeypatch)
    with pytest.raises(ValueError):
        strict_offline.compact.lspp_run_operation(
            operation,
            {"model": str(strict_offline.main)},
            execution="gui",
            session_id="sess-ready",
            preview=preview,
        )
    assert not strict_offline.session_reads
    assert not list(strict_offline.work_root.iterdir())


@pytest.mark.parametrize("operation", ["save_model", "model.save_model"])
@pytest.mark.parametrize("session_id", [None, "", "   "])
@pytest.mark.parametrize("preview", [False, True])
def test_compact_save_model_gui_run_missing_or_blank_session_rejected(
    strict_offline,
    monkeypatch: pytest.MonkeyPatch,
    operation: str,
    session_id: str | None,
    preview: bool,
):
    _block_model_save(monkeypatch)
    with pytest.raises(ValueError):
        strict_offline.compact.lspp_run_operation(
            operation,
            {"model": str(strict_offline.main)},
            execution="gui",
            session_id=session_id,
            preview=preview,
        )
    assert not strict_offline.session_reads
    assert not list(strict_offline.work_root.iterdir())


@pytest.mark.parametrize("operation", ["save_model", "model.save_model"])
@pytest.mark.parametrize("session_id", ["sess-ready", ""])
@pytest.mark.parametrize("preview", [False, True])
def test_compact_save_model_direct_with_session_id_rejected(
    strict_offline,
    monkeypatch: pytest.MonkeyPatch,
    operation: str,
    session_id: str,
    preview: bool,
):
    _block_model_save(monkeypatch)
    with pytest.raises(ValueError, match="session_id"):
        strict_offline.compact.lspp_describe_operation(
            operation, execution="direct", session_id=session_id
        )
    with pytest.raises(ValueError, match="session_id"):
        strict_offline.compact.lspp_run_operation(
            operation,
            {"model": str(strict_offline.main)},
            execution="direct",
            session_id=session_id,
            preview=preview,
        )
    assert not list(strict_offline.work_root.iterdir())


@pytest.mark.parametrize("operation", ["save_model", "model.save_model"])
def test_compact_save_model_direct_preview_has_no_side_effects(
    strict_offline, monkeypatch: pytest.MonkeyPatch, operation: str
):
    _block_model_save(monkeypatch)
    planned = strict_offline.compact.lspp_run_operation(
        operation,
        {"model": str(strict_offline.main)},
        execution="direct",
        preview=True,
    )
    assert planned["status"] == "planned"
    assert planned["executed"] is False
    assert planned["execution"] == "direct"
    assert planned["route"] == "direct"
    assert planned["arguments_valid"] is True
    assert not list(strict_offline.work_root.iterdir())


def test_compact_p11_legacy_alias_routing_boundaries(
    strict_offline, monkeypatch: pytest.MonkeyPatch
):
    _block_model_save(monkeypatch)
    # export_keyword in gui mode requires session_id and forbids implicit 'model'
    with pytest.raises(ValueError, match="session_id"):
        strict_offline.compact.lspp_run_operation(
            "export_keyword", {}, execution="gui", session_id=None, preview=True
        )
    with pytest.raises(ValidationError):
        strict_offline.compact.lspp_run_operation(
            "export_keyword",
            {"model": str(strict_offline.main)},
            execution="gui",
            session_id="sess-ready",
            preview=True,
        )
    # checkpoint_gui_session is a lifecycle op, not a GUI-context workflow route
    for op in ("checkpoint_gui_session", "runtime.checkpoint_gui_session"):
        with pytest.raises(ValueError):
            strict_offline.compact.lspp_describe_operation(
                op, execution="gui", session_id="sess-ready"
            )
        with pytest.raises(ValueError):
            strict_offline.compact.lspp_run_operation(
                op, {}, execution="gui", session_id="sess-ready", preview=True
            )
    # workflow-only alias 'checkpoint' is not a registered compact operation
    with pytest.raises(ValueError, match="Unknown registered operation"):
        strict_offline.compact.lspp_describe_operation("checkpoint", execution="direct")


# ---------------------------------------------------------------------------
# 2. Compact invalid execution, non-bool preview, and malformed arguments
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "bad_execution",
    ["batch", "session", "native", "DIRECT", "GUI", "", " ", None, 0, True],
)
def test_compact_save_model_invalid_execution_rejected(
    strict_offline, monkeypatch: pytest.MonkeyPatch, bad_execution
):
    _block_model_save(monkeypatch)
    with pytest.raises(ValueError, match="execution must be direct or gui"):
        strict_offline.compact.lspp_describe_operation("save_model", execution=bad_execution)
    for preview in (False, True):
        with pytest.raises(ValueError, match="execution must be direct or gui"):
            strict_offline.compact.lspp_run_operation(
                "save_model",
                {"model": str(strict_offline.main)},
                execution=bad_execution,
                preview=preview,
            )
    assert not list(strict_offline.work_root.iterdir())


@pytest.mark.parametrize("bad_preview", [1, 0, "true", "false", "", None, [], {}])
def test_compact_save_model_non_bool_preview_rejected(
    strict_offline, monkeypatch: pytest.MonkeyPatch, bad_preview
):
    _block_model_save(monkeypatch)
    with pytest.raises(ValueError, match="preview must be boolean"):
        strict_offline.compact.lspp_run_operation(
            "save_model",
            {"model": str(strict_offline.main)},
            execution="direct",
            preview=bad_preview,
        )
    assert not list(strict_offline.work_root.iterdir())


@pytest.mark.parametrize("preview", [False, True])
@pytest.mark.parametrize(
    "bad_arguments",
    [
        # Missing required 'model'
        {},
        # Wrong parameter names / unknown extra fields (model_path, output_path, etc.)
        {"model_path": "main.k"},
        {"model_path": ""},
        {"model_path": 123},
        {"model": "main.k", "output_path": "out.k"},
        {"model": "main.k", "output_path": ""},
        {"model": "main.k", "output_dir": "out"},
        {"model": "main.k", "session_id": "sess-ready"},
        {"model": "main.k", "unknown_flag": True},
        # Wrong types for 'model'
        {"model": None},
        {"model": 123},
        {"model": True},
        {"model": ["main.k"]},
        {"model": {"path": "main.k"}},
        # Non-strict / wrong types for expected_counts
        {"model": "main.k", "expected_counts": {"nodes": True}},
        {"model": "main.k", "expected_counts": {"nodes": "4"}},
        {"model": "main.k", "expected_counts": {"nodes": 4.0}},
        {"model": "main.k", "expected_counts": [4, 1]},
        {"model": "main.k", "expected_counts": "nodes=4"},
        # Non-strict / wrong types for expected_part_ids
        {"model": "main.k", "expected_part_ids": [True]},
        {"model": "main.k", "expected_part_ids": ["1"]},
        {"model": "main.k", "expected_part_ids": [1.0]},
        {"model": "main.k", "expected_part_ids": 1},
        {"model": "main.k", "expected_part_ids": "1"},
    ],
)
def test_compact_save_model_invalid_arguments_rejected(
    strict_offline, monkeypatch: pytest.MonkeyPatch, preview: bool, bad_arguments: dict
):
    _block_model_save(monkeypatch)
    with pytest.raises(ValidationError):
        strict_offline.compact.lspp_run_operation(
            "save_model", bad_arguments, execution="direct", preview=preview
        )
    assert not list(strict_offline.work_root.iterdir())


@pytest.mark.parametrize("bad_arguments", [None, "main.k", ["main.k"], 123])
def test_compact_save_model_non_mapping_arguments_rejected(
    strict_offline, monkeypatch: pytest.MonkeyPatch, bad_arguments
):
    _block_model_save(monkeypatch)
    with pytest.raises(ValidationError):
        strict_offline.compact.lspp_run_operation(
            "save_model", bad_arguments, execution="direct", preview=False
        )
    assert not list(strict_offline.work_root.iterdir())


def test_full_server_save_model_schema_rejects_bad_types(tmp_path: Path):
    arg_model = (
        build_server(Settings(tmp_path), "full")
        ._tool_manager.get_tool("save_model")
        .fn_metadata.arg_model
    )
    for bad in (
        {},
        {"model": None},
        {"model": 123},
        {"model": "main.k", "expected_counts": {"nodes": True}},
        {"model": "main.k", "expected_counts": {"nodes": "4"}},
        {"model": "main.k", "expected_part_ids": [False]},
        {"model": "main.k", "expected_part_ids": [1.0]},
    ):
        with pytest.raises(ValidationError):
            arg_model.model_validate(bad)


def test_model_target_tools_save_model_rejects_unknown_kwargs(
    strict_offline, monkeypatch: pytest.MonkeyPatch
):
    _block_model_save(monkeypatch)
    with pytest.raises(TypeError):
        strict_offline.service.save_model(
            model=str(strict_offline.main), output_path=str(strict_offline.tmp_path / "out.k")
        )
    with pytest.raises(TypeError):
        strict_offline.service.save_model(model_path=str(strict_offline.main))


# ---------------------------------------------------------------------------
# 3. Offline expectation & direct parameter validation in model_save.py
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "kwargs",
    [
        {"expected_counts": {}},
        {"expected_counts": {"nodes": -1}},
        {"expected_counts": {"elements": -2}},
        {"expected_counts": {"nodes": 4, "parts": 1}},
        {"expected_counts": {"nodes": True}},
        {"expected_counts": {"nodes": 4.0}},
        {"expected_counts": {"nodes": "4"}},
        {"expected_counts": [4, 1]},
        {"expected_part_ids": [0]},
        {"expected_part_ids": [-1]},
        {"expected_part_ids": [1, 1]},
        {"expected_part_ids": [True]},
        {"expected_part_ids": ["1"]},
        {"expected_part_ids": [1.0]},
        {"expected_part_ids": (1,)},
    ],
)
def test_save_model_invalid_expectations_fail_before_input_or_native(
    strict_offline, kwargs: dict
):
    raw = strict_offline.service.save_model(str(strict_offline.main), **kwargs)
    result = _validate_failed_job_result(raw)
    assert result.job_id is None
    assert not list(strict_offline.work_root.iterdir())


@pytest.mark.parametrize("bad_model", ["", "   ", None, 123])
def test_save_model_empty_or_non_string_model_fails_before_native(
    strict_offline, bad_model
):
    raw = strict_offline.service.save_model(bad_model)
    result = _validate_failed_job_result(raw)
    assert result.job_id is None
    assert not list(strict_offline.work_root.iterdir())


@pytest.mark.parametrize("bad_model", ["", "   "])
def test_compact_save_model_empty_or_whitespace_model_fails_before_native(
    strict_offline, bad_model: str
):
    raw = strict_offline.compact.lspp_run_operation(
        "save_model", {"model": bad_model}, execution="direct", preview=False
    )
    result = _validate_failed_job_result(raw)
    assert result.job_id is None
    assert not list(strict_offline.work_root.iterdir())


# ---------------------------------------------------------------------------
# 4. Offline path, confinement, layout, and lspost.db prechecks
# ---------------------------------------------------------------------------


def test_save_model_offline_path_errors_fail_before_native(strict_offline):
    outside_dir = strict_offline.tmp_path / "outside"
    outside_dir.mkdir()
    outside_file = outside_dir / "secret.k"
    outside_file.write_bytes(b"*KEYWORD\n*END\n")

    cases = [
        (str(strict_offline.source_root / "missing.k"), ""),
        (str(strict_offline.source_root), "regular file"),
        (str(outside_file), "outside"),
        (str(strict_offline.source_root / ".." / "outside" / "secret.k"), "outside"),
        (r"\\server\share\main.k", "network"),
        ("//server/share/main.k", "network"),
        ("CON", "network and device"),
        ("NUL", "network and device"),
        ("main\x00.k", ""),
    ]
    for model_arg, expected_fragment in cases:
        raw = strict_offline.service.save_model(model_arg)
        result = _validate_failed_job_result(raw)
        assert result.job_id is None, f"Job should not be created for {model_arg!r}"
        if expected_fragment:
            assert expected_fragment in result.error["message"].lower(), (
                f"Expected {expected_fragment!r} in {result.error['message']!r}"
            )
    assert not list(strict_offline.work_root.iterdir())


def test_save_model_offline_include_layout_errors_fail_before_native(strict_offline):
    src = strict_offline.source_root
    outside = strict_offline.tmp_path / "outside"
    outside.mkdir()
    (outside / "part.k").write_bytes(b"*NODE\n1,0,0,0\n")

    # 1. Include escaping allowed roots
    escape_main = src / "escape.k"
    escape_main.write_text("*KEYWORD\n*INCLUDE\n../outside/part.k\n*END\n", encoding="utf-8")

    # 2. Cyclic include
    cyc_a = src / "cyc_a.k"
    cyc_b = src / "cyc_b.k"
    cyc_a.write_text("*KEYWORD\n*INCLUDE\ncyc_b.k\n*END\n", encoding="utf-8")
    cyc_b.write_text("*INCLUDE\ncyc_a.k\n", encoding="utf-8")

    # 3. Missing included file
    missing_inc = src / "missing_inc.k"
    missing_inc.write_text("*KEYWORD\n*INCLUDE\nno_such_child.k\n*END\n", encoding="utf-8")

    # 4. Unsupported INCLUDE variant
    (src / "opaque.bin").write_bytes(b"binary")
    variant_main = src / "variant.k"
    variant_main.write_text("*KEYWORD\n*INCLUDE_BINARY\nopaque.bin\n*END\n", encoding="utf-8")

    # 5. Parameterized include filename
    param_main = src / "param.k"
    param_main.write_text("*KEYWORD\n*INCLUDE\n&meshfile\n*END\n", encoding="utf-8")

    # 6. Misaligned *INCLUDE (not column 1)
    indented_main = src / "indented.k"
    indented_main.write_text("*KEYWORD\n *INCLUDE\nnodes.k\n*END\n", encoding="utf-8")

    # 7. *INCLUDE after *END
    after_end_main = src / "after_end.k"
    after_end_main.write_text(
        "*KEYWORD\n*NODE\n1,0,0,0\n*END\n*INCLUDE\nnodes.k\n", encoding="utf-8"
    )

    # 8. Nested *INCLUDE_PATH_RELATIVE inside subdirectory
    sub = src / "sub"
    sub.mkdir()
    (sub / "child.k").write_text("*INCLUDE_PATH_RELATIVE\n.\n*NODE\n1,0,0,0\n", encoding="utf-8")
    nested_rel = src / "nested_rel.k"
    nested_rel.write_text("*KEYWORD\n*INCLUDE\nsub/child.k\n*END\n", encoding="utf-8")

    # 9. Ambiguous *INCLUDE across two search directories
    (src / "dir_a").mkdir()
    (src / "dir_b").mkdir()
    (src / "dir_a" / "dup.k").write_text("*NODE\n1,0,0,0\n", encoding="utf-8")
    (src / "dir_b" / "dup.k").write_text("*NODE\n1,0,0,0\n", encoding="utf-8")
    ambiguous = src / "ambiguous.k"
    ambiguous.write_text(
        "*KEYWORD\n*INCLUDE_PATH\ndir_a\ndir_b\n*INCLUDE\ndup.k\n*END\n",
        encoding="utf-8",
    )

    layout_cases = [
        (escape_main, "outside"),
        (cyc_a, "cyclic"),
        (missing_inc, "preflight"),
        (variant_main, "only plain"),
        (param_main, "parameterized"),
        (indented_main, "first column"),
        (after_end_main, "after *end"),
        (nested_rel, "nested include_path_relative"),
        (ambiguous, "ambiguous"),
    ]
    for path, expected_fragment in layout_cases:
        raw = strict_offline.service.save_model(str(path))
        result = _validate_failed_job_result(raw)
        assert result.job_id is None, f"Job should not be created for layout error {path.name}"
        assert expected_fragment in result.error["message"].lower(), (
            f"Expected {expected_fragment!r} in {result.error['message']!r}"
        )
    assert not list(strict_offline.work_root.iterdir())


def test_save_model_refuses_active_native_session_context_without_dispatch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    source_root = tmp_path / "source"
    work_root = tmp_path / "work"
    work_root.mkdir()
    main = _make_sample_deck(source_root)
    monkeypatch.setattr(service_module, "run_batch", _forbid("service.run_batch"))
    monkeypatch.setattr(runner_module, "run_batch", _forbid("runner.run_batch"))
    monkeypatch.setattr(subprocess, "run", _forbid("subprocess.run"))
    monkeypatch.setattr(subprocess, "Popen", _forbid("subprocess.Popen"))

    service = Service(Settings(work_root, allowed_roots=(source_root,)))
    with service._native_context.using(_forbid("native_context.executor")):
        raw = service.save_model(str(main))
    result = _validate_failed_job_result(raw)
    assert "session operations cannot load a batch input" in result.error["message"].lower()


@pytest.mark.parametrize("db_kind", ["file", "directory"])
def test_raw_reopen_root_with_existing_lspost_db_refused_before_launch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, db_kind: str
):
    monkeypatch.setattr(service_module, "run_batch", _forbid("service.run_batch"))
    monkeypatch.setattr(runner_module, "run_batch", _forbid("runner.run_batch"))
    monkeypatch.setattr(subprocess, "run", _forbid("subprocess.run"))
    monkeypatch.setattr(subprocess, "Popen", _forbid("subprocess.Popen"))

    exe = tmp_path / "lsprepost4.13.exe"
    exe.touch()
    service = Service(Settings(tmp_path / "work", exe))
    job_dir, _ = service.jobs.create("save_model", {})
    saved_root = job_dir / "deck"
    main = _make_sample_deck(saved_root)

    existing_db = saved_root / "lspost.db"
    if db_kind == "file":
        existing_db.write_bytes(b"existing-user-database")
    else:
        existing_db.mkdir()
        (existing_db / "marker.txt").write_bytes(b"keep")

    with pytest.raises(ValueError, match="reserves lspost.db"):
        service._native("inspect_model", {}, model=str(main), raw_keyword_tree=True)

    if db_kind == "file":
        assert existing_db.read_bytes() == b"existing-user-database"
    else:
        assert (existing_db / "marker.txt").read_bytes() == b"keep"


def test_raw_reopen_guard_rejects_unowned_or_non_bool_flag_before_launch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(service_module, "run_batch", _forbid("service.run_batch"))
    monkeypatch.setattr(runner_module, "run_batch", _forbid("runner.run_batch"))
    monkeypatch.setattr(subprocess, "run", _forbid("subprocess.run"))
    monkeypatch.setattr(subprocess, "Popen", _forbid("subprocess.Popen"))

    exe = tmp_path / "lsprepost4.13.exe"
    exe.touch()
    source_root = tmp_path / "unowned"
    main = _make_sample_deck(source_root)
    service = Service(Settings(tmp_path / "work", exe, allowed_roots=(source_root,)))

    with pytest.raises(ValueError, match="boolean"):
        service._native("inspect_model", {}, model=str(main), raw_keyword_tree=1)
    with pytest.raises(ValueError, match="owned"):
        service._native("inspect_model", {}, model=str(main), raw_keyword_tree=True)


def test_keyword_deck_save_as_rejects_invalid_output_paths_offline(tmp_path: Path):
    source_root = tmp_path / "source"
    main = _make_sample_deck(source_root)
    before = {p.name: p.read_bytes() for p in source_root.iterdir()}
    deck = KeywordDeck.load(main)

    # Output directory equal to input directory would overwrite input files
    with pytest.raises(ValueError, match="overwrite the input files"):
        deck.save_as(source_root)

    # Pre-existing target file with overwrite=False must fail without modifying it
    existing_out = tmp_path / "existing_out"
    existing_out.mkdir()
    sentinel = existing_out / "main.k"
    sentinel.write_bytes(b"do-not-overwrite")
    with pytest.raises(FileExistsError):
        deck.save_as(existing_out, overwrite=False)
    assert sentinel.read_bytes() == b"do-not-overwrite"

    # Regular file given as output directory must fail cleanly
    file_target = tmp_path / "not_a_dir"
    file_target.write_bytes(b"occupied")
    with pytest.raises(OSError):
        deck.save_as(file_target)
    assert file_target.read_bytes() == b"occupied"

    assert {p.name: p.read_bytes() for p in source_root.iterdir()} == before
