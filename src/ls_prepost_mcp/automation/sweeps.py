"""A09. Bounded keyword studies with isolated jobs and durable per-case receipts."""

import csv
import hashlib
import io
import math
import os
import re
from collections import Counter
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from typing import Literal

import numpy as np
from pydantic import StrictInt

from ..core.contracts import JobResult
from ..domain.model import KeywordDeck, geometry
from ..domain.model.access import confined, root_guard
from ..domain.model.persist import atomic_write
from ..jobs import atomic_json, now
from ..native.versions import require_capability
from ..programs import render
from . import velocity_sweep
from .recipes import ROOT, _check_recipe_mode, load_recipe, validate_parameters
from .sweep_receipts import _digest, _hash, _owned, _read, _require

IDS = ("start_id", "end_id")
COLUMNS = ("dx", "dy", "dz", "distance")
RECIPE = ROOT / "node_distance" / "recipe.yaml"


@contextmanager
def _exclusive(directory):
    # Kernel lock is released on process death. No stale-lock expiry or PID guesses.
    with _owned(directory, directory / ".lock").open("a+b") as stream:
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
            raise ValueError("Another worker owns this sweep") from exc
        yield


def _prepare(service, model, cases, backend, recipe, launch_mode):
    _require(recipe in ("node_distance", velocity_sweep.RECIPE) and backend in ("keyword", "lsprepost"), "Unknown recipe or backend")
    _require(launch_mode == "c" or backend == "lsprepost" and launch_mode == "runc", "Invalid launch mode")
    _require(isinstance(cases, list) and 1 <= len(cases) <= 50, "Supply 1..50 cases")
    seen = set()
    for case in cases:
        _require(isinstance(case, dict) and set(case) == {"id", "parameters"}
                 and isinstance(case["id"], str) and re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,47}", case["id"])
                 and case["id"].lower() not in seen, "Case IDs must be unique ASCII identifiers")
        seen.add(case["id"].lower())
    if recipe == velocity_sweep.RECIPE:
        plan, files = velocity_sweep.prepare(service, model, cases, backend, launch_mode)
        return plan, files, None, None
    spec, template, _, source = load_recipe(RECIPE)
    for case in cases:
        validate_parameters(spec.parameters, case["parameters"])
    path = service.settings.input_path(model)
    _require(path.suffix.lower() in (".k", ".key", ".dyn") and 0 < path.stat().st_size <= 16 * 1024**2,
             "Expected a flat keyword model up to 16 MiB")
    service.settings.check_keyword_includes(path, max_references=0)
    with confined(root_guard((path.parent,))):
        deck = KeywordDeck.load(path, max_references=0)
        blocks = deck.blocks("*NODE*")
        _require(not deck.includes and not deck.warnings and len(deck.files) == 1
                 and all(b.name == "*NODE" for b in blocks), "Expected a flat deck with plain *NODE blocks")
        count = sum(bool(line.strip()) for b in blocks for _, line in b.data())
        _require(2 <= count <= 1_000_000, "Expected 2..1000000 nodes")
        ids, xyz = geometry.nodes(deck)
    _require(count == len(ids) == len(np.unique(ids)) and (ids > 0).all() and np.isfinite(xyz).all(),
             "Duplicate, skipped or invalid nodes")
    wanted = {n for case in cases for n in case["parameters"].values()}
    nodes = {int(n): point.tolist() for n, point in zip(ids, xyz, strict=True) if n in wanted}
    raw = deck.main.original
    engine = None
    if backend == "lsprepost":
        exe = service.settings.native_executable()
        installed = require_capability(exe, "batch")
        _check_recipe_mode(spec, installed, launch_mode)
        engine = dict(path=str(exe), sha256=_digest(exe), profile=installed)
    plan = dict(schema=1, recipe=recipe, backend=backend, cases=cases, model=str(path),
                model_sha256=hashlib.sha256(raw).hexdigest(), nodes=count, source=source,
                engine=engine, launch_mode=launch_mode)
    return plan, raw, nodes, template


def _reference(nodes, params):
    start, end = (params[key] for key in IDS)
    _require(start != end and start in nodes and end in nodes, "Expected two distinct existing node IDs")
    a, b = nodes[start], nodes[end]
    values = [y - x for x, y in zip(a, b, strict=True)] + [math.dist(a, b)]
    _require(all(map(math.isfinite, values)), "Non-finite keyword geometry")
    return values


def _csv(rows):
    stream = io.StringIO()
    csv.writer(stream).writerows(rows)
    return stream.getvalue().encode("utf8")


