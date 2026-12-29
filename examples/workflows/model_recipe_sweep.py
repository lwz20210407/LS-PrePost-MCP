"""A09 host control/output sweep. Pass --cases a JSON array, e.g.

[{"id":"slow","recipe":"model:control-termination","parameters":{"params":{"endtim":0.02}}},
 {"id":"fast","recipe":"model:output-ascii","parameters":{"params":{"names":["glstat"],"dt":0.001}}}]

Use one explicit --units label for the flat model. Each worker is a private MCP stdio server.
Only pinned P10 host recipes are accepted. No LS-PrePost, solver or unit conversion.
"""
import argparse
import asyncio
import csv
import hashlib
import io
import json
import os
import re
from collections import Counter, defaultdict
from html import escape
from importlib.metadata import version
from pathlib import Path

from examples.workflows import recipe_sweep as sweep
from examples.workflows.engineering_request import call, connect, require
from examples.workflows.macro_pick import digest
from ls_prepost_mcp import model_recipes
from ls_prepost_mcp.automation.recipes import validate_parameters
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.core.validation import unit_label
from ls_prepost_mcp.domain.model import KeywordDeck, controls
from ls_prepost_mcp.domain.model.access import confined, root_guard
from ls_prepost_mcp.domain.model.persist import atomic_write
from ls_prepost_mcp.jobs import atomic_json


def unique(pairs):
    require(len(pairs) == len(dict(pairs)), "Duplicate JSON key")
    return dict(pairs)


def deck(path):
    with confined(root_guard((path.parent,))):
        model = KeywordDeck.load(path, max_references=0)
        names = [block.name for block in model.iter_blocks()]
        require(not model.includes and not model.main.wide
                and [name for name in names if name in ("*KEYWORD", "*END")] == ["*KEYWORD", "*END"]
                and names[-1] == "*END" and not any(n.startswith("*INCLUDE") for n in names),
                "Expected one flat, 8-bit keyword deck ending in *END")
        return model


def matches(image, groups):
    for group in groups:
        for card in group:
            blocks = [b for b in image.iter_blocks() if b.name == card["keyword"]]
            if len(blocks) != 1 or any(image.get(blocks[0], name).value != value
                                       for name, value in card["fields"].items()):
                return False
    return True


def prepare(model, baseline, row, contract, definition, units):
    """Compute the complete expected image using the existing control-card engine."""
    values = validate_parameters(contract["parameters"], dict(row["parameters"], units=units))
    operations = model_recipes._operations(definition, values)
    image = deck(model)
    products = []
    for edit in operations:
        cards = controls.apply_recipe(image, edit["recipe"], edit["params"])
        products.append([{k: c[k] for k in ("keyword", "action", "line", "fields")} for c in cards])
    raw = image.main.data()
    require(not matches(baseline, products), "No model change")
    require(all(c.exact for c in image.changes), "Requested value is not representable exactly")
    return dict(values=values, edits=operations, cards=products, sha256=hashlib.sha256(raw).hexdigest())


def plan_for(model, cases, units, workers, profile):
    require(profile in ("full", "compact") and model.suffix.lower() in (".k", ".key", ".dyn"), "Invalid input")
    require(isinstance(units, str) and units.isprintable() and unit_label(units) == units and units[0].isalnum(), "Declare a single unit label")
    require(model.is_file() and cases.is_file() and 0 < model.stat().st_size <= 16 * 1024**2
            and 0 < cases.stat().st_size <= 256 * 1024, "Expected bounded local inputs")
    raw = cases.read_bytes()
    rows = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique)
    require(isinstance(rows, list) and 1 <= len(rows) <= 50, "Expected 1 to 50 cases")
    require(type(workers) is int and 1 <= workers <= min(8, len(rows)), "Invalid worker count")
    json.dumps(rows, ensure_ascii=False, allow_nan=False).encode("utf8")
    original = digest(model)
    baseline = deck(model)
    registry, types, provider, identity = model_recipes.load_registry()
    require(version(provider["package"]) == provider["version"], "Schema provider differs")
    contracts, ids, items = {}, set(), []
    for i, row in enumerate(rows, 1):
        require(isinstance(row, dict) and set(row) == {"id", "recipe", "parameters"}, "Invalid case keys")
        name, recipe = row["id"], row["recipe"]
        require(isinstance(name, str) and re.fullmatch("[A-Za-z][A-Za-z0-9_-]{0,47}", name)
                and name.lower() not in ids, "Invalid or repeated case ID")
        ids.add(name.lower())
        require(isinstance(recipe, str) and recipe in registry
                and registry[recipe]["family"] in ("control", "control_bundle"), "Only P10 host recipes")
        if recipe not in contracts:
            contracts[recipe] = model_recipes.describe(registry[recipe], types, provider, identity)
        item = dict(row, deck=f"{i:02}_{name}.k")
        try:
            require(isinstance(row["parameters"], dict) and "units" not in row["parameters"],
                    "Use an object and the common unit label")
            item["target"] = prepare(model, baseline, row, contracts[recipe], registry[recipe], units)
        except (ValueError, OverflowError) as exc:
            item["rejection"] = str(exc)[:240]
        items.append(item)
    return dict(schema=1, profile=profile, workers=workers, units=units, cases=items, contracts=contracts,
                model=str(model), model_sha256=original, table=str(cases), table_sha256=hashlib.sha256(raw).hexdigest(),
                client_sha256=digest(Path(__file__)))


