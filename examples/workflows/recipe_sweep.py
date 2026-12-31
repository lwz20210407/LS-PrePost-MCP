"""A09. Sweep one bundled mesh recipe over up to 50 CSV parameter sets.

By default use real MCP discovery and independent keyword checks only. An
explicit --native-executable enables one headless job at a time. Resume uses
the original inputs and output, never repeats a terminal case, and refuses
an interrupted dispatch without a unique, verified completion receipt.
"""
import argparse
import asyncio
import csv
import hashlib
import io
import json
import math
import os
import re
import shutil
import signal
import tempfile
import threading
from collections import Counter
from contextlib import contextmanager
from pathlib import Path

from examples.workflows import measure_mesh as mesh
from examples.workflows.engineering_request import call, connect, require
from examples.workflows.macro_pick import digest
from examples.workflows.measure_selection import check_job
from examples.workflows.mesh_reference import reference
from ls_prepost_mcp.automation.recipes import ROOT as RECIPES
from ls_prepost_mcp.automation.recipes import load_recipe, validate_parameters
from ls_prepost_mcp.domain.model.access import root_guard
from ls_prepost_mcp.jobs import atomic_json
from ls_prepost_mcp.native.versions import require_capability
from ls_prepost_mcp.programs import render

REPORTS = {
    "node_distance": ("distance.csv", ("distance", "dx", "dy", "dz")),
    "part_bounds": ("part_bounds.csv", ("span_x", "span_y", "span_z")),
    "node_set_stats": ("node_set.csv", ("mean_x", "mean_y", "mean_z")),
}


def fingerprint(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, allow_nan=False).encode()).hexdigest()


def rows_from(raw, schema):
    require(0 < len(raw) <= 65536, "Expected up to 64 KiB of CSV")
    reader = csv.reader(io.StringIO(raw.decode("utf-8-sig")), strict=True)
    keys = schema["required"]
    require(next(reader, []) == ["id", *keys], "Expected CSV header id," + ",".join(keys))
    rows, seen = [], set()
    for i, row in enumerate(reader, 2):
        require(len(row) == len(keys) + 1 and re.fullmatch("[a-zA-Z][a-zA-Z0-9_-]{0,47}", row[0])
                and row[0].lower() not in seen, f"Invalid or duplicate case at row {i}")
        seen.add(row[0].lower())
        require(all(re.fullmatch("[1-9][0-9]{0,9}", v) for v in row[1:]), f"Invalid ID at row {i}")
        parameters = dict(zip(keys, map(int, row[1:]), strict=True))
        validate_parameters(schema, parameters)
        rows.append(dict(id=row[0], parameters=parameters))
    require(1 <= len(rows) <= 50, "Expected 1 to 50 cases")
    return rows


def identify(model, cases, recipe, profile, executable, mode):
    require(recipe in REPORTS and profile in ("compact", "full") and mode in ("c", "runc"),
            "Unknown recipe, profile or launch mode")
    require(model.is_file() and model.suffix.lower() in (".k", ".key", ".dyn"),
            "Expected a flat keyword model (.k, .key or .dyn)")
    require(cases.is_file() and cases.suffix.lower() == ".csv", "Expected a .csv parameter table")
    spec, _, _, identity = load_recipe(RECIPES / recipe / "recipe.yaml")
    require(cases.stat().st_size <= 65536, "CSV too large")
    raw = cases.read_bytes()
    engine = None
    if executable:
        require(executable.is_file(), "Expected a local LS-PrePost executable")
        info = require_capability(executable, "batch")
        engine = dict(path=str(executable), sha256=digest(executable), version=info["version"],
                      file_version=info["file_version"], fixed_file_version=info["fixed_file_version"])
    return dict(schema=1, profile=profile, mode=mode, recipe=recipe, source=identity,
                model=str(model), model_sha256=digest(model), cases=str(cases),
                cases_sha256=hashlib.sha256(raw).hexdigest(), rows=rows_from(raw, spec.parameters),
                engine=engine, client_sha256=digest(Path(__file__)))


@contextmanager
def exclusive(path):
    """OS lock, released even on an unclean exit. Never infer ownership from file age."""
    with path.open("a+b") as stream:
        if not stream.tell():
            stream.write(b"0")
            stream.flush()
        stream.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise ValueError("Another sweep owns this output") from exc
        yield


@contextmanager
def stop_request():
    """Finish a single in-flight operation before honoring the first Ctrl+C."""
    paused = threading.Event()
    if threading.current_thread() is not threading.main_thread():
        yield paused
        return
    previous = signal.getsignal(signal.SIGINT)

    def request(signum, frame):
        if paused.is_set():
            raise KeyboardInterrupt
        paused.set()

    signal.signal(signal.SIGINT, request)
    try:
        yield paused
    finally:
        signal.signal(signal.SIGINT, previous)


