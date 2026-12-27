"""Project one recorded SECFORC history into a reviewed, bounded ASCII extraction.

The recorded command file and its paths never enter the MCP workspace.
Review excludes unknown lines from the executable projection without deleting them.
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import hashlib
import json
import math
import os
import re
from pathlib import Path

from examples.workflows.engineering_request import call, connect, require
from examples.workflows.force_history import digest, read_component
from examples.workflows.include_impact import _local
from examples.workflows.record_to_recipe import VIEWS
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.core.script_parameters import render_cfile
from ls_prepost_mcp.database_native import FORCE_COMPONENTS
from ls_prepost_mcp.domain.model.access import root_guard
from ls_prepost_mcp.domain.results.ascii_forces import read
from ls_prepost_mcp.native.commands import save_xypair

TEMPLATE = (
    'new\nascii secforc open "input_data" 0\nascii secforc plot {{component_code}} Sec-{{section_id}}\n'
    + save_xypair("curve.xy")
    + "\nexit\n"
)
OPEN = re.compile(r'ascii secforc open "[^"]+" 0', re.I | re.ASCII)
PLOT = re.compile(r"ascii secforc plot ([123]) Sec-([1-9][0-9]{0,9})", re.I | re.ASCII)
SAVE = re.compile(r'xyplot 1 savefile (ms_csv|xypair) "[^"]+" 1 all', re.I | re.ASCII)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def encode(data):
    return (json.dumps(data, ensure_ascii=False, allow_nan=False, sort_keys=True, indent=2) + "\n").encode()


def parse(raw):
    require(0 < len(raw) <= 1024**2, "Use one UTF-8 command recording up to 1 MiB")
    text = raw.decode("utf-8-sig")
    require(
        not re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\x85\u2028\u2029]", text), "Unexpected control code"
    )
    retained = [b"\xef\xbb\xbf"] if raw.startswith(b"\xef\xbb\xbf") else []
    labels, sequence, unverified = [], [], []
    defaults = None
    ended = False
    for i, line in enumerate(text.splitlines(keepends=True), 1):
        command = line.rstrip("\r\n")
        clean = re.sub(r"[ \t]+", " ", command.strip(" \t"))
        key = clean.lower()
        kind = "unverified"
        if not clean or clean.startswith(("$", "#")):
            kind = "comment"
        elif ended:
            pass
        elif key in VIEWS:
            kind = "view"
        elif re.fullmatch(r'openc d3plot "[^"]+"', key):
            kind = "external_d3plot_excluded"
        elif OPEN.fullmatch(clean):
            kind = "input_replaced"
        elif match := PLOT.fullmatch(clean):
            kind = "plot"
            defaults = dict(section_id=int(match[2]), component_code=int(match[1]))
        elif SAVE.fullmatch(clean):
            kind = "export_replaced"
        elif key in {"exit", "quit"}:
            kind = "end"
            ended = True
        if kind in {"input_replaced", "plot", "export_replaced"}:
            sequence.append(kind)
        if kind == "unverified":
            unverified.append(i)
            if key.split(" ", 1)[0] in {"ascii", "xyplot"}:
                sequence.append("ambiguous")
        if kind != "view":
            retained.append(line.encode())
        labels.append(dict(line=i, command=command, classification=kind))
    valid = (
        sequence == ["input_replaced", "plot", "export_replaced"] and defaults["section_id"] <= 2_000_000_000
    )
    return dict(lines=labels, unverified=unverified, defaults=defaults if valid else None), b"".join(retained)


def project(defaults, section_id, axis):
    uid = defaults["section_id"] if section_id is None else section_id
    require(type(uid) is int and 1 <= uid <= 2_000_000_000, "Use a positive integer section ID")
    require(axis is None or axis in ("x", "y", "z"), "Use one of x, y, z")
    code = defaults["component_code"] if axis is None else FORCE_COMPONENTS[axis + "_force"]
    params = dict(section_id=uid, component_code=code)
    (component,) = [k for k, v in FORCE_COMPONENTS.items() if v == code]
    return params, component, render_cfile(TEMPLATE, params).encode("ascii")


def expected(source, component, uid):
    data = read(source, "secforc", component)
    require(uid in data["ids"] and len(data["time"]) >= 2, "Need a written section and at least two states")
    i = data["ids"].index(uid)
    values = [(t, row[i]) for t, row in zip(data["time"], data["values"], strict=True)]
    frame = data["entity_metadata"]["local_frame_reference"][i]["id"]
    return values, frame


def job(work, uid):
    require(isinstance(uid, str) and re.fullmatch("[a-f0-9]{32}", uid), "Invalid job identity")
    directory = work / "jobs" / uid
    path = directory / "job.json"
    require(path.resolve(strict=True) == path, "Redirected job")
    rec = json.loads(path.read_bytes())
    require(rec["job_id"] == uid and rec["status"] == "succeeded", "Unsuccessful job")
    return directory, rec


def native_receipt(work, exe, code, uid, cmd, h, values, comparison):
    (curve,) = comparison["curves"]
    directory, rec = job(work, curve["native_job_id"])
    proc = rec["process"]
    require(
        rec["action"] == "extract_native_ascii_curve"
        and proc["returncode"] == 0
        and proc["graphics"] is False
        and proc["timed_out"] is False
        and proc["launch_mode"] == "c"
        and proc["argv"] == [str(exe), "c=" + str(directory / "commands.cfile"), "-nographics"]
        and rec["parameters"]
        == dict(database="secforc", component=code, entity_id=uid, units="as_stored", side=None)
        and rec["data"]["component_code"] == code
        and rec["data"]["entity_id"] == uid
        and rec["data"]["database"] == "secforc"
        and rec["data"]["row_count"] == len(values),
        "Wrong native command, inputs or section",
    )
    (source,) = rec["inputs"]
    (artifact,) = rec["artifacts"]
    path = directory / "curve.csv"
    for name in ("commands.cfile", "curve.csv", "input_data"):
        require(
            (directory / name).resolve(strict=True) == directory / name, "Unexpected native artifact path"
        )
    require(
        source["path"] == str(work / "secforc")
        and source["sha256"] == h == digest(directory / "input_data")
        and (directory / "commands.cfile").read_bytes() == cmd
        and artifact["kind"] == "csv"
        and artifact["validated"] is True
        and artifact["path"] == str(path)
        and artifact["sha256"] == digest(path),
        "Wrong staged input, generated command file or native CSV",
    )
    with path.open(encoding="utf8", newline="") as f:
        reader = csv.reader(f)
        require(next(reader) == ["time", "value"], "Unexpected native columns")
        rows = [(float(t), float(v)) for t, v in reader]
    atol = 1e-6 * max(abs(v) for t, v in values)
    for (time, value), (t, v) in zip(rows, values, strict=True):
        require(
            math.isfinite(time)
            and math.isfinite(value)
            and abs(time - t) <= 1e-6 * abs(t)
            and abs(value - v) <= atol + 2e-5 * abs(v),
            "Native sample disagrees",
        )
    require(
        digest(path) == artifact["sha256"]
        and curve["value_atol"] == atol
        and curve["max_value_absolute_error"]
        == max(abs(a[1] - b[1]) for a, b in zip(rows, values, strict=True))
        and curve["max_time_absolute_error"]
        == max(abs(a[0] - b[0]) for a, b in zip(rows, values, strict=True)),
        "Native error summary disagrees",
    )
    return dict(file_version=proc["capabilities"]["file_version"], csv_sha256=artifact["sha256"], **curve)


L2 = '''"""Run outside the source tree with A07_RECORDING, A07_SECFORC and A07_EXECUTABLE."""
import asyncio
import os
from pathlib import Path

import pytest

from examples.workflows.recorded_history import run


@pytest.mark.native
def test_recorded_section(tmp_path):
    if os.environ.get("A07_REVIEW_SHA256") != "{reviewed}":
        pytest.fail("Set A07_REVIEW_SHA256 after reviewing this exact projection")
    result = asyncio.run(run(Path(os.environ["A07_RECORDING"]), Path(os.environ["A07_SECFORC"]),
                             tmp_path / "out", section_id={uid}, axis="{axis}", profile="{profile}",
                             reviewed="{reviewed}", executable=Path(os.environ["A07_EXECUTABLE"])))
    assert result["review_sha256"] == "{reviewed}"
    assert result["csv_sha256"] == "{csv_hash}"
    assert result["native"]["samples"] == {n}
'''


async def run(
    recording,
    source,
    output,
    *,
    section_id=None,
    axis=None,
    profile="compact",
    reviewed=None,
    executable=None,
):
    require(
        profile in ("full", "compact") and (reviewed is None) == (executable is None),
        "Use both a reviewed SHA-256 and native executable, or neither for preview",
    )
    roots = tuple(Path(v) for v in os.getenv("LSPP_ALLOWED_ROOTS", "").split(os.pathsep) if v)
    for path in (recording, source):
        root_guard(roots or (path.absolute().parent,))(path.absolute())
    recording, source, output = map(_local, (recording, source, output))
    require(
        recording.suffix.lower() == ".cfile"
        and recording.is_file()
        and recording.stat().st_size <= 1024**2
        and source.name == "secforc"
        and source.is_file()
        and source.stat().st_size <= 64 * 1024**2,
        "Expected a local recording and an explicit secforc file up to 64 MiB",
    )
    raw = recording.read_bytes()
    parsed, retained = parse(raw)
    output.mkdir(parents=True, exist_ok=False)
    (output / "source.txt").write_bytes(raw)
    (output / "retained.txt").write_bytes(retained)
    work = output / "work"
    work.mkdir()
    staged = work / "secforc"
    staged.write_bytes(source.read_bytes())
    h = digest(staged)
    review = dict(
        **parsed,
        profile=profile,
        source_sha256=h,
        recording_sha256=sha(raw),
        retained_sha256=sha(retained),
        policy="Only one explicit SECFORC plot. No recorded text or paths are executed. Export uses XY pairs.",
    )
    if not parsed["defaults"]:
        (output / "review.json").write_bytes(encode(review))
        raise ValueError("Expected one unambiguous SECFORC open, XYZ plot and export")
    params, component, cmd = project(parsed["defaults"], section_id, axis)
    uid = params["section_id"]
    values, frame = expected(staged, component, uid)
    peak_t, peak = max(values, key=lambda row: abs(row[1]))
    review.update(
        parameters=params,
        component=component,
        frame_reference=frame,
        command_sha256=sha(cmd),
        samples=len(values),
        peak_absolute_at=peak_t,
        signed_value_at_peak=peak,
        samples_sha256=sha(encode(values)),
        units="as_stored",
    )
    (output / "template.cfile").write_bytes(TEMPLATE.encode("ascii"))
    (output / "projection.cfile").write_bytes(cmd)
    (output / "review.json").write_bytes(encode(review))
    token = sha(encode(review))
    native = executable is not None
    require(not native or token == reviewed, "Review the exact projection before replay")
    exe = _local(executable) if native else None
    args = dict(
        path=str(staged),
        database="secforc",
        entity_ids=[uid],
        units="as_stored",
        time_units="as_stored",
        component=component,
        native_check=native,
    )
    async with connect(work, profile, exe) as session:
        require(digest(recording) == sha(raw) and digest(source) == digest(staged) == h, "Input changed")
        result = JobResult.model_validate(await call(session, profile, "extract_database", **args))
    curves = read_component(result, work, "secforc", uid, component, "as_stored", "as_stored", native)
    (column,) = result.data["stored_columns"]
    require(
        result.data["entity_metadata"]["local_frame_reference"][column]["id"] == frame, "Wrong section frame"
    )
    directory, rec = job(work, result.job_id)
    file = directory / "database.csv"
    require(
        rec["action"] == "extract_database"
        and rec["result"] == result.model_dump(mode="json")
        and rec["parameters"]["source"] == str(staged)
        and rec["parameters"]["native_check"] is native
        and file.resolve(strict=True) == file == Path(result.artifacts[0].path)
        and curves == {None: values},
        "Host receipt or samples differ",
    )
    if native:
        record = native_receipt(
            work, exe, params["component_code"], uid, cmd, h, values, result.data["native_comparison"]
        )
    else:
        record = None
    require(
        digest(recording) == sha(raw)
        and digest(source) == digest(staged) == h
        and digest(output / "review.json") == token
        and digest(output / "projection.cfile") == sha(cmd)
        and digest(output / "retained.txt") == sha(retained)
        and digest(output / "source.txt") == sha(raw),
        "Inputs or reviewed projection changed",
    )
    csv = file.read_bytes()
    require(sha(csv) == result.artifacts[0].sha256, "CSV changed")
    (output / "history.csv").write_bytes(csv)
    (output / "test_recorded_section.py").write_bytes(
        L2.format(
            uid=uid, axis=component[0], profile=profile, reviewed=token, csv_hash=sha(csv), n=len(values)
        ).encode()
    )
    summary = dict(
        review_sha256=token,
        unverified=parsed["unverified"],
        parameters=params,
        component=component,
        samples=len(values),
        csv_sha256=sha(csv),
        job_id=result.job_id,
        native=record,
        warnings=list(result.warnings),
    )
    (output / "summary.json").write_bytes(encode(summary))
    return summary


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("recording", "source", "output"):
        p.add_argument("--" + key, type=Path, required=True)
    p.add_argument("--profile", choices=("compact", "full"), default="compact")
    p.add_argument("--section-id", type=int)
    p.add_argument("--axis", choices=("x", "y", "z"))
    p.add_argument("--review-sha256", dest="reviewed")
    p.add_argument("--native-executable", dest="executable", type=Path)
    print(json.dumps(asyncio.run(run(**vars(p.parse_args())))))


if __name__ == "__main__":
    main()
