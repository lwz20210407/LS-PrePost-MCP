"""Opt-in, byte-preserving LONG=Y copy and the unchanged default native workflow."""
import asyncio
import json
from contextlib import asynccontextmanager
from pathlib import Path

import pytest

from examples.workflows import checked_set_export as flow
from tests.test_checked_set_export import sha, synthetic
from tests.test_long_set_selectors import HEADERS, expected

LONG, PARAMETER = map(expected, HEADERS)
PREFIX = b"$ *KEYWORD_LONG\n\r\n   $ ignored *KEYWORD_LONG   \r\n"
BEFORE = PREFIX + LONG.replace(b"*KEYWORD_LONG\n", b"*keyword_long  \r\n")
AFTER = PREFIX + PARAMETER.replace(b"*KEYWORD LONG=Y\n", b"*KEYWORD LONG=Y  \r\n")


@pytest.mark.parametrize("profile", ["full", "compact"])
@pytest.mark.parametrize("convert", [False, True])
def test_export_only_changes_the_selected_header_token(tmp_path, monkeypatch, profile, convert):
    model, out, exe = tmp_path / "owned.k", tmp_path / "trial", tmp_path / "fake"
    model.write_bytes(BEFORE)
    exe.write_bytes(b"binary")
    staged = AFTER if convert else BEFORE
    calls = []

    @asynccontextmanager
    async def connect(work, name, executable):
        assert name == profile and executable == exe and model.read_bytes() == BEFORE
        assert (work / "source.k").read_bytes() == staged
        yield work

    async def call(work, name, action, *, model):
        assert action == "export_keyword" and name == profile
        source = Path(model)
        assert source == (calls[-1] if calls else work / "source.k")
        assert source.read_bytes() == (PARAMETER if calls else staged)
        job = synthetic(work, source, PARAMETER, str(len(calls) + 1) * 32, exe, None)
        calls.append(Path(job["artifacts"][0]["path"]))
        return job

    monkeypatch.setattr(flow, "connect", connect)
    monkeypatch.setattr(flow, "call", call)
    monkeypatch.setattr(flow, "require_capability", lambda *args: None)
    args = {"normalize_long_header": True} if convert else {}
    receipt = asyncio.run(flow.run(model=model, output=out, executable=exe, profile=profile, **args))
    assert len(calls) == 2 and model.read_bytes() == BEFORE
    assert receipt["accepted"] and receipt == json.loads((out / "summary.json").read_bytes())
    assert receipt["observations"][0]["set_order"]["input_sha256"] == sha(staged)
    if convert:
        assert receipt["header"] == json.loads((out / "header.json").read_bytes()) == {
            "original": "*KEYWORD_LONG", "original_sha256": sha(BEFORE),
            "staged": "*KEYWORD LONG=Y", "staged_sha256": sha(AFTER),
        }
    else:
        assert "header" not in receipt and not (out / "header.json").exists()


@pytest.mark.parametrize("data, option", [
    (PARAMETER, True), (LONG, 1), (LONG, "false"), (LONG.replace(b"*END", b"*INCLUDE\nmore.k\n*END"), True)
])
def test_reject_unexpected_header_option_or_include_before_launch(tmp_path, data, option):
    model, out = tmp_path / "owned.k", tmp_path / "trial"
    model.write_bytes(data)
    with pytest.raises(ValueError):
        asyncio.run(flow.run(model=model, output=out, executable=tmp_path / "not-installed",
                             profile="compact", normalize_long_header=option))
    assert not out.exists() and model.read_bytes() == data


def test_validate_replacement_before_opening_any_session(tmp_path, monkeypatch):
    model, out = tmp_path / "owned.k", tmp_path / "trial"
    model.write_bytes(LONG)
    monkeypatch.setattr(flow, "require_capability", lambda *args: None)
    monkeypatch.setattr(flow, "_normalize_long_header", lambda _: PARAMETER.replace(b"3010", b"3018"))
    with pytest.raises(ValueError, match="Changed set members"):
        asyncio.run(flow.run(model=model, output=out, executable=model,
                             profile="compact", normalize_long_header=True))
    assert model.read_bytes() == LONG and not (out / "summary.json").exists()
    assert not (out / "header.json").exists() and not (out / "work/jobs").exists()


def test_staged_limit_is_checked_too(monkeypatch):
    monkeypatch.setattr(flow, "LIMIT", len(PARAMETER) - 1)
    with pytest.raises(ValueError, match="32 MiB"):
        flow._normalize_long_header(LONG)
