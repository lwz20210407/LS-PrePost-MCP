"""Exercise all 34 registered ASCII output options and five control/output recipes on a public solid model."""

import argparse
import asyncio
import json
from pathlib import Path

import numpy as np

from examples.workflows import include_impact as impact
from examples.workflows.engineering_request import call, connect, require
from examples.workflows.fixture_roundtrip import reopen_export
from examples.workflows.surface_sets import digest
from ls_prepost_mcp import model_recipes
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.domain.model import KeywordDeck, controls, geometry
from ls_prepost_mcp.domain.model.access import confined, root_guard
from ls_prepost_mcp.native.versions import require_capability
from ls_prepost_mcp.service import Service

SOURCE = "8ea5e3bcca107017cd8c574ab09a6afdc36c8ae94dd20106228997f7dc82a0fb"
BUNDLE = "model:control-output"
UNITS = "mm-t-s"
EXPECTED = dict(expected_counts=dict(nodes=440, elements=252), expected_part_ids=[4, 5])
NAMES = tuple("""glstat matsum rcforc nodout elout secforc spcforc rwforc sleout bndout deforc jntforc nodfor
abstat ncforc rbdout gceout sbtout swforc defgeo dcfail disbout avsflt curvout tprint trhist sphout
sphmassflow ssstat demassflow pllyout prtube atdout pbstat""".split())
EXISTING = {"*CONTROL_ENERGY", "*CONTROL_TERMINATION", "*DATABASE_GLSTAT", "*DATABASE_MATSUM",
            "*DATABASE_BINARY_D3PLOT"}


def parameters(units):
    require(units == UNITS, "The example requires an explicit mm-t-s convention, without conversion")
    require(controls.ASCII == NAMES, "Review changed ASCII output options before replay")
    return dict(units=units, termination=dict(endtim=5.e-5), d3plot=dict(dt=1.e-6),
                ascii=dict(names=list(NAMES), dt=1.e-7, binary=1), hourglass=dict(ihq=1, qh=.03),
                timestep=dict(tssfac=.9), energy=dict(hgen=1))


def expected_fields():
    return {
        "*CONTROL_TERMINATION": {"endtim": .00005}, "*CONTROL_TIMESTEP": {"tssfac": .9},
        "*CONTROL_HOURGLASS": {"ihq": 1, "qh": .03}, "*CONTROL_ENERGY": {"hgen": 1},
        "*DATABASE_BINARY_D3PLOT": {"dt": .000001},
        **{"*DATABASE_" + name.upper(): {"dt": .0000001, "binary": 1} for name in NAMES},
    }


def verify_fields(actual):
    expected = expected_fields()
    require(set(actual) == set(expected), f"Changed control and database keywords: {sorted(set(actual) ^ set(expected))}")
    for keyword, fields in expected.items():
        row = actual[keyword]
        require(row == fields and all(type(row[k]) is type(v) for k, v in fields.items()),
                f"Wrong fields in {keyword}: {row}")
    return sum(map(len, expected.values()))


def fixed_fields(line, count):
    line = line.rstrip()
    require(10 * (count - 1) < len(line) <= 10 * count and "," not in line, "Unexpected fixed-width record")
    fields = [line[k:k+10].strip() for k in range(0, 10 * count, 10)]
    return [float(v) if v else None for v in fields]


def verify_auxiliary(sections, implicit, parts, refs, sites, *, native):
    """Certify the exact alternate layout independently and retain the original AST diagnostics."""
    require(sections == [[k, 18, 0, None, None, None, 0, 0] for k in (1, 2)]
            and parts == [[4, 1, 1], [5, 2, 2]], "Changed part, material or section fields")
    require(len(implicit) == 4 and list(map(len, implicit[:3])) == [8, 7, 8]
            and len(implicit[3]) in ((6, 7) if native else (6,))
            and all(v is not None and np.isfinite(v) for row in implicit for v in row),
            "Incomplete implicit-solution records")
    kssize = implicit[3][6] if len(implicit[3]) == 7 else None
    require(kssize is None or kssize == 10., "Unexpected additional implicit-solution field")
    coalesced = native and "*SECTION_SOLID" in refs["unchecked_blocks"]
    blocks = {"*SECTION_SOLID": 1} if coalesced else {}
    if native and kssize is not None and "*CONTROL_IMPLICIT_SOLUTION" in refs["unchecked_blocks"]:
        blocks["*CONTROL_IMPLICIT_SOLUTION"] = 1
    definitions = dict(part=2, material=2, solid=252, node=440, node_set=2)
    if not coalesced:
        definitions["section"] = 2
    expected = [["section", k, "*PART", "secid", k+3] for k in (1, 2)] if coalesced else []
    require(refs == dict(defined=definitions, duplicates=0, dangling=0, unverified_dangling=len(expected),
                         unverified_kinds=["section"] if coalesced else [], unchecked_blocks=blocks)
            and sites == expected, "Unexplained reference findings")
    return dict(parts=parts, section_rows=sections, kssize=kssize,
                implicit_fields_sha256=digest([*implicit[:3], implicit[3][:6]]),
                ast_reference_summary=refs, independently_checked_section_links=sites)


