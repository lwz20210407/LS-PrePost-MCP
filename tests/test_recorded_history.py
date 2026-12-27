"""A07 host tests use hand-made commands and two local sections. No native execution."""

import asyncio
import csv
import hashlib
import json

import pytest

from examples.workflows import recorded_history as history
from examples.workflows.force_history import digest


def fixture():
    """A two-section test table, independent of vendor results."""
    header = [
        " Synthetic two-section component check",
        "                    ls-dyna",
        "",
        "{BEGIN LEGEND}",
        " Entity #        Title",
        "        1     First",
        "        2     Second",
        "{END LEGEND}",
        "",
        "",
        "",
        " line#1  section#     time        x-force     y-force     z-force    magnitude",
        " line#2  resultant  moments       x-moment    y-moment    z-moment   magnitude",
        " line#3  centroids                x           y           z            area  ",
    ]
    for step in range(5):
        for sid, sgn in ((1, 1), (2, -1)):
            factor = step * sgn
            vals = (factor * 3, factor * 4, factor * 12, step * 13)
            header.extend(
                [
                    f"{sid:12d}{step / 4:15.5E}   " + "".join(f"{value:12.4E}" for value in vals),
                    " " * 30 + f"{0.0:12.4E}" * 4,
                    " " * 30 + f"{0.0:12.4E}" * 3 + f"{1.0:12.4E}",
                ]
            )
        header.append("")
    return ("\n".join(header) + "\n").encode("ascii")


def recording():
    return (
        b'\xef\xbb\xbf$ hand made\r\nac\r\nopenc d3plot "old/d3plot"\n'
        b'Message 1 \t\r\nascii secforc open "old/secforc" 0\r\n'
        b'ascii secforc plot 2 Sec-1\nxyplot 1 savefile ms_csv "old/out.csv" 1 all\r\n'
        b"\tunknown &item   \r\nexit\nunrecognized"
    )


def test_exactly_preserve_unverified_and_never_splice_text_or_paths():
    raw = recording()
    parsed, retained = history.parse(raw)
    assert retained == raw.replace(b"\nac\r\n", b"\n")
    assert parsed["unverified"] == [4, 8, 10]
    assert [r["line"] for r in parsed["lines"]] == list(range(1, 11))
    assert parsed["defaults"] == dict(section_id=1, component_code=2)
    params, axis, cmd = history.project(parsed["defaults"], 2, "x")
    assert params == dict(section_id=2, component_code=1) and axis == "x_force"
    assert cmd.splitlines() == [
        b"new",
        b'ascii secforc open "input_data" 0',
        b"ascii secforc plot 1 Sec-2",
        b'xyplot 1 savefile xypair "curve.xy" 1 all',
        b"exit",
    ]


@pytest.mark.parametrize(
    "replacement",
    [
        b"ascii secforc plot 1 Sec-1; exit",
        b"ascii secforc plot 3 Sec-1\nascii secforc plot 1 Sec-2",
        b"ascii rcforc plot 1 Ma-2",
        b"ascii secforc plot 1 Sec-2\nxyplot 1 delete",
        b"ascii secforc plot 4 Sec-1",
        b"ascii secforc plot 2 Sec-2000000001",
        b"exit\nascii secforc plot 2 Sec-1",
    ],
)
def test_ambiguous_or_unavailable_history_cannot_be_projected(replacement):
    raw = recording().replace(b"ascii secforc plot 2 Sec-1", replacement)
    parsed, retained = history.parse(raw)
    assert parsed["defaults"] is None and replacement in retained


@pytest.mark.parametrize(
    "uid,axis", [(0, "x"), (True, "z"), (1, "x\nquit"), (2_000_000_001, "y"), (3, "value")]
)
def test_reject_invalid_parameters(uid, axis):
    with pytest.raises(ValueError):
        history.project({}, uid, axis)


@pytest.fixture
def files(tmp_path, monkeypatch):
    source = tmp_path / "input"
    source.mkdir()
    monkeypatch.setenv("LSPP_ALLOWED_ROOTS", str(source))
    cfile = source / "old.cfile"
    cfile.write_bytes(recording())
    sec = source / "secforc"
    sec.write_bytes(fixture())
    return cfile, sec


def test_changed_review_rejected_before_connection(files, tmp_path, monkeypatch):
    def fail(*args):
        pytest.fail("Unreviewed projection reached the MCP server")

    monkeypatch.setattr(history, "connect", fail)
    with pytest.raises(ValueError, match="Review"):
        asyncio.run(
            history.run(*files, tmp_path / "denied", reviewed="0" * 64, executable=tmp_path / "unused")
        )
    h = digest(tmp_path / "denied/review.json")
    with pytest.raises(ValueError, match="Review"):
        asyncio.run(
            history.run(
                *files, tmp_path / "wrong-id", section_id=2, reviewed=h, executable=tmp_path / "unused"
            )
        )
    files[0].write_bytes(recording() + b"\nopaque")
    with pytest.raises(ValueError, match="Review"):
        asyncio.run(history.run(*files, tmp_path / "unknown", reviewed=h, executable=tmp_path / "unused"))
    with pytest.raises(ValueError, match="written section"):
        asyncio.run(history.run(*files, tmp_path / "missing", section_id=9))


