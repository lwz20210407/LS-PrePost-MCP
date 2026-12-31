"""A09. Offline K-file studies. See offline_sweep.md for runnable examples."""

import argparse
import asyncio
import csv
import io
import json
import math
import os
import re
import stat
import sys
from decimal import Decimal
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path, PureWindowsPath
from tempfile import TemporaryDirectory

from mcp.shared.memory import create_connected_server_and_client_session

from examples.workflows import model_recipe_sweep as recipes
from examples.workflows import output_interval_sweep as interval
from examples.workflows import recipe_sweep as sweep
from examples.workflows import shell_design_sweep as shell
from examples.workflows.engineering_request import call, require
from examples.workflows.macro_pick import digest
from ls_prepost_mcp import model_recipes
from ls_prepost_mcp.automation.recipes import validate_parameters
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.core.validation import unit_label
from ls_prepost_mcp.domain.model import operations
from ls_prepost_mcp.domain.model.access import confined, root_guard
from ls_prepost_mcp.domain.model.includes import is_network, require_unambiguous
from ls_prepost_mcp.domain.model.persist import atomic_write
from ls_prepost_mcp.jobs import atomic_json
from ls_prepost_mcp.server import build_server

OPERATIONS = {"shell": "thickness-density", "output": "d3plot-dt"}
REPORTS = {"summary.json", "summary.csv", "comparison.svg"}
KEYWORD_COLUMNS = {"node_distance": ("start_id", "end_id"), "part_velocity_z": ("part_id", "vz")}


def direct(value, *, new=False, roots=()):
    """Reject aliases before following any path component, including the output parent."""
    require_unambiguous(value)
    require(".." not in Path(value).parts, "Parent traversal is not supported")
    path = Path(value).absolute()
    require(not is_network(str(value)) and not is_network(str(path)), "Use local paths")
    if roots:
        require(any(path.is_relative_to(base) for base in roots), "Input outside LSPP_ALLOWED_ROOTS")
    for item in [*reversed(path.parents), path]:
        if item == Path(item.anchor):
            continue
        name = item.name
        require(
            name
            and not name.endswith((" ", "."))
            and ":" not in name
            and not PureWindowsPath(name).is_reserved(),
            "Unsafe path component",
        )
        if new and item == path:
            require(not os.path.lexists(item), "Use a new output directory")
            break
        info = item.lstat()
        require(
            not stat.S_ISLNK(info.st_mode)
            and not getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT,
            "Links and junctions are not supported",
        )
    require(path.parent.is_dir() and path.resolve(strict=not new) == path, "Use direct paths")
    if roots:
        root_guard(roots)(path)
    return path


def source_files(args):
    roots = tuple(direct(p) for p in os.getenv("LSPP_ALLOWED_ROOTS", "").split(os.pathsep) if p)
    model, cases = direct(args.model, roots=roots), direct(args.cases, roots=roots)
    for path, extensions, limit in ((model, {".k", ".key", ".dyn"}, 16 * 1024**2), (cases, {".csv"}, 65536)):
        require(
            path.suffix.lower() in extensions and path.is_file() and 0 < path.stat().st_size <= limit,
            "Expected a model up to 16 MiB and a CSV up to 64 KiB"
            if args.family == "keyword"
            else "Expected a flat model up to 16 MiB and a CSV up to 64 KiB",
        )
    require(not model.samefile(cases), "Inputs must be distinct")
    return model, cases


def inputs(args):
    model, cases = source_files(args)
    output = direct(args.output, new=not args.resume)
    require(
        not output.is_relative_to(model.parent) and not cases.is_relative_to(output),
        "Keep the study outside the model folder and separate from the CSV",
    )
    return model, cases, output