def auxiliary(deck, path, native):
    reference = deck.references(True)
    refs = reference.summary()
    sites = reference.unverified()
    require(all(Path(r["file"]) == path for r in sites) and reference.defined["material"] == {1, 2},
            "Wrong reference file or material identity")
    links = sorted([[row[k] for k in ("kind", "id", "keyword", "field", "row")] for row in sites])
    parts = sorted([[deck.get(block, key, row=i).value for key in ("pid", "secid", "mid")]
                    for block in deck.blocks("*PART") for i in deck.layout(block).rows])
    sections = [fixed_fields(line, 8) for b in deck.blocks("*SECTION_SOLID") for _, line in b.data()]
    implicit, = deck.blocks("*CONTROL_IMPLICIT_SOLUTION")
    rows = [line for _, line in implicit.data()]
    require(len(rows) == 4, "Unexpected implicit card count")
    sizes = (8, 7, 8, 7 if len(rows[3].rstrip()) > 60 else 6)
    records = [fixed_fields(line, count) for line, count in zip(rows, sizes, strict=True)]
    return verify_auxiliary(sections, records, parts, refs, links, native=native)


def snapshot(path, *, original=False, native=False):
    wanted, fields = expected_fields(), {}
    with confined(root_guard((path.parent,))):
        deck = KeywordDeck.load(path, max_references=0)
        require(not deck.warnings and not deck.includes, "Unexpected solid model diagnostics")
        info = auxiliary(deck, path, native)
        for block in deck.iter_blocks():
            key = block.name
            if not key.startswith("*DATABASE_") and key not in wanted:
                continue
            require(key in wanted and key not in fields, f"Unexpected or duplicate output keyword {key}")
            fields[key] = {name: deck.get(block, name).value for name in wanted[key]}
        ids, xyz = geometry.nodes(deck)
        eids, pids, conn = geometry.elements(deck, "*ELEMENT_SOLID", 8)
        require(len(set(ids)) == len(ids) == 440 and len(set(eids)) == len(eids) == 252 and set(pids) == {4, 5}
                and np.isfinite(xyz).all() and set(conn.flat) == set(ids), "Changed solid model inventory")
        ni, ei = np.argsort(ids), np.argsort(eids)
        rows = np.column_stack((eids[ei], pids[ei], conn[ei])).tolist()
    if original:
        require(set(fields) == EXISTING, "Changed initial controls and databases")
    else:
        verify_fields(fields)
    return dict(node_ids=ids[ni].tolist(), xyz=xyz[ni], solid_rows=rows, fields=fields, auxiliary=info)


def compare(base, path, *, native):
    after = snapshot(path, native=native)
    require(after["auxiliary"]["implicit_fields_sha256"] == base["auxiliary"]["implicit_fields_sha256"],
            "Original implicit-solution fields changed")
    require(after["solid_rows"] == base["solid_rows"] and after["node_ids"] == base["node_ids"],
            "Changed element IDs, nodes, part membership or connectivity")
    original = base["xyz"]
    if native:
        # This fixed public input has no nonzero coordinate below one in magnitude.
        require(np.all((original == 0.) | (np.abs(original) >= 1.)), "Unexpected input coordinate range")
        expected = np.array([[float(format(float(np.float32(v)), ".7g")) for v in row] for row in original])
    else:
        expected = original
    require(np.array_equal(after["xyz"], expected), "Unexpected coordinate representation")
    changed = np.abs(after["xyz"] - original)
    return dict(auxiliary=after["auxiliary"], max_coordinate_error=float(changed.max()), changed_coordinates=int(np.count_nonzero(changed)),
                checked_fields=verify_fields(after["fields"]), field_sha256=digest(sorted(after["fields"].items())))


def pinned_reference():
    rows, types, provider, identity = model_recipes.load_registry()
    row = rows[BUNDLE]
    return model_recipes.pinned_reference(row, model_recipes.parameter_schema(row, types), provider, identity)


