"""A07. Native recording byte boundaries in an owned session directory. No GUI launched."""

import hashlib
import json
import os
from pathlib import Path

import pytest

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.jobs import atomic_json
from ls_prepost_mcp.service import Service
from ls_prepost_mcp.sessions import process_identity

SID = "c" * 32
COMMANDS = (b"top\r\nshad\r\nmeasure axes set 0\r\nmeasure scalefactor 1\r\n"
            b"measure dist N11 N23\r\nmeasure dist N37 N11\r\n")


@pytest.fixture
def session(tmp_path):
    service = Service(Settings(tmp_path))
    manager = service._session_manager()
    directory = manager.directory(SID)
    directory.mkdir(parents=True)
    atomic_json(directory / "session.json", dict(process=process_identity(os.getpid()), state="ready",
                                                  model_kind="d3plot", staged_model=None))
    return service, directory / "lspost.cfile"


def verify_report(report, expected, scope, *issues):
    path = Path(report["raw_commands"])
    assert path.read_bytes() == expected and report["native_bytes"] == len(expected)
    assert report["status"] == ("needs_review" if issues else "succeeded")
    assert report["native_capture"] == scope
    assert report["native_sha256"] == hashlib.sha256(expected).hexdigest()
    assert json.loads((path.parent / "recording.json").read_bytes()) == report
    workflow = json.loads(Path(report["workflow"]).read_bytes())
    assert workflow.get("unrecognized_commands", []) == report["review_reasons"]
    assert [reason["native_issue"] for reason in report["review_reasons"]] == list(issues)


def test_log_opened_after_start_becomes_a_reviewable_recipe(session):
    service, native = session
    begin = service.start_session_recording(SID)
    assert not begin["native_available"] and begin["recording"]["native_offset"] is None
    raw = COMMANDS + b"genselect clear\r\n"
    native.write_bytes(raw)
    report = service.stop_session_recording(SID)
    verify_report(report, raw, "created")
    imported = service.record_to_recipe(report["raw_commands"])["data"]
    assert imported["removed_view_lines"] == [1, 2] and imported["unverified_lines"] == [7]
    assert imported["parameters"] == {"start_id": 11, "end_id": 23} and not imported["executed"]
    folder = Path(imported["recipe"]).parent
    assert json.loads((folder / "audit.json").read_bytes())["source_sha256"] == report["native_sha256"]
    assert (folder / "source.cfile").read_bytes() == raw
    assert (folder / "template.cfile").read_bytes().endswith(b"genselect clear\r\n")
    assert (folder / "test_recording_l2.py").is_file()


@pytest.mark.parametrize("prefix", [
    b"", b"\xef\xbb\xbf", b"$ start\r\n", b"$ prior\r", b"\xff\n", "$ 试验\n".encode(),
    pytest.param(b"$ padding " + (b"x" * 140000) + b"\r\n", id="multi-chunk"),
])
def test_append_starts_at_the_original_byte_boundary(session, prefix):
    service, native = session
    native.write_bytes(prefix)
    start = service.start_session_recording(SID)
    assert start["native_available"] and start["recording"]["native_offset"] == len(prefix)
    with native.open("ab") as stream:
        stream.write(COMMANDS)
    report = service.stop_session_recording(SID)
    verify_report(report, COMMANDS, "append")
    assert native.read_bytes() == prefix + COMMANDS


def test_absent_log_does_not_invent_native_commands(session):
    service, _ = session
    service.start_session_recording(SID)
    verify_report(service.stop_session_recording(SID), b"", "absent")


@pytest.mark.parametrize("action,issue", [
    ("truncate", "truncated"), ("rewrite", "prefix_changed"), ("rotate", "replaced"),
    ("same_bytes", "replaced"), ("missing", "missing"),
])
def test_old_offset_never_discards_bytes_from_an_unrelated_log(session, action, issue):
    service, native = session
    prefix = b"$ earlier GUI activity\r\n"
    native.write_bytes(prefix)
    service.start_session_recording(SID)
    raw = b""
    if action == "missing":
        native.rename(native.with_name("old.cfile"))
    elif action == "truncate":
        raw = b"top\r\n"
    elif action == "rewrite":
        raw = prefix.replace(b"earlier", b"another") + COMMANDS
    else:
        native.rename(native.with_name("old.cfile"))
        raw = prefix + COMMANDS if action == "same_bytes" else COMMANDS
    if raw:
        native.write_bytes(raw)
    report = service.stop_session_recording(SID)
    verify_report(report, raw, "current_file" if raw else "missing", issue)
    assert not service.jobs.root.exists()