def _distance_csv(params, expected):
    return _csv([[*IDS, *COLUMNS], [*(params[key] for key in IDS), *expected]])


def _measurement(root, path, params, expected, native):
    _owned(root, path)
    artifact = path.relative_to(root).as_posix()
    _require(path.is_file(), f"Missing measurement in {artifact}")
    with path.open("rb") as stream:
        raw = stream.read(4097)
    _require(0 < len(raw) <= 4096, f"Missing or excessive measurement in {artifact}")
    # A quoted newline must never join two fragments into a plausible ID or value.
    _require(len(raw.splitlines()) == 2, f"Expected two physical CSV lines in {artifact}")
    if not native:
        # The host writer is deterministic even if it died before persisting case.json.
        _require(raw == _distance_csv(params, expected), f"Unexpected host measurement bytes in {artifact}")
    try:
        header, row = csv.reader(io.StringIO(raw.decode("ascii"), newline=""), strict=True)
    except (ValueError, csv.Error) as exc:
        raise ValueError(f"Expected one ASCII CSV header and one data row in {artifact}") from exc
    _require(header == [*IDS, *COLUMNS] and len(row) == len(header) and row[:2] == [str(params[key]) for key in IDS],
             f"Measurement columns or IDs changed in {artifact}")
    _require(all("_" not in x for x in row[2:]), f"Invalid numeric measurement in {artifact}")
    try:
        values = list(map(float, row[2:]))
    except ValueError as exc:
        raise ValueError(f"Non-numeric measurement in {artifact}") from exc
    _require(all(math.isclose(x, y, rel_tol=1e-6 if native else 0)
                 for x, y in zip(values, expected, strict=True)), f"Measurement differs from keyword geometry in {artifact}")
    return dict(artifact=artifact, sha256=hashlib.sha256(raw).hexdigest(),
                values=dict(zip(COLUMNS, values, strict=True)))


def _check_native_chain(root, job, record, raw):
    """Check the engine and script receipts even if the parent died before recording their hashes."""
    engine = _read(root, job / "engine-result.json")
    result = JobResult.model_validate(engine)
    _require(result.job_id == job.name and result.operation == "execute_native_program"
             and result.backend == "lsprepost" and result.stage == "execution"
             and result.status in ("unverified", "succeeded") and result.error is None
             and result.check_status not in ("failed", "missing", "invalid")
             and _hash(engine) == _hash(record["engine_result"])
             and _hash(record["process"]) == _hash(dict(engine["data"], engine_status=result.status,
                                                        engine_error=result.error)),
             "Native process and engine receipt mismatch")
    # The bundled node_distance recipe adds only its own identity to run_script data.
    data = {key: value for key, value in raw["data"].items() if key != "recipe"}
    script = _read(root, job / "script-result.json")
    _require(_hash(script) == _hash(dict(raw, operation="run_script", data=data))
             and data["diagnostics"] == [] and data["native_echo"]["errors"] == []
             and data["native_echo"]["decoding_lossy"] is False, "Native script or diagnostic mismatch")


