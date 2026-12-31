"""Prepare or replay the pinned JohnCSu rotation on an explicit replacement d3plot.

The archived model path is discarded as text, never resolved. Native execution
is opt-in. This example does not extend the general .mac grammar.
"""
import argparse
import asyncio
import hashlib
import json
import ntpath
import os
import re
import shutil
from pathlib import Path

from PIL import Image, ImageChops

from examples.workflows.engineering_request import call, connect, require
from ls_prepost_mcp.domain.model.access import root_guard
from ls_prepost_mcp.domain.results.family import plan_family
from ls_prepost_mcp.native import commands as nc
from ls_prepost_mcp.native_macros import compile_macro
from ls_prepost_mcp.result_validity import reject_adaptive_family

SOURCE_SHA256 = "1acba797bcea9bbf08180c6f077298109a39898e3d4b89d914807fbf37f5ea16"
CHECKPOINTS = (28, 52, 72)
FRAMES = [f"p{n}.png" for n in (0, *CHECKPOINTS)]
OUTPUTS = [dict(name=name, kind="png") for name in FRAMES]


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def migration(raw, model):
    """Recognize exactly one reviewed layout. Never emit the original open command."""
    require(0 < len(raw) <= 8192 and re.fullmatch(rb"[\x20-\x7e\n]+", raw), "Expected ASCII with LF endings")
    lines = raw.decode("ascii").splitlines()
    require(len(lines) == 73 and lines[:2] == ["*lsprepost macro command file", "*macro begin rotate"]
            and lines[3] == "ac" and lines[-1] == "*macro end", "Unexpected rotate block")
    old = re.fullmatch(r'open d3plot "([A-Za-z]:\\(?:[A-Za-z0-9_. -]+\\)+d3plot)"', lines[2])
    require(old is not None, "Line 3 must contain one quoted local model reference")
    candidate = os.fspath(model)
    require(candidate and ntpath.basename(candidate) == "d3plot" and
            ntpath.normcase(ntpath.abspath(candidate)) != ntpath.normcase(old[1]),
            "Explicit replacement d3plot required")
    body = ["ac", nc.print_png(FRAMES[0])]
    for number, line in enumerate(lines[4:-1], 5):
        require(re.fullmatch(r"quat(?: +-?0\.[0-9]{6}){4};?", line)
                and line.endswith(";") == (number in CHECKPOINTS), f"Line {number}: expected one quaternion")
        command = line.removesuffix(";")
        norm2 = sum(float(x) ** 2 for x in command.split()[1:])
        require(abs(norm2 - 1) < 5e-6, f"Line {number}: non-unit quaternion")
        body.append(command)
        if number in CHECKPOINTS:
            body.append(nc.print_png(f"p{number}.png"))
    require(digest(raw) == SOURCE_SHA256, "Unknown revision of the public rotation file")
    macro = "\n".join([*lines[:2], *body, lines[-1], ""])
    rendered, bound, _ = compile_macro(macro, {}, "rotate")
    require(rendered == "\n".join([*body, ""]) and ";" not in rendered, "Unexpected macro expansion")
    return macro, rendered, bound


def _input(path, *, executable=False):
    path = Path(path).absolute()
    roots = tuple(Path(r) for r in os.environ.get("LSPP_ALLOWED_ROOTS", "").split(os.pathsep) if r)
    root_guard((path.parent,) if executable or not roots else roots)(path)
    require(path.is_file() and path.resolve(strict=True) == path, "Expected an unlinked local input")
    return path


def family(model):
    plan = plan_family(model, root_guard((model.parent,)))
    reject_adaptive_family(model)
    require(len(plan.paths) <= 1000 and all(
        p.resolve(strict=True) == p and 0 < p.stat().st_size <= 64 * 1024**2 for p in plan.paths)
        and sum(p.stat().st_size for p in plan.paths) <= 2 * 1024**3,
        "Use a nonadaptive d3plot of up to 1000 files, 64 MiB per file, 2 GiB total")
    return plan.capture()