def checked(root, file):
    root_guard((root,))(file)
    require(file.resolve(strict=True) == file and file.is_file(), "Unexpected receipt path")
    return file


def read_json(root, file):
    return json.loads(checked(root, file).read_bytes())


def check_inputs(plan, snapshot):
    for file, key in ((snapshot, "model_sha256"), (Path(plan["model"]), "model_sha256"),
                      (Path(plan["cases"]), "cases_sha256")):
        if digest(file) != plan[key]:
            raise RuntimeError("Model or cases changed")
    for source in plan["source"].values():
        if digest(Path(source["path"])) != source["sha256"]:
            raise RuntimeError("Recipe source changed")


def geometry(snapshot, name, parameters):
    if name == "node_distance":
        return mesh.reference(snapshot, **parameters)
    return reference(snapshot, name, parameters)


def verified(plan, snapshot, row, job_id, raw=None):
    """Re-read the actual engine receipt. Bind it to this model, code, install and case."""
    require(re.fullmatch("[0-9a-f]{32}", job_id or ""), "Missing execution job ID")
    work, params, name = snapshot.parent, row["parameters"], plan["recipe"]
    job = work / "jobs" / job_id
    data = read_json(work, job / "recipe-result.json")
    require(data["job_id"] == job_id and (raw is None or data == raw), "Different recipe response")
    require(data.get("status") == "succeeded", f"Native case failed: {data.get('error')}")
    record = read_json(work, job / "job.json")
    process, engine = record["process"], plan["engine"]
    installed = data["data"]["recipe"]["installed_profile"]
    model, = record["inputs"]
    require(record["job_id"] == job_id and record["action"] == "execute_native_program"
            and record["status"] == "succeeded" and record["native_channel"] == "scl"
            and Path(model["path"]) == snapshot and model["sha256"] == plan["model_sha256"]
            and process["launch_mode"] == plan["mode"] and process["returncode"] == 0
            and not process["graphics"] and not process["timed_out"] and not process["diagnostics"]
            and Path(process["argv"][0]).resolve(strict=True) == Path(engine["path"])
            and installed == process["capabilities"]
            and all(installed[k] == engine[k] for k in ("version", "file_version", "fixed_file_version")),
            "Model, binary, version or process mismatch")
    _, template, _, identity = load_recipe(RECIPES / name / "recipe.yaml")
    program = render(template, params)
    bundle = hashlib.sha256(program.encode()).hexdigest()
    require(identity == plan["source"] and data["data"]["declared_contract_verified"] is True
            and data["data"]["requested_source"] == program
            and bundle == record["parameters"]["sha256"] == data["data"]["bundle_sha256"]
            == digest(checked(work, job / "program.scl")), "Unexpected rendered SCL")
    filename, columns = REPORTS[name]
    if name == "node_distance":
        result = mesh.verify(data, name, params, identity, work, geometry(snapshot, name, params))
        hashes = {filename: result["sha256"]}
        measured = result["row"]
    else:
        result = check_job(data, work, snapshot, plan["model_sha256"], name, params,
                           identity, plan["mode"], Path(engine["path"]))
        hashes = result["sha256"]
        measured, = csv.DictReader((job / filename).read_text(encoding="ascii").splitlines(), strict=True)
    values = {k: float(measured[k]) for k in columns}
    require(all(math.isfinite(x) for x in values.values()), "Non-finite measurement")
    for item in ("job.json", "recipe-result.json"):
        hashes[item] = digest(checked(work, job / item))
    return dict(status="succeeded", job_id=job_id, bundle_sha256=bundle, files=hashes, values=values)


def job_ids(work):
    return {p.name for p in (work / "jobs").glob("*") if re.fullmatch("[0-9a-f]{32}", p.name)}


def restore(plan, snapshot, rows):
    used = set()
    require(len(rows) == len(plan["rows"]) and sum(s["status"] == "running" for s in rows) <= 1,
            "Invalid checkpoint length or active job count")
    for case, state in zip(plan["rows"], rows, strict=True):
        status = state["status"]
        require(status in (("pending", "failed", "running", "succeeded") if plan["engine"] else
                           ("pending", "failed", "checked")), "Wrong execution state")
        if status == "running":
            new = job_ids(snapshot.parent) - set(state["before"])
            candidates = [i for i in new if (snapshot.parent / "jobs" / i / "recipe-result.json").is_file()]
            require(len(candidates) == 1, f"Interrupted case {case['id']} has no unique receipt. Refusing replay")
            result = verified(plan, snapshot, case, candidates[0])
            state.clear()
            state.update(result)
        elif status == "succeeded":
            require(state == verified(plan, snapshot, case, state["job_id"]), "Stored result changed")
        if state.get("job_id"):
            require(re.fullmatch("[0-9a-f]{32}", state["job_id"]) and state["job_id"] not in used,
                    "Invalid or duplicate execution job")
            used.add(state["job_id"])