def test_host_preview_preserves_unknown_data_and_yields_runnable_l2(files, tmp_path):
    target = tmp_path / "preview"
    before = [digest(p) for p in files]
    result = asyncio.run(history.run(*files, target, section_id=2, axis="x"))
    assert result["unverified"] == [4, 8, 10] and result["native"] is None
    assert result["review_sha256"] == digest(target / "review.json")
    assert result["csv_sha256"] == digest(target / "history.csv")
    with (target / "history.csv").open(newline="") as f:
        rows = list(csv.DictReader(f))
    assert [(float(x["time"]), int(x["entity_id"]), float(x["x_force"])) for x in rows] == [
        (i / 4, 2, -3 * i) for i in range(5)
    ]
    record = json.loads((target / "review.json").read_bytes())
    assert record["signed_value_at_peak"] == -12 and record["frame_reference"] is None
    assert (target / "source.txt").read_bytes() == recording()
    assert [digest(p) for p in files] == before
    assert digest(target / "work/secforc") == before[1]
    assert not list((target / "work").rglob("*.cfile"))
    body = (target / "test_recorded_section.py").read_text(encoding="utf8")
    compile(body, "generated", "exec")
    assert result["review_sha256"] in body and "A07_REVIEW_SHA256" in body
    assert "old/d3plot" not in body and "unknown" not in body and "A07_EXECUTABLE" in body
    with pytest.raises(FileExistsError):
        asyncio.run(history.run(*files, target))


def derive_fixture(raw):
    """Double the known 250-step public source for ID testing. Only section 2 has reversed vector signs."""
    assert (
        hashlib.sha256(raw).hexdigest() == "34b04d5632b7fa898e095fca61d72387853fb604aae075fbd04f9fd99278606c"
    )
    lines = raw.splitlines(keepends=True)
    assert len(lines) == 13 + 4 * 250
    legend = b"        2     Derived_Reversed_Component".ljust(83) + b"\n"
    out = lines[:6] + [legend] + lines[6:13]
    for i in range(13, len(lines), 4):
        body, moment, center, gap = lines[i : i + 4]
        assert body[:12] == b"           1" and len(body) == 79 and gap == b"\n"
        flipped = b"".join(f"{-float(body[c : c + 12]):12.4E}".encode("ascii") for c in (30, 42, 54))
        point = b"           2" + body[12:30] + flipped + body[66:]
        out.extend((body, moment, center, point, moment, center, gap))
    return b"".join(out)


def test_missing_and_outside_sources_are_not_opened(files, tmp_path):
    with pytest.raises(PermissionError, match="outside"):
        asyncio.run(history.run(files[0], tmp_path / "private/secforc", tmp_path / "denied"))
    assert not (tmp_path / "denied").exists()
    with pytest.raises(ValueError, match="both"):
        asyncio.run(history.run(*files, tmp_path / "no-review", executable=tmp_path / "dummy.exe"))


def test_native_receipt_checks_exact_command_bytes(tmp_path):
    identifier = "1" * 32
    folder = tmp_path / "jobs" / identifier
    folder.mkdir(parents=True)
    exe = tmp_path / "dummy.exe"
    params = dict(database="secforc", component=2, entity_id=1, units="as_stored", side=None)
    proc = dict(
        returncode=0,
        graphics=False,
        timed_out=False,
        launch_mode="c",
        argv=[str(exe), "c=" + str(folder / "commands.cfile"), "-nographics"],
    )
    _, _, cmd = history.project(dict(section_id=1, component_code=2), None, None)
    (folder / "commands.cfile").write_bytes(cmd.replace(b"Sec-1", b"Sec-2"))
    (folder / "curve.csv").write_bytes(b"time,value\n0,1\n1,2\n")
    (folder / "input_data").write_bytes(fixture())
    h = digest(folder / "input_data")
    data = dict(component_code=2, entity_id=1, database="secforc", row_count=2)
    item = dict(
        kind="csv", validated=True, path=str(folder / "curve.csv"), sha256=digest(folder / "curve.csv")
    )
    src = dict(path=str(tmp_path / "secforc"), sha256=h)
    doc = dict(
        job_id=identifier,
        status="succeeded",
        action="extract_native_ascii_curve",
        process=proc,
        parameters=params,
        data=data,
        inputs=[src],
        artifacts=[item],
    )
    (folder / "job.json").write_text(json.dumps(doc))
    with pytest.raises(ValueError, match="generated command file"):
        history.native_receipt(
            tmp_path,
            exe,
            2,
            1,
            cmd,
            h,
            [(0.0, 1.0), (1.0, 2.0)],
            dict(curves=[dict(native_job_id=identifier)]),
        )
