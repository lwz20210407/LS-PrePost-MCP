"""Check an old numeric JSON template against an exact bundled recipe, without native execution."""

import argparse
import asyncio
import json
import os
import re
from pathlib import Path

from examples.workflows.engineering_request import call, connect, require
from examples.workflows.macro_pick import digest
from ls_prepost_mcp.automation.recipes import ROOT, load_legacy, load_recipe, validate_parameters
from ls_prepost_mcp.core.script_parameters import render_cfile
from ls_prepost_mcp.domain.model.access import root_guard
from ls_prepost_mcp.programs import numeric_parameters, render


def unique(pairs):
    require(len(pairs) == len(dict(pairs)), "Duplicate JSON keys")
    return dict(pairs)


def read_source(path):
    roots = tuple(Path(x) for x in os.environ.get("LSPP_ALLOWED_ROOTS", "").split(os.pathsep) if x)
    root_guard(roots or (path.absolute().parent,))(path)
    require(
        path.is_file() and path.suffix.lower() == ".json" and path.stat().st_size <= 1024 * 1024,
        "Expected a local JSON template up to 1 MiB",
    )
    before = digest(path)
    original = json.loads(path.read_bytes(), object_pairs_hook=unique)
    require(
        isinstance(original, dict)
        and type(original.get("schema_version")) is int
        and set(original) - {"dependencies"}
        == {"schema_version", "kind", "name", "language", "code", "defaults", "outputs", "expected_counts"}
        and original.get("dependencies", []) == [],
        "Expected a self-contained numeric JSON template",
    )
    require(original == load_legacy(path) and before == digest(path), "Legacy JSON changed during inspection")
    return original, before


def project(old, spec, code, parameters):
    """Preserve the complete effective argument set, including any non-standard legacy defaults."""
    require(
        spec.channel in ("cfile", "scl")
        and not spec.dependencies
        and "batch" in spec.contexts
        and spec.input_kind == "keyword",
        "Unsupported target contract",
    )
    require(
        old["language"] == spec.channel and old["code"] == code, "Template channel or source text differs"
    )
    require(
        old["outputs"] == [v.model_dump() for v in spec.outputs]
        and old["expected_counts"] == spec.expected_counts,
        "Output contract or expected counts differ",
    )
    overrides = numeric_parameters(parameters)
    require(set(overrides) <= set(old["defaults"]), "Unknown legacy parameter")
    values = numeric_parameters({**old["defaults"], **overrides})
    checked = validate_parameters(spec.parameters, values)
    require(set(checked) == set(values), "Target silently adds defaults")
    rendered = render_cfile(code, checked) if spec.channel == "cfile" else render(code, checked)
    require(rendered == render(old["code"], values), "Legacy and target interpolation disagree")
    return values, rendered


async def prepare(session, profile, work, old, code, parameters):
    result = await call(
        session,
        profile,
        "prepare_native_program",
        language=old["language"],
        code=code,
        parameters=parameters,
        outputs=old["outputs"],
        expected_counts=old["expected_counts"],
    )
    require(
        result["status"] == "prepared"
        and result["action"] == "prepare_native_program"
        and re.fullmatch("[a-f0-9]{32}", result["job_id"]),
        "Expected a preparation-only receipt",
    )
    folder = work / "jobs" / result["job_id"]
    contract = json.loads((folder / "contract.json").read_bytes())
    program = folder / ("program.cfile" if old["language"] == "cfile" else "program.scl")
    require(
        contract["program"] == program.name
        and contract["language"] == old["language"]
        and contract["dependencies"] == []
        and contract["outputs"] == old["outputs"]
        and contract["expected_counts"] == old["expected_counts"]
        and contract["source_sha256"] == contract["sha256"] == digest(program) == result["data"]["sha256"],
        "Prepared artifact or output contract differs",
    )
    return result["job_id"], contract, program.read_bytes()


