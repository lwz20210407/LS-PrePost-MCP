"""M4. Sweep positive *DATABASE_BINARY_D3PLOT DT on one flat fixed-column model.

Uses the pinned P10 host keyword recipe with explicit units. Each job starts
from identical source bytes. The reported ENDTIM/DT ratio is arithmetic only.
No solver, LS-PrePost, conversion or predicted result-frame count is involved.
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
import tempfile
from decimal import Decimal
from importlib.metadata import version
from pathlib import Path

from examples.workflows import recipe_sweep as sweep
from examples.workflows.engineering_request import call, connect, require
from examples.workflows.macro_pick import digest
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.core.validation import unit_label
from ls_prepost_mcp.domain.model.access import root_guard
from ls_prepost_mcp.jobs import atomic_json
from ls_prepost_mcp.model_recipes import load_registry, parameter_schema, pinned_reference

RECIPE = "model:output-d3plot"
TARGET = b"*DATABASE_BINARY_D3PLOT"
END = b"*CONTROL_TERMINATION"


def positive(text):
    require(re.fullmatch(r"[0-9]{1,12}(?:\.[0-9]{1,12})?(?:[Ee][+-]?[0-9]{1,2})?", text),
            "Expected a decimal time")
    number = Decimal(text)
    require(number > 0 and math.isfinite(float(number)) and number == Decimal(str(float(number))),
            "Expected a positive, round-trippable time")
    return number


def locate(raw):
    """Independent fixed-column reference. No includes, schedules, or optional DT controls."""
    fields = {}
    current = None
    offset = 0
    begin = finished = False
    for n, line in enumerate(raw.splitlines(keepends=True), 1):
        value = line.strip()
        if value and not value.startswith(b"$"):
            require(not finished, "Unexpected data after *END")
            if value.startswith(b"*"):
                name = value.upper()
                require(not name.startswith(b"*INCLUDE"), "Expected one flat model")
                if not begin:
                    require(name == b"*KEYWORD", "Only standard fixed-width keyword decks are supported")
                    begin = True
                elif name.startswith(b"*KEYWORD"):
                    raise ValueError("Multiple keyword sections")
                finished = name == b"*END"
                current = None
                if name.startswith((TARGET, END)):
                    require(name in (TARGET, END) and name not in fields, "Duplicate or variant control card")
                    fields[name] = None
                    current = name
            elif not begin:
                raise ValueError("Expected *KEYWORD before data")
            elif current:
                require(fields[current] is None and len(line.rstrip(b"\r\n")) >= 10,
                        "Expected one standard fixed-column data record")
                if current == TARGET:
                    require(not line[10:].strip(), "Only a plain DT without output controls is supported")
                number = positive(line[:10].decode("ascii").strip())
                fields[current] = (n,offset,number)
        offset += len(line)
    require(finished and fields.get(TARGET) and fields.get(END), "Missing DT or ENDTIM")
    line, start, dt = fields[TARGET]
    return dict(line=line, offset=start, dt=str(dt), endtim=str(fields[END][2]))


def verify_edit(before, after, field, requested):
    index = field["offset"]
    require(len(after) == len(before) and before[:index] == after[:index]
            and before[index+10:] == after[index+10:], "Bytes outside DT changed")
    target = positive(requested)
    require(target != positive(field["dt"]) and target <= positive(field["endtim"]), "Unchanged or excessive DT")
    token = after[index:index+10].decode("ascii").strip()
    require(positive(token) == target, "DT was truncated or rounded")
    return token


def parameter_table(raw):
    require(len(raw) <= 65536, "Parameter table too large")
    reader = csv.reader(io.StringIO(raw.decode("utf-8-sig")), strict=True)
    require(next(reader, []) == ["id","dt"], "Expected CSV header id,dt")
    rows, ids = [], set()
    for n, row in enumerate(reader, 1):
        require(len(row) == 2 and re.fullmatch("[A-Za-z][A-Za-z0-9_-]{0,47}",row[0])
                and row[0].lower() not in ids, "Invalid or duplicate case ID")
        ids.add(row[0].lower())
        positive(row[1])
        rows.append(dict(id=row[0],dt=row[1],output=f"decks/{n:02}_{row[0]}.k"))
    require(1 <= len(rows) <= 50, "Expected 1 to 50 cases")
    return rows


def contract():
    rows, types, provider, identity = load_registry()
    schema = parameter_schema(rows[RECIPE], types)
    reference = pinned_reference(rows[RECIPE],schema,provider,identity)
    return dict(reference=reference, source=identity, provider_snapshot=provider)


def parameters(plan, row):
    dt = positive(row["dt"])
    require(dt != positive(plan["field"]["dt"]) and dt <= positive(plan["field"]["endtim"]),
            "DT equals the existing value or exceeds ENDTIM")
    return dict(units=plan["units"],params=dict(dt=float(dt)))


def verify_job(output, plan, row, job_id, response=None):
    work = output / "work"
    source = work / "model.k"
    require(re.fullmatch("[0-9a-f]{32}",job_id), "Invalid job")
    job = work / "jobs" / job_id
    raw = sweep.read_json(work,job/"recipe-result.json")
    require(response is None or response == raw, "Job response differs from receipt")
    outcome = JobResult.model_validate(raw)
    require(outcome.job_id == job_id and outcome.operation == "run_recipe" and outcome.status == "succeeded"
            and outcome.stage == "execution" and outcome.backend == "keyword", f"Edit failed: {outcome.error}")
    params = parameters(plan,row)
    recipe = raw["data"]["recipe"]
    require(recipe["id"] == RECIPE and recipe["reference_policy"] == "pinned"
            and recipe["requested_reference"] == plan["contract"]["reference"]
            and all(recipe[k] == v for k,v in plan["contract"].items())
            and recipe["parameters"] == params and recipe["native_executed"] is False
            and recipe["verification_level"] == "L1", "Different recipe, parameters or backend")
    record = sweep.read_json(work,job/"job.json")
    edits = [dict(op="set_control",recipe="d3plot",params=params["params"],units=params["units"])]
    change, = raw["data"]["changes"]
    require(record["action"] == "edit_keywords" and record["job_id"] == job_id
            and record["status"] == "succeeded" and record["result"]["artifacts"] == raw["artifacts"]
            and record["parameters"] == dict(model=str(source),edits=edits)
            and raw["data"]["modified_files"] == [str(source)] and not raw["data"]["new_dangling"]
            and change["exact"] is True and change["line"] == plan["field"]["line"]
            and change["keyword"] == TARGET.decode("ascii"), "Unexpected edit")
    artifact, = outcome.artifacts
    file = sweep.checked(work,job / "deck" / "model.k")
    require(artifact.kind == "keyword" and artifact.verification == "verified"
            and Path(artifact.path) == Path(raw["data"]["main"]) == file
            and artifact.size_bytes == source.stat().st_size == file.stat().st_size
            and digest(file) == artifact.sha256 and digest(source) == plan["model_sha256"],
            "Input or output identity changed")
    token = verify_edit(source.read_bytes(),file.read_bytes(),plan["field"],row["dt"])
    return dict(status="succeeded", job_id=job_id, output_sha256=artifact.sha256, dt_written=token,
                job_sha256=digest(job/"job.json"), receipt_sha256=digest(job/"recipe-result.json"),
                endtim_over_dt=str(positive(plan["field"]["endtim"])/positive(row["dt"])))


def publish(output, plan, rows):
    done = set()
    summary = []
    for case, state in zip(plan["rows"],rows,strict=True):
        row = dict(id=case["id"],dt=case["dt"],endtim=plan["field"]["endtim"],status=state["status"],
                   job_id=state.get("job_id"),model_sha256=plan["model_sha256"],
                   recipe=plan["contract"]["reference"],output="",dt_written="",endtim_over_dt="",output_sha256="")
        if state["status"] == "succeeded":
            job_id = state["job_id"]
            require(job_id not in done and verify_job(output,plan,case,job_id) == state, "Stale or reused job")
            done.add(job_id)
            target = output / case["output"]
            source = output / "work/jobs" / job_id / "deck/model.k"
            root_guard((output,))(target)
            require(target.parent.resolve(strict=True) == target.parent, "Invalid export directory")
            if not target.exists():
                with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as stream:
                    temporary = Path(stream.name)
                    stream.write(source.read_bytes())
                temporary.replace(target)
            require(digest(sweep.checked(output,target)) == state["output_sha256"], "Published deck changed")
            row["output"] = case["output"]
            for key in ("dt_written","endtim_over_dt","output_sha256"):
                row[key] = state[key]
        summary.append(row)
    with tempfile.NamedTemporaryFile(mode="w",encoding="ascii",newline="",dir=output,delete=False) as stream:
        table = Path(stream.name)
        writer = csv.DictWriter(stream,fieldnames=list(summary[0]))
        writer.writeheader()
        writer.writerows(summary)
    table.replace(output/"summary.csv")
    failed = sum(s["status"] == "failed" for s in rows)
    pending = len(rows)-len(done)-failed
    result = dict(status="paused" if pending else "failed" if failed else "succeeded",
                  succeeded=len(done),failed=failed,pending=pending,model_sha256=plan["model_sha256"],
                  units=plan["units"],recipe=plan["contract"]["reference"],native_executed=False,
                  cases_sha256=plan["cases_sha256"],summary_sha256=digest(output/"summary.csv"),
                  state_sha256=digest(output/"state.json"))
    atomic_json(output/"summary.json",result)
    return result

async def run(model, cases, output, *, units, profile="compact", resume=False, stop_after=None):
    require(profile in ("compact","full") and model.suffix.lower() in (".k",".key",".dyn")
            and cases.suffix.lower() == ".csv", "Expected a model, a CSV and an MCP profile")
    require(stop_after is None or type(stop_after) is int and 1 <= stop_after <= 50,"Invalid stop count")
    roots = tuple(Path(v) for v in os.getenv("LSPP_ALLOWED_ROOTS","").split(os.pathsep) if v)
    for path in (model,cases):
        root_guard(roots or (path.absolute().parent,))(path.absolute())
    model,cases = model.resolve(strict=True),cases.resolve(strict=True)
    require(model.is_file() and model.stat().st_size <= 64*1024**2
            and cases.is_file() and cases.stat().st_size <= 65536,"Expected bounded local files")
    source, raw = model.read_bytes(), cases.read_bytes()
    plan = dict(profile=profile, units=unit_label(units), model=str(model),cases=str(cases),
                model_sha256=hashlib.sha256(source).hexdigest(), cases_sha256=hashlib.sha256(raw).hexdigest(),
                rows=parameter_table(raw),field=locate(source),contract=contract(),
                sdk=version("ansys-dyna-core"), client_sha256=digest(Path(__file__)))
    root_guard((output.absolute().parent,))(output.absolute())
    output = output.resolve()
    if not resume:
        output.mkdir(parents=True,exist_ok=False)
    work = output/"work"
    snapshot = work/"model.k"
    journal = output/"state.json"

    def check_inputs():
        if not (digest(model) == digest(sweep.checked(output,snapshot)) == plan["model_sha256"]
                and digest(cases) == plan["cases_sha256"]):
            raise RuntimeError("Model or parameter file changed")

    root_guard((output,))(output/".lock")
    with sweep.exclusive(output/".lock"):
        if resume:
            data = sweep.read_json(output,journal)
            state = data["state"]
            require(sweep.fingerprint(state) == data["sha256"] and state["plan"] == plan,
                    "Changed study inputs or checkpoint")
            rows = state["rows"]
            check_inputs()
            require(sum(r["status"] == "running" for r in rows) <= 1, "More than one interrupted job")
            for case, row in zip(plan["rows"],rows,strict=True):
                require(row["status"] in ("running","pending","succeeded","failed"), "Invalid status")
                if row["status"] == "running":
                    candidates = sweep.job_ids(work) - set(row["before"])
                    require(len(candidates) == 1, "Interrupted job has no unique receipt")
                    job_id = candidates.pop()
                    require((work/"jobs"/job_id/"recipe-result.json").is_file(), "Interrupted job lacks a receipt")
                    receipt = verify_job(output, plan, case, job_id)
                    row.clear()
                    row.update(receipt)
        else:
            work.mkdir()
            (output/"decks").mkdir()
            shutil.copyfile(model,snapshot)
            rows = [dict(status="pending") for _ in plan["rows"]]

        def save():
            current = dict(plan=plan,rows=rows)
            atomic_json(journal,dict(state=current,sha256=sweep.fingerprint(current)))

        check_inputs()
        save()
        if resume:
            publish(output,plan,rows)
        if any(row["status"] == "pending" for row in rows):
            async with connect(work,profile) as session:
                hits = await call(session,profile,"find_recipe",task_id="P10",channel="keyword",include_candidates=True)
                selected, = [hit for hit in hits if hit["id"] == RECIPE]
                require(selected["backend"] == "keyword" and selected["native_executed"] is False
                        and selected["verification_level"] == "L1"
                        and all(selected[k] == v for k,v in plan["contract"].items()), "Different host recipe")

                async def worker(i):
                    check_inputs()
                    case = plan["rows"][i]
                    params = parameters(plan,case)
                    before = sweep.job_ids(work)
                    rows[i] = dict(status="running",before=sorted(before))
                    save()
                    response = await call(session,profile,"run_recipe",recipe=selected["reference"],
                                          model=str(snapshot),file_type="keyword",parameters=params)
                    job_id = response.get("job_id")
                    require(re.fullmatch("[0-9a-f]{32}",job_id or "") and job_id not in before,"Invalid job ID")
                    try:
                        return verify_job(output,plan,case,job_id,response)
                    except (ValueError,KeyError,TypeError,OSError) as exc:
                        return dict(status="failed",job_id=job_id,error=str(exc)[:300])

                with sweep.stop_request() as paused:
                    await sweep.dispatch(rows,worker,save,paused=paused,stop_after=stop_after)
        check_inputs()
        return publish(output,plan,rows)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("model","cases","output"):
        parser.add_argument("--"+key,type=Path,required=True)
    parser.add_argument("--units",required=True)
    parser.add_argument("--profile",choices=("compact","full"),default="compact")
    parser.add_argument("--stop-after",type=int)
    parser.add_argument("--resume",action="store_true")
    result = asyncio.run(run(**vars(parser.parse_args(argv))))
    print(json.dumps(result,indent=2))
    return int(bool(result["failed"]))


if __name__ == "__main__":
    raise SystemExit(main())
