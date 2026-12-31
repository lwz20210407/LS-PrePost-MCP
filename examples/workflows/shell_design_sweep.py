"""A09. Sweep shell section thickness and material density through real MCP edits.

Pass every part sharing the selected section or material in --parts. All must
use the same section and material. A flat fixed-width model, uniform positive
T1-T4 and a supported direct RO are required. The comparison is nominal
density times thickness in declared model units, with no solver or conversion.
"""

import argparse
import asyncio
import csv
import hashlib
import io
import json
import os
import re
from decimal import Decimal
from importlib.metadata import version
from pathlib import Path

from examples.workflows import recipe_sweep as sweep
from examples.workflows.engineering_request import call, connect, require
from examples.workflows.macro_pick import digest
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.domain.model import KeywordDeck, geometry
from ls_prepost_mcp.domain.model.access import confined, root_guard
from ls_prepost_mcp.domain.model.fields import format_value, parse_number
from ls_prepost_mcp.jobs import atomic_json

THICKNESS = ("t1", "t2", "t3", "t4")
MATERIALS = {"*MAT_ELASTIC", "*MAT_PLASTIC_KINEMATIC", "*MAT_PIECEWISE_LINEAR_PLASTICITY"}
NUMBER = re.compile(r"-?[0-9]{1,12}(?:\.[0-9]{1,12})?(?:[eE][+-]?[0-9]{1,2})?")


def table(raw):
    require(0 < len(raw) <= 65536, "Expected a small CSV")
    rows = csv.reader(io.StringIO(raw.decode("utf-8-sig")), strict=True)
    require(next(rows, None) == ["id", "thickness", "density"], "Expected id,thickness,density")
    cases, ids = [], set()
    for i, row in enumerate(rows, 1):
        require(
            len(row) == 3
            and re.fullmatch("[A-Za-z][A-Za-z0-9_-]{0,47}", row[0])
            and row[0].lower() not in ids,
            f"Invalid or repeated ID in case {i}",
        )
        require(all(NUMBER.fullmatch(v) for v in row[1:]), f"Expected decimal values in case {i}")
        ids.add(row[0].lower())
        cases.append(dict(id=row[0], thickness=row[1], density=row[2], deck=f"{i:03d}_{row[0]}.k"))
    require(1 <= len(cases) <= 50, "Expected 1 through 50 cases")
    return cases


def layout(model, parts):
    """Resolve part ownership and locate just five direct scalar fields in the original byte stream."""
    require(
        parts
        and all(type(p) is int and 0 < p <= 2_000_000_000 for p in parts)
        and len(set(parts)) == len(parts),
        "Expected distinct positive part IDs",
    )
    raw = model.read_bytes()
    lines = raw.splitlines(keepends=True)
    starts, offset = [], 0
    for line in lines:
        starts.append(offset)
        offset += len(line)
    with confined(root_guard((model.parent,))):
        deck = KeywordDeck.load(model, max_references=0)
        require(
            len(deck.files) == 1 and not deck.includes and not deck.warnings, "Expected a flat keyword model"
        )
        owners = {}
        for b in deck.blocks("*PART*"):
            require(b.name == "*PART", "Unsupported part definition or transform")
            for pid in deck.layout(b).rows:
                require(pid not in owners and pid > 0, "Duplicate or invalid part")
                owners[pid] = tuple(deck.get(b, k, row=pid).value for k in ("secid", "mid"))
        require(set(parts) <= owners.keys(), "Unknown part ID")
        sec, mid = owners[parts[0]]
        require(type(sec) is type(mid) is int and sec > 0 and mid > 0, "Invalid section or material ID")
        affected = {p for p, (s, m) in owners.items() if s == sec or m == mid}
        require(
            set(parts) == affected and all(owners[p] == (sec, mid) for p in parts),
            f"Shared cards require one identical section/material pair and all affected parts {sorted(affected)}",
        )
        require(
            all(b.name in {"*ELEMENT_SHELL", "*ELEMENT_SOLID"} for b in deck.blocks("*ELEMENT*")),
            "Expected only plain shell/solid elements",
        )
        _, pids, conn = geometry.elements(deck, "*ELEMENT_SHELL", 8)
        _, solids, _ = geometry.elements(deck, "*ELEMENT_SOLID", 8)
        require(
            set(parts) <= set(pids)
            and not set(parts).intersection(solids)
            and not any(any(c[4:]) for c, p in zip(conn, pids, strict=True) if p in affected),
            "Selected parts must contain only linear shells",
        )
        sections = [b for b in deck.blocks("*SECTION*") if deck.get(b, "secid").value == sec]
        materials = [b for b in deck.blocks("*MAT_*") if deck.get(b, "mid").value == mid]
        require(len(sections) == len(materials) == 1, "Ambiguous section or material")
        section, material = sections[0], materials[0]
        require(
            section.name == "*SECTION_SHELL" and material.name.removesuffix("_TITLE") in MATERIALS,
            "Unsupported shell section or material",
        )
        fields = {}
        for key in (*THICKNESS, "ro"):
            b = material if key == "ro" else section
            field = deck.get(b, key)
            slot = deck.layout(b).lookup(key, field.card, None).slot
            require(
                field.parameter is None and slot.token is None and slot.width == len(field.raw) == 10,
                "Expected direct fixed-width fields",
            )
            pos = starts[field.line - 1] + slot.offset
            require(
                raw[pos : pos + 10] == field.raw.encode("ascii")
                and field.value is not None
                and field.value > 0,
                "Invalid scalar or byte position",
            )
            fields[key] = dict(line=field.line, offset=pos, keyword=b.name, value=str(field.value))
        require(
            len({Decimal(fields[k]["value"]) for k in THICKNESS}) == 1, "Expected uniform shell thickness"
        )
        return dict(parts=sorted(parts), secid=sec, mid=mid, fields=fields)


