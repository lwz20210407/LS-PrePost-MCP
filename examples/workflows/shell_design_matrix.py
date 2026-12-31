"""A09. Build a two-axis shell design matrix using isolated host-only MCP workers.

All thickness/density pairs start from the same immutable deck. This checks
nominal density times thickness in the declared units, not structural fitness.
"""

import argparse
import asyncio
import csv
import io
import json
import os
import re
import uuid
from decimal import Decimal
from importlib.metadata import version
from pathlib import Path

from examples.workflows import recipe_sweep as sweep
from examples.workflows import shell_design_sweep as shell
from examples.workflows.engineering_request import call, connect, require
from examples.workflows.macro_pick import digest
from ls_prepost_mcp.domain.model.access import root_guard
from ls_prepost_mcp.jobs import atomic_json


def axis(values):
    require(isinstance(values, (list, tuple)) and 2 <= len(values) <= 25, "Expected 2 to 25 axis values")
    require(all(isinstance(v, str) and shell.NUMBER.fullmatch(v) for v in values), "Use decimal axis values")
    numbers = list(map(Decimal, values))
    require(numbers[0] > 0 and numbers == sorted(set(numbers)), "Use increasing, distinct positive values")
    return list(values)


def grid(thickness, density):
    x, y = axis(thickness), axis(density)
    require(len(x) * len(y) <= 50, "Maximum 50 combinations")
    csv_text = "id,thickness,density\n" + "".join(
        f"t{i:02d}_d{j:02d},{t},{d}\n" for i, t in enumerate(x, 1) for j, d in enumerate(y, 1)
    )
    return shell.table(csv_text.encode())


def lane(output, worker):
    return output / f"worker-{worker + 1:02d}"


def audit(output, plan, rows):
    """Reconcile every worker before any new dispatch. Each can have one unfinished transaction."""
    require(len(rows) == len(plan["cases"]), "Invalid checkpoint size")
    workers = plan["workers"]
    expected = {lane(output, w) for w in range(workers)}
    require(set(output.glob("worker-*")) == expected, "Unexpected worker directory")
    for worker in range(workers):
        folder = lane(output, worker)
        for item in ("decks", "work/jobs"):
            root_guard((output,))(folder / item)
        source = sweep.checked(output, folder / "work/input/model.k")
        require(digest(source) == plan["model_sha256"], "Worker source changed")
        cases = plan["cases"][worker::workers]
        states = rows[worker::workers]
        previous_jobs = set()
        finished_prefix = False
        for row in states:
            require(not finished_prefix or row == {"status": "pending"}, "Invalid worker sequence")
            if row["status"] == "running":
                require(
                    row == {"status": "running", "before": sorted(previous_jobs)},
                    "Interrupted edit has no unique worker history",
                )
            finished_prefix = row["status"] in ("pending", "running")
            if "job_id" in row:
                previous_jobs.add(row["job_id"])
        shell.restore(folder, {**plan, "cases": cases}, states)
        files = {c["deck"] for c, r in zip(cases, states, strict=True) if r["status"] == "succeeded"}
        require({f.name for f in (folder / "decks").iterdir()} == files, "Untracked deck")
    for key in ("job_id", "sha256"):
        values = [row[key] for row in rows if key in row]
        require(len(values) == len(set(values)), f"Repeated {key} across cases")