def work_dir(output, index, plan):
    return output / f"worker-{index % plan['workers'] + 1:02}"


def checked_jobs(work):
    jobs = work / "jobs"
    root_guard((work,))(jobs)
    if not jobs.exists():
        return set()
    require(jobs.resolve() == jobs and jobs.is_dir(), "Unexpected job directory")
    ids = sweep.job_ids(work)
    require(all(p.name in ids and p.is_dir() and p.resolve() == p for p in jobs.iterdir()), "Foreign job")
    return ids


def receipt(work, plan, case, job_id, response=None):
    require(isinstance(job_id, str) and re.fullmatch("[0-9a-f]{32}", job_id), "Invalid job ID")
    folder = work / "jobs" / job_id
    source = sweep.checked(work, work / "model.k")
    require(digest(source) == plan["model_sha256"], "Worker source changed")
    saved = sweep.read_json(work, folder / "job.json")
    raw = sweep.read_json(work, folder / "recipe-result.json")
    require(response is None or response == raw, "Different MCP receipt")
    job = JobResult.model_validate(raw)
    definition = plan["contracts"][case["recipe"]]
    target = case["target"]
    ref = definition["reference"]
    metadata = dict(id=case["recipe"], reference=ref, requested_reference=ref, reference_policy="pinned",
                    origin="bundled_model_registry_snapshot", backend="keyword", verification_level="L1",
                    source=definition["source"], provider_snapshot=definition["provider_snapshot"],
                    parameters=target["values"], native_executed=False, versions_verified=[], scope=definition["scope"])
    data = saved["result"]["data"]
    expected = dict(saved["result"], operation="run_recipe", backend="keyword", data=dict(data, recipe=metadata))
    require(job.job_id == saved["job_id"] == job_id and saved["action"] == saved["result"]["operation"] == "edit_keywords"
            and saved["result"]["backend"] == "keyword-engine" and saved["status"] == job.status
            and job.stage == "execution"
            and sweep.fingerprint(saved["parameters"]) == sweep.fingerprint(dict(model=str(source), edits=target["edits"]))
            and sweep.fingerprint(expected) == sweep.fingerprint(raw)
            and not (folder / "engine-result.json").exists(), "Recipe or job identity mismatch")
    state = dict(job_id=job_id, status=job.status, receipt_sha256=digest(folder / "recipe-result.json"),
                 job_sha256=digest(folder / "job.json"))
    if job.status == "failed":
        require(not job.artifacts and not (folder / "deck").exists(), "Failed job has an output")
        reason = raw["error"].get("message") if isinstance(raw["error"], dict) else None
        return dict(state, reason="Keyword engine: " + str(reason or "edit rejected")[:220])
    require(job.execution_accepted and not data["new_dangling"] and data["modified_files"] == [str(source)]
            and data["changes"] and all(c["exact"] is True and c["file"] == str(source) for c in data["changes"]),
            "Unverified or inexact changes")
    expected_cards = [dict(edit=i, op="set_control", cards=[dict(c, file=str(source)) for c in cards])
                      for i, cards in enumerate(target["cards"])]
    require(data["summaries"] == expected_cards, "Unexpected written cards")
    item, = job.artifacts
    path = sweep.checked(work, folder / "deck/model.k")
    require(set(path.parent.iterdir()) == {path}, "Untracked model artifact")
    require(Path(item.path) == Path(data["main"]) == path and item.kind == "keyword"
            and item.verification == "verified" and item.size_bytes == path.stat().st_size
            and item.metadata == dict(source=str(source), modified=True)
            and digest(path) == item.sha256 == target["sha256"], "Changed model artifact")
    require(matches(deck(path), target["cards"]), "Unexpected written value")
    return dict(state, sha256=item.sha256)


def publish(output, work, case, state, new):
    if state["status"] != "succeeded":
        return
    target = output / "decks" / case["deck"]
    root_guard((output,))(target)
    require(target.resolve() == target, "Linked output deck")
    if new and not target.exists():
        original = sweep.checked(work, work / "jobs" / state["job_id"] / "deck/model.k")
        atomic_write(target, original.read_bytes())
    require(digest(sweep.checked(output, target)) == state["sha256"], "Changed published deck")