def plan_for(args, model, cases, output, original, table):
    require(OPERATIONS.get(args.family) == args.operation, "Unsupported study")
    require(not recipes.deck(model).warnings, "Resolve model warnings first")
    modules = (sweep, recipes, interval, shell, operations, model_recipes)
    plan = dict(
        schema=1,
        family=args.family,
        operation=args.operation,
        backend="keyword",
        model=str(model),
        cases=str(cases),
        output=str(output),
        model_sha256=sha256(original).hexdigest(),
        cases_sha256=sha256(table).hexdigest(),
        sdk=version("ansys-dyna-core"),
        client_sha256=digest(Path(__file__)),
        implementations={m.__name__: digest(Path(m.__file__)) for m in modules},
    )
    if args.family == "shell":
        for label in (args.mass_unit, args.length_unit):
            require(re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,19}", label), "Invalid mass or length unit")
        plan.update(
            selection=shell.layout(model, args.parts),
            mass_unit=args.mass_unit,
            length_unit=args.length_unit,
            units=f"{args.mass_unit}/{args.length_unit}²",
            rows=shell.table(table),
        )
    else:
        units = unit_label(args.time_unit)
        require(units == args.time_unit and units[0].isalnum(), "Invalid time unit")
        registry, types, provider, identity = model_recipes.load_registry()
        definition = registry[interval.RECIPE]
        contract = model_recipes.describe(definition, types, provider, identity)
        model_recipes._provider_check(definition, types, provider, {})
        plan.update(
            units=units,
            definition=definition,
            contract=contract,
            field=interval.locate(original),
            rows=interval.parameter_table(table),
        )
    return plan


def edits(plan, case):
    if plan["family"] == "shell":
        return shell.edits(case, plan["selection"])
    values = validate_parameters(plan["contract"]["parameters"], interval.parameters(plan, case))
    return model_recipes._operations(plan["definition"], values)


def target(case):
    return case["output"] if "output" in case else "decks/" + case["deck"]


def verified(plan, case, original, raw):
    if plan["family"] == "shell":
        fields = shell.verify_bytes(original, raw, plan["selection"], case)
        result = dict(nominal_mass_per_area=str(Decimal(case["thickness"]) * Decimal(case["density"])))
    else:
        fields = dict(dt=interval.verify_edit(original, raw, plan["field"], case["dt"]))
        result = dict(endtim_over_dt=str(Decimal(plan["field"]["endtim"]) / Decimal(case["dt"])))
    return dict(
        id=case["id"],
        status="succeeded",
        deck=target(case),
        sha256=sha256(raw).hexdigest(),
        written=fields,
        **result,
    )


def render(output, original, changes):
    """Use only edits produced by the two fixed adapters, always on private source bytes."""
    with TemporaryDirectory(dir=output, prefix=".stage-") as folder:
        root = Path(folder)
        source = root / "model.k"
        source.write_bytes(original)
        with confined(root_guard((root,))):
            outcome = operations.edit_deck(
                str(source), changes, output_dir=str(root / "edited"), require_property_units=True
            )
        require(outcome["status"] == "succeeded", outcome.get("error", "Keyword edit failed"))
        require(outcome["written"] and all(c["exact"] for c in outcome["changes"]), "Inexact edit")
        return (root / "edited/model.k").read_bytes()


def save(output, plan, rows, prepared=None):
    state = dict(plan=plan, rows=rows, prepared=prepared)
    atomic_json(output / "state.json", dict(state=state, sha256=sweep.fingerprint(state)))


def regular(path):
    info = path.lstat()
    require(
        stat.S_ISREG(info.st_mode)
        and info.st_nlink == 1
        and not getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT,
        "Expected an ordinary unlinked study file",
    )


def restore(output, plan, original):
    """Audit the terminal prefix and recover only the next explicitly prepared publication."""
    direct(output / "decks")
    for name in REPORTS | {"state.json"}:
        if os.path.lexists(output / name):
            regular(output / name)
    journal = output / "state.json"
    require(journal.stat().st_size <= 1024**2, "Excessive checkpoint")
    data = json.loads(journal.read_bytes(), object_pairs_hook=recipes.unique)
    state = data["state"]
    require(
        data["sha256"] == sweep.fingerprint(state)
        and sweep.fingerprint(state["plan"]) == sweep.fingerprint(plan),
        "Changed inputs or checkpoint",
    )
    rows, prepared = state["rows"], state["prepared"]
    cases = plan["rows"]
    require(isinstance(rows, list) and len(rows) <= len(cases), "Invalid checkpoint length")
    expected = set()
    if prepared is not None:
        require(len(rows) < len(cases) and re.fullmatch("[0-9a-f]{64}", prepared), "Invalid pending hash")
    for case, row in zip(cases, rows):
        if row["status"] == "failed":
            require(
                set(row) == {"id", "status", "reason"}
                and row["id"] == case["id"]
                and isinstance(row["reason"], str)
                and row["reason"].startswith("Rejected: "),
                "Invalid failed row",
            )
        else:
            path = output / target(case)
            regular(path)
            require(
                path.stat().st_size == len(original)
                and verified(plan, case, original, path.read_bytes()) == row,
                "Changed deck or result",
            )
            expected.add(path.name)
    if prepared is not None:
        case = cases[len(rows)]
        path = output / target(case)
        if os.path.lexists(path):
            regular(path)
            require(path.stat().st_size == len(original) and digest(path) == prepared, "Changed pending deck")
            rows.append(verified(plan, case, original, path.read_bytes()))
            expected.add(path.name)
            prepared = None
    require({p.name for p in (output / "decks").iterdir()} == expected, "Unexpected deck in study")
    return rows, prepared