def hashes(snapshot):
    return {Path(row["path"]).name: row["sha256"] for row in snapshot.records}


def _file(folder, name):
    path = folder / name
    require(path.resolve(strict=True) == path and path.is_file() and path.stat().st_nlink == 1,
            f"Bad job file {name}")
    return path


def _json(folder, name):
    return json.loads(_file(folder, name).read_bytes())


def _job(work, reply, action, status):
    uid = reply.get("job_id")
    require(isinstance(uid, str) and re.fullmatch(r"[a-f0-9]{32}", uid)
            and reply.get("action") == action and reply.get("status") == status
            and not reply.get("error") and not reply.get("warnings"), f"{action} did not return {status}")
    folder = work / "jobs" / uid
    require(str(folder) == reply["job_directory"] and _json(folder, "job.json") == reply,
            "Unexpected or inconsistent job")
    return folder


def prepared(work, reply, macro, rendered, bound):
    folder = _job(work, reply, "prepare_native_program", "prepared")
    contract = _json(folder, "contract.json")
    checksum = digest(rendered.encode())
    require(reply["data"] == {**contract, "rendered_source": rendered}
            and contract["language"] == "cfile" and contract["program"] == "program.cfile"
            and contract["outputs"] == OUTPUTS and contract["expected_counts"] == {}
            and contract["dependencies"] == [] and contract["script_references"] == {"program.cfile": []}
            and contract["sha256"] == checksum == contract["source_sha256"]
            and contract["native_macro"]["name"] == "rotate"
            and contract["native_macro"]["source_text_sha256"] == digest(macro.encode()),
            "Prepared rotation contract differs")
    for name, text in (("program.cfile", rendered), ("source.mac", macro), ("bound.mac", bound)):
        path = _file(folder, name)
        require(path.read_text(encoding="ascii") == text, f"Mismatch in {name}")
    require(digest(_file(folder, "program.cfile").read_bytes()) == checksum, "Changed command bytes")
    return checksum


def inspect_frames(folder, records):
    """Measure changes over the complete image. A moving FPS counter alone is insufficient."""
    require([r["path"] for r in records] == [str(folder / name) for name in FRAMES], "Wrong PNG list")
    prior, receipts = None, []
    for row, name in zip(records, FRAMES, strict=True):
        path = _file(folder, name)
        require(row["kind"] == "png" and row["validated"] is True and row["size"] == path.stat().st_size
                and digest(path.read_bytes()) == row["sha256"], f"Wrong PNG identity {name}")
        with Image.open(path) as image:
            require(image.format == "PNG" and image.n_frames == 1 and all(32 <= n <= 8192 for n in image.size),
                    "Unsupported image")
            rgb = image.convert("RGB")
        changed = None
        if prior is not None:
            require(prior.size == rgb.size, "Unequal frame sizes")
            delta = ImageChops.difference(prior, rgb)
            changed = sum(delta.convert("L").histogram()[1:])
            require(changed > rgb.width * rgb.height * .001, "Insufficient whole-frame change")
        receipts.append(dict(name=name, size=list(rgb.size), file_sha256=row["sha256"],
                             rgb_sha256=digest(rgb.tobytes()), changed_luma_pixels=changed))
        prior = rgb
    require(len({r["rgb_sha256"] for r in receipts}) == 4, "Repeated frame")
    return receipts