async def dispatch(rows, worker, save, *, parallelism=1, stop_after=None, paused=None):
    """One producer and bounded consumers. Only isolated mock workers use N > 1."""
    require(type(parallelism) is int and 1 <= parallelism <= 8, "Invalid worker count")
    pending = [i for i, row in enumerate(rows) if row["status"] == "pending"]
    queue = iter(pending[:stop_after])

    async def consume():
        for i in queue:
            if paused and paused.is_set():
                return
            try:
                result = await worker(i)
            except (ValueError, KeyError, TypeError, csv.Error, IndexError) as exc:
                result = dict(status="failed", error=str(exc)[:300])
            rows[i] = result
            save()

    if parallelism == 1:
        await consume()
    else:
        async with asyncio.TaskGroup() as tasks:
            for _ in range(parallelism):
                tasks.create_task(consume())

def plot(plan, rows):
    name = plan["recipe"]
    columns = REPORTS[name][1]
    values = [x for row in rows for x in row.get("values", {}).values()]
    low, high = min([0, *values]), max([0, *values])
    if high == low:
        high += 1
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" width="1020" height="460" viewBox="0 0 1020 460">',
           '<rect width="100%" height="100%" fill="white"/>',
           '<g font-family="Arial,sans-serif" font-size="13" fill="#18324a">',
           f'<text x="92" y="29" font-size="18">{name} (model units)</text>',
           '<text x="92" y="446">Case number in CSV order. Gaps indicate missing results.</text>']
    for n in range(6):
        y = 65 + 64*n
        svg.append(f'<path d="M92 {y}h900" stroke="#dae2ea"/>')
        svg.append(f'<text x="86" y="{y+5}" text-anchor="end">{high-n*(high-low)/5:.5g}</text>')
    for k, color in zip(columns, ("#004488","#dd5533","#009966","#8e43a6")):
        svg.append(f'<text x="{510+columns.index(k)*120}" y="29" fill="{color}">{k}</text>')
        previous = None
        for n, (case, row) in enumerate(zip(plan["rows"], rows, strict=True)):
            x = 92 + 900*n/(len(rows)-1) if len(rows)>1 else 542
            if k == columns[0] and (n == 0 or (n+1) % math.ceil(len(rows)/10) == 0):
                svg.append(f'<text x="{x:.2f}" y="407" text-anchor="middle">{n+1}</text>')
            if "values" not in row:
                previous = None
                continue
            value = row["values"][k]
            y = 65+320*(high-value)/(high-low)
            if previous:
                svg.append(f'<path d="M{previous}L{x:.2f} {y:.2f}" stroke="{color}" stroke-width="2"/>')
            previous = f"{x:.2f} {y:.2f}"
            svg.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="3" fill="{color}">'
                       f'<title>{case["id"]} {k} {value:.9g}</title></circle>')
    return "\n".join([*svg, "</g></svg>"])


def publish(output, plan, rows):
    name = plan["recipe"]
    filename, columns = REPORTS[name]
    counts = dict(Counter(r["status"] for r in rows))
    status = ("paused" if counts.get("pending") else "failed" if counts.get("failed") else
              "succeeded" if plan["engine"] else "checked")
    base = dict(recipe=name, profile=plan["profile"], mode=plan["mode"], plan_sha256=fingerprint(plan),
                model_sha256=plan["model_sha256"], definition_sha256=plan["source"]["definition"]["sha256"],
                template_sha256=plan["source"]["template"]["sha256"],
                file_version=(plan["engine"] or {}).get("file_version"),
                exe_sha256=(plan["engine"] or {}).get("sha256"))
    buffer = io.StringIO()
    keys = ["id", *plan["rows"][0]["parameters"], "status", *columns, "job_id", "artifact",
            "artifact_sha256", "bundle_sha256", *base]
    writer = csv.DictWriter(buffer, fieldnames=keys)
    writer.writeheader()
    for case, row in zip(plan["rows"], rows, strict=True):
        job = row.get("job_id")
        writer.writerow(dict(id=case["id"], **case["parameters"], status=row["status"],
                             **row.get("values", {}), job_id=job,
                             artifact=f"work/jobs/{job}/{filename}" if "values" in row else "",
                             artifact_sha256=row.get("files",{}).get(filename),
                             bundle_sha256=row.get("bundle_sha256"), **base))
    outputs = {}
    for path, text in (("summary.csv", buffer.getvalue()), ("comparison.svg", plot(plan, rows))):
        with tempfile.NamedTemporaryFile(dir=output, delete=False) as stream:
            tmp = Path(stream.name)
            stream.write(text.encode())
        tmp.replace(output / path)
        outputs[path] = digest(output/path)
    summary = dict(status=status, counts=counts, units="as_stored", **base, files=outputs,
                   state_sha256=digest(output / "state.json"))
    atomic_json(output / "summary.json", summary)
    return summary


