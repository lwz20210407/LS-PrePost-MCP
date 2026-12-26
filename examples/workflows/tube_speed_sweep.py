"""Generate axial-speed input variants for the pinned public K-agent thin-wall tube example.

The public source declares mm-ton-s, -Z translation of part 1 and no rotation.
This host-side exercise changes only the named VZ field, leaving even the
original 10 m/s comment alone. Read the actual case velocity in summary.csv.
No native application or solver is invoked. No physical suitability is implied.
"""

import argparse
import asyncio
import csv
import hashlib
import io
import json
import os
import re
import shutil
import tempfile
from decimal import Decimal
from importlib.metadata import version
from pathlib import Path

from examples.workflows import recipe_sweep as sweep
from examples.workflows.engineering_request import call, connect, require
from examples.workflows.macro_pick import digest
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.domain.model import KeywordDeck
from ls_prepost_mcp.domain.model.access import confined, root_guard
from ls_prepost_mcp.jobs import atomic_json

MAIN = "crash.k"
MESH = "mesh_tube.k"
KEY = "*INITIAL_VELOCITY_GENERATION"
ORIGINAL = {
    MAIN: "313395e394c9b599bdcc658f37f43d7455aa83a2d30381b94aeceb788b179ab4",
    MESH: "861e4709badf0fda00f52fdd3f902cdfa8455a1503e1aba6397f0b502f688e89",
}


def table(data):
    reader = csv.reader(io.StringIO(data.decode("utf-8-sig")), strict=True)
    require(next(reader, []) == ["id", "speed_m_s"], "Expected CSV header id,speed_m_s")
    cases, names = [], set()
    for n, row in enumerate(reader, 1):
        require(
            len(row) == 2
            and re.fullmatch("[A-Za-z][A-Za-z0-9_-]{0,47}", row[0])
            and row[0].lower() not in names,
            "Invalid or duplicate case name",
        )
        names.add(row[0].lower())
        require(
            re.fullmatch(r"(?:0|[1-9][0-9]{0,3})(?:\.[0-9]{1,3})?", row[1]),
            "Use positive m/s with at most three fractional digits",
        )
        # Decimal m/s -> integer mm/s. The model's original direction is negative Z.
        vz = -int(Decimal(row[1]) * 1000)
        require(vz < 0, "Speed must be positive")
        cases.append(dict(id=row[0], speed_m_s=row[1], vz_mm_s=vz, directory=f"decks/{n:02}_{row[0]}"))
    require(1 <= len(cases) <= 50, "Expected 1 to 50 cases")
    return cases


def original(model):
    require(model.name == MAIN, "Select the original crash.k and its adjacent mesh_tube.k")
    for name, checksum in ORIGINAL.items():
        source = sweep.checked(model.parent, model.parent / name)
        require(digest(source) == checksum, f"Unexpected public source {name}")
    return model


def observation(model):
    """Use the project AST and field schema for the INCLUDE graph and every physical value."""
    guard = root_guard((model.parent,))
    with confined(guard):
        deck = KeywordDeck.load(model, max_references=1)
        require(
            not deck.warnings
            and len(deck.includes) == 1
            and {file.path for file in deck.files.values()} == {model, model.parent / MESH},
            "Expected the original one-level tube mesh INCLUDE",
        )
        (block,) = deck.blocks("*INITIAL_VELOCITY*")
        require(block.name == KEY and block.file.path == model, "Expected a single root velocity card")
        (part,) = deck.blocks("*PART")
        require(set(deck.layout(part).rows) == {1}, "Expected only tube part 1")
        fields = {item.name: item for item in deck.fields(block)}
        require(
            fields["id"].value == 1
            and fields["styp"].value == 2
            and all(
                fields[key].value == 0 for key in ("omega", "vx", "vy", "ivatn", "icid", "phase", "irigid")
            ),
            "Unexpected part, rotation, coordinate system, or transverse speed",
        )
        field = fields["vz"]
        slot = deck.layout(block).lookup("vz", "card1", None).slot
        require(
            field.parameter is None
            and field.line == 102
            and slot.token is None
            and slot.width == len(field.raw) == 10,
            "Expected one direct scalar VZ",
        )
        return dict(line=field.line, offset=slot.offset, width=slot.width, raw=field.raw, vz_mm_s=field.value)


def invariant(source, target, before, expected):
    """Exactly one schema-located field may differ. Source comments and all INCLUDE bytes remain unchanged."""
    require(
        digest(sweep.checked(target.parent, target.parent / MESH)) == ORIGINAL[MESH], "Mesh INCLUDE changed"
    )
    current = observation(target)
    require(current["vz_mm_s"] == expected, "Written VZ differs from requested speed")
    require(all(current[k] == before[k] for k in ("line", "offset", "width")), "Velocity slot moved")
    raw = source.read_bytes()
    old = before["raw"].encode("ascii")
    require(hashlib.sha256(raw).hexdigest() == ORIGINAL[MAIN] and raw.count(old) == 1, "Baseline changed")
    require(
        target.read_bytes() == raw.replace(old, current["raw"].encode("ascii"), 1), "Bytes outside VZ changed"
    )
    return current["raw"]


