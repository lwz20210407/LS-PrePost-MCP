"""Exact set order, independent native job identity and strict workflow checks."""
import asyncio
import hashlib
import json
from contextlib import asynccontextmanager
from pathlib import Path

import pytest

from examples.workflows import checked_set_export as flow
from ls_prepost_mcp import export_order as order


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def row(*ids):
    return ("".join(str(i).rjust(10) for i in ids) + "\n").encode("ascii")


PART = b"*SET_PART_LIST\n" + row(114)
ORIGINAL = PART + row(71, 21, 39, 95, 15, 85)
REORDERED = PART + row(15, 21, 39, 71, 85, 95, 0, 0)
NODE = b"*SET_NODE_LIST\n" + row(114) + row(901, 103)
SHELL = b"*SET_SHELL_LIST\n" + row(112) + row(147, 933, 623)
SOLID = b"*SET_SOLID\n" + row(113) + row(801, 303, 719)
TRI = b"*SET_SEGMENT\n" + row(115) + row(692, 198, 401, 401)
QUAD = row(45, 612, 62, 413)
SETS = ORIGINAL + NODE + SHELL + SOLID + TRI + QUAD


def deck(sets):
    return b"*KEYWORD\n" + sets + b"*END\n"


def check(tmp_path, before, after):
    a, b = tmp_path / "input.k", tmp_path / "model.k"
    a.write_bytes(deck(before))
    b.write_bytes(deck(after))
    result = order.compare(a, b, sha(deck(before)), sha(deck(after)))
    assert a.read_bytes() == deck(before) and b.read_bytes() == deck(after)
    assert json.loads(json.dumps(result)) == result
    return result


def test_literals_keep_card_order_and_member_order_separate(tmp_path):
    moved = NODE + SHELL + SOLID + ORIGINAL + TRI + QUAD
    same = check(tmp_path, SETS, moved)
    assert same["status"] == "unchanged" and same["card_order_changed"] and not order.warning(same)
    assert same["input_sets"] == same["output_sets"] == 5
    result = check(tmp_path, SETS, moved.replace(ORIGINAL, REORDERED))
    assert result["status"] == "changed" and result["difference_count"] == 1
    changed, = result["differences"]
    assert changed["kind"] == "part" and changed["sid"] == 114 and changed["reason"] == "reordered"
    assert (changed["index"], changed["before"], changed["after"]) == (1, 71, 15)
    assert "part SID 114 reordered" in order.warning(result)
    assert changed["before_sha256"] != changed["after_sha256"]
    assert check(tmp_path, b"", b"")["status"] == "absent"


@pytest.mark.parametrize(("before", "after", "reason"), [
    (NODE, NODE.replace(row(901, 103), row(103, 901)), "reordered"),
    (SHELL, SHELL.replace(row(147, 933, 623), row(623, 933, 147)), "reordered"),
    (SOLID, SOLID.replace(row(801, 303, 719), row(801, 719, 303)), "reordered"),
    (NODE, NODE.replace(row(901, 103), row(901)), "members_changed"),
    (TRI, TRI.replace(row(692, 198, 401, 401), row(692, 401, 198, 198)), "members_changed"),
    (TRI + QUAD, TRI + row(413, 45, 612, 62), "members_changed"),
    (TRI + QUAD, TRI.replace(row(692, 198, 401, 401), QUAD) + row(692, 198, 401, 401), "reordered"),
    (ORIGINAL, b"", "removed"),
    (b"", SHELL, "added"),
])
def test_order_or_shape_changes_are_visible(tmp_path, before, after, reason):
    receipt = check(tmp_path, before, after)
    assert receipt["status"] == "changed" and receipt["differences"][0]["reason"] == reason


@pytest.mark.parametrize("bad", [
    ORIGINAL + ORIGINAL, PART, PART + row(6, 6), PART + row(0, 1), PART + row(1, "", 2),
    PART + row(1, -2), PART + row(*range(1, 10)), PART + row("&x"), PART + b"1,2,3\n",
    b"*SET_NODE_ADD\n" + row(114) + row(1, 2), b"*SET_PART_LIST_TITLE\n\n" + row(111) + ORIGINAL,
    TRI + row(1, 1, 3, 4), TRI + row(692, 401, 198, 198), TRI + row(1, 2, 3, 0),
    b"*SET_NODE_LIST_GENERATE\n" + row(114) + row(1, 2), b"*INCLUDE\nfile.k\n", b"*UNKNOWN\n" + b" " * 4097 + b"\n",
    b"*END\n" + NODE, b"*SET_PART_LIST\n" + row(114, 3) + row(1),
])
def test_never_certify_unsupported_or_ambiguous_input(tmp_path, bad):
    for before, after in [(bad, SETS), (SETS, bad)]:
        result = check(tmp_path, before, after)
        assert result["status"] == "unverified" and order.warning(result)


