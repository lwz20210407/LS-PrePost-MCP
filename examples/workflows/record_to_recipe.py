"""A07. Project recorded global keyword distances into a typed MCP workflow.

Only explicit global axes and unit scale on one flat model are supported.
The annotated recording is never sent to the engine. Unknown operations
remain unverified review items. The optional headless replay uses A08
node_distance, not raw GUI commands. Its CSV parameters also feed A09.
"""
import argparse
import asyncio
import csv
import hashlib
import json
import math
import os
import re
import shutil
from pathlib import Path

from examples.workflows import measure_mesh as mesh
from examples.workflows import recipe_sweep as sweep
from examples.workflows.engineering_request import call, connect, require
from examples.workflows.macro_pick import digest
from ls_prepost_mcp.core.script_parameters import render_cfile
from ls_prepost_mcp.domain.model.access import root_guard
from ls_prepost_mcp.jobs import atomic_json

AXES = "measure axes set 0"
SCALE = "measure scalefactor 1"
TEMPLATE = AXES + "\n" + SCALE + "\nmeasure dist N{{start_id}} N{{end_id}}\n"
NAME = "Recorded global distance"
RECIPE = "node_distance"
# Exact body of the generated end-of-program count probe in programs.py.
COMPLETE_SHA256 = "74f6c6550531f8c544db8f07a4c571befb1c9e990fb6f4f3ab788f9c55060207"
VIEWS = frozenset("top bottom left right front back home shad wire hide edge feat grid view ac "
                  "parallel perspective".split()) | {"isometric x"}
PAIR = re.compile(r"measure dist N([1-9][0-9]{0,9}) N([1-9][0-9]{0,9})", re.ASCII | re.IGNORECASE)
OPEN = re.compile(r'open keyword (?:"([^"]+)"|([^ "]+))', re.ASCII | re.IGNORECASE)


def pair(a, b):
    require(a != b and all(type(i) is int and 1 <= i <= 2_000_000_000 for i in (a,b)),
            "Expected two distinct node user IDs")
    return dict(start_id=a, end_id=b)


def parse(source, model, data):
    """Account for every line. Never interpolate paths, opaque commands or free text."""
    require(0 < len(data) <= 1024**2 and b"\x00" not in data, "Expected up to 1 MiB of UTF-8 commands")
    text = data.decode("utf-8-sig")
    require(not re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\x85\u2028\u2029]", text), "Unexpected control code")
    items, queries, blockers, retained = [], [], [], []
    axes = scale = opened = reset = ended = completed = False
    for number, raw in enumerate(text.splitlines(keepends=True), 1):
        original = raw.rstrip("\r\n")
        line = re.sub(r"[ \t]+", " ", original.strip(" \t"))
        cmd = line.lower()
        match = PAIR.fullmatch(line)
        target = OPEN.fullmatch(original.strip(" \t"))
        kind = "unverified"
        if not line or line.startswith(("$", "#")):
            kind = "comment"
        elif ended:
            pass
        elif cmd in VIEWS or re.fullmatch("(showlegend|showtriad|timestamp|title toggle) [01]", cmd):
            kind = "view"
        elif cmd == "new" and not (reset or opened or axes or scale or queries):
            reset = True
            kind = "reset"
        elif target and not (opened or axes or scale or queries):
            path = target[1] or target[2]
            # Only match the supplied file or the adjacent staged snapshot,
            # never open an arbitrary path copied from a recording.
            if source.parent / path == model or (
                path == "input_data" and sibling_matches(source, path, digest(model))
            ):
                opened = True
                kind = "keyword"
        elif cmd == AXES and not completed:
            axes = True
            kind = "axes"
        elif cmd == SCALE and not completed:
            scale = True
            kind = "scale"
        elif match and axes and scale and not completed and (not reset or opened):
            params = pair(*map(int, match.groups()))
            queries.append(dict(line=number, parameters=params))
            kind = "distance"
        elif (cmd == 'runscript "complete.scl"' and queries and not completed
              and sibling_matches(source, "complete.scl", COMPLETE_SHA256)):
            kind = "completion"
            completed = True
        elif cmd in {"exit","quit"}:
            ended = True
            kind = "end"
        if kind == "unverified":
            blockers.append(number)
        if kind != "view":
            retained.append(raw)
        items.append(dict(line=number, command=original, classification=kind))
    require(len(queries) <= 50, "At most 50 queries")
    return dict(lines=items, queries=queries, unverified=blockers), "".join(retained)