def requested(case, key):
    return Decimal(case["density" if key == "ro" else "thickness"])


def edits(case, source):
    operations = []
    for key in (*THICKNESS, "ro"):
        field = source["fields"][key]
        value = requested(case, key)
        require(value > 0 and Decimal(str(float(value))) == value, "Expected positive round-trippable values")
        if value != Decimal(field["value"]):
            _, exact = format_value(float(value), 10, "float")
            require(exact, "Requested value would round in a 10-column field")
            match = "mid" if key == "ro" else "secid"
            operations.append(
                dict(
                    op="set",
                    keyword=field["keyword"],
                    match={match: source[match]},
                    field=key,
                    value=float(value),
                )
            )
    require(operations, "Both values are unchanged")
    return operations


def verify_bytes(before, after, source, case):
    """Independently decode every target and compare all non-target bytes, including line endings."""
    require(len(before) == len(after), "Changed model size")
    expected = bytearray(before)
    tokens = {}
    for key, field in source["fields"].items():
        start = field["offset"]
        text = after[start : start + 10].decode("ascii")
        actual = parse_number(text)
        require(
            actual is not None and Decimal(str(actual)) == requested(case, key), f"Changed or rounded {key}"
        )
        if Decimal(field["value"]) != requested(case, key):
            expected[start : start + 10] = text.encode("ascii")
        tokens[key] = text.strip()
    require(expected == after, "Bytes outside selected fields changed")
    return tokens


def receipt(work, plan, case, job_id, response=None):
    require(re.fullmatch("[a-f0-9]{32}", job_id or ""), "Invalid job ID")
    source = work / "input" / "model.k"
    folder = work / "jobs" / job_id
    manifest = sweep.read_json(work, folder / "job.json")
    raw = manifest["result"]
    require(response is None or raw == response, "MCP result differs from saved receipt")
    result = JobResult.model_validate(raw)
    operations = edits(case, plan["selection"])
    require(
        result.job_id == manifest["job_id"] == job_id
        and result.operation == manifest["action"] == "edit_keywords"
        and result.status == manifest["status"]
        and result.backend == "keyword-engine"
        and manifest["parameters"] == dict(model=str(source), edits=operations),
        "Unexpected edit job",
    )
    state = dict(status=result.status, job_id=job_id, receipt_sha256=digest(folder / "job.json"))
    if result.status == "failed":
        require(not result.artifacts and not (folder / "deck/model.k").exists(), "Failed edit left an output")
        return dict(**state, reason="Edit rejected by keyword engine")
    data = raw["data"]
    require(
        result.status == "succeeded"
        and result.stage == "execution"
        and not data["new_dangling"]
        and data["modified_files"] == [str(source)]
        and len(data["changes"]) == len(operations),
        "Unexpected edit result",
    )
    for i, (change, op) in enumerate(zip(data["changes"], operations, strict=True)):
        require(
            change["exact"] is True
            and change["edit"] == i
            and change["file"] == str(source)
            and change["line"] == plan["selection"]["fields"][op["field"]]["line"]
            and change["keyword"] == op["keyword"],
            "Wrong change location or inexact edit",
        )
    (artifact,) = result.artifacts
    file = sweep.checked(work, folder / "deck/model.k")
    require(
        file == Path(artifact.path) == Path(data["main"])
        and artifact.kind == "keyword"
        and artifact.verification == "verified"
        and artifact.metadata["source"] == str(source)
        and artifact.metadata["modified"] is True
        and file.stat().st_size == artifact.size_bytes
        and digest(file) == artifact.sha256,
        "Invalid model artifact",
    )
    tokens = verify_bytes(source.read_bytes(), file.read_bytes(), plan["selection"], case)
    return dict(
        **state,
        sha256=artifact.sha256,
        written=tokens,
        nominal_mass_per_area=str(Decimal(case["thickness"]) * Decimal(case["density"])),
    )