def publish(output, plan, rows):
    table = io.StringIO(newline="")
    writer = csv.writer(table, lineterminator="\n")
    shell_mode = plan["family"] == "shell"
    names = ("thickness", "density") if shell_mode else ("dt",)
    metric = "nominal_mass_per_area" if shell_mode else "endtim_over_dt"
    writer.writerow(
        [
            "id",
            "family",
            "operation",
            *names,
            "units",
            "status",
            "written",
            metric,
            "deck",
            "sha256",
            "reason",
        ]
    )
    points = []
    for i, case in enumerate(plan["rows"]):
        row = rows[i] if i < len(rows) else {"status": "pending"}
        if row["status"] == "succeeded":
            points.append((i, float(row[metric]), case["id"]))
        writer.writerow(
            [
                case["id"],
                plan["family"],
                plan["operation"],
                *(case[k] for k in names),
                plan["units"],
                row["status"],
                json.dumps(row["written"]) if "written" in row else "",
                row.get(metric),
                row.get("deck"),
                row.get("sha256"),
                row.get("reason"),
            ]
        )
    chart = recipes.chart(
        {metric: points} if points else {},
        len(plan["rows"]),
        plan["units"] if shell_mode else "ENDTIM / DT, dimensionless",
    )
    atomic_write(output / "summary.csv", table.getvalue().encode("utf8"))
    atomic_write(output / "comparison.svg", chart)
    failed, pending = len(rows) - len(points), len(plan["rows"]) - len(rows)
    summary = dict(
        status="paused" if pending else "failed" if failed else "succeeded",
        succeeded=len(points),
        failed=failed,
        pending=pending,
        native_executed=False,
        family=plan["family"],
        operation=plan["operation"],
        units=plan["units"],
        model_sha256=plan["model_sha256"],
        cases_sha256=plan["cases_sha256"],
        hashes={name: digest(output / name) for name in ("state.json", "summary.csv", "comparison.svg")},
    )
    atomic_json(output / "summary.json", summary)
    return summary


def run(args):
    model, cases, output = inputs(args)
    original, table = model.read_bytes(), cases.read_bytes()
    plan = plan_for(args, model, cases, output, original, table)

    def unchanged():
        require(
            digest(direct(model)) == plan["model_sha256"] and digest(direct(cases)) == plan["cases_sha256"],
            "Inputs changed during study",
        )

    unchanged()
    if args.resume:
        regular(output / ".lock")
        require((output / ".lock").stat().st_size == 1, "Missing study lock marker")
    else:
        output.mkdir()
    with sweep.exclusive(output / ".lock"), sweep.stop_request() as paused:
        if args.resume:
            rows, prepared = restore(output, plan, original)
        else:
            (output / "decks").mkdir()
            rows, prepared = [], None
        save(output, plan, rows, prepared)
        for case in plan["rows"][len(rows) :][: args.stop_after]:
            if paused.is_set():
                break
            unchanged()
            try:
                raw = render(output, original, edits(plan, case))
                row = verified(plan, case, original, raw)
            except ValueError as exc:
                require(prepared is None, "Previously prepared edit failed")
                row = dict(id=case["id"], status="failed", reason=f"Rejected: {exc}"[:300])
            else:
                require(prepared is None or prepared == row["sha256"], "Prepared edit changed")
                unchanged()
                direct(output / "decks")
                save(output, plan, rows, row["sha256"])
                path = output / target(case)
                atomic_write(path, raw, overwrite=False)
                require(digest(path) == row["sha256"], "Published deck changed")
            rows.append(row)
            prepared = None
            save(output, plan, rows)
        unchanged()
        # Recheck all published bytes before certifying an aggregate, including earlier rows.
        checked, pending = restore(output, plan, original)
        require(checked == rows and pending == prepared, "Checkpoint changed during study")
        return publish(output, plan, rows)


