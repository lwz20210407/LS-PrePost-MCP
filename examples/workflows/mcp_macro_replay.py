"""Select one bounded .mac block via MCP stdio. Preview unless --native-executable is provided.

Accepted blocks clear a selection, pick a node, shell or solid by ID or select
shells or solids by part, then save one job-local .k file. The host selects the block. LS-PrePost
reads its parameter references in a command file, without invoking the Macro panel.
Run from a source checkout with python -m examples.workflows.mcp_macro_replay.
"""

import argparse
import asyncio
import hashlib
import json
import re
import shutil
from pathlib import Path

from examples.workflows import native_macro_replay as gate
from examples.workflows.engineering_request import call, connect
from ls_prepost_mcp.core.contracts import JobResult, Selector
from ls_prepost_mcp.domain.model.access import root_guard
from ls_prepost_mcp.native_macros import NAME, REFERENCE, compile_macro, parse_blocks, syntax_error
from ls_prepost_mcp.program_bundle import identity
from ls_prepost_mcp.programs import output_contract

KINDS = {
    ("node", "node"): ("pick_node", "n"),
    ("shell", "shell"): ("pick_shell", "e"),
    ("shell", "part"): ("shells_of_part", "p"),
    ("solid", "solid"): ("pick_solid", "e"),
    ("solid", "part"): ("solids_of_part", "p"),
}
SAFE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,47}\.k")


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def checked_path(path):
    absolute = Path(path).absolute()
    root_guard((absolute.parent,))(absolute)
    gate.require(absolute.is_file(), "Expected a regular local input")
    return absolute.resolve(strict=True)


def identifier(ref):
    return ref[1] or ref[2]


def inspect_block(text, name):
    """Only pass reviewed, single-purpose commands and comments to the native reader."""
    blocks = parse_blocks(text)
    gate.require(name in blocks, "Choose an existing macro by name")
    block = blocks[name]
    start, end = block["first_line"], block["last_line"]
    if not re.fullmatch(NAME, name):
        raise syntax_error(start, "Use a simple macro name")
    commands = []
    defaults = {}
    for line, raw in enumerate(block["lines"], start + 1):
        word = raw.strip()
        if not word:
            continue
        if not raw.isascii() or any(ord(c) < 32 and c != "\t" for c in raw) or ";" in raw:
            raise syntax_error(line, "Use single ASCII commands")
        if re.fullmatch(r"(?:\$|[cC](?: |$))[A-Za-z0-9 _.,:!?+-]*", word):
            continue
        if word.lower().startswith("parameter "):
            match = re.fullmatch(rf"parameter +({NAME}) +(.+)", word)
            if not match or commands or match[1] in defaults:
                raise syntax_error(line, "Use unique parameter defaults before commands")
            defaults[match[1]] = (line, match[2])
            continue
        prefixes = ("genselect clear", "genselect target ", "genselect ", "save keyword ")
        if len(commands) >= len(prefixes) or not word.startswith(prefixes[len(commands)]):
            raise syntax_error(line, "Unexpected command in the selected macro")
        commands.append((line, word))
    if len(commands) != 4:
        raise syntax_error(end, "Expected four selection/export commands")
    (n0, clear), (n1, target), (n2, add), (n3, save) = commands
    if clear != "genselect clear":
        raise syntax_error(n0, "Expected genselect clear")
    target = re.fullmatch(r"genselect target (node|shell|solid)", target)
    if not target:
        raise syntax_error(n1, "Target must be node, shell or solid")
    add = re.fullmatch(r"genselect (node|shell|solid) add (node|shell|solid|part) (\S+)", add)
    if not add or add[1] != target[1] or (add[1], add[2]) not in KINDS:
        raise syntax_error(n2, "Unsupported selection command or target")
    kind, suffix = KINDS[add[1], add[2]]
    ref = REFERENCE.fullmatch(add[3])
    if not ref or ref[3] not in (None, suffix):
        raise syntax_error(n2, "Use one complete ID reference with a matching pick domain")
    key = identifier(ref)
    match = re.fullmatch(r'save keyword (?:"([^"]+)"|([^"\s]+))', save)
    if not match:
        raise syntax_error(n3, "Expected one keyword export")
    value = match[1] or match[2]
    var = REFERENCE.fullmatch(value)
    if var and (var[3] or identifier(var).casefold() == key.casefold()):
        raise syntax_error(n3, "Output needs a separate string parameter")
    if not var and not SAFE_NAME.fullmatch(value):
        raise syntax_error(n3, "Use a simple local .k filename")
    out_key = identifier(var) if var else None
    for param, (where, default) in defaults.items():
        if param == key:
            valid = re.fullmatch("[1-9][0-9]{0,9}", default) and int(default) <= 2_000_000_000
        else:
            valid = (
                param == out_key
                and default.startswith('"')
                and default.endswith('"')
                and SAFE_NAME.fullmatch(default[1:-1])
            )
        if not valid:
            raise syntax_error(where, "Unsupported, unused or nonliteral default")
    return dict(
        kind=kind,
        domain=add[2],
        key=key,
        suffix=ref[3],
        output_key=out_key,
        output=value,
        id_line=n2,
        output_line=n3,
    )