def publish_deck(output, case, state, *, new):
    path = output / "decks" / case["deck"]
    root_guard((output,))(path)
    if new and not path.exists():
        src = sweep.checked(output, output / "work/jobs" / state["job_id"] / "deck/model.k")
        with path.open("xb") as file:
            file.write(src.read_bytes())
    require(digest(sweep.checked(output, path)) == state["sha256"], "Published variant changed")


def restore(output, plan, rows):
    work = output / "work"
    jobs = sweep.job_ids(work)
    require(
        len(rows) == len(plan["cases"]) and sum(r["status"] == "running" for r in rows) <= 1,
        "Invalid checkpoint",
    )
    used = set()
    for case, row in zip(plan["cases"], rows, strict=True):
        if row["status"] == "pending":
            require(row == {"status": "pending"}, "Invalid pending entry")
            continue
        try:
            edits(case, plan["selection"])
        except ValueError as exc:
            require(row == dict(status="failed", reason=str(exc)), "Changed rejected case")
            continue
        recover = row["status"] == "running"
        if recover:
            remaining = jobs - set(row["before"])
            require(len(remaining) == 1, "Interrupted edit has no unique receipt")
            row.clear()
            row.update(receipt(work, plan, case, remaining.pop()))
        else:
            require(row == receipt(work, plan, case, row["job_id"]), "Stored edit differs from receipt")
        require(row["job_id"] not in used, "Repeated edit job")
        used.add(row["job_id"])
        if row["status"] == "succeeded":
            publish_deck(output, case, row, new=recover)
    require(jobs == used, "Untracked job in sweep workspace")


def summary(output, plan, rows):
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(
        [
            "id",
            "thickness",
            "density",
            "nominal_mass_per_area",
            "status",
            "job_id",
            "deck",
            "sha256",
            "reason",
        ]
    )
    good = 0
    peak = max([float(s["nominal_mass_per_area"]) for s in rows if s["status"] == "succeeded"] or [1.0])
    svg = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="960" height="400" viewBox="0 0 960 400">',
        '<rect width="960" height="400" fill="white"/><g font-family="Arial,sans-serif" font-size="13" fill="#18324a">',
        f'<text x="96" y="28" font-size="18">Nominal mass per area ({plan["mass_unit"]}/{plan["length_unit"]}²)</text>',
    ]
    for i in range(5):
        y = 348 - i * 70
        svg.extend(
            [
                f'<path d="M96 {y}H930" stroke="#dce6eb"/>',
                f'<text x="89" y="{y + 4}" text-anchor="end">{peak * i / 4:.4g}</text>',
            ]
        )
    prev = None
    for i, (case, row) in enumerate(zip(plan["cases"], rows, strict=True)):
        ok = row["status"] == "succeeded"
        writer.writerow(
            [
                case["id"],
                case["thickness"],
                case["density"],
                row.get("nominal_mass_per_area"),
                row["status"],
                row.get("job_id"),
                "decks/" + case["deck"] if ok else None,
                row.get("sha256"),
                row.get("reason"),
            ]
        )
        if not ok:
            prev = None
            continue
        good += 1
        x = 96 + 834 * i / (len(rows) - 1) if len(rows) > 1 else 513
        value = row["nominal_mass_per_area"]
        y = 348 - 280 * float(value) / peak
        if prev:
            svg.append(f'<path d="M{prev}L{x:.3f} {y:.3f}" stroke="#03787c" stroke-width="2"/>')
        prev = f"{x:.3f} {y:.3f}"
        svg.append(
            f'<circle cx="{x:.3f}" cy="{y:.3f}" r="4" fill="#03787c"><title>{case["id"]} {value}</title></circle>'
        )
    svg.append('<text x="96" y="384">CSV row order. Gaps indicate unavailable results.</text></g></svg>')
    for name, content in [("summary.csv", buffer.getvalue()), ("comparison.svg", "\n".join(svg))]:
        path = output / name
        root_guard((output,))(path)
        temp = path.with_name(path.name + "." + hashlib.sha256(os.urandom(16)).hexdigest()[:16] + ".tmp")
        with temp.open("x", encoding="utf8", newline="") as stream:
            stream.write(content)
        temp.replace(path)
    pending = sum(s["status"] == "pending" for s in rows)
    failed = len(rows) - good - pending
    result = dict(
        status="paused" if pending else "partial" if failed else "succeeded",
        succeeded=good,
        failed=failed,
        pending=pending,
        parts=plan["selection"]["parts"],
        mass_unit=plan["mass_unit"],
        length_unit=plan["length_unit"],
        model_sha256=plan["model_sha256"],
        cases_sha256=plan["cases_sha256"],
        state_sha256=digest(output / "state.json"),
        summary_sha256=digest(output / "summary.csv"),
        comparison_sha256=digest(output / "comparison.svg"),
        native_executed=False,
        solver_executed=False,
    )
    atomic_json(output / "summary.json", result)
    return result


