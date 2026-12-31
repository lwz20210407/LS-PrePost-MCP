"""Cross-check four fixed block/plate inputs against recorded LS-PrePost Contact Check commands."""

import argparse
import asyncio
import json
import math
import os
import re
from pathlib import Path

from examples.workflows import include_impact as impact
from examples.workflows.engineering_request import call, connect, require
from examples.workflows.fixture_roundtrip import fixture
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.core.native_log import decode_with_info
from ls_prepost_mcp.engine.batch import BatchEngine
from ls_prepost_mcp.engine.jobs import BatchJob
from ls_prepost_mcp.native import commands
from ls_prepost_mcp.native.versions import require_capability
from ls_prepost_mcp.service import Service

NODES = list(range(101, 110))
REPORT = "nodal-penetrations.txt"
TOLERANCE = 1.e-4
# The footprint spans -5 to +5 in X and Y. Only plate node 38 is strictly under it.
# The plate top is at 4 mm, the block starts at 5 mm and moves down by 1.4 mm.
DEPTH = .4
CHECKS = {
    "surface": "inipene check contact 2 1 3 3 0 0 1 1 2 0 1 19 0 1.025 0 -1 0 0 0 0 1",
    "nodes": "inipene check contact 1 1 4 3 0 0 1 1 2 0 1 17 0 1.025 0 -1 0 0 0 0 1",
}
PINS = {
    "surface-overlap": "7a8c1ec46cbb2ce2ec08ab51e5d8c2a8d6898e070eee7f7a3a21bc4767195d7a",
    "surface-gap": "ce8f484e61b068c9565401825729cea0df98eb829a67a39d911efb97176bd2a3",
    "nodes-overlap": "4716be811d202416b7f9bc518d58d1fec275bdcc15200f6acf99c9e825ae045b",
    "nodes-gap": "fd3ba8780f0c8d5fb5c864228bbd74f4fec6c26b3b561b254d4a2eed696f88a0",
}
OBSERVE = """import json, os
import DataCenter as dc
record = {}
for key in ("num_nodes", "num_elements", "num_solid_elements", "num_parts"):
    record[key] = int(dc.get_data(key))
ids = dc.get_data("validpart_ids")
record["parts"] = sorted(int(ids[i]) for i in range(len(ids)))
record["model"] = str(dc.get_data("model_directory"))
record["pid"] = os.getpid()
with open(TARGET, "x") as out:
    json.dump(record, out)
"""


def contact(family):
    require(family in CHECKS, "Unknown contact family")
    recipe = "automatic_" + family + "_to_surface"
    a = {"part": 2} if family == "surface" else {"nodes": NODES.copy()}
    return dict(op="add_contact", recipe=recipe, a=a, b={"part": 1}, params=dict(fs=.15, fd=.12))


def verify_host(path, result, family, overlap):
    expected = NODES if overlap else []
    require(result["operation"] == "check_model" and result["status"] == "succeeded"
            and result["data"]["read_only"] is True, "Unconfirmed host check")
    check = result["data"]["contact_geometry"]
    coverage = check["coverage"]
    require(check["method"] == "keyword_triangle_gap" and check["native_verified"] is False
            and check["read_only"] is True and check["units"] == "model_coordinates"
            and check["tolerance"] == TOLERANCE and not check["not_checked"] and coverage["complete"] is True
            and coverage["status"] == "passed" and coverage["total_contacts"] == coverage["evaluated_contacts"] == 1
            and coverage["candidate_nodes_found"] == coverage["candidate_nodes_reported"] == len(expected),
            "Missing or incomplete one-way geometric coverage")
    row, = check["evaluated"]
    n = 26 if family == "surface" else 9
    require(row["keyword"] == "*CONTACT_" + contact(family)["recipe"].upper() and Path(row["file"]) == path
            and row["checked"] is True and row["penetrating"] == len(expected) and row["master_faces"] == 48
            and row["slave_nodes"] == n and row["coverage"] == dict(slave_nodes=n, nearest_feature_evaluated=n,
                                                                      unsearched_slave_nodes=0)
            and row["master"] == {"parts": [1]} and row["slave"] == ({"parts": [2]} if n == 26 else {"node_set": 1})
            and abs(row["max_depth"] - (DEPTH if overlap else 0.)) <= 1e-12, "Unexpected contact sides or count")
    candidates = [dict(contact_index=0, keyword=row["keyword"], file=row["file"], line=row["line"], **item)
                  for item in row["nodes"]]
    require(candidates == check["candidates"] and sorted(c["node"] for c in candidates) == expected
            and all(abs(c["depth"] - DEPTH) <= 1e-12 and len(set(c["master_face"])) == 4
                    and set(c["master_face"]) <= set(range(26, 51)) for c in candidates),
            "Host node identities, faces or depths changed")
    return {c["node"]: c["depth"] for c in candidates}