def keyword_cases(recipe, raw):
    """Convert CSV cells to the exact numeric types accepted by run_sweep."""
    columns = KEYWORD_COLUMNS[recipe]
    reader = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
    require(next(reader, []) == ["id", *columns], "Expected CSV header id," + ",".join(columns))
    cases = []
    for i, row in enumerate(reader, 2):
        require(len(row) == 3, f"Expected three cells at row {i}")
        parameters = {}
        for key, cell in zip(columns, row[1:], strict=True):
            if key == "vz":
                require(
                    re.fullmatch(r"[+-]?[0-9]{1,20}(?:\.[0-9]{1,20})?(?:[Ee][+-]?[0-9]{1,3})?", cell),
                    f"Expected signed decimal vz at row {i}",
                )
                number = Decimal(cell)
                value = float(number)
                require(
                    math.isfinite(value)
                    and number == Decimal(str(value))
                    and (not value.is_integer() or number == value),
                    f"Loss of precision in vz at row {i}",
                )
                parameters[key] = value
            else:
                require(re.fullmatch("[1-9][0-9]{0,9}", cell), f"Invalid {key} at row {i}")
                parameters[key] = int(cell)
        cases.append(dict(id=row[0], parameters=parameters))
    require(1 <= len(cases) <= 50, "Expected 1 to 50 cases")
    return cases


async def keyword_call(settings, profile, request):
    server = build_server(settings, profile)
    async with create_connected_server_and_client_session(server) as session:
        try:
            return await call(session, profile, "run_sweep", **request)
        except ValueError as exc:
            # Leave the in-memory transport normally so its task groups do not wrap tool errors.
            error = exc
    raise error


def job_directory(workspace, job_id):
    require(re.fullmatch("[a-f0-9]{32}", job_id or ""), "Expected a sweep job ID")
    return direct(workspace / "jobs" / job_id)


def checked_file(path, checksum, size=None):
    regular(direct(path))
    actual = path.stat().st_size
    require(
        actual <= 16 * 1024**2 and size in (None, actual) and digest(path) == checksum,
        "Changed sweep artifact",
    )
    return str(path)


def keyword_summary(raw, workspace, request, model_hash):
    """Bind the MCP reply to the committed job before exposing any paths to the caller."""
    result = JobResult.model_validate(raw)
    data = result.data
    require(
        result.operation == "run_sweep"
        and result.stage == "execution"
        and result.backend == "keyword"
        and data["engine"] is None
        and data["recipe"] == request["recipe"]
        and data["model_sha256"] == model_hash
        and request["resume_job_id"] in (None, result.job_id),
        "Unexpected keyword sweep response",
    )
    root = job_directory(workspace, result.job_id)
    manifest = root / "job.json"
    regular(manifest)
    require(manifest.stat().st_size <= 8 * 1024**2, "Excessive sweep manifest")
    saved = json.loads(manifest.read_bytes(), object_pairs_hook=recipes.unique)
    plan = saved["parameters"]
    require(
        str(root) == data["directory"]
        and saved["action"] == "run_sweep"
        and sweep.fingerprint({key: saved[key] for key in raw}) == sweep.fingerprint(raw)
        and sweep.fingerprint(plan) == data["plan_sha256"]
        and all(plan[key] == request[key] for key in ("recipe", "model", "cases", "backend")),
        "Sweep job differs from request or response",
    )
    velocity = data["recipe"] == "part_velocity_z"
    expected = {"csv": "summary.csv", "svg": "velocity.svg" if velocity else "distance.svg"}
    reports = {}
    for artifact in result.artifacts:
        path = root / expected[artifact.kind]
        require(
            artifact.kind not in reports
            and artifact.verification == "verified"
            and artifact.path == str(path),
            "Unexpected sweep report",
        )
        reports[artifact.kind] = checked_file(path, artifact.sha256, artifact.size_bytes)
    require(reports.keys() == expected.keys(), "Missing CSV or SVG")
    rows = []
    for i, row in enumerate(data["cases"]):
        item = dict(row)
        if row["status"] == "succeeded":
            folder = root / f"c{i:02}"
            if velocity:
                child = job_directory(folder, row["job_id"])
                checked_file(child / "job.json", row["job_sha256"])
                deck = child / "deck"
                main = deck / Path(request["model"]).name
                edited = root / row["edited_file"]
                require(edited.is_relative_to(deck), "Unexpected velocity edit path")
                item["edited_file"] = checked_file(edited, row["edited_sha256"])
            else:
                main = folder / "distance.csv"
            require(row["artifact"] == main.relative_to(root).as_posix(), "Unexpected case output")
            item["artifact"] = checked_file(main, row["sha256"])
        rows.append(item)
    return dict(
        status=result.status,
        job_id=result.job_id,
        directory=str(root),
        backend=result.backend,
        recipe=data["recipe"],
        plan_sha256=data["plan_sha256"],
        model_sha256=model_hash,
        native_executed=False,
        cases=rows,
        **reports,
        **{key: data["counts"].get(key, 0) for key in ("succeeded", "failed", "pending")},
    )