async def run(output, legacy=None, parameters=None, recipe="box_mesh", profile="compact", demo=False):
    require((legacy is not None) != demo and profile in {"compact", "full"}, "Choose one JSON input or demo")
    require(re.fullmatch("[a-z][a-z0-9_-]{0,79}", recipe), "Expected bundled recipe ID")
    spec, code, source, identities = load_recipe(ROOT / recipe / "recipe.yaml")
    require(
        recipe == spec.id and spec.versions_verified and spec.l2_case, "Expected a verified bundled target"
    )
    values = {} if parameters is None else numeric_parameters(parameters)
    if demo:
        require(recipe == "box_mesh", "The self-contained example uses the bundled box_mesh template")
    else:
        old, before = read_source(legacy)
        effective, rendered = project(old, spec, code, values)
    output = output.absolute()
    root_guard((output.parent,))(output)
    output.mkdir(parents=True)
    work = output / "work"
    work.mkdir()
    async with connect(work, profile) as session:
        hits = await call(
            session, profile, "find_recipe", channel=spec.channel, task_id=spec.task_id, limit=50
        )
        (target,) = [r for r in hits if r["reference"] == recipe]
        require(
            target["tier"] == "T2" and all(target[k] == v for k, v in spec.model_dump(mode="json").items()),
            "Discovery does not match the bundled definition",
        )
        if demo:
            defaults = validate_parameters(spec.parameters, {})
            defaults["width"] = 5
            old = dict(
                name="legacy box example",
                language=spec.channel,
                code=code,
                defaults=defaults,
                outputs=target["outputs"],
                expected_counts=spec.expected_counts,
            )
            created = await call(session, profile, "create_native_macro", **old)
            legacy = work / "jobs" / created["job_id"] / "macro.json"
            require(
                created["status"] == "succeeded" and Path(created["artifacts"][0]["path"]) == legacy,
                "Unexpected compatibility alias output",
            )
            hits = await call(
                session,
                profile,
                "find_recipe",
                query="legacy",
                task_id="A08",
                channel=spec.channel,
                include_candidates=True,
                limit=50,
            )
            (candidate,) = [r for r in hits if r["reference"] == str(legacy)]
            require(
                candidate["tier"] == "candidate"
                and candidate["parameters"] == defaults
                and not candidate["versions_verified"]
                and candidate["l2_case"] is None,
                "A legacy candidate must retain defaults without inheriting verification",
            )
            old, before = read_source(legacy)
            effective, rendered = project(old, spec, code, values)
        first = await prepare(session, profile, work, old, old["code"], effective)
        second = await prepare(session, profile, work, old, rendered, {})
    require(first[0] != second[0] and first[1:] == second[1:], "Prepared programs or contracts differ")
    require(
        before == digest(legacy) and identities == load_recipe(source)[3], "Legacy or bundled source changed"
    )
    require(not list(work.rglob("engine-result.json")), "Unexpected native receipt")
    result = dict(
        profile=profile,
        legacy_sha256=before,
        recipe=recipe,
        definition_sha256=identities["definition"]["sha256"],
        template_sha256=identities["template"]["sha256"],
        parameters=effective,
        requires_model=spec.requires_model,
        channel=spec.channel,
        outputs=old["outputs"],
        expected_counts=old["expected_counts"],
        prepared_jobs=[first[0], second[0]],
        program_sha256=first[1]["source_sha256"],
        scope="Equal prepared bytes and output contracts for this parameter set only",
        native_executed=False,
    )
    (output / "comparison.json").write_text(
        json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )
    return result


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    choice = cli.add_mutually_exclusive_group(required=True)
    choice.add_argument("--legacy", type=Path, help="Trusted self-contained macro.json")
    choice.add_argument(
        "--demo", action="store_true", help="Generate an original box example with legacy width 5"
    )
    cli.add_argument("--recipe", default="box_mesh", help="Verified bundled recipe ID")
    cli.add_argument("--parameters", type=lambda v: json.loads(v, object_pairs_hook=unique), default={})
    cli.add_argument("--profile", choices=("compact", "full"), default="compact")
    cli.add_argument("--output", type=Path, required=True)
    result = asyncio.run(run(**vars(cli.parse_args())))
    print(result["scope"], result["program_sha256"])


if __name__ == "__main__":
    main()