def chart(plan, rows):
    x = list(map(Decimal, plan["thickness"]))
    densities = plan["density"]
    values = [Decimal(row["nominal_mass_per_area"]) if row["status"] == "succeeded" else None for row in rows]
    maximum = max((v for v in values if v is not None), default=Decimal(1))
    height = max(460, 100 + 24 * len(densities))
    units = f"{plan['mass_unit']}/{plan['length_unit']}²"
    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="1100" height="{height}" viewBox="0 0 1100 {height}">',
        '<rect width="100%" height="100%" fill="white"/>',
        '<g font-family="Arial,sans-serif" font-size="13" fill="#203648">',
        f'<text x="110" y="30" font-size="18">Nominal mass per area ({units})</text>',
        f'<text x="858" y="52" font-weight="bold">Density ({plan["mass_unit"]}/{plan["length_unit"]}³)</text>',
    ]
    for i in range(6):
        y = 370 - 60 * i
        lines += [
            f'<path d="M110 {y}H810" stroke="#d7e2eb"/>',
            f'<text x="100" y="{y + 4}" text-anchor="end">{float(maximum) * i / 5:.4g}</text>',
            f'<text x="{110 + 140 * i}" y="392" text-anchor="middle">{float(x[0] + (x[-1] - x[0]) * i / 5):.5g}</text>',
        ]
    if plan["budget"] and Decimal(plan["budget"]) <= maximum:
        y = 370 - 300 * float(Decimal(plan["budget"]) / maximum)
        lines.append(
            f'<path d="M110 {y}H810" stroke="#9f3c24" stroke-dasharray="5 4"><title>Budget</title></path>'
        )
    for j, density in enumerate(densities):
        color = f"hsl({(188 + j * 137) % 360},68%,34%)"
        lines += [
            f'<path d="M858 {76 + 24 * j}h28" stroke="{color}" stroke-width="3"/>',
            f'<text x="896" y="{80 + 24 * j}">{density}</text>',
        ]
        previous = None
        for i, value in enumerate(values[j :: len(densities)]):
            if value is None:
                previous = None
                continue
            px = 110 + 700 * float((x[i] - x[0]) / (x[-1] - x[0]))
            py = 370 - 300 * float(value / maximum)
            case = plan["cases"][i * len(densities) + j]
            if previous:
                lines.append(f'<path d="M{previous}L{px} {py}" stroke="{color}" stroke-width="2"/>')
            lines.append(
                f'<circle cx="{px}" cy="{py}" r="4" fill="{color}"><title>{case["id"]} {value}</title></circle>'
            )
            previous = f"{px} {py}"
    lines += [
        f'<text x="460" y="417" text-anchor="middle">Thickness ({plan["length_unit"]})</text>',
        '<text x="110" y="445">Gaps indicate unavailable cases. The dashed line marks an in-range budget.</text>',
        "</g></svg>",
    ]
    return "\n".join(lines)


def summary(output, plan, rows):
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(
        [
            "id",
            "thickness",
            "density",
            "nominal_mass_per_area",
            "delta_percent",
            "within_budget",
            "status",
            "job_id",
            "deck",
            "sha256",
            "reason",
        ]
    )
    fields = plan["selection"]["fields"]
    baseline = Decimal(fields["t1"]["value"]) * Decimal(fields["ro"]["value"])
    limit = Decimal(plan["budget"]) if plan["budget"] else None
    eligible = []
    for i, (case, row) in enumerate(zip(plan["cases"], rows, strict=True)):
        deck = delta = within = None
        if row["status"] == "succeeded":
            value = Decimal(row["nominal_mass_per_area"])
            require(value == Decimal(case["thickness"]) * Decimal(case["density"]), "Wrong areal mass")
            delta = f"{(value - baseline) * 100 / baseline:.8f}"
            if limit is not None:
                within = value <= limit
                if within:
                    eligible.append((Decimal(case["thickness"]), -value, case["id"]))
            deck = (lane(output, i % plan["workers"]) / "decks" / case["deck"]).relative_to(output).as_posix()
        writer.writerow(
            [
                case["id"],
                case["thickness"],
                case["density"],
                row.get("nominal_mass_per_area"),
                delta,
                within,
                row["status"],
                row.get("job_id"),
                deck,
                row.get("sha256"),
                row.get("reason"),
            ]
        )
    for name, text in [("summary.csv", buffer.getvalue()), ("comparison.svg", chart(plan, rows))]:
        target = output / name
        temporary = output / (uuid.uuid4().hex + ".tmp")
        with temporary.open("x", encoding="utf8", newline="") as stream:
            stream.write(text)
        temporary.replace(target)
    pending = sum(r["status"] == "pending" for r in rows)
    failed = sum(r["status"] == "failed" for r in rows)
    result = dict(
        status="paused" if pending else "partial" if failed else "succeeded",
        pending=pending,
        failed=failed,
        succeeded=len(rows) - failed - pending,
        workers=plan["workers"],
        parts=plan["selection"]["parts"],
        mass_unit=plan["mass_unit"],
        length_unit=plan["length_unit"],
        baseline_mass_per_area=str(baseline),
        budget=plan["budget"],
        within_budget=len(eligible) if limit is not None else None,
        thickest_observed_within_budget=max(eligible)[2] if eligible and not pending else None,
        model_sha256=plan["model_sha256"],
        state_sha256=digest(output / "state.json"),
        csv_sha256=digest(output / "summary.csv"),
        comparison_sha256=digest(output / "comparison.svg"),
        native_executed=False,
        solver_executed=False,
    )
    atomic_json(output / "summary.json", result)
    return result