async def run(model, recipe, cases, output, *, profile="compact", executable=None,
              launch_mode="c", resume=False, stop_after=None):
    require(stop_after is None or type(stop_after) is int and 1 <= stop_after <= 50, "Bad stop count")
    roots = tuple(Path(v) for v in os.getenv("LSPP_ALLOWED_ROOTS", "").split(os.pathsep) if v)
    for source in (model, cases):
        root_guard(roots or (source.absolute().parent,))(source.absolute())
    model, cases = model.resolve(strict=True), cases.resolve(strict=True)
    if executable:
        root_guard((executable.absolute().parent,))(executable.absolute())
        executable = executable.resolve(strict=True)
    plan = identify(model, cases, recipe, profile, executable, launch_mode)
    root_guard((output.absolute().parent,))(output.absolute())
    output = output.resolve()
    if not resume:
        output.mkdir(parents=True, exist_ok=False)
    work = output / "work"
    snapshot = work / "model.k"
    state_file = output / "state.json"
    lock = output / ".sweep.lock"
    root_guard((output,))(lock)
    with exclusive(lock):
        if resume:
            data = read_json(output, state_file)
            require(data["sha256"] == fingerprint(data["state"]) and data["state"]["plan"] == plan,
                    "Checkpoint or inputs changed")
            rows = data["state"]["rows"]
        else:
            work.mkdir()
            shutil.copyfile(model, snapshot)
            rows = [dict(status="pending") for _ in plan["rows"]]

        def save():
            state = dict(plan=plan, rows=rows)
            atomic_json(state_file, dict(state=state, sha256=fingerprint(state)))

        check_inputs(plan, checked(output, snapshot))
        restore(plan, snapshot, rows)
        save()
        if any(r["status"] == "pending" for r in rows):
            async with connect(work, profile, executable) as session:
                ids = await mesh.discover(session, profile, {recipe: plan["rows"][0]["parameters"]})
                require(ids[recipe] == plan["source"], "Discovery changed")

                async def worker(i):
                    case = plan["rows"][i]
                    params = case["parameters"]
                    check_inputs(plan, checked(output, snapshot))
                    geometry(snapshot, recipe, params)
                    if not executable:
                        return dict(status="checked")
                    before = job_ids(work)
                    rows[i] = dict(status="running", before=sorted(before))
                    save()
                    raw = await call(session, profile, "run_recipe", recipe=recipe, parameters=params,
                                     model=str(snapshot), file_type="keyword", launch_mode=launch_mode)
                    job_id = raw.get("job_id")
                    if not re.fullmatch("[0-9a-f]{32}", job_id or "") or job_id in before:
                        raise ValueError("Missing or reused execution job")
                    try:
                        return verified(plan, snapshot, case, job_id, raw)
                    except (ValueError, KeyError, TypeError, OSError, csv.Error, IndexError) as exc:
                        return dict(status="failed", job_id=job_id, error=str(exc)[:300])

                with stop_request() as paused:
                    await dispatch(rows, worker, save, stop_after=stop_after, paused=paused)
        check_inputs(plan, checked(output, snapshot))
        if executable:
            require(digest(executable) == plan["engine"]["sha256"], "Executable changed")
        return publish(output, plan, rows)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("model", "cases", "output"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--recipe", required=True, choices=REPORTS)
    parser.add_argument("--profile", choices=("full", "compact"), default="compact")
    parser.add_argument("--launch-mode", choices=("c", "runc"), default="c")
    parser.add_argument("--native-executable", type=Path, dest="executable")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--stop-after", type=int, help="Pause after this many new cases")
    result = asyncio.run(run(**vars(parser.parse_args(argv))))
    print(json.dumps(result, indent=2))
    return int(bool(result["counts"].get("failed")))


if __name__ == "__main__":
    raise SystemExit(main())