def plan(text, name, parameters, selector=None):
    spec = inspect_block(text, name)
    gate.require(isinstance(parameters, dict), "Expected an object of literal parameters")
    key = spec["key"]
    # A selector supplies the real ID during the MCP query. A temporary literal allows
    # validation of the rest of the source without sending anything to the server.
    values = dict(parameters)
    if selector is not None:
        chosen = Selector.model_validate(selector)
        gate.require(
            chosen.entity_type == spec["domain"]
            and chosen.configuration == "reference"
            and chosen.validity == "all"
            and spec["suffix"]
            and key not in values,
            "Selector must replace one annotated ID of the correct domain",
        )
        values[key] = 1
    compiled, bound, meta = compile_macro(text, values, name)
    params = meta["parameters"]
    uid = params[key]
    export = params[spec["output_key"]] if spec["output_key"] else spec["output"]
    if type(uid) is not int or not 1 <= uid <= 2_000_000_000:
        raise syntax_error(spec["id_line"], "Use one positive integer user ID")
    if not isinstance(export, str) or not SAFE_NAME.fullmatch(export):
        raise syntax_error(spec["output_line"], "Use a simple local .k filename")
    outputs = output_contract([gate.OUTPUTS[0], {"name": export, "kind": "keyword"}])
    return spec, uid, outputs, compiled, bound, meta