async def run(
    model,
    output,
    *,
    thickness,
    density,
    parts,
    mass_unit,
    length_unit,
    budget=None,
    workers=2,
    profile="compact",
    stop_after=None,
    resume=False,
):
    cases = grid(thickness, density)
    require(
        type(workers) is int and 1 <= workers <= min(8, len(cases)),
        "Expected 1 to 8 workers up to case count",
    )
    require(stop_after is None or type(stop_after) is int and 1 <= stop_after <= 50, "Invalid stop limit")
    require(
        profile in ("compact", "full") and model.suffix.lower() in (".key", ".k", ".dyn"), "Invalid input"
    )
    require(
        budget is None or isinstance(budget, str) and shell.NUMBER.fullmatch(budget) and Decimal(budget) > 0,
        "Expected a positive areal mass budget",
    )
    for label in (mass_unit, length_unit):
        require(re.fullmatch("[A-Za-z][A-Za-z0-9_-]{0,19}", label), "Expected explicit units")
    roots = tuple(Path(v) for v in os.getenv("LSPP_ALLOWED_ROOTS", "").split(os.pathsep) if v)
    root_guard(roots or (model.absolute().parent,))(model.absolute())
    root_guard((output.absolute().parent,))(output.absolute())
    model, output = model.resolve(strict=True), output.resolve()
    require(not output.is_relative_to(model.parent), "Output must be outside the model folder")
    plan = dict(
        schema=1,
        model=str(model),
        model_sha256=digest(model),
        selection=shell.layout(model, parts),
        thickness=list(thickness),
        density=list(density),
        cases=cases,
        workers=workers,
        profile=profile,
        mass_unit=mass_unit,
        length_unit=length_unit,
        budget=budget,
        sdk=version("ansys-dyna-core"),
        code={p.name: digest(p) for p in (Path(__file__), Path(shell.__file__), Path(sweep.__file__))},
    )
    if not resume:
        output.mkdir(parents=True, exist_ok=False)
    for name in (".lock", "state.json", "summary.json", "summary.csv", "comparison.svg"):
        root_guard((output,))(output / name)
    with sweep.exclusive(output / ".lock"):
        journal = output / "state.json"
        if resume:
            data = sweep.read_json(output, journal)
            require(
                data["sha256"] == sweep.fingerprint(data["state"]) and data["state"]["plan"] == plan,
                "Changed source, axes, units, profile, budget, workers or checkpoint",
            )
            rows = data["state"]["rows"]
        else:
            rows = [dict(status="pending") for _ in cases]
            for w in range(workers):
                folder = lane(output, w)
                snapshot = folder / "work/input/model.k"
                snapshot.parent.mkdir(parents=True)
                snapshot.write_bytes(model.read_bytes())
                (folder / "decks").mkdir()

        def persist():
            state = dict(plan=plan, rows=rows)
            atomic_json(journal, dict(state=state, sha256=sweep.fingerprint(state)))

        def reconcile():
            require(digest(model) == plan["model_sha256"], "Source model changed")
            audit(output, plan, rows)
            persist()

        reconcile()
        pending = [i for i, row in enumerate(rows) if row["status"] == "pending"][:stop_after]

        async def consume(worker, pause):
            assigned = [i for i in pending if i % workers == worker]
            if not assigned:
                return
            folder = lane(output, worker)
            work = folder / "work"
            snapshot = work / "input/model.k"
            async with connect(work, profile) as session:
                for i in assigned:
                    if pause.is_set():
                        break
                    require(
                        digest(model) == digest(snapshot) == plan["model_sha256"], "Source changed during run"
                    )
                    case = cases[i]
                    try:
                        operations = shell.edits(case, plan["selection"])
                    except ValueError as exc:
                        rows[i] = dict(status="failed", reason=str(exc))
                        persist()
                        continue
                    before = sweep.job_ids(work)
                    rows[i] = dict(status="running", before=sorted(before))
                    persist()
                    response = await call(
                        session, profile, "edit_keywords", model=str(snapshot), edits=operations
                    )
                    job = response["job_id"]
                    require(sweep.job_ids(work) - before == {job}, "Ambiguous worker receipt")
                    checked = shell.receipt(work, plan, case, job, response)
                    if checked["status"] == "succeeded":
                        shell.publish_deck(folder, case, checked, new=True)
                    rows[i] = checked
                    persist()

        with sweep.stop_request() as pause:
            async with asyncio.TaskGroup() as group:
                for w in range(workers):
                    group.create_task(consume(w, pause))
        reconcile()
        return summary(output, plan, rows)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("model", "output"):
        parser.add_argument("--" + name, required=True, type=Path)
    for name in ("thickness", "density"):
        parser.add_argument("--" + name, nargs="+", required=True)
    parser.add_argument("--parts", type=int, nargs="+", required=True)
    parser.add_argument("--mass-unit", required=True)
    parser.add_argument("--length-unit", required=True)
    parser.add_argument("--budget", help="Maximum nominal mass per area in declared model units")
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--profile", choices=("full", "compact"), default="compact")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--stop-after", type=int)
    result = asyncio.run(run(**vars(parser.parse_args(argv))))
    print(json.dumps(result, indent=2))
    return int(bool(result["failed"]))


if __name__ == "__main__":
    raise SystemExit(main())
