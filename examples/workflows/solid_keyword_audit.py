"""P09. Compare eight pinned public solid model variants to native Keyword Check, without a solver."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
from pathlib import Path

from examples.workflows import include_impact as impact
from examples.workflows import reviewed_cfile as batch
from examples.workflows.engineering_request import call, connect, require
from ls_prepost_mcp.gui_quality import parse_keyword_report
from ls_prepost_mcp.native import commands as nc
from ls_prepost_mcp.native.versions import require_capability

SOURCE = ("https://github.com/ansys/pydyna/blob/3286c93226b37541105d5cf385aca45f7ab67f29/"
          "tests/testfiles/initial/solution/test_elementary_transform.k")
PINS = {
    "clean": "c39fe5d5ab1da55f59dd242ac1575cc49e2d95c9b907e8e53d7512c17101a0ba",
    "unused": "2e5e0c8b559cc0580acc66c6160f33b6bab86d306a804c10ade37951efe27aac",
    "missing_material": "34d47d7294c30d69eca954875b946cfc6aa99b9726dab68fc74bb5802c2915aa",
    "duplicate_material": "81c015d34da004cbf89db256ea867cb2b5ca2e805c9faf763c4ded3e85ad8b12",
    "missing_node": "1875b97360066c17672df7e1c3de0dd156d198cbc345c2c5b5139aab15161b81",
    "inverted": "84e80cb2b70d6f72c60267078fec8b04a71fc59d98cf8611bc0c031c39c5bb76",
    "coincident": "72e5c3f71ce04ec52ea526d32e1efe07d25acf00aa7615d1ecb400ee173d72ad",
    "stretched": "2f738e0a192d6d276a4c5dd108b30d7c399f3df7dc4f4209d3ccdf87488d5cdc",
}
PROGRAM = "modelcheck checkgeneral\n" + nc.modelcheck_report("findings.txt") + "\n"
REPORT = "findings.txt"
ASPECT_LIMIT = 1.5
COINCIDENT = 1e-6
BUILDS = ("4.10.0.1", "4.11.0.1", "4.12.0.1", "4.13.0.1", "4.14.0.1")
INTERPRETATION = {
    "clean": "No findings within these checks",
    "unused": "Unused material 901 reported by both",
    "missing_material": "Missing MID 902 and unused MID 1 on both sides. Native also reports 24 mass warnings",
    "duplicate_material": "Host detects duplicate MID 1. Native Keyword Check counts one MAT and reports no issue",
    "missing_node": "Missing node 90 and unused node 19. Host excludes solid 1 from grading",
    "inverted": "Nonpositive signed volume of solid 1 reported by both",
    "coincident": "Host detects coincident nodes 1 and 70. Native reports only unused node 70",
    "stretched": "Host flags aspect ratio of solid 5 against the supplied limit. No native keyword finding",
}


def variants(raw):
    require(hashlib.sha256(raw).hexdigest() == PINS["clean"], "Unreviewed public model")
    text = raw.decode("ascii")
    end = text.index("*END")
    spare = "*MAT_ELASTIC\n" + f"{901:10d}{1e-9:10g}{1000.:10g}{.25:10g}\n"
    first = "".join(f"{x:8d}" for x in (1, 1, 1, 2, 8, 7, 13, 14, 20, 19))
    inverse = "".join(f"{x:8d}" for x in (1, 1, 1, 7, 8, 2, 13, 19, 20, 14))
    part = "".join(f"{x:10d}" for x in (1, 1, 1, 0, 0, 0, 0, 0))
    duplicate = f"{70:8d}{0.:16.1f}{0.:16.1f}{0.:16.1f}{0:8d}{0:8d}\n"
    stretched = "".join(line[:8]+f"{32.:16.1f}"+line[24:] if line[8:24].strip() == "20.0" else line
                        for line in text.splitlines(keepends=True))
    items = {key: value.encode("ascii") for key, value in {
        "clean": text,
        "unused": text[:end] + spare + text[end:],
        "missing_material": text.replace(part, part[:20] + f"{902:10d}" + part[30:]),
        "duplicate_material": text[:end] + spare.replace(f"{901:10d}", f"{1:10d}") + text[end:],
        "missing_node": text.replace(first, first[:-8] + f"{90:8d}"),
        "inverted": text.replace(first, inverse),
        "coincident": text[:end] + duplicate + text[end:],
        "stretched": stretched,
    }.items()}
    require({k: hashlib.sha256(v).hexdigest() for k, v in items.items()} == PINS, "Changed test variants")
    return items


def _host_coverage(name, host):
    """Only the solid with missing node 90 is excluded from the aspect-ratio check."""
    missing = name == "missing_node"
    expected = dict(complete=not missing)
    if missing:
        expected.update(thresholds_incomplete=["aspect_ratio"], not_evaluated=[
            dict(keyword="*ELEMENT_SOLID", count=1, ids=[1], ids_truncated=False, reason="undefined node references"),
        ])
    coverage = host["quality"]["quality_coverage"]
    require(host["complete"] is (not missing) and coverage == expected
            and not host["thresholds_not_applied"] and host["threshold_violations"] == int(name == "stretched"),
            "Unexpected quality coverage for " + name)
    return coverage


def host_findings(name, model, reply):
    """Preserve the difference between host errors, caller thresholds and advisory diagnostics."""
    host = reply["data"]
    require(reply["status"] == "succeeded" and reply["operation"] == "check_model"
            and host["read_only"] is host["mesh_checked"] is True
            and not host["unchecked"] and not host["warnings"], "Incomplete host check")
    coverage = _host_coverage(name, host)
    refs, quality = host["references"], host["quality"]
    unused = {"unused": [901], "missing_material": [1]}.get(name, [])
    nodes = 25 if name == "coincident" else 24
    require(refs["defined"] == dict(part=1, section=1, material=2 if name == "unused" else 1, solid=5, node=nodes)
            and not refs["unverified_kinds"] and refs["unused"]["material"] == unused
            and not any(v for k, v in refs["unused"].items() if k != "material")
            and not quality["not_graded"] and not quality["unchecked_mesh_blocks"] and quality["nodes"] == nodes,
            "Unexpected inventory, unused references or unchecked blocks")
    expected = []
    if name in ("missing_node", "missing_material"):
        node = name == "missing_node"
        site = dict(kind="node" if node else "material", id=90 if node else 902, file=str(model),
                    keyword="*ELEMENT_SOLID" if node else "*PART", line=20 if node else 6,
                    field="n8" if node else "mid", row=1)
        expected.append(dict(kind="dangling_references", count=1, sample=[site]))
        if node:
            expected.append(dict(kind="solids_with_undefined_nodes", count=1, ids=[1]))
    elif name == "duplicate_material":
        sites = [dict(keyword=k, file=str(model), line=line, field="mid", row=None)
                 for k, line in (("*MAT_PIECEWISE_LINEAR_PLASTICITY", 12), ("*MAT_ELASTIC", 52))]
        expected.append(dict(kind="duplicate_ids", count=1, sample=[dict(kind="material", id=1, sites=sites)]))
    elif name == "inverted":
        expected.append(dict(kind="inverted_or_degenerate_hexahedra", count=1, ids=[1]))
    require(host["errors"] == expected and host["ok"] is (not expected), "Unexpected host error or definition site")
    metrics = quality["solids"]["hexahedra"]
    aspect, volume = metrics["aspect_ratio"], metrics["volume"]
    bad = [5] if name == "stretched" else []
    missing = {"coincident": [70], "missing_node": [19]}.get(name, [])
    pairs = [dict(a=1, b=70, distance=0.0)] if name == "coincident" else []
    detached, close = quality["nodes_not_in_solid_or_shell_elements"], quality["coincident_nodes"]
    require(detached["sample"] == missing and detached["count"] == len(missing)
            and close["pairs"] == pairs and close["count"] == len(pairs) and close["tolerance"] == COINCIDENT
            and metrics["count"] == (4 if name == "missing_node" else 5)
            and aspect["threshold"] == ASPECT_LIMIT and aspect["failing_ids"] == bad and aspect["failing"] == len(bad)
            and aspect["max"] == (4.0 if bad else 1.0) and volume["min"] == (-64.0 if name == "inverted" else 64.0)
            and metrics["min_scaled_jacobian"]["min"] == (-1.0 if name == "inverted" else 1.0),
            "Unexpected geometry, threshold result or coincidence")
    return dict(ok=host["ok"], quality_coverage=coverage, errors=[e["kind"] for e in expected], unused_material_ids=unused,
                detached_node_ids=missing, coincident_pairs=pairs, threshold_failed_ids=bad,
                maximum_aspect_ratio=aspect["max"], minimum_signed_volume=volume["min"], graded=metrics["count"],
                nodes=nodes, elements=refs["defined"]["solid"])


def expected_details(name):
    if name == "missing_material":
        return [
            ("MAT", "unref", "MAT_PIECEWISE_LINEAR_PLASTICITY(ID: 1) is unreferenced"),
            *(("NODE", "warning", f"NODE_NODE(ID: {n}): has no mass") for n in range(1, 25)),
            ("PART", "error", "PART_PART(ID: 1): No material (MID) defined"),
            ("PART", "undefine", "MAT(ID: 902) is not defined"),
        ]
    return {
        "coincident": [("NODE", "unref", "NODE_NODE(ID: 70) is unreferenced")],
        "unused": [("MAT", "unref", "MAT_ELASTIC(ID: 901) is unreferenced")],
        "inverted": [("ELEMENT", "error", "ELEMENT_SOLID(ID: 1): volume is negative")],
        "missing_node": [("ELEMENT", "undefine", "NODE(ID: 90) is not defined"),
                         ("NODE", "unref", "NODE_NODE(ID: 19) is unreferenced")],
    }.get(name, [])


def native_findings(name, text, version="4.13.0.1"):
    """Match every diagnostic to the right group, including mass warnings and missing IDs."""
    require(name in PINS, "Unknown case")
    require(version in BUILDS, "Unexpected Keyword Check version")
    error_first = version == "4.14.0.1"
    report = parse_keyword_report(text)
    inventory = dict(ELEMENT=5, KEYWORD=1, MAT=2 if name == "unused" else 1,
                     NODE=25 if name == "coincident" else 24, PART=1, SECTION=1, TITLE=1)
    interpretation = INTERPRETATION[name]
    if error_first:
        inventory.pop("TITLE")
        if name == "inverted":
            interpretation = "Host detects negative volume of solid 1. Native Keyword Check reports no issue"
        elif name == "missing_material":
            interpretation += ", without the 4.13 Part error"
    totals = dict(warning=0, error=0, unref=0, undefine=0)
    rows = {k: dict(keyword=k, count=n, **totals) for k, n in inventory.items()}
    details = {k: [] for k in inventory}
    expected = expected_details(name)
    # Replays of identical bytes on each listed build disagreed on this one extra
    # line. Still match the full table, detail order, two mandatory IDs and
    # any optional error verbatim. The disconnected cell has no defined volume.
    if name == "missing_node" and version in ("4.10.0.1", "4.11.0.1", "4.12.0.1"):
        if report["totals"]["error"]:
            expected.insert(0, ("ELEMENT", "error", "ELEMENT_SOLID(ID: 1): volume is negative"))
            interpretation += ". Native also reports negative volume on that incomplete cell"
        interpretation += ". Volume is unverified. This extra diagnostic varies between runs"
    for group, category, finding in expected:
        # These two error details really are absent on this build. The
        # independent host checks above must still detect both defects.
        if error_first and category == "error" and name in ("inverted", "missing_material"):
            continue
        if error_first and not rows[group][category]:
            headings = {"warning": "*Warning", "unref": "*Unreferenced", "undefine": "*Undefined"}
            details[group].append(headings[category])
        totals[category] += 1
        rows[group][category] += 1
        details[group].append(finding)
    lines = [line for k in inventory for line in ("*" + k, *details[k])]
    require(report["categories"] == list(rows.values()) and report["totals"] == totals
            and report["details"] == lines, "Different Keyword Check counts or details")
    return dict(counts=inventory, totals=report["totals"], has_findings=report["has_findings"],
                interpretation=interpretation)


def inspect_job(name, path, version):
    echoed = batch.read_local(path / "lspost.cfile", 65536).decode("ascii").splitlines()
    require([s for s in echoed if not s.startswith("$#")] == [
        "new", nc.open_model("input_data"), "modelcheck checkgeneral", "selectentity getalllabel",
        "selectentity getalllabel", nc.modelcheck_report(REPORT), nc.run_script("complete.scl", "scl"), "exit"
    ], "Unexpected keyword check sequence")
    raw = batch.read_local(path / REPORT, 32768)
    return dict(native_findings(name, raw.decode("ascii"), version), job_id=path.name,
                report_sha256=hashlib.sha256(raw).hexdigest())


async def run(source, output, profile="compact", native_executable=None):
    source, output = impact._local(source), impact._local(output)
    inputs = variants(batch.read_local(source, 4096))
    require(profile in ("full", "compact"), "Unexpected profile")
    exe = impact._local(native_executable) if native_executable else None
    version = require_capability(exe, "batch")["file_version"] if exe else None
    require(version is None or version in BUILDS, "Unexpected Keyword Check version")
    work = output / "work"
    output.mkdir(parents=True, exist_ok=False)
    work.mkdir()
    cases = {}
    async with connect(work, profile, exe) as session:
        for name, content in inputs.items():
            model = work / (name + ".k")
            with model.open("xb") as f:
                f.write(content)
            reply = await call(session, profile, "check_model", model=str(model),
                               thresholds=dict(aspect_ratio=ASPECT_LIMIT), coincident_tolerance=COINCIDENT)
            host = host_findings(name, model, reply)
            counts = dict(nodes=host["nodes"], elements=host["elements"])
            plan = await batch.prepare(session, profile, work, PROGRAM, [dict(name=REPORT, kind="text")], counts)
            native = None
            if exe:
                path = await batch.execute(session, profile, model, PINS[name], plan, exe, version)
                native = inspect_job(name, path, version)
            require(impact._sha(model) == PINS[name], "Changed test model")
            cases[name] = dict(sha256=PINS[name], host=host, prepared=plan["job_id"], native=native)
    require(impact._sha(source) == PINS["clean"], "Public source changed")
    report = dict(status="native_compared" if exe else "host_only", profile=profile, file_version=version,
                  source=SOURCE, cases=cases, program_sha256=hashlib.sha256(PROGRAM.encode()).hexdigest(),
                  aspect_limit=ASPECT_LIMIT, coincidence_tolerance=COINCIDENT, solver_run=False)
    impact._write(output / "report.json", report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--profile", choices=("full", "compact"), default="compact")
    parser.add_argument("--native-executable", type=Path, help="Opt in to eight isolated headless checks")
    report = asyncio.run(run(**vars(parser.parse_args())))
    print(report["status"], len(report["cases"]), report["profile"])


if __name__ == "__main__":
    main()