def test_verified_default_headers_title_and_bounds(tmp_path, monkeypatch):
    observed = (b"*SET_NODE_LIST_TITLE\nNamed\n" + row(114, "0.0", "0.0", "0.0", "0.0", "MECH", 1)
                + row(901, 103, 0, 0))
    assert check(tmp_path, NODE, observed)["status"] == "unchanged"
    src = tmp_path / "input.k"
    assert order.compare(src, src, sha(deck(NODE)), "f" * 64)["status"] == "unverified"
    assert order.compare(src, src, None, None)["status"] == "unverified"
    assert order.compare(src, tmp_path / "missing", sha(deck(NODE)), "f" * 64)["status"] == "unverified"
    for attr in ["MAX_ROWS", "MAX_SETS", "LIMIT"]:
        with monkeypatch.context() as scoped:
            scoped.setattr(order, attr, 1)
            assert check(tmp_path, SETS, SETS)["status"] == "unverified"


def test_difference_summary_is_bounded(tmp_path):
    before = b"".join(b"*SET_NODE_LIST\n" + row(sid) + row(2, 1) for sid in range(1, 35))
    result = check(tmp_path, before, before.replace(row(2, 1), row(1, 2)))
    assert len(result["differences"]) == 20 and result["difference_count"] == 34


def synthetic(work, source, target_data, uid, exe, fault):
    folder = work / "jobs" / uid
    folder.mkdir(parents=True)
    (folder / "input_data").write_bytes(source.read_bytes())
    target = folder / "model.k"
    target.write_bytes(target_data)
    job = dict(job_id=uid, backend="lsprepost", job_directory=str(folder), status="succeeded", action="export_keyword",
               input=dict(path=str(source), sha256=sha(source.read_bytes())),
               process=dict(argv=[str(exe)], graphics=False, timed_out=False, returncode=0,
                            configuration=dict(source_modified=False)),
               artifacts=[dict(path=str(target), kind="keyword", sha256=sha(target_data), validated=True)])
    if fault == "staged":
        (folder / "input_data").write_bytes(b"corrupt")
    elif fault == "assessment":
        job["set_order"] = {"status": "unchanged"}
    (folder / "job.json").write_text(json.dumps(job))
    return job


@pytest.mark.parametrize("profile", ["full", "compact"])
@pytest.mark.parametrize("change_at", [1, 2, None])
def test_consume_only_consecutive_matching_exports(tmp_path, monkeypatch, profile, change_at):
    original, output, exe = tmp_path / "owned.k", tmp_path / "out", tmp_path / "fake"
    original.write_bytes(deck(SETS))
    exe.write_bytes(b"test")
    calls = []

    @asynccontextmanager
    async def connect(work, name, executable):
        assert name == profile and executable == exe
        yield work

    async def call(work, name, action, *, model):
        assert name == profile and action == "export_keyword"
        source = Path(model)
        assert source == (calls[-1] if calls else work / "source.k")
        cycle = len(calls) + 1
        payload = SETS.replace(ORIGINAL, REORDERED) if cycle == change_at else SETS
        job = synthetic(work, source, deck(payload), str(cycle) * 32, exe, None)
        calls.append(Path(job["artifacts"][0]["path"]))
        return job

    monkeypatch.setattr(flow, "connect", connect)
    monkeypatch.setattr(flow, "call", call)
    monkeypatch.setattr(flow, "require_capability", lambda *args: None)
    run = flow.run(model=original, output=output, executable=exe, profile=profile)
    if change_at:
        with pytest.raises(ValueError, match="part SID 114 reordered"):
            asyncio.run(run)
        assert len(calls) == change_at and not (output / "summary.json").exists()
        result = json.loads((output / "rejected.json").read_bytes())
        assert not result["accepted"] and "main" not in result
    else:
        result = asyncio.run(run)
        assert len(calls) == 2 and result["accepted"] and output / result["main"] == calls[-1]
    assert original.read_bytes() == deck(SETS)


@pytest.mark.parametrize("fault", ["staged", "assessment"])
def test_stale_job_or_incorrect_assessment_fails_closed(tmp_path, fault):
    source = tmp_path / "source.k"
    source.write_bytes(deck(ORIGINAL))
    exe = tmp_path / "fake"
    job = synthetic(tmp_path, source, deck(REORDERED), "e" * 32, exe, fault)
    with pytest.raises(ValueError, match="staged|assessment"):
        flow._validate(job, source, sha(deck(ORIGINAL)), tmp_path, exe)
