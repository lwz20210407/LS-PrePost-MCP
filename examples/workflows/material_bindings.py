"""Exercise six material, two EOS and one Part assembly recipe on the owned impact fixture."""

import argparse
import asyncio
import json
import math
import re
from pathlib import Path

from examples.workflows import fixture_roundtrip as fixture
from examples.workflows import include_impact as impact
from examples.workflows.engineering_request import call, connect, require
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.domain.model import KeywordDeck
from ls_prepost_mcp.domain.model.access import confined, root_guard
from ls_prepost_mcp.native.versions import require_capability
from ls_prepost_mcp.service import Service

# Example inputs only, declared in mm, tonne and seconds. No material calibration is inferred.
STEEL = dict(ro=7.8e-9, e=210000., pr=.3)
JOHNSON_COOK = dict(ro=7.83e-9, g=77000., a=792., b=510., n=.26, c=.014, m=1.03, tm=1793.,
                    tr=293., epso=1., cp=4.77e8)
GRUNEISEN = dict(c=4.57e6, s1=1.49, gamao=1.93)
CARDS = {
    "model:mat-001-elastic": ("*MAT_ELASTIC", "mid", 101, STEEL),
    "model:mat-003-plastic-kinematic": ("*MAT_PLASTIC_KINEMATIC", "mid", 103, dict(STEEL, sigy=350., etan=1000.)),
    "model:mat-015-johnson-cook": ("*MAT_JOHNSON_COOK", "mid", 115, JOHNSON_COOK),
    "model:mat-020-rigid": ("*MAT_RIGID", "mid", 120, dict(STEEL, cmo=1., con1=7., con2=7.)),
    "model:mat-024-piecewise-linear-plasticity": (
        "*MAT_PIECEWISE_LINEAR_PLASTICITY", "mid", 124, dict(STEEL, sigy=350., etan=1000.)),
    "model:mat-098-simplified-johnson-cook": (
        "*MAT_SIMPLIFIED_JOHNSON_COOK", "mid", 198, dict(STEEL, a=350., b=275., n=.36, c=.022)),
    "model:eos-linear-polynomial": ("*EOS_LINEAR_POLYNOMIAL", "eosid", 201, dict(c1=100000.)),
    "model:eos-gruneisen": ("*EOS_GRUNEISEN", "eosid", 202, GRUNEISEN),
}
ASSEMBLY = "model:johnson-cook-solid-part"
BINDINGS = [[1, 1, 1, 0], [2, 41, 31, 51]]


def parameters(units):
    require(units == "mm-t-s", "The example values and input deck require declared units mm-t-s")
    for name, (_, key, identity, fields) in CARDS.items():
        yield name, dict(units=units, params=dict(fields), **{key: identity})
    yield ASSEMBLY, dict(units=units, mid=31, eosid=51, secid=41, pid=2, part_action="set",
                         material=dict(JOHNSON_COOK), eos=dict(GRUNEISEN), section=dict(elform=1))


def section_rows(deck):
    """Read fixed-width solid section records even when LS-PrePost coalesces their headings."""
    rows = {}
    for block in deck.blocks("*SECTION_*"):
        require(block.lines[0].strip().upper() == "*SECTION_SOLID", "Unexpected section layout")
        data = [line.rstrip("\r\n") for line in block.lines[1:] if not line.startswith("$")]
        require(data, "Empty section block")
        for row in data:
            require(20 <= len(row) <= 80 and len(row) % 10 == 0
                    and all(re.fullmatch(r" *[0-9]+ *", row[i:i+10]) for i in (0, 10)),
                    "Expected standard fixed-width SECID and ELFORM")
            secid, elform = int(row[:10]), int(row[10:20])
            require(secid not in rows, "Duplicate section identifier")
            rows[secid] = elform
    require(set(rows) == {1, 41}, "Unexpected section identifiers")
    return rows


def check_bindings(path):
    """Reconstruct every link by field name. A valid reference to the wrong material also fails."""
    with confined(root_guard((path.parent,))):
        deck = KeywordDeck.load(path, max_references=0)
        require(len(deck.files) == 1 and not deck.warnings and not deck.references(True).dangling(),
                "Unexpected warning or dangling reference")
        parts = sorted([[deck.get(block, key, row=row).value for key in ("pid", "secid", "mid", "eosid")]
                        for block in deck.blocks("*PART") for row in deck.layout(block).rows])
        require(parts == BINDINGS, "Unexpected Part Data binding")
        checks = [
            ("*MAT_ELASTIC", "mid", 1, dict(ro=7.85e-9, e=210000., pr=.30)),
            ("*MAT_ELASTIC", "mid", 2, dict(ro=7.85e-9, e=200000., pr=.29)),
            ("*SECTION_SOLID", "secid", 1, dict(elform=1)),
            *CARDS.values(),
            ("*MAT_JOHNSON_COOK", "mid", 31, JOHNSON_COOK),
            ("*EOS_GRUNEISEN", "eosid", 51, GRUNEISEN),
            ("*SECTION_SOLID", "secid", 41, dict(elform=1)),
        ]
        sections = section_rows(deck)
        require(len(deck.blocks("*MAT_*")) + len(deck.blocks("*EOS_*")) + len(sections) == len(checks),
                "Unexpected number of material, EOS or section cards")
        records = []
        for keyword, key, ident, expected in checks:
            if key != "secid":
                (block, row), = deck.find(keyword, **{key: ident})
            values = {}
            for field, value in expected.items():
                actual = sections[ident] if key == "secid" else deck.get(block, field, row=row).value
                require(type(actual) in (int, float) and math.isclose(actual, value, rel_tol=1e-6),
                        f"Wrong {keyword} {key}={ident} {field}: {actual}")
                values[field] = actual
            records.append(dict(keyword=keyword, key=key, id=ident, fields=values))
        return dict(part_fields=["pid", "secid", "mid", "eosid"], parts=parts, cards=records)