async def run(
    model, cases, output, *, parts, mass_unit, length_unit, profile="compact", resume=False, stop_after=None
):
    require(
        profile in ("compact", "full")
        and model.suffix.lower() in {".key", ".k", ".dyn"}
        and cases.suffix.lower() == ".csv",
        "Expected keyword model, CSV, and full or compact profile",
    )
    require(stop_after is None or type(stop_after) is int and 1 <= stop_after <= 50, "Invalid stop limit")
    for label in (mass_unit, length_unit):
        require(
            re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,19}", label), "Expected explicit mass and length units"
        )
    roots = tuple(Path(v) for v in os.getenv("LSPP_ALLOWED_ROOTS", "").split(os.pathsep) if v)
    for path in (model, cases):
        root_guard(roots or (path.absolute().parent,))(path.absolute())
    model, cases = model.resolve(strict=True), cases.resolve(strict=True)
    require(cases.stat().st_size <= 65536 and model.is_file(), "Expected a model and small CSV")
    raw = cases.read_bytes()
    plan = dict(
        profile=profile,
        model=str(model),
        model_sha256=digest(model),
        cases_file=str(cases),
        cases_sha256=hashlib.sha256(raw).hexdigest(),
        selection=layout(model, parts),
        cases=table(raw),
        mass_unit=mass_unit,
        length_unit=length_unit,
        sdk=version("ansys-dyna-core"),
        client_sha256=digest(Path(__file__)),
    )
    root_guard((output.absolute().parent,))(output.absolute())
    output = output.resolve()
    require(not output.is_relative_to(model.parent), "Output must be outside the model folder")
    if not resume:
        output.mkdir(parents=True, exist_ok=False)
    work = output / "work"
    snapshot = work / "input/model.k"
    journal = output / "state.json"
    for name in (".lock", "work", "decks", "summary.json", "state.json"):
        root_guard((output,))(output / name)
    with sweep.exclusive(output / ".lock"):
        if resume:
            data = sweep.read_json(output, journal)
            state = data["state"]
            require(
                data["sha256"] == sweep.fingerprint(state) and state["plan"] == plan,
                "Changed source, cases, client, profile, units or checkpoint",
            )
            rows = state["rows"]
        else:
            snapshot.parent.mkdir(parents=True)
            snapshot.write_bytes(model.read_bytes())
            (output / "decks").mkdir()
            rows = [dict(status="pending") for _ in plan["cases"]]

        def inputs():
            if (
                digest(model) != plan["model_sha256"]
                or digest(cases) != plan["cases_sha256"]
                or (digest(sweep.checked(output, snapshot)) != plan["model_sha256"])
            ):
                raise RuntimeError("Input changed while sweeping")

        def save():
            current = dict(plan=plan, rows=rows)
            atomic_json(journal, dict(state=current, sha256=sweep.fingerprint(current)))

        inputs()
        restore(output, plan, rows)
        save()
        if any(s["status"] == "pending" for s in rows):
            async with connect(work, profile) as session:

                async def worker(i):
                    inputs()
                    case = plan["cases"][i]
                    try:
                        operations = edits(case, plan["selection"])
                    except ValueError as exc:
                        return dict(status="failed", reason=str(exc))
                    jobs = sweep.job_ids(work)
                    rows[i] = dict(status="running", before=sorted(jobs))
                    save()
                    try:
                        raw = await call(
                            session, profile, "edit_keywords", model=str(snapshot), edits=operations
                        )
                        job = raw["job_id"]
                        require(sweep.job_ids(work) - jobs == {job}, "Missing or ambiguous edit job")
                        state = receipt(work, plan, case, job, raw)
                        if state["status"] == "succeeded":
                            publish_deck(output, case, state, new=True)
                        return state
                    except (KeyError, ValueError, TypeError, IndexError) as exc:
                        raise RuntimeError("Edit receipt unverified. Resolve before resume") from exc

                with sweep.stop_request() as pause:
                    await sweep.dispatch(rows, worker, save, stop_after=stop_after, paused=pause)
        inputs()
        restore(output, plan, rows)
        return summary(output, plan, rows)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("model", "cases", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--parts", nargs="+", type=int, required=True)
    parser.add_argument("--mass-unit", required=True)
    parser.add_argument("--length-unit", required=True)
    parser.add_argument("--profile", choices=("compact", "full"), default="compact")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--stop-after", type=int)
    result = asyncio.run(run(**vars(parser.parse_args(argv))))
    print(json.dumps(result, indent=2))
    return int(bool(result["failed"]))


if __name__ == "__main__":
    raise SystemExit(main())
