"""Run a reversible, field-local edit of the public include_contact model via MCP."""

import argparse
import asyncio
import hashlib
import math
from pathlib import Path

from examples.workflows import include_impact as impact
from examples.workflows.engineering_request import call, connect, require
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.native.versions import require_capability
from ls_prepost_mcp.service import Service

MAIN = "mainboltaexpl.k"
TARGET = "bolted_connection_a.k"
SOURCE = {
    MAIN: "11558f0583b58d74cb092af5571bbdce14f4ca408e0958c08fd7f05dd9338e8f",
    TARGET: "409f5168355c5f364c87557e70b6ec7076f44d3441450150b11bb8263ae16794",
    "control_explicit.k": "1e9451d4c4d6278781525ce7e2bcd42026dd61639f6da435f2f6f632b8dd0d5f",
    "includes.k": "ed0e16ebfb74d367c0d9a060dc475ba01dd64dfe31235103e3fc96cd27425665",
}
EXPECT = dict(expected_counts=dict(nodes=1946, elements=1341), expected_part_ids=[10, 20, 100])
UNITS = "kg-mm-ms"  # Declared by this published fixture (stress in GPa).
PLASTIC = dict(keyword="*MAT_PLASTIC_KINEMATIC", match=dict(mid=10))
ELASTIC = dict(keyword="*MAT_ELASTIC", fields=dict(mid=901, ro=7.85e-6, e=210.0, pr=0.3))


def files(base):
    out = {}
    for name in SOURCE:
        p = base / name
        require(p.resolve(strict=True) == p and p.is_file() and p.stat().st_nlink == 1
                and 0 < p.stat().st_size <= 1_000_000, "Unexpected file in the four-file Bolt A tree")
        out[name] = p.read_bytes()
    return out


def digests(contents):
    return {name: hashlib.sha256(body).hexdigest() for name, body in contents.items()}


def verify_edit(old, new, action, yield_gpa):
    """Independent fixed-column and byte-range checks for the pinned published deck."""
    require(set(old) == set(new) == set(SOURCE)
            and [k for k in old if old[k] != new[k]] == [TARGET], "Changes outside the material include")
    a, b = (deck[TARGET].splitlines(keepends=True) for deck in (old, new))
    if action == "set":
        require(len(a) == len(b) and a[:158] == b[:158] and a[159:] == b[159:]
                and a[158][:40] == b[158][:40] and a[158][50:] == b[158][50:]
                and a[158][40:50].strip() == b"0.18" and float(b[158][40:50]) == yield_gpa,
                "Expected only SIGY at line 159, columns 41–50")
        return
    require(action in ("insert", "delete"), "Unknown edit")
    if action == "delete":
        a, b = b, a
    # This fixture pins the complete field guide and all four lexical values.
    # Do not derive an oracle from the card formatter that produced the edit.
    names = (b"ro", b"e", b"pr", b"da", b"db", b"unused")
    comment = b"$#" + b"mid".rjust(8) + b"".join(s.rjust(10) for s in names) + b"\n"
    fields = b"".join(s.rjust(10) for s in (b"901", b"7.85e-06", b"210.0", b"0.3")) + b"\n"
    require(len(b) == len(a) + 3 and b[:156] == a[:156] and b[159:] == a[156:]
            and b[156:159] == [b"*MAT_ELASTIC\n", comment, fields],
            "Wrong insertion position, field guide or fixed-column values")
    row = b[158]
    require(int(row[:10]) == 901 and tuple(float(row[i:i+10]) for i in (10, 20, 30)) == (7.85e-6, 210., .3),
            "Incorrect inserted material fields")