def sibling_matches(source, name, expected):
    file = source.parent / name
    return (file.is_file() and file.resolve(strict=True) == file
            and digest(file) == expected)


def definition(model, defaults, bound):
    values = {k: {"$param": k} for k in defaults} if bound else defaults
    arguments = dict(recipe=RECIPE, parameters=values, model=str(model), file_type="keyword", launch_mode="c")
    return dict(schema_version=1, name=NAME, defaults=defaults if bound else {},
                steps=[dict(id="distance", action="run_recipe", arguments=arguments)])


def workflow_artifact(work, result, expected):
    artifact, = result["artifacts"]
    job_id = result["job_id"]
    require(result["status"] == "succeeded" and re.fullmatch("[0-9a-f]{32}", job_id), "Workflow not created")
    file = sweep.checked(work, work / "jobs" / job_id / "workflow.json")
    require(artifact["kind"] == "json" and artifact["validated"] is True and Path(artifact["path"]) == file
            and artifact["size"] == file.stat().st_size and artifact["sha256"] == digest(file)
            and json.loads(file.read_bytes()) == expected, "Workflow differs from expected projection")
    return file


async def compile_workflow(session, profile, snapshot, defaults):
    base = definition(snapshot, defaults, False)
    raw = await call(session, profile, "create_workflow", name=NAME, steps=base["steps"])
    source = workflow_artifact(snapshot.parent, raw, base)
    bindings = [dict(step_id="distance", path=["parameters", key], parameter=key) for key in defaults]
    bound = await call(session, profile, "parameterize_workflow", path=str(source), bindings=bindings)
    return workflow_artifact(snapshot.parent, bound, definition(snapshot, defaults, True))


def export_cases(output, queries, pairs):
    require(1 <= len(queries) + len(pairs) <= 50, "Expected 1 to 50 total cases")
    table = output / "cases.csv"
    with table.open("x", newline="", encoding="ascii") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(["id","start_id","end_id"])
        for q in queries:
            writer.writerow([f"line_{q['line']}", *q["parameters"].values()])
        for n, ids in enumerate(pairs, 1):
            writer.writerow([f"pair_{n}", *pair(*ids).values()])
    return table


def check_execution(result, work, filename, params, plan):
    job_id = result["job_id"]
    require(re.fullmatch("[0-9a-f]{32}", job_id) and result["action"] == "run_workflow"
            and result["status"] == "succeeded", f"Workflow failed: {result.get('error')}")
    job = work / "jobs" / job_id
    data = result["data"]
    require(sweep.read_json(work, job / "job.json") == result and result["parameters"]["parameters"] == params
            and Path(result["parameters"]["path"]) == filename
            and sweep.read_json(work, job / "definition.json") == definition(work / "model.k",
                        plan["rows"][0]["parameters"], True)
            and data["gates"]["distance"]["passed"] is True
            and data["attempted_steps"] == data["completed_steps"] == 1
            and set(data["steps"]) == {"distance"} and data["failed_step"] is None,
            "Unexpected workflow result")
    raw = data["steps"]["distance"]
    return sweep.verified(plan, work / "model.k", dict(parameters=params), raw["job_id"], raw)