@pytest.mark.parametrize("prefix,tail,issues", [
    (b"old\n", b"opaque \xff\n", ["invalid_utf8"]),
    (b"old\n", b"\xff\xfet\0o\0p\0", ["invalid_utf8"]),
    (b"old\n", b"top\0shad", ["control_character"]),
    (b"old\n", "top\u2028shad".encode(), ["control_character"]),
    (b"old\n", "measure 汉".encode()[:-1], ["invalid_utf8"]),
    (b"measure dist N", b"11 N23\n", ["split_command"]),
    (b"old \xe5", b"\x90\x8d\n", ["split_command", "invalid_utf8"]),
], ids=["invalid-byte", "utf16", "nul", "line-separator", "split-end", "initial-fragment", "split-start"])
def test_unusable_recording_preserves_the_exact_suffix(session, prefix, tail, issues):
    service, native = session
    native.write_bytes(prefix)
    service.start_session_recording(SID)
    with native.open("ab") as stream:
        stream.write(tail)
    report = service.stop_session_recording(SID)
    verify_report(report, tail, "append", *issues)
    with pytest.raises(ValueError, match="review|unrecognized|Unrecognized"):
        service.run_workflow(report["workflow"], session_id=SID)


def test_preexisting_session_without_prefix_identity_needs_review(session):
    service, native = session
    native.write_bytes(COMMANDS)
    manager = service._session_manager()
    meta = manager.read(SID)
    meta["recording"] = dict(id="a" * 32, initial_model=None, native_offset=4, journal_offset=0)
    manager.save(SID, meta)
    verify_report(service.stop_session_recording(SID), COMMANDS, "current_file", "legacy_offset")


def test_inactive_log_link_rejected_without_reading_or_changing_external_input(session, tmp_path):
    service, native = session
    source = tmp_path / "unrelated.cfile"
    source.write_bytes(COMMANDS)
    service.start_session_recording(SID)
    native.hardlink_to(source)
    with pytest.raises(ValueError, match="regular|linked"):
        service.stop_session_recording(SID)
    assert source.read_bytes() == COMMANDS
    assert service._session_manager().read(SID)["recording"]
    assert not list(native.parent.rglob("native.cfile"))


def test_appending_while_collecting_leaves_the_same_recording_available_for_retry(session, monkeypatch):
    from ls_prepost_mcp import workflows

    service, native = session
    prefix = b"ac\r\n"
    native.write_bytes(prefix)
    start = service.start_session_recording(SID)
    original = workflows._recording_prefix

    def during_read(stream, size):
        state = original(stream, size)
        with native.open("ab") as file:
            file.write(COMMANDS)
        return state

    with monkeypatch.context() as patch:
        patch.setattr(workflows, "_recording_prefix", during_read)
        with pytest.raises(ValueError, match="changed while reading"):
            service.stop_session_recording(SID)
    assert service._session_manager().read(SID)["recording"] == start["recording"]
    assert not (native.parent / "recordings").exists()
    verify_report(service.stop_session_recording(SID), COMMANDS, "append")


def test_another_start_while_waiting_for_the_lock_cannot_overwrite_the_active_capture(session, monkeypatch):
    service, _ = session
    manager = service._session_manager()
    monkeypatch.setattr(service, "_session_manager", lambda: manager)
    original = manager.read
    winner = {"id": "a" * 32, "native_offset": None, "journal_offset": 0}

    def another_start(sid):
        first = original(sid)
        manager.save(sid, dict(first, recording=winner))
        monkeypatch.setattr(manager, "read", original)
        return first

    monkeypatch.setattr(manager, "read", another_start)
    with pytest.raises(ValueError, match="already active"):
        service.start_session_recording(SID)
    assert manager.read(SID)["recording"] == winner


def test_invalid_byte_indices_include_the_original_bom(session):
    service, native = session
    service.start_session_recording(SID)
    raw = b"\xef\xbb\xbftop\r\n\xef\xbc"
    native.write_bytes(raw)
    report = service.stop_session_recording(SID)
    verify_report(report, raw, "created", "invalid_utf8")
    assert report["review_reasons"][0]["reason"].endswith("byte 8")