def edit(case):
    return dict(op="set", keyword=KEY, match=dict(id=1, styp=2), field="vz", value=float(case["vz_mm_s"]))


def verify(work, case, before, job_id, response=None):
    require(re.fullmatch("[0-9a-f]{32}", job_id), "Bad job ID")
    source = work / "inputs" / MAIN
    job = work / "jobs" / job_id
    manifest = sweep.read_json(work, job / "job.json")
    raw = manifest["result"]
    outcome = JobResult.model_validate(raw)
    require(response is None or raw == response, "Saved result differs from MCP response")
    require(
        outcome.job_id == manifest["job_id"] == job_id
        and outcome.operation == manifest["action"] == "edit_keywords"
        and outcome.status == manifest["status"] == "succeeded"
        and outcome.backend == "keyword-engine"
        and outcome.stage == "execution",
        f"Edit failed: {outcome.error}",
    )
    require(
        manifest["parameters"] == dict(model=str(source), edits=[edit(case)])
        and not raw["data"]["new_dangling"],
        "Unexpected parameters or new dangling references",
    )
    (change,) = raw["data"]["changes"]
    require(
        change["keyword"] == KEY
        and change["line"] == before["line"]
        and change["exact"] is True
        and change["file"] == str(source)
        and raw["data"]["modified_files"] == [str(source)],
        "Unexpected changes",
    )
    folder = job / "deck"
    require(
        Path(raw["data"]["main"]) == folder / MAIN and len(outcome.artifacts) == 2,
        "Expected one main file with one mesh",
    )
    hashes = {}
    for item in outcome.artifacts:
        file = sweep.checked(work, Path(item.path))
        require(
            file.parent == folder
            and file.name in ORIGINAL
            and file.name not in hashes
            and item.kind == "keyword"
            and item.verification == "verified"
            and item.metadata["source"] == str(source.parent / file.name)
            and item.metadata["modified"] is (file.name == MAIN)
            and file.stat().st_size == item.size_bytes
            and digest(file) == item.sha256,
            "Invalid or unverified keyword artifact",
        )
        hashes[file.name] = item.sha256
    token = invariant(source, folder / MAIN, before, case["vz_mm_s"])
    return dict(
        status="succeeded",
        job_id=job_id,
        files=hashes,
        vz_written=token,
        receipt_sha256=digest(job / "job.json"),
    )


def check_output(output, case, state):
    folder = output / case["directory"]
    root_guard((output,))(folder)
    require(folder.resolve() == folder, "Unexpected output link")
    if not folder.exists():
        temporary = Path(tempfile.mkdtemp(dir=output / "decks"))
        for name in ORIGINAL:
            shutil.copyfile(output / "work/jobs" / state["job_id"] / "deck" / name, temporary / name)
        temporary.rename(folder)
    require(
        {p.name for p in folder.iterdir()} == set(ORIGINAL)
        and all(digest(sweep.checked(output, folder / k)) == v for k, v in state["files"].items()),
        "Published case changed",
    )


def summary(output, plan, rows):
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="ascii", newline="", dir=output, delete=False
    ) as stream:
        temp = Path(stream.name)
        writer = csv.writer(stream)
        writer.writerow(
            [
                "id",
                "speed_m_s",
                "vz_mm_s",
                "source_speed_m_s",
                "status",
                "job_id",
                "main",
                "mesh",
                "main_sha256",
                "mesh_sha256",
            ]
        )
        for case, state in zip(plan["cases"], rows, strict=True):
            folder = case["directory"]
            done = state["status"] == "succeeded"
            hashes = state.get("files", {})
            writer.writerow(
                [
                    case["id"],
                    case["speed_m_s"],
                    case["vz_mm_s"],
                    10,
                    state["status"],
                    state.get("job_id"),
                    f"{folder}/{MAIN}" if done else "",
                    f"{folder}/{MESH}" if done else "",
                    hashes.get(MAIN),
                    hashes.get(MESH),
                ]
            )
    temp.replace(output / "summary.csv")
    failed = sum(row["status"] == "failed" for row in rows)
    pending = sum(row["status"] == "pending" for row in rows)
    result = dict(
        status="paused" if pending else "failed" if failed else "succeeded",
        succeeded=len(rows) - failed - pending,
        pending=pending,
        failed=failed,
        source=ORIGINAL,
        unit_system="mm-ton-s",
        part_id=1,
        native_executed=False,
        solver_executed=False,
        note="Original 10 m/s comment retained. Use summary.csv and the numeric VZ field for each case.",
        cases_sha256=plan["cases_sha256"],
        summary_sha256=digest(output / "summary.csv"),
        state_sha256=digest(output / "state.json"),
    )
    atomic_json(output / "summary.json", result)
    return result