def _verify_native(case_dir, plan, params, template, response):
    """Bind a child completion to the exact input, launch, rendered program and output."""
    root = case_dir.parent
    jobs = _owned(root, case_dir / "jobs")
    candidates = [_owned(root, p) for p in jobs.iterdir() if re.fullmatch("[a-f0-9]{32}", p.name)]
    receipts = [p for p in candidates if _owned(root, p / "recipe-result.json").is_file()]
    _require(len(candidates) == 2 and len(receipts) == 1,
             "Interrupted dispatch lacks a unique completion receipt; refusing replay")
    job, = receipts
    prepared, = [p for p in candidates if p != job]
    raw = _read(root, job / "recipe-result.json")
    result = JobResult.model_validate(raw)
    _require((response is None or _hash(raw) == _hash(response)) and result.operation == "run_recipe"
             and result.job_id == job.name and result.backend == "lsprepost" and result.stage == "execution"
             and result.status == "succeeded", f"Unverified native completion: {result.error}")
    record = _read(root, job / "job.json")
    _check_native_chain(root, job, record, raw)
    process, engine = record["process"], plan["engine"]
    model, = record["inputs"]
    _require(record["action"] == "execute_native_program" and record["job_id"] == job.name
             and record["status"] == "succeeded" and record["native_channel"] == "scl"
             and process["launch_mode"] == plan["launch_mode"]
             and type(process["pid"]) is int and process["pid"] > 0
             and type(process["returncode"]) is int and process["returncode"] == 0
             and process["graphics"] is False and process["timed_out"] is False and process["diagnostics"] == []
             and Path(process["argv"][0]) == Path(engine["path"])
             and process["capabilities"] == engine["profile"]
             and Path(model["path"]) == root / "model.k" and model["sha256"] == plan["model_sha256"]
             == _digest(_owned(root, job / "input_data")), "Native process or model mismatch")
    data, identity = result.data, plan["source"]
    recipe = data["recipe"]
    program = render(template, params)
    # native.commands.write_scl emits LF even on a CRLF checkout. The request stays byte-exact.
    compiled = program.replace("\r\n", "\n").replace("\r", "\n").encode("utf8")
    bundle = hashlib.sha256(compiled).hexdigest()
    preparation = _read(root, prepared / "job.json")
    contract = _read(root, prepared / "contract.json")
    _require(preparation["action"] == "prepare_native_program" and preparation["status"] == "prepared"
             and preparation["job_id"] == prepared.name == record["parameters"]["prepared_job_id"]
             and _hash(preparation["data"]) == _hash(dict(contract, rendered_source=program))
             and _hash(contract) == _hash(_read(root, job / "contract.json"))
             and contract["language"] == record["parameters"]["language"] == "scl"
             and contract["program"] == "program.scl" and contract["dependencies"] == []
             and contract["outputs"] == [{"name": "distance.csv", "kind": "csv"}]
             and contract["sha256"] == contract["source_sha256"] == bundle
             == _digest(_owned(root, prepared / "program.scl")), "Native preparation mismatch")
    _require(data["context"] == "batch" and data["language"] == "scl" and data["counts"]["nodes"] == plan["nodes"]
             and data["declared_contract_verified"] is True and data["requested_source"] == program
             and bundle == data["bundle_sha256"] == record["parameters"]["sha256"]
             == _digest(_owned(root, job / "program.scl"))
             and recipe["id"] == plan["recipe"] and recipe["origin"] == "bundled"
             and _hash(recipe["parameters"]) == _hash(params) and recipe["installed_profile"] == engine["profile"]
             and recipe["source"] == identity["definition"]
             and recipe["template_sha256"] == identity["template"]["sha256"], "Native recipe mismatch")
    path = _owned(root, job / "distance.csv")
    artifact, = result.artifacts
    _require(artifact.kind == "csv" and artifact.verification == "verified" and Path(artifact.path) == path
             and artifact.size_bytes == path.stat().st_size <= 4096 and artifact.sha256 == _digest(path),
             "Native artifact mismatch")
    return path, dict(job_id=job.name, pid=process["pid"], bundle_sha256=bundle,
                      job_sha256=_digest(job / "job.json"), receipt_sha256=_digest(job / "recipe-result.json"))


def _checked_result(case_dir, plan, params, expected, template, response=None):
    native = plan["backend"] == "lsprepost"
    path, details = case_dir / "distance.csv", {}
    if native:
        path, details = _verify_native(case_dir, plan, params, template, response)
    measured = _measurement(case_dir.parent, path, params, expected, native)
    return dict(status="succeeded", **measured, **details)


def _evaluate(service, case_dir, plan, params, nodes, template, *, recover):
    if plan["recipe"] == velocity_sweep.RECIPE:
        return velocity_sweep.evaluate(service, case_dir, plan, params, recover=recover)
    directory = case_dir.parent
    response = None
    expected = _reference(nodes, params)
    if not recover:
        if plan["backend"] == "lsprepost":
            model = _owned(directory, directory / "model.k")
            _require(_digest(model) == plan["model_sha256"], "Frozen model changed")
            _require(load_recipe(RECIPE)[3] == plan["source"], "Recipe changed")
            child = type(service)(replace(service.settings, workspace=case_dir, allowed_roots=(directory,)))
            response = child.run_recipe(plan["recipe"], parameters=params, model=str(model),
                                        launch_mode=plan["launch_mode"])
        else:
            atomic_write(case_dir / "distance.csv", _distance_csv(params, expected))
    return _checked_result(case_dir, plan, params, expected, template, response)