def reconcile(output, plan, rows):
    """One unfinished transaction per worker can be recovered only from one matching receipt."""
    workers = plan["workers"]
    require(len(rows) == len(plan["cases"]), "Checkpoint length changed")
    require(set(output.glob("worker-*")) == {work_dir(output, i, plan) for i in range(workers)},
            "Changed worker set")
    seen, decks = set(), set()
    for w in range(workers):
        work = work_dir(output, w, plan)
        require(digest(sweep.checked(output, work / "model.k")) == plan["model_sha256"], "Changed snapshot")
        jobs, used, tail = checked_jobs(work), set(), False
        require(not jobs.intersection(seen), "Reused job")
        seen.update(jobs)
        for i in range(w, len(rows), workers):
            case, row = plan["cases"][i], rows[i]
            require(not tail or row == {"status": "pending"}, "Invalid worker order")
            tail = row["status"] in ("pending", "running")
            if row["status"] == "pending":
                require(row == {"status": "pending"}, "Invalid pending row")
                continue
            if "rejection" in case:
                require(row == dict(status="failed", reason=case["rejection"]), "Changed rejection")
                continue
            recovering = row["status"] == "running"
            if recovering:
                require(row == dict(status="running", before=sorted(used)) and len(jobs - used) == 1,
                        "Interrupted transaction has no unique receipt")
                job_id, = jobs - used
            else:
                job_id = row["job_id"]
            require(job_id in jobs - used, "Missing or repeated job")
            checked = receipt(work, plan, case, job_id)
            require(recovering or row == checked, "Recorded outcome changed")
            publish(output, work, case, checked, recovering)
            rows[i] = checked
            used.add(job_id)
            if checked["status"] == "succeeded":
                decks.add(case["deck"])
        require(used == jobs, "Untracked job")
    require({p.name for p in (output / "decks").iterdir()} == decks, "Untracked deck")


def chart(series, count, units):
    """Keep quantities on separate axes; gaps are absent results, never zeroes."""
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="820" height="{60 + 126 * len(series)}">',
             '<rect width="100%" height="100%" fill="white"/>',
             f'<text x="18" y="28">Verified inputs by case number ({escape(units)})</text>']
    for panel, (label, points) in enumerate(sorted(series.items())):
        y = panel * 126 + 55
        low, high = min(p[1] for p in points), max(p[1] for p in points)
        parts.append(f'<text x="18" y="{y}">{escape(label)} [{low}, {high}]</text>')
        runs = []
        previous = None
        for i, value, name in points:
            if previous is None or i != previous + 1:
                runs.append([])
            previous = i
            x = 32 + 760 * i / max(count - 1, 1)
            v = y + 90 - 65 * ((value - low) / (high - low) if high > low else 0.5)
            runs[-1].append(f"{x:.3f},{v:.3f}")
            parts.append(f'<circle cx="{x:.3f}" cy="{v:.3f}" r="4" fill="#025e70">'
                         f'<title>#{i + 1} {name}: {value}</title></circle>')
        for coords in runs:
            if len(coords) > 1:
                parts.append(f'<polyline fill="none" stroke="#025e70" points="{" ".join(coords)}"/>')
    return ("\n".join([*parts, "</svg>"]) + "\n").encode()


def summary(output, plan, rows):
    text = io.StringIO(newline="")
    writer = csv.writer(text)
    writer.writerow(["case", "worker", "id", "recipe", "reference", "units", "parameters", "status",
                     "job_id", "deck", "sha256", "job_sha256", "receipt_sha256", "failure"])
    series = defaultdict(list)
    for i, (case, row) in enumerate(zip(plan["cases"], rows, strict=True)):
        published = ""
        if row["status"] == "succeeded":
            published = "decks/" + case["deck"]
            for group in case["target"]["cards"]:
                for card in group:
                    for name, value in card["fields"].items():
                        series[card["keyword"] + "." + name].append((i, value, case["id"]))
        writer.writerow([i + 1, i % plan["workers"] + 1, case["id"], case["recipe"],
                         plan["contracts"][case["recipe"]]["reference"], plan["units"],
                         json.dumps(case["parameters"], sort_keys=True), row["status"], row.get("job_id", ""),
                         published, row.get("sha256", ""), row.get("job_sha256", ""),
                         row.get("receipt_sha256", ""), row.get("reason", "")])
    atomic_write(output / "summary.csv", text.getvalue().encode())
    atomic_write(output / "comparison.svg", chart(series, len(rows), plan["units"]))
    counts = dict(Counter(row["status"] for row in rows))
    status = "paused" if counts.get("pending") else "failed" if counts.get("failed") else "succeeded"
    result = dict(status=status, counts=counts, profile=plan["profile"],
                  workers=plan["workers"], native_executed=False, scope="P10 host input variants only",
                  plan_sha256=sweep.fingerprint(plan), model_sha256=plan["model_sha256"],
                  table_sha256=plan["table_sha256"], csv_sha256=digest(output / "summary.csv"),
                  svg_sha256=digest(output / "comparison.svg"))
    atomic_json(output / "summary.json", result)
    return result