async def parameter_fields(session, profile, main, yield_gpa, log):
    """Cross-check the model_info inventory and field-level replies from the same MCP session."""
    async def read(**options):
        request = dict(model=str(main), **options)
        raw = await call(session, profile, "model_info", **request)
        result = JobResult.model_validate(raw)
        require(result.operation == "model_info" and result.backend == "keyword-engine"
                and result.status == "succeeded" and not result.error and not result.artifacts
                and result.data["read_only"] is True and not result.data.get("errors"),
                "Expected a successful read-only MCP model_info result")
        log.append(dict(request=request, response=raw))
        return result.data

    async def field_at(keyword, field, path, match=None):
        data = await read(keyword=keyword, fields=[field], **({"match": match} if match else {}))
        require(data["keyword"] == keyword and data["match"] == (match or {}) and data["count"] == 1
                and len(data["results"]) == 1, "Expected one matching card")
        row, = data["results"]
        require(row["keyword"] == keyword and Path(row["file"]) == path and set(row["fields"]) == {field}
                and not row.get("error") and not row["fields"][field].get("error"),
                "Unexpected field identity or unresolved reference")
        return row["fields"][field]

    definitions = (await read())["parameters"]
    rows = []
    for keyword, field, name, line, text, value in (
        ("*CONTROL_TERMINATION", "endtim", "tEnd", 82, "5.0", 5.0),
        ("*DATABASE_BINARY_D3PLOT", "dt", "dtPlot", 135, "TEnd/100.0", 5.0 / 100.0),
    ):
        item = await field_at(keyword, field, main)
        records = [p for p in definitions if p["name"].casefold() == name.casefold()]
        require(len(records) == 1, "Missing or ambiguous parameter definition")
        param, = records
        require(item["line"] == line and item["parameter"] == param["name"] == name and item["raw"] == "&" + name
                and item["value"] == param["value"] == value and param["raw"] == text and not param["error"]
                and param["expression"] is (name == "dtPlot") and not param["local"] and Path(param["file"]) == main,
                "Parameter source or evaluated value changed")
        if "definition" in item:
            require(item["definition"] == {k: param[k] for k in ("name", "raw", "expression", "local", "file", "line")},
                    "Card definition differs from the parameter inventory")
        rows.append(dict(keyword=keyword, field=field, line=line, token=item["raw"], source=param["raw"],
                         value=item["value"], expression=param["expression"], units="ms"))
    sigy = await field_at(PLASTIC["keyword"], "sigy", main.parent / TARGET, PLASTIC["match"])
    require(sigy["line"] == 159 and sigy["value"] == yield_gpa and sigy["parameter"] is None,
            "Material field did not round-trip")
    return rows


def receipt(service, result, request):
    manifest = service.jobs.get(result.job_id)
    require(manifest["action"] == result.operation and manifest["status"] == result.status
            and manifest["result"] == result.model_dump(mode="json")
            and manifest["parameters"] == request, "Job identity mismatch")


def verify_artifacts(work, model, result):
    changes = result.data["changes"]
    check = result.data
    main = work / "jobs" / result.job_id / "deck" / MAIN
    require(result.operation == "edit_keywords" and result.status == "succeeded"
            and result.check_status == "passed" and not result.error and not check["new_dangling"]
            and Path(check["main"]) == main and check["modified_files"] == [str(model.parent / TARGET)]
            and len(changes) == 1 and changes[0]["exact"] is True
            and changes[0]["file"] == str(model.parent / TARGET), "Unverified P02 edit")
    contents = files(main.parent)
    hashes = digests(contents)
    require(len(result.artifacts) == len(SOURCE)
            and {Path(a.path): a.sha256 for a in result.artifacts} == {main.parent / k: v for k, v in hashes.items()},
            "Edited file manifest mismatch")
    for item in result.artifacts:
        name = Path(item.path).name
        require(item.kind == "keyword" and item.verification == "verified" and item.size_bytes == len(contents[name])
                and Path(item.metadata["source"]) == model.parent / name
                and item.metadata["modified"] is (name == TARGET), "Artifact binding mismatch")
    return main, contents


def rejected(service, main, result):
    require(result.operation == "edit_keywords" and result.status == "failed"
            and "dangling" in result.error["message"] and "main" not in result.data
            and not result.artifacts and not (service.settings.workspace / "jobs" / result.job_id / "deck").exists(),
            "Unexpected output after deleting a referenced material")
    dangling, = result.data["new_dangling"]
    require(dangling == dict(kind="material", id=10, keyword="*PART", file=str(main.parent / TARGET),
                             line=153, field="mid", row=10), "Wrong dangling reference identity")
    return dict(job_id=result.job_id, status=result.status, dangling=dict(dangling, file=TARGET))