def _dispatch(service, directory, plan, nodes, template, rows, pending, workers):
    """Bound claims to the worker count. Drain started cases and leave the rest resumable."""
    if not pending:
        return
    waiting = iter(pending)
    active = {}
    pool = ThreadPoolExecutor(max_workers=workers)
    try:
        while True:
            while len(active) < workers:
                index = next(waiting, None)
                if index is None:
                    break
                future = pool.submit(_case, service, directory, plan, nodes, template, index)
                active[future] = index
            if not active:
                return
            completed, _ = wait(active, return_when=FIRST_COMPLETED)
            for future in completed:
                rows[active.pop(future)] = future.result()
    finally:
        # Hold the sweep lock while in-flight writes finish, even on KeyboardInterrupt.
        pool.shutdown(wait=True, cancel_futures=True)


def _case(service, directory, plan, nodes, template, index, *, recover=False):
    """A directory is an exclusive dispatch claim. Never resubmit an existing one."""
    case_dir = _owned(directory, directory / f"c{index:02}")
    if not recover:
        case_dir.mkdir()
    case = plan["cases"][index]
    params = case["parameters"]
    try:
        result = _evaluate(service, case_dir, plan, params, nodes, template, recover=recover)
    except Exception as exc:
        message = f"{type(exc).__name__}: {exc}"[:500]
        if recover:
            message = "Uncertain dispatch; no automatic replay. " + message
        result = dict(status="failed", error=message)
    row = dict(**case, **result)
    atomic_json(_owned(directory, case_dir / "case.json"), row)
    return row


def _status(counts, total):
    return ("succeeded" if counts.get("succeeded") == total else
            "failed" if counts.get("failed") == total else "partial")


def _checkpoint(manifest, plan, directory):
    """A published terminal case must have a receipt. Pending cases may now have one too."""
    if manifest.get("status") == "created":
        _require(set(manifest) == {"action", "job_id", "status", "created_at", "parameters", "artifacts", "warnings"}
                 and manifest["artifacts"] == manifest["warnings"] == [], "Invalid initial sweep checkpoint")
        return {}
    data, saved = manifest.get("data"), manifest.get("receipts")
    _require(isinstance(data, dict) and data.get("plan_sha256") == _hash(plan)
             and manifest.get("operation") == "run_sweep" and manifest.get("backend") == plan["backend"]
             and data.get("directory") == str(directory) and data.get("recipe") == plan["recipe"]
             and data.get("model_sha256") == plan["model_sha256"]
             and "engine" in data and _hash(data["engine"]) == _hash(plan["engine"])
             and isinstance(saved, dict), "Incomplete sweep checkpoint")
    rows = data.get("cases")
    _require(isinstance(rows, list) and len(rows) == len(plan["cases"]), "Incomplete sweep checkpoint rows")
    committed, counts = {}, Counter()
    for i, (case, row) in enumerate(zip(plan["cases"], rows, strict=True)):
        _require(isinstance(row, dict) and row.get("status") in ("succeeded", "failed", "pending")
                 and _hash({k: row.get(k) for k in case}) == _hash(case), "Invalid sweep checkpoint row")
        counts[row["status"]] += 1
        if row["status"] == "pending":
            _require(row == dict(**case, status="pending"), "Invalid pending checkpoint row")
        else:
            _require(str(i) in saved, "Missing terminal checkpoint receipt")
            committed[i] = saved[str(i)], row
    _require(len(saved) == len(committed) and _hash(data.get("counts")) == _hash(dict(counts))
             and manifest.get("status") == _status(counts, len(rows)), "Inconsistent sweep checkpoint")
    return committed


def _validate_terminal(service, case_dir, plan, nodes, template, case, row):
    _require(isinstance(row, dict), "Invalid sweep case receipt")
    if row.get("status") == "succeeded":
        details = _evaluate(service, case_dir, plan, case["parameters"], nodes, template, recover=True)
        _require(_hash(row) == _hash(dict(**case, **details)), "Completed case changed")
    else:
        _require(row.get("status") == "failed" and isinstance(row.get("error"), str)
                 and _hash(row) == _hash(dict(**case, status="failed", error=row["error"])),
                 "Invalid terminal case")