def parse_vectors(text):
    values = {}
    for line in text.splitlines():
        fields = line.split()
        require(len(fields) == 4 and re.fullmatch("[1-9][0-9]*", fields[0]), "Invalid nodal report row")
        uid = int(fields[0])
        vector = [float(value) for value in fields[1:]]
        require(uid not in values and all(math.isfinite(x) for x in vector), "Duplicate or invalid node vector")
        values[uid] = vector
    require(values, "Empty native report")
    return values


def compare_native(family, overlap, hosts, log, report):
    """Keep host A-to-B results separate from the additional plate-side vector."""
    require(family in CHECKS and sorted(hosts) == (NODES if overlap else [])
            and all(abs(v - DEPTH) <= 1e-12 for v in hosts.values()), "Unverified host candidates")
    extra = [38] if family == "surface" and overlap else []
    count = len(hosts) + len(extra)
    lines = log.splitlines()
    marker = f"{count} nodes to surface penetrations for contact 1"
    checks = [line for line in lines if line.startswith("inipene check")]
    require(checks == [CHECKS[family]] and [s for s in lines if "penetrations for contact" in s] == [marker]
            and lines.count("exit") == 1 and lines.index(CHECKS[family]) < lines.index(marker) < lines.index("exit"),
            "Missing or inconsistent native Contact Check")
    peaks = [s for s in lines if s.startswith("Largest penetration")]
    dumps = [s for s in lines if s.startswith("inipene dump") or "penetrating nodes written" in s]
    if overlap:
        require(report is not None and dumps == ['inipene dump  "' + REPORT + '"',
                f"{count} penetrating nodes written to file: {REPORT}"] and len(peaks) == 1
                and lines.index(marker) < lines.index(peaks[0]) < lines.index(dumps[0]) < lines.index(dumps[1])
                < lines.index("exit"), "Missing or inconsistent native report")
        vectors = parse_vectors(report)
        require(sorted(vectors) == sorted([*hosts, *extra]), "Unexpected node IDs in native report")
        for uid, (x, y, z) in vectors.items():
            expected = DEPTH if uid in extra else -hosts[uid]
            require(x == y == 0. and abs(z - expected) <= 1.1e-5, "Wrong native direction or depth")
        peak = max(abs(v[2]) for v in vectors.values())
        require(peaks == [f"Largest penetration. dist.: {peak:.6f}"], "Disagreement with logged maximum")
    else:
        require(report is None and not peaks and not dumps, "Unexpected penetration output for clear geometry")
        vectors, peak = {}, 0.
    return dict(native_count=count, max_depth_mm=peak, vectors_mm=vectors, matched_a_to_b=sorted(hosts),
                additional_plate_nodes=extra, exact_node_set_agreement=not extra)


def regular(path, maximum):
    require(path.resolve(strict=True) == path and path.is_file() and path.stat().st_nlink == 1
            and 0 < path.stat().st_size <= maximum, "Expected a bounded, unique local file")
    return path.read_bytes()


def native_case(exe, root, source, family, overlap, hosts, version):
    name = family + ("-overlap" if overlap else "-gap")
    require(impact._sha(source) == PINS[name], "Unreviewed keyword input")
    root.mkdir()
    model = root / "contact.k"
    with model.open("xb") as stream:
        stream.write(regular(source, 100_000))
    require(impact._sha(model) == PINS[name], "Contact staging mismatch")
    observed = root / "observed.json"
    command = root / "input.cfile"
    reader = root / "observe.py"
    reader.write_text(OBSERVE.replace("TARGET", ascii(str(observed))), encoding="ascii")
    steps = [commands.open_model(model), commands.run_script(reader), "inipene contactoff", "selectentity getalllabel",
             "edge", "inipene savestate", "inipene display 14;", "inipene contactoff", "displayentity Contact General on 1",
             CHECKS[family]]
    # Only a fixed basename in this fresh job. The absolute-path pilot stalled after writing the file.
    report = root / REPORT
    require(not os.path.lexists(report) and not os.path.lexists(observed), "Stale native output")
    if overlap:
        steps.append("inipene dump  " + commands.quoted_path(REPORT))
    commands.write_cfile(command, [*steps, "exit"])
    before = [impact._sha(p) for p in (command, reader, model)]
    result = BatchEngine().run(BatchJob(exe, command, root, 60, graphics=False))
    impact._write(root / "process.json", result.model_dump(mode="json"))
    proc = result.data
    alias = proc.get("workspace_alias")
    if alias:
        require(alias["path"] == proc["cwd"] and Path(alias["target"]) == root, "Unbound execution alias")
    require(result.status == "unverified" and result.job_id == root.name and result.error is None
            and proc["timed_out"] is proc["graphics"] is False and proc["returncode"] == 0
            and not proc["diagnostics"] and "-nographics" in proc["argv"] and (alias or Path(proc["cwd"]) == root)
            and proc["configuration"]["source_modified"] is False and proc["capabilities"]["file_version"] == version,
            f"Unsuccessful batch process for {name}")
    record = json.loads(regular(observed, 4096))
    require(record["pid"] == proc["pid"] and Path(record["model"]).resolve(strict=True) == model
            and record["parts"] == [1, 2] and record["num_nodes"] == 77 and record["num_parts"] == 2
            and record["num_solid_elements"] == record["num_elements"] == 24, "Wrong process or model")
    log, decode = decode_with_info(regular(root / "lspost.msg", 1_000_000))
    require(not decode["lossy"] and before == [impact._sha(p) for p in (command, reader, model)]
            and impact._sha(source) == PINS[name], "Changed inputs or unreadable native log")
    text = regular(report, 4096).decode("ascii") if os.path.lexists(report) else None
    checked = compare_native(family, overlap, hosts, log, text)
    return dict(checked, file_version=version, cfile_sha256=before[0], log_sha256=impact._sha(root / "lspost.msg"),
                report_sha256=impact._sha(report) if text is not None else None)