L2 = '''"""Run with pytest from the checkout and an explicit A07_L2_EXECUTABLE."""
import asyncio
import json
import math
import os
from pathlib import Path

import pytest

from examples.workflows.record_to_recipe import run


@pytest.mark.skipif(not os.getenv("A07_L2_EXECUTABLE"), reason="Explicit native opt-in required")
def test_recorded_distance(tmp_path):
    original = json.loads(Path(__file__).with_name("summary.json").read_bytes())
    result = asyncio.run(run(Path(original["recording"]), Path(original["model"]), tmp_path / "replay",
                            profile=original["profile"], pairs=original["pairs"],
                            executable=Path(os.environ["A07_L2_EXECUTABLE"])))
    assert result["recording_sha256"] == original["recording_sha256"]
    assert result["model_sha256"] == original["model_sha256"]
    assert result["status"] == "succeeded"
    for actual, expected in zip(result["cases"], original["cases"], strict=True):
        assert actual["parameters"] == expected["parameters"]
        for key, target in expected["reference"].items():
            assert math.isclose(actual["result"]["values"][key], target, rel_tol=1e-6)
'''

def measurement_log(path, queries, references):
    """Check ordered native echoes, user IDs, XYZ and all four displayed measurements."""
    require(path.is_file() and path.stat().st_size <= 16*1024**2, "Expected a native message log")
    lines = path.read_bytes().decode("utf8", errors="replace").splitlines()
    positions = [n for n, line in enumerate(lines) if line.strip().lower().startswith("measure dist ")]
    outputs = []
    for index, query, ref in zip(positions, queries, references, strict=True):
        match = PAIR.fullmatch(lines[index].strip())
        require(match and pair(*map(int, match.groups())) == query["parameters"], "Different native query")
        displayed = []
        for offset, end in ((1, "start"), (2, "end")):
            node = re.fullmatch(r"Nid#\s+([0-9]+), xyz=(\S+)", lines[index + offset].strip())
            require(node and int(node[1]) == ref[end+"_id"], "Different measured node")
            displayed.extend(map(float, node[2].split(",")))
        row = re.fullmatch(r"dx=(\S+) dy=(\S+) dz=(\S+) dist=(\S+)",lines[index+3].strip())
        require(row, "Missing native distance")
        values = list(map(float, row.groups()))
        expected = [*ref["start_xyz"], *ref["end_xyz"], *ref["delta"], ref["distance"]]
        require(all(math.isfinite(x) and math.isclose(x, y, rel_tol=1e-5)
                    for x, y in zip(displayed+values, expected, strict=True)), "Native log differs from model")
        outputs.append(dict(zip(("dx","dy","dz","distance"), values, strict=True)))
    return outputs