def _restore(service, directory, plan, nodes, template, manifest):
    committed = _checkpoint(manifest, plan, directory)
    recover = []
    rows = []
    for i, case in enumerate(plan["cases"]):
        case_dir = _owned(directory, directory / f"c{i:02}")
        receipt = _owned(directory, case_dir / "case.json")
        location = f"Sweep case {case['id']} ({case_dir.name}/case.json)"
        if i in committed:
            _require(receipt.is_file() and _digest(receipt) == committed[i][0], f"{location}: Completed receipt changed")
        if receipt.is_file():
            try:
                row = _read(directory, receipt)
                if i in committed:
                    _require(_hash(row) == _hash(committed[i][1]), "Receipt differs from published checkpoint")
                _validate_terminal(service, case_dir, plan, nodes, template, case, row)
            except (ValueError, TypeError, KeyError, csv.Error) as exc:
                raise ValueError(f"{location} failed verification on resume: {exc}") from exc
        else:
            if case_dir.exists():
                _require(case_dir.is_dir(), "Invalid sweep case directory")
                recover.append(i)
            row = dict(**case, status="pending")
        rows.append(row)
    # Validate prior outputs before writing orphan receipts or starting new work.
    aggregates, interrupted = _prior_aggregates(directory, manifest, plan, rows)
    if interrupted and any(row["status"] == "pending" for row in rows):
        # Finish the verified publication before advancing the receipt set. A
        # second crash must not strand a third, unrecognizable aggregate version.
        receipts = _final_receipts(service, directory, manifest, plan, rows, nodes, template)
        _, manifest, aggregates = _publish(directory, manifest, plan, rows, receipts, aggregates)
    for i in recover:
        rows[i] = _case(service, directory, plan, nodes, template, i, recover=True)
    return rows, aggregates, manifest


def _plot(rows, *, velocity=False):
    column = "written_vz" if velocity else "distance"
    label = "Initial Z velocity" if velocity else "Node distance"
    values = [row["values"][column] for row in rows if row["status"] == "succeeded"]
    bottom = min([0, *values])
    top = max([0, *values])
    if top == bottom:
        top = 1
    scale = max(abs(bottom), abs(top))
    parts = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 920 360">',
             '<rect width="920" height="360" fill="white"/>',
             '<g font-family="sans-serif" font-size="13" fill="#18324a">',
             f'<text x="100" y="26" font-size="17">{label} (model units)</text>',
             '<text x="100" y="344">Case number in input order. Gaps indicate missing results.</text>']
    for tick in range(5):
        y = 286 - 58 * tick
        parts.append(f'<path d="M100 {y}h780" stroke="#dce4ea"/>')
        level = bottom * (1 - tick / 4) + top * (tick / 4)
        parts.append(f'<text x="94" y="{y+4}" text-anchor="end">{level:.5g}</text>')
    previous = None
    for i, row in enumerate(rows):
        x = 100 + 780 * i / (len(rows)-1) if len(rows) > 1 else 490
        if i == 0 or (i+1) % math.ceil(len(rows)/10) == 0:
            parts.append(f'<text x="{x:.2f}" y="310" text-anchor="middle">{i+1}</text>')
        if row["status"] != "succeeded":
            previous = None
            continue
        value = row["values"][column]
        fraction = (value / scale - bottom / scale) / (top / scale - bottom / scale)
        y = 286 - 232 * fraction
        if previous:
            parts.append(f'<path d="M{previous}L{x:.2f} {y:.2f}" stroke="#01746c" stroke-width="2"/>')
        previous = f"{x:.2f} {y:.2f}"
        parts.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="3" fill="#01746c">'
                     f'<title>{row["id"]} {value:.9g}</title></circle>')
    return "\n".join([*parts, "</g></svg>"]).encode("ascii")


def _final_receipts(service, directory, manifest, plan, rows, nodes, template):
    """Recheck completed outputs after all workers stop, without repairing or dispatching anything."""
    previous = manifest.get("receipts", {})
    verified = {}
    for i, (case, row) in enumerate(zip(plan["cases"], rows, strict=True)):
        if row["status"] == "pending":
            continue
        try:
            receipt = _owned(directory, directory / f"c{i:02}" / "case.json")
            _require(receipt.is_file() and receipt.stat().st_size <= 8 * 1024**2, "Missing or excessive receipt")
            digest = _digest(receipt)
            _require(previous.get(str(i), digest) == digest, "Published receipt changed")
            _require(_hash(_read(directory, receipt)) == _hash(row), "Receipt differs from worker result")
            _validate_terminal(service, receipt.parent, plan, nodes, template, case, row)
            _require(_digest(receipt) == digest, "Receipt changed during readback")
        except (ValueError, OSError, TypeError, KeyError, csv.Error) as exc:
            raise ValueError(f"Sweep case {case['id']} failed verification before publication: {exc}") from exc
        verified[str(i)] = digest
    _require(_hash(_read(directory, directory / "job.json")) == _hash(manifest),
             "Sweep checkpoint changed before publication")
    return verified