def transaction(service, model, result, reference, values):
    require(result.operation == "run_recipe" and result.backend == "keyword" and result.status == "succeeded"
            and result.check_status == "passed" and not result.error and not result.data["new_dangling"],
            "Control and output transaction failed")
    recipe = result.data["recipe"]
    require(recipe["requested_reference"] == recipe["reference"] == reference and recipe["parameters"] == values
            and recipe["reference_policy"] == "pinned" and recipe["native_executed"] is False,
            "Recipe definition or inputs changed")
    job = service.jobs.get(result.job_id)
    folder = service.settings.workspace / "jobs" / result.job_id
    edits = [dict(op="set_control", recipe=name, params=params, units=values["units"])
             for name, params in values.items() if name != "units"]
    require(job["parameters"] == dict(model=str(model), edits=edits)
            and job["status"] == "succeeded" and job["action"] == "edit_keywords"
            and job["result"]["artifacts"] == [a.model_dump(mode="json") for a in result.artifacts]
            and json.loads((folder / "recipe-result.json").read_bytes()) == result.model_dump(mode="json"),
            "Unbound recipe transaction")
    summaries = result.data["summaries"]
    require(len(summaries) == 6 and all(g["edit"] == i and g["op"] == "set_control"
                                       for i, g in enumerate(summaries)), "Incomplete recipe operations")
    records = {}
    for group in summaries:
        for row in group["cards"]:
            key = row["keyword"]
            require(key not in records and Path(row["file"]) == model
                    and row["action"] == ("updated" if key in EXISTING else "inserted"),
                    "Missing, duplicated or incorrectly updated control card")
            records[key] = row["fields"]
    verify_fields(records)
    item, = result.artifacts
    path = folder / "deck" / model.name
    require(path.resolve(strict=True) == path == Path(item.path) == Path(result.data["main"])
            and item.kind == "keyword" and item.verification == "verified" and Path(item.metadata["source"]) == model
            and item.metadata["modified"] is True and path.stat().st_nlink == 1
            and item.size_bytes == path.stat().st_size and impact._sha(path) == item.sha256,
            "Unexpected edited artifact")
    return path, item.sha256


async def run(source, output, units, profile="compact", native_executable=None):
    values = parameters(units)
    source, output = impact._local(source), impact._local(output)
    require(source.name == "frf_solid.k" and source.is_file() and source.stat().st_size == 58799
            and not output.is_relative_to(source.parent) and impact._sha(source) == SOURCE,
            "Supply the unmodified public solid model and a separate output directory")
    require(profile in ("full", "compact"), "Unexpected profile")
    exe = impact._local(native_executable) if native_executable else None
    caps = require_capability(exe, "batch") if exe else None
    output.mkdir(parents=True, exist_ok=False)
    work = output / "work"
    work.mkdir()
    model = work / source.name
    with model.open("xb") as f:
        f.write(source.read_bytes())
    require(impact._sha(model) == SOURCE, "Staged source changed")
    original = snapshot(model, original=True)
    reference = pinned_reference()
    service = Service(Settings(work, exe))
    report = dict(profile=profile, source_sha256=SOURCE, reference=reference, parameters=values,
                  original=original["fields"], connectivity_sha256=digest(original["solid_rows"]),
                  expected=expected_fields(), native=None, solver_run=False)
    async with connect(work, profile, exe) as session:
        result = JobResult.model_validate(await call(session, profile, "run_recipe", recipe=reference,
                                                       parameters=values, model=str(model)))
        edited, signature = transaction(service, model, result, reference, values)
        report.update(recipe_job=result.job_id, edited_sha256=signature, host=compare(original, edited, native=False))
        if exe:
            out, proof = await reopen_export(service, session, profile, edited, caps, EXPECTED)
            report["native"] = dict(proof, export=compare(original, out, native=True))
    require(impact._sha(source) == impact._sha(model) == SOURCE and impact._sha(edited) == signature,
            "Source or edited deck changed")
    report["status"] = "native_export_with_precision_change" if exe else "host_only"
    impact._write(output / "report.json", report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--units", choices=(UNITS,), required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--profile", choices=("compact", "full"), default="compact")
    parser.add_argument("--native-executable", type=Path)
    result = asyncio.run(run(**vars(parser.parse_args())))
    print(result["status"], len(result["expected"]), "cards", result["host"]["checked_fields"], "fields")


if __name__ == "__main__":
    main()