async def run(recording, model, output, *, profile="compact", pairs=(), executable=None, log=None):
    require(profile in ("compact","full") and recording.suffix.lower() == ".cfile",
            "Expected a .cfile and a supported profile")
    roots = tuple(Path(v) for v in os.getenv("LSPP_ALLOWED_ROOTS","").split(os.pathsep) if v)
    for path in (recording, model, log):
        if path is not None:
            root_guard(roots or (path.absolute().parent,))(path.absolute())
    recording, model = recording.resolve(strict=True), model.resolve(strict=True)
    require(recording.is_file() and recording.stat().st_size <= 1024**2 and model.is_file(),
            "Expected local recording and model files")
    raw = recording.read_bytes()
    checksum = digest(model)
    report, retained = parse(recording, model, raw)
    output = output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    (output / "source.txt").write_bytes(raw)
    (output / "retained.txt").write_bytes(retained.encode())
    atomic_json(output / "review.json", report)
    queries = report["queries"]
    summary = dict(recording=str(recording), recording_sha256=hashlib.sha256(raw).hexdigest(),
                   model=str(model), model_sha256=checksum, profile=profile, recipe=RECIPE,
                   projection="global_keyword_distance", units="as_stored", pairs=list(pairs),
                   unverified=report["unverified"], review_sha256=digest(output / "review.json"))
    if report["unverified"] or not queries:
        summary.update(status="needs_review", executed=False)
        atomic_json(output / "summary.json", summary)
        return summary

    table = export_cases(output, queries, pairs)
    if executable:
        executable = executable.resolve(strict=True)
    plan = sweep.identify(model, table, RECIPE, profile, executable, "c")
    require(checksum == plan["model_sha256"], "Recording model changed")
    work = output / "work"
    work.mkdir()
    snapshot = work / "model.k"
    shutil.copyfile(model, snapshot)
    refs = [mesh.reference(snapshot, **case["parameters"]) for case in plan["rows"]]
    if log is not None:
        log = log.resolve(strict=True)
        require(log == recording.with_name("lspost.msg"), "Use the recording's own message log")
        summary.update(log=str(log), log_sha256=digest(log),
                       recorded_values=measurement_log(log,queries,refs[:len(queries)]))

    template = output / "distance.cfile"
    template.write_bytes(TEMPLATE.encode())
    summary.update(template_sha256=digest(template), cases_sha256=plan["cases_sha256"],
                   source=plan["source"], engine=plan["engine"], cases=[])

    def unchanged():
        sweep.check_inputs(plan, snapshot)
        require(digest(recording) == summary["recording_sha256"]
                and digest(template) == summary["template_sha256"]
                and (log is None or digest(log) == summary["log_sha256"]), "Recording or template changed")

    unchanged()
    async with connect(work, profile, executable) as session:
        defaults = plan["rows"][0]["parameters"]
        identities = await mesh.discover(session, profile, {RECIPE: defaults})
        require(identities[RECIPE] == plan["source"], "Different bundled recipe")
        filename = await compile_workflow(session, profile, snapshot, defaults)
        summary.update(workflow=str(filename), workflow_sha256=digest(filename))
        seen = set()
        for row, ref in zip(plan["rows"], refs, strict=True):
            params = row["parameters"]
            path = output / (row["id"] + ".cfile")
            path.write_bytes(render_cfile(TEMPLATE, params).encode())
            values = dict(zip(("dx","dy","dz","distance"), [*ref["delta"],ref["distance"]], strict=True))
            case = dict(**row, reference=values, cfile=path.name, cfile_sha256=digest(path))
            preview = await call(session, profile, "inspect_workflow", path=str(filename), parameters=params)
            step, = preview["steps"]
            require(preview["ready"] is True and preview["executed"] is False
                    and step["method"] == "run_recipe" and step["route"] == "service",
                    "Unexpected workflow preflight")
            if executable:
                unchanged()
                require(digest(filename) == summary["workflow_sha256"], "Workflow file changed")
                result = await call(session, profile, "run_workflow", path=str(filename), parameters=params)
                receipt = check_execution(result, work, filename, params, plan)
                require(receipt["job_id"] not in seen, "Reused measurement job")
                seen.add(receipt["job_id"])
                case.update(workflow_job=result["job_id"], result=receipt)
            summary["cases"].append(case)
    unchanged()
    if executable:
        require(digest(executable) == plan["engine"]["sha256"], "Engine changed")
    (output / "test_recording_l2.py").write_bytes(L2.encode())
    summary.update(status="succeeded" if executable else "checked", executed=bool(executable))
    atomic_json(output / "summary.json", summary)
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("model","recording","output"):
        parser.add_argument("--"+key, type=Path, required=True)
    parser.add_argument("--profile", choices=["compact","full"], default="compact")
    parser.add_argument("--native-executable", type=Path, dest="executable")
    parser.add_argument("--measurement-log", type=Path, dest="log")
    parser.add_argument("--pair", nargs=2, type=int, metavar=("FROM","TO"), action="append",
                        dest="pairs", default=[])
    summary = asyncio.run(run(**vars(parser.parse_args(argv))))
    print(json.dumps(summary, indent=2))
    return int(summary["status"] == "needs_review")


if __name__ == "__main__":
    raise SystemExit(main())