def _publication_files(directory, plan, rows, receipts):
    """Only the receipts, input snapshots and files referenced by terminal rows."""
    velocity = plan["recipe"] == velocity_sweep.RECIPE
    if velocity:
        for name, digest in plan["files"].items():
            yield directory / "inputs" / name, digest
    else:
        yield directory / "model.k", plan["model_sha256"]
    for i, row in enumerate(rows):
        if row["status"] == "pending":
            continue
        case = directory / f"c{i:02}"
        yield case / "case.json", receipts[str(i)]
        if row["status"] != "succeeded":
            continue
        if velocity:
            folder = (directory / row["artifact"]).parent
            for name, digest in plan["files"].items():
                path = folder / name
                yield path, row["edited_sha256"] if path == directory / row["edited_file"] else digest
        else:
            yield directory / row["artifact"], row["sha256"]
        if "job_id" in row:
            job = case / "jobs" / row["job_id"]
            yield job / "job.json", row["job_sha256"]
            if not velocity:
                yield job / "input_data", plan["model_sha256"]
                yield job / "recipe-result.json", row["receipt_sha256"]
                yield job / "program.scl", row["bundle_sha256"]


def _stamp(path):
    stat = path.stat()
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns


def _check_products(directory, plan, rows, receipts):
    checked = {}
    for path, digest in _publication_files(directory, plan, rows, receipts):
        relative = path.relative_to(directory)
        name = relative.parts[0]
        prefix = f"Sweep case {rows[int(name[1:])]['id']}: " if re.fullmatch(r"c\d\d", name) else ""
        message = f"{prefix}{relative.as_posix()} changed before publication"
        try:
            stamp = _stamp(_owned(directory, path))
            _require(stamp[2] <= 16 * 1024**2 and _digest(path) == digest and _stamp(path) == stamp, message)
        except OSError as exc:
            raise ValueError(message) from exc
        checked[path] = stamp, message
    return checked


def _check_source_files(plan, checked):
    """Recheck the caller's originals after writing aggregates, including nested velocity inputs."""
    source = Path(plan["model"])
    files = plan["files"] if plan["recipe"] == velocity_sweep.RECIPE else {source.name: plan["model_sha256"]}
    for name, digest in files.items():
        message = f"Sweep source {name} changed before publication"
        try:
            path = _owned(source.parent, source.parent / name)
            stamp = _stamp(path)
            valid = path.is_file() and stamp[2] <= 16 * 1024**2 and _digest(path) == digest
        except (OSError, ValueError) as exc:
            raise ValueError(message) from exc
        _require(valid, message)
        checked[path] = stamp, message


def _matches(path, data):
    return path.is_file() and path.stat().st_size == len(data) and path.read_bytes() == data


def _rollback(directory, manifest, written, products, error):
    # Never overwrite another writer's revision or undo a completed manifest.
    try:
        if not written or _hash(_read(directory, directory / "job.json")) != _hash(manifest):
            return
    except (ValueError, OSError) as exc:
        error.add_note(f"Sweep rollback could not confirm the previous checkpoint: {exc}")
        return
    for path, prior in reversed(written):
        try:
            if not _matches(_owned(directory, path), products[path]):
                continue
            if prior is None:
                path.unlink()
            else:
                previous, times = prior
                atomic_write(path, previous)
                os.utime(path, ns=times)
        except (ValueError, OSError) as exc:
            error.add_note(f"Sweep aggregate rollback failed for {path.name}: {exc}")


def _commit(directory, plan, rows, receipts, products, manifest, replacement, aggregates):
    """One bounded digest pass, then a metadata check before the manifest commit.

    The sweep lock serializes our writers. External writers can still change a file
    after its last check. An abrupt process exit can leave uncommitted aggregates.
    """
    checkpoint = directory / "job.json"
    changes = {}
    for path, raw in products.items():
        prior = previous = None
        if path.exists():
            info = path.stat()
            _require(path.is_file() and info.st_size <= 8 * 1024**2, "Invalid sweep aggregate")
            previous = path.read_bytes()
            prior = (previous, (info.st_atime_ns, info.st_mtime_ns))
        _require(previous == aggregates[path], f"Sweep aggregate {path.name} changed during dispatch")
        if previous != raw:
            changes[path] = prior

    checked = _check_products(directory, plan, rows, receipts)
    _require(_hash(_read(directory, checkpoint)) == _hash(manifest), "Sweep checkpoint changed before publication")
    written = []
    try:
        for path, prior in changes.items():
            _owned(directory, path)
            _require(not path.exists() if prior is None else _matches(path, prior[0]),
                     f"Sweep aggregate {path.name} changed before publication")
            written.append((path, prior))
            atomic_write(path, products[path])
        _check_source_files(plan, checked)
        for path, raw in products.items():
            _require(_matches(_owned(directory, path), raw), "Sweep artifact readback failed")
        for path, (stamp, message) in checked.items():
            _require(path.is_file() and _stamp(path) == stamp, message)
        _require(_hash(_read(directory, checkpoint)) == _hash(manifest), "Sweep checkpoint changed before publication")
        if replacement is not None:
            atomic_json(checkpoint, replacement)
    except BaseException as error:
        _rollback(directory, manifest, written, products, error)
        raise


