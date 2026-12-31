"""Export a standalone, owned deck and require literal, ordered sets at both export cycles."""
import argparse
import asyncio
import hashlib
import io
import json
import os
import re
from pathlib import Path

from examples.workflows.engineering_request import call, connect, require
from examples.workflows.macro_pick import digest
from ls_prepost_mcp.domain.model.access import root_guard
from ls_prepost_mcp.export_order import LIMIT, compare, read_sets, warning
from ls_prepost_mcp.native.versions import require_capability


def _bytes(path):
    require(path.is_file() and not path.is_symlink(), "Expected a regular model file")
    with path.open("rb") as stream:
        data = stream.read(LIMIT + 1)
    require(0 < len(data) <= LIMIT, "Use a nonempty model up to 32 MiB")
    return data


def _store(path, result):
    with path.open("x", encoding="utf8") as stream:
        json.dump(result, stream, allow_nan=False, indent=2)


def _validate(job, source, token, work, executable):
    uid = job["job_id"]
    require(re.fullmatch("[a-f0-9]{32}", uid) and job["action"] == "export_keyword"
            and job["status"] == "succeeded" and job["backend"] == "lsprepost",
            "No successful native keyword export")
    folder = work / "jobs" / uid
    require(folder.resolve(strict=True) == folder and Path(job["job_directory"]) == folder
            and json.loads((folder / "job.json").read_bytes()) == job, "Export receipt mismatch")
    process = job["process"]
    require(Path(process["argv"][0]) == executable and process["returncode"] == 0
            and process["timed_out"] is process["graphics"] is False
            and process["configuration"]["source_modified"] is False, "Unexpected native execution")
    require(Path(job["input"]["path"]) == source and job["input"]["sha256"] == token
            and _bytes(source) == _bytes(folder / "input_data"), "Incorrect or changed staged input")
    artifact, = job["artifacts"]
    target = folder / "model.k"
    require(Path(artifact["path"]) == target and target.resolve(strict=True) == target
            and artifact["kind"] == "keyword" and artifact["validated"], "Unexpected exported file")
    checked = compare(source, target, token, artifact["sha256"])
    require("set_order" not in job or job["set_order"] == checked, "Export order assessment mismatch")
    return target, checked


async def export(session, profile, source, token, work, executable):
    observations = []
    for cycle in (1, 2):
        job = await call(session, profile, "export_keyword", model=str(source))
        target, report = _validate(job, source, token, work, executable)
        require(all(previous["job"] != job["job_id"] for previous in observations), "Repeated export job")
        observations.append(dict(cycle=cycle, job=job["job_id"], set_order=report))
        if report["status"] != "unchanged":
            return dict(accepted=False, profile=profile, observations=observations,
                        reason=warning(report) or "No explicit sets verified")
        source, token = target, report["output_sha256"]
    return dict(accepted=True, profile=profile, observations=observations,
                main=source.relative_to(work.parent).as_posix())


def _normalize_long_header(raw):
    """Replace just the first keyword token in a previously validated standalone deck."""
    old, new = b"*KEYWORD_LONG", b"*KEYWORD LONG=Y"
    require(len(raw) + len(new) - len(old) <= LIMIT, "Normalized copy would exceed 32 MiB")
    source = io.BytesIO(raw)
    for row in source:
        if not row.strip() or row.lstrip().startswith(b"$"):
            continue
        require(row.rstrip(b" \r\n").upper() == old, "Expected *KEYWORD_LONG as the first keyword")
        offset = source.tell() - len(row)
        return raw[:offset] + new + raw[offset + len(old):]
    raise ValueError("Expected *KEYWORD_LONG as the first keyword")


async def run(*, model, output, executable, profile, normalize_long_header=False):
    require(profile in ("full", "compact"), "Use a full or compact profile")
    allowed = tuple(Path(p) for p in os.environ.get("LSPP_ALLOWED_ROOTS", "").split(os.pathsep) if p)
    root_guard(allowed or (model.absolute().parent,))(model.absolute())
    root_guard((output.absolute().parent,))(output.absolute())
    original = _bytes(model)
    token = hashlib.sha256(original).hexdigest()
    members = read_sets(model, token)
    require(members, "No explicit sets to compare")
    require(isinstance(normalize_long_header, bool), "Expected a boolean header option")
    staged = _normalize_long_header(original) if normalize_long_header else original
    staged_token = hashlib.sha256(staged).hexdigest() if normalize_long_header else token
    exe = executable.resolve(strict=True)
    require_capability(exe, "batch")
    binary = digest(exe)
    output = output.resolve()
    output.mkdir()
    work = output / "work"
    work.mkdir()
    source = work / "source.k"
    with source.open("xb") as stream:
        stream.write(staged)
    try:
        if normalize_long_header:
            require(read_sets(source, staged_token) == members, "Changed set members in normalized copy")
            header = dict(original_sha256=token, staged_sha256=staged_token,
                          original="*KEYWORD_LONG", staged="*KEYWORD LONG=Y")
            _store(output / "header.json", header)
        async with connect(work, profile, exe) as session:
            result = await export(session, profile, source, staged_token, work, exe)
    finally:
        require(_bytes(source) == staged and original == _bytes(model) and digest(exe) == binary,
                "Model or executable changed")
    for row in result["observations"]:
        target = work / "jobs" / row["job"] / "model.k"
        require(hashlib.sha256(_bytes(target)).hexdigest() == row["set_order"]["output_sha256"],
                "Exported artifact changed")
    result["binary_sha256"] = binary
    if normalize_long_header:
        result["header"] = header
    if not result["accepted"]:
        _store(output / "rejected.json", result)
        raise ValueError(result["reason"])
    _store(output / "summary.json", result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-native", action="store_true", required=True)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--executable", type=Path, required=True)
    parser.add_argument("--profile", choices=("full", "compact"), default="compact")
    parser.add_argument("--normalize-long-header", action="store_true",
                        help="Change *KEYWORD_LONG to *KEYWORD LONG=Y only in the staged copy")
    args = vars(parser.parse_args())
    args.pop("run_native")
    print(json.dumps(asyncio.run(run(**args)), indent=2))


if __name__ == "__main__":
    main()
