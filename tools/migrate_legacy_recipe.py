"""Convert a trusted create_native_macro JSON artifact to an unverified YAML recipe.

This offline conversion neither executes the script nor reads the original source
paths recorded in its dependency list. Keep the original macro.json and assets.
"""

import argparse
import ast
import hashlib
import json
import os
import re
from pathlib import Path

import yaml

from ls_prepost_mcp.automation.recipes import Recipe, load_recipe, validate_parameters
from ls_prepost_mcp.core.script_parameters import render_cfile
from ls_prepost_mcp.core.script_request import ScriptRequest
from ls_prepost_mcp.domain.model.access import root_guard
from ls_prepost_mcp.jobs import atomic_json
from ls_prepost_mcp.program_bundle import (
    checked_dependencies,
    relative_name,
    validate_names,
    validate_script_references,
    write_dependencies,
)
from ls_prepost_mcp.programs import (
    LANGUAGES,
    PLACEHOLDER,
    count_contract,
    numeric_parameters,
    output_contract,
    render,
)

FIELDS = {"schema_version", "kind", "name", "language", "code", "defaults", "outputs", "expected_counts"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(content):
    return hashlib.sha256(content).hexdigest()


def unique(items):
    require(len(items) == len(dict(items)), "Duplicate JSON keys")
    return dict(items)


def read_legacy(path):
    """Accept only the original numeric, schema-v1 JSON template contract."""
    require(
        path.suffix.lower() == ".json"
        and path.is_file()
        and path.resolve() == path
        and 0 < path.stat().st_size <= 1024**2,
        "Expected a local legacy JSON file up to 1 MiB",
    )
    raw = path.read_bytes()
    data = json.loads(raw.decode("utf8"), object_pairs_hook=unique)
    require(
        isinstance(data, dict)
        and FIELDS <= data.keys() <= FIELDS | {"dependencies"}
        and type(data["schema_version"]) is int
        and data["schema_version"] == 1
        and data["kind"] == "native_macro",
        "Expected a version 1 native_macro JSON definition",
    )
    require(
        type(data["name"]) is str and data["name"].strip() and len(data["name"]) <= 120,
        "Expected a nonempty legacy name up to 120 characters",
    )
    language, code = data["language"], data["code"]
    require(
        type(language) is str
        and language in LANGUAGES
        and type(code) is str
        and code.strip()
        and "\x00" not in code
        and not code.startswith("\ufeff"),
        "Unsupported language or source",
    )
    defaults = numeric_parameters(data["defaults"])
    require(
        set(PLACEHOLDER.findall(code)) == defaults.keys(),
        "Legacy defaults must exactly cover the placeholders",
    )
    remaining = PLACEHOLDER.sub("", code)
    require("{{" not in remaining and "}}" not in remaining, "Unrecognized template syntax")
    require(
        type(data["outputs"]) is list and type(data["expected_counts"]) is dict,
        "Explicit outputs and count contracts are required",
    )
    output_contract(data["outputs"])
    count_contract(data["expected_counts"])
    return raw, data


def snapshot(source, data):
    entries = data.get("dependencies", [])
    require(isinstance(entries, list) and len(entries) <= 100, "Invalid dependency list")
    if not entries:
        return []
    require(data["language"] != "command", "Command recipes do not support dependency bundles")
    for item in entries:
        require(
            isinstance(item, dict)
            and set(item) == {"name", "source", "size", "sha256"}
            and type(item["source"]) is str
            and type(item["size"]) is int
            and item["size"] >= 0
            and type(item["sha256"]) is str
            and re.fullmatch(r"[0-9a-f]{64}", item["sha256"]),
            "Expected name, source, size and sha256 for each frozen dependency",
        )
        relative_name("assets/" + relative_name(item["name"]))
    validate_names([entry["name"] for entry in entries], data["outputs"])
    assets = source.parent / "assets"
    require(assets.resolve() == assets and assets.is_dir(), "Missing or redirected frozen assets")
    for item in entries:
        file = assets / item["name"]
        require(
            file.resolve() == file and file.is_file() and file.stat().st_nlink == 1,
            "Expected a local, unlinked asset",
        )
    # The historical 'source' field may be stale, private, or on another machine.
    # checked_dependencies reads only assets/<name>, verifying bounds, length and digest.
    return checked_dependencies(assets, data)


class _LiteralCheck(ast.NodeTransformer):
    """Replace rewritten lookups for comparison to the old renderer without evaluating code."""

    def __init__(self, values):
        self.values = values
        self.count = 0

    def visit_Subscript(self, node):
        if isinstance(node.value, ast.Name) and node.value.id == "PARAMETERS":
            require(
                isinstance(node.ctx, ast.Load)
                and isinstance(node.slice, ast.Constant)
                and node.slice.value in self.values,
                "Expected a numeric parameter read",
            )
            self.count += 1
            return ast.parse(repr(self.values[node.slice.value]), mode="eval").body
        return self.generic_visit(node)


def migrate_python(code, defaults):
    require(
        not re.search(r"\bPARAMETERS\b", code), "Reserved PARAMETERS may conflict with the legacy program"
    )
    target, count = PLACEHOLDER.subn(lambda m: f"PARAMETERS[{m[1]!r}]", code)
    # A negative literal can change operator precedence, notably -x**2. Strings,
    # comments and partial tokens are not standalone numeric expressions.
    trials = [
        defaults,
        {k: -i for i, k in enumerate(defaults, 2)},
        {k: i + 0.25 for i, k in enumerate(defaults, 2)},
    ]
    try:
        for values in trials:
            check = _LiteralCheck(values)
            actual = check.visit(ast.parse(target))
            original = ast.parse(render(code, values))
            require(
                check.count == count and ast.dump(actual) == ast.dump(original),
                "Python placeholders must be standalone numeric expressions with unchanged precedence",
            )
    except (SyntaxError, RecursionError) as exc:
        raise ValueError("Unsupported Python syntax or non-expression placeholder") from exc
    return target


def convert(data, source_sha, captured):
    language, code, defaults = data["language"], data["code"], data["defaults"]
    template = migrate_python(code, defaults) if language == "python" else code
    rendered = (
        template
        if language == "python"
        else render_cfile(code, defaults)
        if language == "cfile"
        else render(code, defaults)
    )
    if language != "python":
        require(rendered == render(code, defaults), "Legacy source and candidate rendering differ")
    deps = [
        dict(name=item["name"], path="assets/" + item["name"], sha256=item["sha256"]) for item, _ in captured
    ]
    ScriptRequest(
        language=language,
        code=rendered,
        dependencies=deps,
        outputs=data["outputs"],
        expected_counts=data["expected_counts"],
        parameters=defaults if language == "python" else {},
    )
    validate_script_references(rendered.encode("utf8"), language, captured)
    identifier = "legacy_" + source_sha[:20]
    schema = dict(
        type="object",
        additionalProperties=False,
        properties={k: dict(type="number", default=v) for k, v in defaults.items()},
    )
    spec = Recipe(
        id=identifier,
        name=data["name"],
        task_id="A08",
        channel=language,
        template="template." + LANGUAGES[language],
        description="Converted legacy JSON. Review source and model requirements before native execution.",
        tags=["legacy", "native_macro", identifier],
        parameters=schema,
        outputs=data["outputs"],
        expected_counts=data["expected_counts"],
        dependencies=deps,
        contexts=["batch", "session"],
        input_kind="any",
        requires_model=False,
        execution_modes={
            mode: dict(status="unverified", evidence="migration.json") for mode in ("c_nographics", "runc")
        },
    )
    require(validate_parameters(schema, {}) == defaults, "Parameter defaults changed")
    return spec, template.encode("utf8")


def migrate(source, output):
    """Write a new self-contained directory. Publish recipe.yaml only after the asset checks."""
    source, output = Path(source).absolute(), Path(output).absolute()
    roots = tuple(Path(p) for p in os.getenv("LSPP_ALLOWED_ROOTS", "").split(os.pathsep) if p)
    root_guard(roots or (source.parent,))(source)
    root_guard((output.parent,))(output)
    require(output.resolve() == output and not output.exists(), "Output directory must be new and local")
    require(not output.is_relative_to(source.parent / "assets"), "Output cannot be inside frozen assets")
    raw, data = read_legacy(source)
    captured = snapshot(source, data)
    spec, template = convert(data, digest(raw), captured)
    definition = yaml.safe_dump(spec.model_dump(mode="json"), sort_keys=False, allow_unicode=True).encode(
        "utf8"
    )
    require(max(len(definition), len(template)) <= 1024**2, "Migrated definition or template exceeds 1 MiB")
    require(Recipe.model_validate(yaml.safe_load(definition)) == spec, "YAML changed the recipe contract")
    require(source.read_bytes() == raw, "Source changed during migration")
    output.mkdir(parents=True)
    assets = output / "assets"
    write_dependencies(assets, captured)
    checked_dependencies(assets, data)
    target = output / spec.template
    target.write_bytes(template)
    require(target.read_bytes() == template, "Template write did not round-trip")
    report = dict(
        schema_version=1,
        recipe_id=spec.id,
        channel=spec.channel,
        source_sha256=digest(raw),
        source_code_sha256=digest(data["code"].encode("utf8")),
        template_sha256=digest(template),
        recipe_sha256=digest(definition),
        dependencies=[dict(name=d["name"], size=len(b), sha256=digest(b)) for d, b in captured],
        parameters="json_data" if spec.channel == "python" else "numeric_placeholders",
        native_status="unverified",
        executed=False,
        legacy_source_modified=False,
    )
    atomic_json(output / "migration.json", report)
    path = output / "recipe.yaml"
    with path.open("xb") as stream:
        stream.write(definition)
    actual, code, _, identities = load_recipe(path)
    require(
        actual == spec
        and code.encode("utf8") == template
        and identities["definition"]["sha256"] == digest(definition)
        and source.read_bytes() == raw,
        "Definition or legacy source changed during publication",
    )
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Original macro.json, with adjacent assets when present")
    parser.add_argument(
        "--output", type=Path, required=True, help="New local directory for the YAML candidate"
    )
    args = parser.parse_args()
    print(json.dumps(migrate(args.source, args.output), indent=2))


if __name__ == "__main__":
    main()