def _aggregate_products(directory, plan, rows):
    velocity = plan["recipe"] == velocity_sweep.RECIPE
    columns = (["part_id", "vz", "status", "written_vz", "edited_file", "line", "edited_sha256", "files_sha256"]
               if velocity else [*IDS, "status", *COLUMNS])
    keys = ["id", *columns, "job_id", "artifact", "sha256", "model_sha256", "plan_sha256"]
    if plan.get("summary_schema") == 2:
        keys.append("error")
    plan_hash = _hash(plan)
    summary = [keys]
    for row in rows:
        fields = dict(**row, **row["parameters"], **row.get("values", {}),
                      model_sha256=plan["model_sha256"], plan_sha256=plan_hash)
        # A recovered failure can contain text from a pre-existing receipt.
        # Keep spreadsheet programs from evaluating that cell as a formula.
        error = fields.get("error", "")
        if error.lstrip().startswith(("=", "+", "-", "@")):
            fields["error"] = "'" + error
        summary.append([fields.get(k, "") for k in keys])
    artifacts = []
    products = {}
    chart = "velocity.svg" if velocity else "distance.svg"
    for name, content, kind in (("summary.csv", _csv(summary), "csv"), (chart, _plot(rows, velocity=velocity), "svg")):
        path = _owned(directory, directory / name)
        products[path] = content
        artifacts.append(dict(path=str(path), kind=kind, size_bytes=len(content), sha256=hashlib.sha256(content).hexdigest(),
                              verification="verified", metadata={}))
    return products, artifacts


def _prior_aggregates(directory, manifest, plan, rows):
    """Accept only committed bytes or a crash between aggregate writes and job.json.

    Case receipts precede aggregate writes. The only other defensible version can
    therefore be reconstructed from the validated newer receipts, without dispatch.
    """
    published = manifest["status"] != "created"
    previous = manifest["data"]["cases"] if published else rows
    expected, artifacts = _aggregate_products(directory, plan, previous)
    if published:
        _require(_hash(manifest.get("artifacts")) == _hash(artifacts), "Invalid sweep aggregate checkpoint")
    staged = None
    saved = {}
    for path, content in expected.items():
        if not path.exists():
            _require(not published, f"Missing sweep aggregate {path.name}")
            saved[path] = None
            continue
        _require(path.is_file() and path.stat().st_size <= 8 * 1024**2, f"Invalid sweep aggregate {path.name}")
        saved[path] = path.read_bytes()
        if published and saved[path] == content:
            continue
        if staged is None:
            staged = _aggregate_products(directory, plan, rows)[0] if published else expected
        _require(any(row["status"] != "pending" for row in rows) and saved[path] == staged[path],
                 f"Sweep aggregate {path.name} differs from committed or recovered results")
    return saved, staged is not None


def _publish(directory, manifest, plan, rows, receipts, aggregates):
    velocity = plan["recipe"] == velocity_sweep.RECIPE
    plan_hash = _hash(plan)
    products, artifacts = _aggregate_products(directory, plan, rows)
    counts = dict(Counter(row["status"] for row in rows))
    status = _status(counts, len(rows))
    message = "Pending cases can be resumed. Failed and completed cases are terminal and never auto-replayed."
    result = JobResult(
        operation="run_sweep", job_id=directory.name, status=status, backend=plan["backend"],
        scope=("Prepared keyword decks with signed global Z velocities in model units. No solver or native run."
               if velocity else "Host keyword geometry only; no native execution" if plan["engine"] is None else
               "Headless SCL measurements checked against independent keyword geometry"),
        data=dict(recipe=plan["recipe"], plan_sha256=plan_hash, model_sha256=plan["model_sha256"],
                  engine=plan["engine"], counts=counts, cases=rows, directory=str(directory)),
        artifacts=artifacts, warnings=[message] if status == "partial" else [],
        error=dict(message="All sweep cases failed; inspect data.cases") if status == "failed" else None,
    ).model_dump(mode="json", exclude={"comparison_data"})
    replacement = None
    if manifest.get("receipts") != receipts or any(manifest.get(k) != v for k, v in result.items()):
        replacement = {**manifest, **result, "finished_at": now(), "receipts": receipts}
    _commit(directory, plan, rows, receipts, products, manifest, replacement, aggregates)
    return result, replacement or manifest, products