def receipt(service, model, result, reference, values):
    require(result.status == "succeeded" and result.operation == "run_recipe" and result.backend == "keyword"
            and result.check_status == "passed" and not result.error and not result.data["new_dangling"],
            "Recipe failed on the fixture")
    folder = service.settings.workspace / "jobs" / result.job_id
    source = service.jobs.get(result.job_id)
    require(source["action"] == "edit_keywords" and source["status"] == "succeeded"
            and Path(source["parameters"]["model"]) == model
            and len(source["parameters"]["edits"]) == (4 if reference.startswith(ASSEMBLY+"@") else 1)
            and source["result"]["artifacts"] == [a.model_dump(mode="json") for a in result.artifacts]
            and json.loads((folder / "recipe-result.json").read_bytes()) == result.model_dump(mode="json"),
            "Missing or inconsistent recipe transaction")
    recipe = result.data["recipe"]
    require(recipe["requested_reference"] == recipe["reference"] == reference
            and recipe["reference_policy"] == "pinned" and recipe["native_executed"] is False
            and recipe["parameters"] == values, "Recipe reference or input changed")
    path = folder / "deck" / model.name
    item, = result.artifacts
    require(path.resolve(strict=True) == path == Path(item.path) == Path(result.data["main"])
            and path.is_file() and path.stat().st_nlink == 1 and item.verification == "verified"
            and item.kind == "keyword" and Path(item.metadata["source"]) == model
            and item.metadata["modified"] is True and path.stat().st_size == item.size_bytes
            and impact._sha(path) == item.sha256, "Invalid edited deck")
    return path, dict(reference=reference, job_id=result.job_id, sha256=item.sha256)


async def run(output, units, profile="compact", native_executable=None):
    requests = list(parameters(units))
    require(profile in ("full", "compact"), "Unknown profile")
    output = impact._local(output)
    exe = impact._local(native_executable) if native_executable else None
    caps = require_capability(exe, "batch") if exe else None
    body = fixture.fixture()
    output.mkdir(parents=True, exist_ok=False)
    work = output / "work"
    work.mkdir()
    model = work / "impact.k"
    with model.open("xb") as f:
        f.write(body)
    before = fixture.mesh(model)
    snapshots = {model: impact._sha(model)}
    service = Service(Settings(work, exe))
    report = dict(profile=profile, units=units, source_lf=fixture.PINS, fixture_sha256=snapshots[model],
                  mesh_sha256=before, recipes=[], native=None, solver_validated=False)
    async with connect(work, profile, exe) as session:
        rows = await call(session, profile, "find_recipe", task_id="P03", channel="keyword",
                          include_candidates=True, limit=50)
        for name, values in requests:
            row, = [item for item in rows if item["id"] == name]
            ref = row["reference"]
            require(row["backend"] == "keyword" and re.fullmatch(re.escape(name) + "@[0-9a-f]{64}", ref),
                    "Expected a pinned keyword recipe")
            reply = await call(session, profile, "run_recipe", recipe=ref, parameters=values, model=str(model))
            model, record = receipt(service, model, JobResult.model_validate(reply), ref, values)
            report["recipes"].append(record)
            snapshots[model] = record["sha256"]
        require(fixture.mesh(model) == before, "Host edits changed the mesh")
        report["host"] = check_bindings(model)
        if exe:
            out, proof = await fixture.reopen_export(service, session, profile, model, caps)
            require(fixture.mesh(out) == before, "Native export changed the mesh")
            report["native"] = dict(proof, readback=check_bindings(out))
    require(all(impact._sha(p) == sha for p, sha in snapshots.items()) and fixture.fixture() == body,
            "An earlier input changed")
    report["status"] = "native_export_verified" if exe else "host_only"
    impact._write(output / "report.json", report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--units", required=True, choices=["mm-t-s"])
    parser.add_argument("--profile", choices=["full", "compact"], default="compact")
    parser.add_argument("--native-executable", type=Path, help="Opt in to a raw save, reopen and native export")
    report = asyncio.run(run(**vars(parser.parse_args())))
    print(report["status"], len(report["recipes"]), "recipes", report["host"]["parts"])


if __name__ == "__main__":
    main()