async def run(model, cases, output, *, units, workers=2, profile="compact", resume=False, stop_after=None):
    require(stop_after is None or type(stop_after) is int and 1 <= stop_after <= 50, "Invalid stop limit")
    roots = tuple(Path(v) for v in os.getenv("LSPP_ALLOWED_ROOTS", "").split(os.pathsep) if v)
    for path in (model, cases):
        root_guard(roots or (path.absolute().parent,))(path.absolute())
    root_guard((output.absolute().parent,))(output.absolute())
    model, cases, output = model.resolve(strict=True), cases.resolve(strict=True), output.resolve()
    require(not any(path.is_relative_to(output) for path in (model, cases)), "Keep inputs outside output")
    plan = plan_for(model, cases, units, workers, profile)
    if not resume:
        output.mkdir(exist_ok=False, parents=True)
    for name in (".lock", "decks", "state.json", "summary.csv", "summary.json", "comparison.svg"):
        root_guard((output,))(output / name)
        require((output / name).resolve() == output / name, "Linked sweep output")
    journal = output / "state.json"
    with sweep.exclusive(output / ".lock"):
        if resume:
            saved = sweep.read_json(output, journal)
            state = saved["state"]
            require(sweep.fingerprint(state) == saved["sha256"]
                    and sweep.fingerprint(state["plan"]) == sweep.fingerprint(plan),
                    "Checkpoint, parameters, inputs or recipe identity changed")
            rows = state["rows"]
        else:
            (output / "decks").mkdir()
            rows = [dict(status="pending") for _ in plan["cases"]]
            for w in range(workers):
                work = work_dir(output, w, plan)
                work.mkdir()
                (work / "model.k").write_bytes(model.read_bytes())

        def save():
            state = dict(plan=plan, rows=rows)
            atomic_json(journal, dict(state=state, sha256=sweep.fingerprint(state)))

        def audit():
            require(digest(model) == plan["model_sha256"] and digest(cases) == plan["table_sha256"],
                    "Inputs changed")
            reconcile(output, plan, rows)
            save()

        audit()
        pending = [i for i, row in enumerate(rows) if row["status"] == "pending"][:stop_after]

        async def consume(w, pause):
            assigned = [i for i in pending if i % workers == w]
            if not assigned:
                return
            work = work_dir(output, w, plan)
            async with connect(work, profile) as session:
                hits = await call(session, profile, "find_recipe", task_id="P10", channel="keyword",
                                  include_candidates=True)
                for name, contract in plan["contracts"].items():
                    require([hit for hit in hits if hit["id"] == name] == [contract], "Discovery changed")
                for i in assigned:
                    if pause.is_set():
                        break
                    case = plan["cases"][i]
                    if "rejection" in case:
                        rows[i] = dict(status="failed", reason=case["rejection"])
                    else:
                        source = sweep.checked(output, work / "model.k")
                        require(digest(source) == plan["model_sha256"], "Worker source changed")
                        before = checked_jobs(work)
                        rows[i] = dict(status="running", before=sorted(before))
                        save()
                        reply = await call(session, profile, "run_recipe", model=str(source), file_type="keyword",
                                           recipe=plan["contracts"][case["recipe"]]["reference"],
                                           parameters=case["target"]["values"])
                        job_id = reply["job_id"]
                        require(checked_jobs(work) - before == {job_id}, "Ambiguous job")
                        result = receipt(work, plan, case, job_id, reply)
                        publish(output, work, case, result, True)
                        rows[i] = result
                    save()

        with sweep.stop_request() as pause:
            async with asyncio.TaskGroup() as group:
                for w in range(workers):
                    group.create_task(consume(w, pause))
        audit()
        return summary(output, plan, rows)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("model", "cases", "output"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--units", required=True)
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--profile", choices=("full", "compact"), default="compact")
    parser.add_argument("--stop-after", type=int)
    parser.add_argument("--resume", action="store_true")
    result = asyncio.run(run(**vars(parser.parse_args(argv))))
    print(json.dumps(result, indent=2))
    return 2 if result["status"] == "failed" else 0


if __name__ == "__main__":
    raise SystemExit(main())