async def run(model, cases, output, *, profile="compact", stop_after=None, resume=False):
    require(
        profile in ("compact", "full") and cases.suffix.lower() == ".csv", "Expected CSV and an MCP profile"
    )
    require(stop_after is None or type(stop_after) is int and 1 <= stop_after <= 50, "Bad stop count")
    roots = tuple(Path(v) for v in os.getenv("LSPP_ALLOWED_ROOTS", "").split(os.pathsep) if v)
    for src in (model, model.parent / MESH, cases):
        root_guard(roots or (src.absolute().parent,))(src.absolute())
    model = original(model.resolve(strict=True))
    cases = cases.resolve(strict=True)
    require(cases.is_file() and cases.stat().st_size <= 65536, "Expected a small CSV")
    data = cases.read_bytes()
    plan = dict(
        profile=profile,
        model=str(model),
        source=ORIGINAL,
        cases_file=str(cases),
        cases=table(data),
        cases_sha256=hashlib.sha256(data).hexdigest(),
        sdk=version("ansys-dyna-core"),
        client_sha256=digest(Path(__file__)),
    )
    root_guard((output.absolute().parent,))(output.absolute())
    output = output.resolve()
    require(not output.is_relative_to(model.parent), "Use a separate output outside the source folder")
    if not resume:
        output.mkdir(parents=True, exist_ok=False)
    work = output / "work"
    snapshot = work / "inputs" / MAIN
    journal = output / "state.json"
    root_guard((output,))(output / ".lock")
    with sweep.exclusive(output / ".lock"):
        if resume:
            data = sweep.read_json(output, journal)
            state = data["state"]
            require(
                data["sha256"] == sweep.fingerprint(state) and state["plan"] == plan,
                "Checkpoint or inputs changed",
            )
            rows = state["rows"]
        else:
            snapshot.parent.mkdir(parents=True)
            (output / "decks").mkdir()
            for name in ORIGINAL:
                shutil.copyfile(model.parent / name, snapshot.parent / name)
            rows = [dict(status="pending") for _ in plan["cases"]]

        def inputs():
            original(model)
            original(sweep.checked(output, snapshot))
            require(digest(cases) == plan["cases_sha256"], "Case table changed")

        def save():
            current = dict(plan=plan, rows=rows)
            atomic_json(journal, dict(state=current, sha256=sweep.fingerprint(current)))

        inputs()
        before = observation(snapshot)
        require(before["vz_mm_s"] == -10000, "Unexpected source velocity")
        used = set()
        for case, row in zip(plan["cases"], rows, strict=True):
            require(row["status"] in ("pending", "failed", "succeeded", "running"), "Unexpected status")
            if row["status"] == "running":
                new = sweep.job_ids(work) - set(row["before"])
                require(len(new) == 1, "Interrupted case has no unique receipt")
                receipt = verify(work, case, before, new.pop())
                row.clear()
                row.update(receipt)
            if row["status"] == "succeeded":
                require(
                    row["job_id"] not in used and verify(work, case, before, row["job_id"]) == row,
                    "Stale or reused completion",
                )
                used.add(row["job_id"])
                check_output(output, case, row)
        save()
        if any(r["status"] == "pending" for r in rows):
            async with connect(work, profile) as session:

                async def worker(i):
                    inputs()
                    case = plan["cases"][i]
                    jobs = sweep.job_ids(work)
                    rows[i] = dict(status="running", before=sorted(jobs))
                    save()
                    raw = await call(
                        session, profile, "edit_keywords", model=str(snapshot), edits=[edit(case)]
                    )
                    job_id = raw.get("job_id")
                    require(
                        re.fullmatch("[a-f0-9]{32}", job_id or "") and job_id not in jobs,
                        "Missing or reused job ID",
                    )
                    try:
                        result = verify(work, case, before, job_id, raw)
                    except (ValueError, TypeError, KeyError, OSError) as exc:
                        return dict(status="failed", job_id=job_id, error=str(exc)[:300])
                    check_output(output, case, result)
                    return result

                with sweep.stop_request() as paused:
                    await sweep.dispatch(rows, worker, save, paused=paused, stop_after=stop_after)
        inputs()
        return summary(output, plan, rows)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("model", "cases", "output"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--profile", choices=("compact", "full"), default="compact")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--stop-after", type=int)
    result = asyncio.run(run(**vars(parser.parse_args(argv))))
    print(json.dumps(result, indent=2))
    return int(bool(result["failed"]))


if __name__ == "__main__":
    raise SystemExit(main())