def run_keyword(args):
    model, cases = source_files(args)
    units = unit_label(args.units)
    require(units == args.units and units[0].isalnum(), "Invalid model units")
    table = cases.read_bytes()
    request = dict(
        model=str(model),
        cases=keyword_cases(args.recipe, table),
        recipe=args.recipe,
        backend="keyword",
        workers=args.workers,
        max_cases=args.max_cases,
        resume_job_id=args.resume_job_id,
    )
    try:
        workspace = direct(args.workspace)
        require(workspace.is_dir(), "Expected a workspace directory")
    except FileNotFoundError:
        workspace = direct(args.workspace, new=True)
    jobs = workspace / "jobs"
    if os.path.lexists(jobs):
        require(direct(jobs).is_dir(), "Expected a jobs directory")
    require(not any(p.is_relative_to(jobs) for p in (model, cases)), "Keep inputs outside workspace/jobs")
    # Units and exact CSV bytes belong to this client. Never change the engine's plan or receipts.
    identity = dict(units=units, cases_sha256=sha256(table).hexdigest())
    label = json.dumps(identity, sort_keys=True).encode("utf8")
    if args.resume_job_id is not None:
        marker = job_directory(workspace, args.resume_job_id) / "offline-inputs.json"
        regular(marker)
        require(marker.stat().st_size == len(label) and marker.read_bytes() == label, "Changed CSV or units")
    model_hash = digest(model)
    settings = Settings(workspace, allowed_roots=(model.parent,))
    raw = asyncio.run(keyword_call(settings, args.profile, request))
    summary = keyword_summary(raw, workspace, request, model_hash)
    require(
        digest(direct(cases)) == identity["cases_sha256"] and digest(direct(model)) == model_hash,
        "Inputs changed during study",
    )
    if args.resume_job_id is None:
        atomic_write(Path(summary["directory"]) / "offline-inputs.json", label, overwrite=False)
    return dict(summary, family="keyword", profile=args.profile, **identity)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    families = parser.add_subparsers(dest="family", required=True)
    for family, operation in OPERATIONS.items():
        sub = families.add_parser(family, allow_abbrev=False)
        sub.add_argument("--operation", choices=[operation], required=True)
        sub.add_argument("--model", required=True, help="Flat local .k, .key or .dyn")
        sub.add_argument("--cases", required=True, help="UTF-8 CSV with 1..50 cases")
        sub.add_argument("--output", required=True, help="New study directory outside the model folder")
        sub.add_argument("--resume", action="store_true", help="Verify existing results and continue")
        sub.add_argument("--stop-after", type=int, choices=range(1, 51), metavar="N")
        if family == "shell":
            sub.add_argument("--parts", type=int, nargs="+", required=True)
            sub.add_argument("--mass-unit", required=True)
            sub.add_argument("--length-unit", required=True)
        else:
            sub.add_argument("--time-unit", required=True)
    keyword = families.add_parser("keyword", allow_abbrev=False, help="Run an offline MCP run_sweep job")
    keyword.add_argument("--recipe", choices=KEYWORD_COLUMNS, required=True)
    keyword.add_argument("--model", required=True, help="Local .k, .key or .dyn")
    keyword.add_argument("--cases", required=True, help="CSV: id,start_id,end_id or id,part_id,vz")
    keyword.add_argument(
        "--units", required=True, help="Model length or signed velocity units, no conversion"
    )
    keyword.add_argument("--workspace", required=True, help="Local MCP workspace containing jobs/")
    keyword.add_argument("--profile", choices=("full", "compact"), default="compact")
    keyword.add_argument("--workers", type=int, choices=range(1, 9), default=1)
    keyword.add_argument("--max-cases", type=int, choices=range(1, 51), metavar="N", help="Limit new cases")
    keyword.add_argument("--resume-job-id", help="Resume a previous keyword CLI job in this workspace")
    args = parser.parse_args(argv)
    try:
        result = run_keyword(args) if args.family == "keyword" else run(args)
    except (ValueError, OSError, LookupError, TypeError, ImportError, csv.Error, RecursionError) as exc:
        print(f"Study refused: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result))
    return 2 if result["failed"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
