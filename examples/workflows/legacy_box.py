"""Migrate the archived width-only Block Mesher JSON request to the bundled box_mesh recipe."""

import argparse
import asyncio
import hashlib
import json
import re
from pathlib import Path

from examples.workflows import engineering_request as client
from examples.workflows.engineering_request import call, connect, require
from examples.workflows.legacy_recipe_check import prepare, read_source, unique
from examples.workflows.macro_pick import digest
from ls_prepost_mcp.automation.recipes import ROOT, load_recipe, validate_parameters
from ls_prepost_mcp.core.script_parameters import render_cfile
from ls_prepost_mcp.domain.model.access import root_guard
from ls_prepost_mcp.programs import count_contract, numeric_parameters, render

MANUAL = client.ROOT / "docs/archive/2026-10/NATIVE_PROGRAMS.md"
TARGET = ROOT / "box_mesh/recipe.yaml"
COMMANDS = (
    "meshing boxsolid create 0 0 0 {{width}} 3 4 1 1 1 0\n"
    "meshing boxsolid accept 1 1 1 boxsolid\n"
)
LEGACY = COMMANDS + 'save keyword "mesh.k"\n'
COUNTS = {"nodes": 8, "elements": 1}


def archived_request():
    """Read the one fenced JSON request in the repository's archived manual."""
    fence = chr(96) * 3
    blocks = re.findall(rf"^{fence}json\n(.*?)^{fence}$", MANUAL.read_text(encoding="utf8"), re.M | re.S)
    require(len(blocks) == 1, "Expected one archived JSON request")
    request = json.loads(blocks[0], object_pairs_hook=unique)
    require(set(request) == {"language", "code", "outputs", "expected_counts", "parameters"}
            and request["parameters"] == {"width": 5}, "Archived request changed")
    return dict(name="Archived width example", defaults=request.pop("parameters"), **request)


def convert(old, width=None):
    """Accept only the complete three-line command and output contract in the manual."""
    require(isinstance(old["name"], str) and old["name"].strip() and len(old["name"]) <= 120
            and old["language"] == "cfile" and old["code"] == LEGACY and old.get("dependencies", []) == []
            and old["outputs"] == [{"name": "mesh.k", "kind": "keyword"}]
            and count_contract(old["expected_counts"]) == COUNTS,
            "Expected the archived width-only cfile and mesh.k contract")
    defaults = numeric_parameters(old["defaults"])
    require(set(defaults) == {"width"}, "Expected exactly one legacy width parameter")
    spec, code, _, identities = load_recipe(TARGET)
    require(spec.id == "box_mesh" and spec.task_id == "A08" and spec.channel == "cfile"
            and not spec.requires_model and "batch" in spec.contexts and spec.input_kind == "keyword"
            and not spec.dependencies and spec.l2_case and spec.versions_verified
            and [item.model_dump() for item in spec.outputs] == [{"name": "box.k", "kind": "keyword"}]
            and spec.expected_counts == COUNTS, "Changed bundled box_mesh contract")
    validate_parameters(spec.parameters, dict(defaults, height=3, depth=4))
    values = defaults if width is None else numeric_parameters({"width": width})
    params = dict(values, height=3, depth=4)
    require(validate_parameters(spec.parameters, params) == params, "Unexpected bundled parameters")
    rendered = render_cfile(code, params)
    require(rendered.replace("\r\n", "\n") == render(COMMANDS, values) + 'save keyword "box.k"\n',
            "Rendered commands differ beyond the declared output name")
    return dict(recipe="box_mesh", parameters=params), rendered, spec, identities


def save(path, data):
    with path.open("x", encoding="utf8") as stream:
        json.dump(data, stream, indent=2, allow_nan=False)
        stream.write("\n")