async def prepare(session, profile, text, name, params, selector, source, snapshot, work):
    spec = inspect_block(text, name)
    jobs = None
    values = dict(params)
    checksum = gate.digest(snapshot)
    if selector is not None:
        reply = await call(
            session,
            profile,
            "query_entities",
            path=str(snapshot),
            source_kind="keyword",
            selector=Selector.model_validate(selector).model_dump(mode="json"),
        )
        query = JobResult.model_validate(reply)
        gate.require(
            query.status == "succeeded"
            and query.operation == "query_entities"
            and query.job_id
            and query.backend == "keyword-engine"
            and not query.warnings
            and query.error is None
            and query.data["count"] == 1
            and len(query.data["entities"]) == 1,
            "Expected exactly one verified reference pick",
        )
        row = query.data["entities"][0]
        gate.require(row["entity_type"] == spec["domain"], "Unexpected selector domain")
        values[spec["key"]] = row["entity_id"]
        jobs = {spec["key"]: query.job_id}
    spec, uid, outputs, compiled, bound, meta = plan(text, name, values)
    geometry, solid_sha = gate.selection_reference(snapshot, spec["kind"], uid)
    counts = {"nodes": len(geometry[0])}
    first = await call(
        session,
        profile,
        "prepare_native_program",
        language="macro",
        path=str(source),
        macro_name=name,
        parameters=params,
        macro_pick_jobs=jobs,
        outputs=outputs,
        expected_counts=counts,
    )
    data = first["data"]
    model = dict(path=str(snapshot), sha256=checksum)
    expected_binding = (
        None
        if not jobs
        else dict(
            model=model,
            picks={spec["key"]: dict(job_id=jobs[spec["key"]], entity_type=spec["domain"], entity_id=uid)},
        )
    )
    record = data["native_macro"]
    gate.require(
        first["action"] == "prepare_native_program"
        and first["status"] == "prepared"
        and re.fullmatch("[0-9a-f]{32}", first["job_id"])
        and data["rendered_source"] == compiled
        and record["name"] == name
        and record["source_text_sha256"] == sha(text.encode())
        and record["parameters"] == meta["parameters"]
        and record["pick_domains"] == meta["pick_domains"]
        and identity(compiled.encode(), data) == data["sha256"]
        and data.get("macro_pick_binding") == expected_binding,
        "MCP binding differs from the requested model or macro",
    )
    folder = work / "jobs" / first["job_id"]
    path = folder / "bound.mac"
    gate.require(path.resolve(strict=True) == path, "Unexpected bound file location")
    raw = path.read_bytes()
    gate.require(
        raw.replace(b"\r\n", b"\n") == bound.encode(), "MCP bound file differs from the audited block"
    )
    dep_sha = {"ready.scl": sha(gate.READY.encode()), "replay.mac": sha(raw)}
    ready = work / "ready.scl"
    ready.write_text(gate.READY, encoding="utf8", newline="\n")
    deps = [{"path": str(path), "name": "replay.mac"}, {"path": str(ready), "name": "ready.scl"}]
    prepared = await call(
        session,
        profile,
        "prepare_native_program",
        language="cfile",
        code=gate.ENTRY,
        dependencies=deps,
        outputs=outputs,
        expected_counts=counts,
    )
    data = prepared["data"]
    gate.require(
        prepared["status"] == "prepared"
        and prepared["action"] == "prepare_native_program"
        and re.fullmatch("[0-9a-f]{32}", prepared["job_id"])
        and prepared["job_id"] != first["job_id"]
        and data["rendered_source"] == gate.ENTRY
        and data["language"] == "cfile"
        and data["outputs"] == outputs
        and data["expected_counts"] == counts
        and data["script_references"]
        == {"program.cfile": ["ready.scl", "replay.mac"], "ready.scl": [], "replay.mac": []}
        and len(data["dependencies"]) == 2
        and {d["name"]: d["sha256"] for d in data["dependencies"]} == dep_sha
        and identity(gate.ENTRY.encode(), data) == data["sha256"],
        "Unexpected replay bundle",
    )
    summary = dict(
        status="prepared",
        profile=profile,
        transport="stdio",
        macro=name,
        entity_id=uid,
        selection_kind=spec["kind"],
        parameters=meta["parameters"],
        export_name=outputs[1]["name"],
        model_sha256=checksum,
        node_count=counts["nodes"],
        expected_selection=geometry[2],
        selector_jobs=jobs,
        macro_job_id=first["job_id"],
        prepared_job_id=prepared["job_id"],
        bound_source=bound,
        replay_sha256=dep_sha["replay.mac"],
        bundle_sha256=data["sha256"],
        command=gate.ENTRY,
        scope="Host-selected single-block command-file replay. No native Macro/Exec or interactive picking.",
    )
    if solid_sha is not None:
        summary["solid_topology_sha256"] = solid_sha
    return summary, geometry, dep_sha