def verified(work, reply, initial, rendered, snapshot, exe):
    folder = _job(work, reply, "execute_native_program", "succeeded")
    checksum = digest(rendered.encode())
    require(reply["parameters"] == dict(prepared_job_id=initial["job_id"], sha256=checksum, language="cfile")
            and reply["data"]["declared_contract_verified"] is True
            and reply["data"]["bundle_sha256"] == checksum
            and _json(folder, "contract.json") == _json(work / "jobs" / initial["job_id"], "contract.json")
            and _file(folder, "program.cfile").read_bytes() == rendered.encode(), "Execution bundle mismatch")
    commands = ["new", nc.open_model("d3plot", "d3plot", openc=True), rendered, nc.run_script("complete.scl", "scl"), "exit"]
    require(_file(folder, "commands.cfile").read_bytes() == ("\n".join(commands) + "\n").encode(),
            "Unexpected execution commands")
    engine = _json(folder, "engine-result.json")
    process = engine["data"]
    require(reply["engine_result"] == engine and engine["job_id"] == reply["job_id"] and not engine["error"]
            and engine["status"] == "unverified" and process["returncode"] == 0 and not process["timed_out"]
            and not process["graphics"] and not process["diagnostics"] and process["launch_mode"] == "c"
            and process["argv"] == [str(exe), "c=" + str(folder / "commands.cfile"), "-nographics"],
            "Unexpected native process")
    for item, expected in zip(reply["inputs"], snapshot.records, strict=True):
        require(item["path"] == expected["path"] and item["sha256"] == expected["sha256"],
                "Staged input mismatch")
    require(hashes(family(folder / "d3plot")) == hashes(snapshot), "Native model copy changed")
    counts = reply["data"]["counts"]
    require([counts[k] for k in ("nodes", "elements", "states")] ==
            [int(n) for n in _file(folder, "complete.txt").read_text().split()]
            and all(type(v) is int and v > 0 for v in counts.values()), "No complete model")
    echo = _file(folder, "lspost.msg").read_bytes().decode("ascii", errors="replace").splitlines()
    require([line for line in echo if line.startswith(("quat ", "print png "))] == rendered.splitlines()[1:],
            "Native command echo differs")
    caps = process["capabilities"]
    return dict(status="succeeded", executed=True, job_id=reply["job_id"], counts=counts,
                engine_status=engine["status"], file_version=caps["file_version"],
                fixed_file_version=caps["fixed_file_version"], echoed_quaternions=68,
                frames=inspect_frames(folder, reply["artifacts"]))


async def run(source, model, output, *, profile="compact", native_executable=None):
    require(profile in ("compact", "full"), "Expected full or compact")
    source = _input(source)
    require(source.stat().st_size <= 8192, "Oversized rotation file")
    macro, rendered, bound = migration(source.read_bytes(), model)
    original = family(_input(model))
    exe = _input(native_executable, executable=True) if native_executable is not None else None
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    work = output / "work"
    copied = work / "input"
    copied.mkdir(parents=True)
    for path in original.plan.paths:
        shutil.copyfile(path, copied / path.name)
    current = family(copied / "d3plot")
    require(hashes(original) == hashes(current), "Model copy mismatch")

    def check():
        original.verify()
        current.verify()
        require(digest(source.read_bytes()) == SOURCE_SHA256, "Source changed")

    check()
    async with connect(work, profile, exe) as session:
        first = await call(session, profile, "prepare_native_program", language="macro", macro_name="rotate",
                           code=macro, outputs=OUTPUTS)
        checksum = prepared(work, first, macro, rendered, bound)
        check()
        summary = dict(profile=profile, status="prepared", executed=False, prepared_job_id=first["job_id"],
                       source_sha256=SOURCE_SHA256, removed_open_line=3, normalized_lines=list(CHECKPOINTS),
                       quaternions=68, program_sha256=checksum, input_sha256=hashes(current),
                       scope="Host-compiled cfile and three sampled view changes. No native Macro/Exec claim.")
        if exe:
            reply = await call(session, profile, "execute_native_program", prepared_job_id=first["job_id"],
                               expected_sha256=checksum, model=str(current.plan.source), file_type="d3plot",
                               graphics=False, launch_mode="c")
            check()
            prepared(work, first, macro, rendered, bound)
            summary.update(verified(work, reply, first, rendered, current, exe))
    check()
    (output / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf8")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--profile", choices=["compact", "full"], default="compact")
    parser.add_argument("--native-executable", type=Path)
    print(json.dumps(asyncio.run(run(**vars(parser.parse_args()))), indent=2))