async def migrate(output, *, legacy=None, archive_example=False, width=None, profile="compact", executable=None):
    require((legacy is not None) != archive_example and profile in {"compact", "full"},
            "Choose one saved macro.json or the archived request")
    if archive_example:
        before = digest(MANUAL)
        old = archived_request()
    else:
        old, before = read_source(legacy)
    request, rendered, spec, identities = convert(old, width)
    params = request["parameters"]
    values = {"width": params["width"]}
    hashes = {k: v["sha256"] for k, v in identities.items()}
    output = output.absolute()
    guard = root_guard((output.parent,))
    guard(output)
    output.mkdir(parents=True)
    work = output / "work"
    work.mkdir()
    async with connect(work, profile) as session:
        hits = await call(session, profile, "find_recipe", query="box_mesh", task_id="A08", channel="cfile")
        (target,) = [r for r in hits if r["reference"] == "box_mesh"]
        require(target["tier"] == "T2" and all(target[k] == v for k, v in spec.model_dump(mode="json").items()),
                "Bundled target differs from discovery")
        if archive_example:
            created = await call(session, profile, "create_native_macro", **old)
            require(created["status"] == "succeeded" and re.fullmatch("[a-f0-9]{32}", created["job_id"]),
                    "Legacy template creation failed")
            legacy = work / "jobs" / created["job_id"] / "macro.json"
            actual, legacy_hash = read_source(legacy)
            require(all(actual[k] == v for k, v in old.items()), "Stored legacy template differs")
        else:
            legacy_hash = before
        first = await prepare(session, profile, work, old, LEGACY, values)
        second = await prepare(session, profile, work, dict(old, outputs=target["outputs"]), rendered, {})
    require(first[0] != second[0] and first[2] == render(LEGACY, values).encode("ascii")
            and second[2] == rendered.encode("ascii"), "Prepared programs differ from the reviewed commands")

    def unchanged():
        require(legacy_hash == digest(legacy) and identities == load_recipe(TARGET)[3]
                and (not archive_example or before == digest(MANUAL)), "Migration input changed")

    unchanged()
    data = dict(profile=profile, source="archived_request" if archive_example else "saved_json",
                source_sha256=before, legacy_sha256=legacy_hash, legacy_defaults=old["defaults"],
                legacy_parameters=values, fixed_dimensions=dict(height=3, depth=4),
                expected_counts=COUNTS, output_mapping={"box.k": "mesh.k"},
                request=request, recipe_sha256=hashes,
                prepared=[dict(job_id=item[0], sha256=item[1]["sha256"]) for item in (first, second)],
                native_executed=False)
    save(output / "run_recipe.json", request)
    if executable is not None:
        args = argparse.Namespace(dimensions=(params["width"], 3, 4), profile=profile,
                                  output=output / "native", native_executable=executable)
        summary = await client.mesh(args, dict(recipe=target, recipe_sha256=hashes))
        source = Path(summary["path"])
        root_guard((args.output / "work",))(source)
        content = source.read_bytes()
        unchanged()
        require(hashlib.sha256(content).hexdigest() == digest(source) == summary["sha256"], "Mesh artifact changed")
        alias = output / "mesh.k"
        guard(alias)
        with alias.open("xb") as stream:
            stream.write(content)
        require(digest(alias) == summary["sha256"], "Legacy output differs from verified mesh")
        data.update(native_executed=True, mesh=dict(job_id=summary["job_id"], sha256=summary["sha256"],
                                                    nodes=summary["nodes"], solids=summary["solids"]))
    save(output / "migration.json", data)
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--legacy", type=Path, help="Existing numeric macro.json using the archived commands")
    source.add_argument("--archive-example", action="store_true", help="Use the repository's archived JSON request")
    parser.add_argument("--width", type=float, help="Override the old width in model units")
    parser.add_argument("--profile", choices=["compact", "full"], default="compact")
    parser.add_argument("--native-executable", type=Path, dest="executable",
                        help="Run only the bundled recipe and publish verified mesh.k")
    parser.add_argument("--output", type=Path, required=True, help="New output directory")
    print(json.dumps(asyncio.run(migrate(**vars(parser.parse_args()))), allow_nan=False))


if __name__ == "__main__":
    main()