async def run(
    model,
    source,
    macro,
    output,
    *,
    parameters=None,
    selector=None,
    profile="compact",
    launch_mode="c",
    native_executable=None,
    before_execute=None,
):
    gate.require(
        profile in ("compact", "full") and launch_mode in ("c", "runc"), "Invalid profile or launch mode"
    )
    params = {} if parameters is None else parameters
    model, source = checked_path(model), checked_path(source)
    output = Path(output).resolve()
    gate.require(
        source.suffix.lower() == ".mac" and source.stat().st_size <= 1024**2, "Use a .mac file up to 1 MiB"
    )
    text = source.read_text(encoding="utf-8-sig")
    gate.require(
        "\x00" not in text and not re.search(r"[\v\f\x1c-\x1e\x85\u2028\u2029]", text),
        "Invalid line separator",
    )
    plan(text, macro, params, selector)
    exe = checked_path(native_executable) if native_executable is not None else None
    work = output / "work"
    output.mkdir(parents=True, exist_ok=False)
    work.mkdir()
    snapshot = work / "model.k"
    script = work / "source.mac"
    source_sha, model_sha = gate.digest(source), gate.digest(model)
    shutil.copyfile(model, snapshot)
    shutil.copyfile(source, script)
    with snapshot.open("rb") as stream:
        gate.require(
            not any(line.lstrip().upper().startswith(b"*INCLUDE") for line in stream),
            "Use one flat keyword model",
        )

    def check_inputs():
        gate.require(
            gate.digest(source) == source_sha == gate.digest(script)
            and script.read_text(encoding="utf-8-sig") == text
            and gate.digest(model) == model_sha == gate.digest(snapshot),
            "Input changed since preparation",
        )

    check_inputs()
    async with connect(work, profile, exe) as session:
        summary, geometry, hashes = await prepare(
            session, profile, text, macro, params, selector, script, snapshot, work
        )
        check_inputs()
        gate.require(summary["model_sha256"] == model_sha, "Changed model")
        summary.update(source_sha256=source_sha, launch_mode=launch_mode)
        if exe is not None:
            if before_execute is not None:
                before_execute(summary)
                check_inputs()
            result = await call(
                session,
                profile,
                "execute_native_program",
                prepared_job_id=summary["prepared_job_id"],
                expected_sha256=summary["bundle_sha256"],
                model=str(snapshot),
                file_type="keyword",
                graphics=False,
                inspect_selection=True,
                launch_mode=launch_mode,
            )
            check_inputs()
            summary = gate.verify_run(
                result,
                summary,
                work,
                model,
                snapshot,
                geometry,
                hashes,
                exe,
                export_name=summary["export_name"],
                selection_kind=summary["selection_kind"],
            )
    (output / "summary.json").write_text(json.dumps(summary, indent=2, allow_nan=False), encoding="utf8")
    return summary


def parameter_object(text):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("Duplicate macro parameter: " + key)
            result[key] = value
        return result

    obj = json.loads(text, object_pairs_hook=unique)
    gate.require(isinstance(obj, dict), "Expected a JSON object of parameters")
    return obj


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    for field in ("model", "source", "output"):
        parser.add_argument("--" + field, type=Path, required=True)
    parser.add_argument("--macro", required=True)
    params = parser.add_mutually_exclusive_group()
    params.add_argument(
        "--parameters", type=parameter_object, default={}, help="JSON object of parameter overrides"
    )
    params.add_argument("--parameters-file", type=Path, help="UTF-8 JSON file with parameter overrides")
    parser.add_argument("--selector", type=Path)
    parser.add_argument("--profile", choices=("compact", "full"), default="compact")
    parser.add_argument("--launch-mode", choices=("c", "runc"), default="c")
    parser.add_argument("--native-executable", type=Path, help="Explicit opt-in for one batch process")
    args = parser.parse_args()
    if args.parameters_file is not None:
        args.parameters = parameter_object(checked_path(args.parameters_file).read_text(encoding="utf-8-sig"))
    del args.parameters_file
    if args.selector is not None:
        args.selector = json.loads(checked_path(args.selector).read_text(encoding="utf-8-sig"))
    result = asyncio.run(run(**vars(args)))
    print(result["status"], result["macro"], result["bundle_sha256"])
    print(result["bound_source"])