async def reopen(service, session, profile, main, before, caps):
    row, = impact.impact(main.parent, [dict(path=MAIN, **EXPECT)], TARGET)["affected"]
    result = JobResult.model_validate(await call(session, profile, "save_model", model=str(main), **EXPECT))
    require(result.operation == "save_model" and service.jobs.get(result.job_id)["result"]
            == result.model_dump(mode="json"), "Wrong save job")
    proof = impact._verify(service, main, result, row)
    require(files(main.parent) == files(Path(result.data["main"]).parent) == before
            and sorted(proof["part_ids"]) == EXPECT["expected_part_ids"]
            and all(proof["counts"][k] == v for k, v in EXPECT["expected_counts"].items()),
            "Saved include tree or entity inventory changed")
    for job_id in proof["native_jobs"]:
        process = service.jobs.get(job_id)["process"]
        require(process["capabilities"]["file_version"] == caps["file_version"], "Executable version changed")
    return proof


async def run(source, output, yield_gpa, profile="compact", native_executable=None):
    source, output = impact._local(source), impact._local(output)
    require(source.name == MAIN and not output.is_relative_to(source.parent), "Use the published main and a separate output")
    require(type(yield_gpa) in (int, float) and math.isfinite(yield_gpa)
            and yield_gpa > 0 and yield_gpa != 0.18, "Supply a changed positive SIGY in GPa")
    require(profile in ("full", "compact"), "Unknown MCP profile")
    original = files(source.parent)
    require(digests(original) == SOURCE, "Unexpected include_contact revision")
    exe = impact._local(native_executable) if native_executable else None
    caps = require_capability(exe, "batch") if exe else None
    output.mkdir(parents=True, exist_ok=False)
    work = output / "work"
    # Only these four, individually verified files are visible to the MCP server.
    staged = work / "input"
    staged.mkdir(parents=True)
    for name, body in original.items():
        with (staged / name).open("xb") as stream:
            stream.write(body)
    main = staged / MAIN
    service = Service(Settings(work, exe))
    logs = dict(before=[], after=[])
    report = dict(source=SOURCE, profile=profile, yield_gpa=yield_gpa, units=UNITS,
                  version=caps["file_version"] if caps else None, edits=[], saves=[])
    snapshots = {staged: original}
    async with connect(work, profile, exe) as session:
        params = await parameter_fields(session, profile, main, 0.18, logs["before"])
        report["parameters"] = params
        for op, line in (
            (dict(op="set", **PLASTIC, field="sigy", value=yield_gpa), 159),
            (dict(op="insert", file=TARGET, before=PLASTIC, card=ELASTIC, units=UNITS), 157),
            (dict(op="delete", keyword="*MAT_ELASTIC", match=dict(mid=901)), 157),
        ):
            request = dict(model=str(main), edits=[op])
            result = JobResult.model_validate(await call(session, profile, "edit_keywords", **request))
            receipt(service, result, request)
            previous = main.parent
            main, contents = verify_artifacts(work, main, result)
            require(result.data["changes"][0]["line"] == line, "Wrong edit site")
            verify_edit(snapshots[previous], contents, op["op"], yield_gpa)
            snapshots[main.parent] = contents
            step = dict(operation=op["op"], line=line, job_id=result.job_id, sha256=digests(contents))
            report["edits"].append(step)
            if op["op"] == "delete":
                observed = await parameter_fields(session, profile, main, yield_gpa, logs["after"])
                require(step["sha256"] == report["edits"][0]["sha256"] and observed == params,
                        "Insert/delete did not restore the field-edited model")
            if exe and op["op"] != "set":
                report["saves"].append(await reopen(service, session, profile, main, contents, caps))
        # Ask for a complete dangling-reference report, without permitting publication of the invalid model.
        request = dict(model=str(main), edits=[dict(op="delete", **PLASTIC, force=True)])
        result = JobResult.model_validate(await call(session, profile, "edit_keywords", **request))
        receipt(service, result, request)
        report["rejected"] = rejected(service, main, result)
    require(files(source.parent) == original and all(files(path) == content for path, content in snapshots.items()),
            "An input or an earlier job changed")
    report["status"] = "verified" if exe else "host_only"
    reads = output / "parameter_reads.json"
    impact._write(reads, logs)
    report["parameter_reads_sha256"] = hashlib.sha256(reads.read_bytes()).hexdigest()
    impact._write(output / "report.json", report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--yield-gpa", required=True, type=float)
    parser.add_argument("--profile", choices=("full", "compact"), default="compact")
    parser.add_argument("--native-executable", type=Path, help="Explicit opt-in for two save/reopen pairs")
    report = asyncio.run(run(**vars(parser.parse_args())))
    print(report["status"], report["version"], len(report["edits"]), "edits", len(report["saves"]), "saves")


if __name__ == "__main__":
    main()