async def edit(service, session, profile, path, operation, item):
    argument = "entities" if operation == "create_entities" else "operations"
    result = JobResult.model_validate(await call(session, profile, operation, model=str(path), **{argument: [item]}))
    job = service.jobs.get(result.job_id)
    require(result.operation == operation and result.status == "succeeded" and result.check_status == "passed"
            and job["parameters"] == dict(model=str(path), edits=[item])
            and job["result"] == result.model_dump(mode="json") and not result.data["new_dangling"],
            "Unverified contact fixture edit")
    out = service.settings.workspace / "jobs" / result.job_id / "deck" / path.name
    artifact, = result.artifacts
    require(out == out.resolve(strict=True) == Path(result.data["main"]) == Path(artifact.path)
            and artifact.verification == "verified" and artifact.sha256 == impact._sha(out)
            and artifact.size_bytes == out.stat().st_size and Path(artifact.metadata["source"]) == path,
            "Unexpected edited artifact")
    return out, result.job_id


async def run(output, profile="compact", native_executable=None):
    output = impact._local(output)
    require(profile in ("compact", "full"), "Unexpected profile")
    exe = impact._local(native_executable) if native_executable else None
    version = require_capability(exe, "batch")["file_version"] if exe else None
    require(version in (None, "4.13.0.1", "4.14.0.1"), "Unreviewed Contact Check version")
    output.mkdir(parents=True, exist_ok=False)
    work = output / "work"
    work.mkdir()
    base = work / "impact.k"
    source = fixture()
    base.write_bytes(source)
    service = Service(Settings(work))
    tests = {}
    async with connect(work, profile) as session:
        for family in CHECKS:
            clear, created = await edit(service, session, profile, base, "create_entities", contact(family))
            selector = dict(entity_type="node", predicate=dict(kind="parts", ids=[2]))
            movement = dict(op="transform_nodes", selector=selector, translate=[0, 0, -1.4])
            shifted, moved = await edit(service, session, profile, clear, "mesh_ops", movement)
            for overlap, path in ((False, clear), (True, shifted)):
                label = family + ("-overlap" if overlap else "-gap")
                require(impact._sha(path) == PINS[label], "Changed fixture, contact definition or coordinates")
                result = await call(session, profile, "check_model", model=str(path),
                                    contact_geometry=dict(tolerance=TOLERANCE))
                hosts = verify_host(path, result, family, overlap)
                require(impact._sha(path) == PINS[label], "Host check modified the input")
                native = native_case(exe, output / label, path, family, overlap, hosts, version) if exe else None
                tests[label] = dict(input_sha256=PINS[label], create_job=created, transform_job=moved if overlap else None,
                                    host_a_to_b_mm=hosts, native=native)
    require(base.read_bytes() == source, "Fixture changed")
    report = dict(status="native_compared" if exe else "host_only", profile=profile, file_version=version,
                  tolerance_mm=TOLERANCE, cases=tests, solver_run=False)
    impact._write(output / "report.json", report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--profile", choices=("full", "compact"), default="compact")
    parser.add_argument("--native-executable", type=Path, help="Opt in to four isolated headless checks")
    report = asyncio.run(run(**vars(parser.parse_args())))
    print(report["status"], sorted(report["cases"]), report["profile"])


if __name__ == "__main__":
    main()