class RecipeSweepTools:
    def run_sweep(
        self,
        model: str,
        cases: list[dict],
        backend: Literal["keyword", "lsprepost"],
        recipe: Literal["node_distance", "part_velocity_z"] = "node_distance",
        workers: StrictInt = 1,
        resume_job_id: str | None = None,
        max_cases: StrictInt | None = None,
        launch_mode: Literal["c", "runc"] = "c",
    ) -> dict:
        """Run 1..50 keyword cases [{id, parameters}] in model units. For recipe=node_distance use
        {start_id,end_id} on a flat mesh with backend=keyword or lsprepost (independent headless jobs).
        For part_velocity_z use {part_id,vz} with backend=keyword and the pydyna extra. Supply signed model-unit
        velocity for an existing fixed-width global axial *INITIAL_VELOCITY_GENERATION (STYP=2). Relative plain
        INCLUDE files below the source folder are preserved. No unit conversion, session or solver. Use 1..8
        workers and max_cases to bound new dispatches. Resume with identical inputs plus resume_job_id. Terminal
        and uncertain cases are never rerun. Returns JobResult with case evidence, summary CSV and SVG."""
        _require(type(workers) is int and 1 <= workers <= 8, "workers must be 1..8")
        _require(max_cases is None or type(max_cases) is int and 1 <= max_cases <= 50, "Invalid max_cases")
        _require(self._native_context.executor is None, "Sweeps require direct execution outside sessions")
        plan, raw, nodes, template = _prepare(self, model, cases, backend, recipe, launch_mode)
        root = _owned(self.settings.workspace, self.jobs.root)
        if resume_job_id is None:
            plan["summary_schema"] = 2
            directory, _ = self.jobs.create("run_sweep", plan)
            if recipe == velocity_sweep.RECIPE:
                for name, content in raw.items():
                    snapshot = _owned(directory, directory / "inputs" / name)
                    snapshot.parent.mkdir(parents=True, exist_ok=True)
                    atomic_write(snapshot, content)
            else:
                atomic_write(directory / "model.k", raw)
        else:
            _require(isinstance(resume_job_id, str) and re.fullmatch("[a-f0-9]{32}", resume_job_id),
                     "Expected a sweep job ID")
            directory = _owned(root, root / resume_job_id)
        with _exclusive(directory):
            manifest = _read(directory, directory / "job.json")
            # Keep the exact plan and aggregate bytes for pre-column checkpoints.
            # A versioned checkpoint must match the supported format, not a user-supplied version.
            saved = manifest.get("parameters")
            if resume_job_id is not None and isinstance(saved, dict) and "summary_schema" in saved:
                plan["summary_schema"] = 2
            _require(manifest.get("action") == "run_sweep" and manifest.get("job_id") == directory.name
                     and _hash(manifest["parameters"]) == _hash(plan), "Sweep inputs or engine changed")
            if recipe == velocity_sweep.RECIPE:
                velocity_sweep.verify_inputs(directory, plan)
            else:
                snapshot = _owned(directory, directory / "model.k")
                _require(_digest(snapshot) == plan["model_sha256"], "Frozen model changed")
            rows, aggregates, manifest = _restore(self, directory, plan, nodes, template, manifest)
            pending = [i for i, row in enumerate(rows) if row["status"] == "pending"][:max_cases]
            _dispatch(self, directory, plan, nodes, template, rows, pending, workers)
            if recipe == velocity_sweep.RECIPE:
                velocity_sweep.verify_inputs(directory, plan)
                velocity_sweep.verify_inputs(directory, plan, original=True)
            else:
                _require(_digest(snapshot) == _digest(Path(plan["model"])) == plan["model_sha256"]
                         and load_recipe(RECIPE)[3] == plan["source"], "Sweep inputs changed during execution before publication")
            if plan["engine"]:
                _require(_digest(Path(plan["engine"]["path"])) == plan["engine"]["sha256"],
                         "Native executable changed during execution")
            receipts = _final_receipts(self, directory, manifest, plan, rows, nodes, template)
            return _publish(directory, manifest, plan, rows, receipts, aggregates)[0]
