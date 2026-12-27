"""A brief read-sharing conflict on the published GUI receipt must never replay a command."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.engine import SessionEngine, SessionJob
from ls_prepost_mcp.engine import session as session_module


@pytest.fixture
def probe(tmp_path, monkeypatch):
    complete = tmp_path / "complete.json"
    clock = SimpleNamespace(now=0., delays=[])

    def sleep(interval):
        assert interval > 0
        clock.delays.append(interval)
        clock.now += interval

    monkeypatch.setattr(session_module, "time", SimpleNamespace(monotonic=lambda: clock.now, sleep=sleep))
    original = Path.read_text
    calls = []
    events = SimpleNamespace(clock=clock, calls=calls, reads=0)

    def run(*, busy=1, timeout=1., content=None, verify=None, submit_error=None, other_error=None):
        reply = {"job_id": tmp_path.name, "ok": True, "data": {"visibility": {"11": True, "22": False}}}

        def submit():
            calls.append("submit")
            if submit_error:
                raise submit_error
            complete.write_text(json.dumps(reply) if content is None else content, encoding="utf8")

        def read(path, *args, **kwargs):
            if path == complete:
                events.reads += 1
                if other_error:
                    raise other_error
                if events.reads <= busy:
                    raise PermissionError(13, "Permission denied", str(complete))
            return original(path, *args, **kwargs)

        monkeypatch.setattr(Path, "read_text", read)
        result = SessionEngine().run(SessionJob("gui_parts", tmp_path, timeout, submit, lambda: True, verify))
        assert calls.count("submit") == 1
        return result

    return run, events


def test_transient_published_receipt_conflict_rechecks_bytes_and_verifier_once(probe):
    run, events = probe

    def verify(reply):
        events.calls.append("verify")
        assert reply["data"]["visibility"] == {"11": True, "22": False}
        return JobResult(operation="gui_parts", job_id=reply["job_id"], status="succeeded")

    result = run(busy=2, verify=verify)
    assert result.status == "succeeded" and events.reads == 3
    assert events.calls == ["submit", "verify"] and events.clock.delays == [.05, .05]


def test_permanent_conflict_is_bounded_and_leaves_uncertainty(probe):
    run, events = probe
    result = run(busy=100)
    assert events.reads == 5 and events.clock.delays == [.05] * 4
    assert result.status == "unverified" and result.error["type"] == "PermissionError"
    assert result.data["submitted"] is True and result.data["replayed"] is False


def test_deadline_is_not_extended_to_get_a_successful_receipt(probe):
    run, events = probe
    result = run(timeout=.065, busy=2)
    assert result.status == "unverified" and result.error["type"] == "TimeoutError"
    assert events.clock.now == pytest.approx(.065) and events.reads == 2
    assert events.calls == ["submit"] and result.data["replayed"] is False


@pytest.mark.parametrize("issue,expected", [
    ("not-json", "JSONDecodeError"), ("wrong-id", "RuntimeError"),
    ("bad-flag", "ValueError"), ("native-error", "NativeFailure"),
])
def test_first_readable_reply_still_controls_the_outcome(probe, tmp_path, issue, expected):
    run, events = probe
    reply = dict(job_id=tmp_path.name, ok=True)
    if issue == "wrong-id":
        reply["job_id"] = "unrelated"
    elif issue == "bad-flag":
        reply["ok"] = 1
    elif issue == "native-error":
        reply.update(ok=False, error=dict(type="NativeFailure", message="rejected"))
    result = run(content="{" if issue == "not-json" else json.dumps(reply))
    assert events.reads == 2 and events.clock.delays == [.05]
    assert result.status == ("failed" if issue == "native-error" else "unverified")
    assert result.error["type"] == expected


@pytest.mark.parametrize("stage", ["submit", "read", "verify"])
def test_only_read_permission_failure_can_be_retried(probe, stage):
    run, events = probe

    def blocked(_):
        events.calls.append("verify")
        raise PermissionError("verifier failed")

    result = run(busy=0, submit_error=PermissionError("send failed") if stage == "submit" else None,
                 other_error=OSError("other read failure") if stage == "read" else None, verify=blocked)
    assert result.status == "unverified" and result.data["replayed"] is False
    assert result.error["type"] == ("OSError" if stage == "read" else "PermissionError")
    assert events.clock.delays == [] and events.reads == int(stage != "submit")
    assert events.calls.count("verify") == int(stage == "verify")
