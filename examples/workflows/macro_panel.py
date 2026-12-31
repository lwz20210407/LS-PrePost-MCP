"""A05. Preview or run named native measure/export macros on a private Windows desktop.

From a checkout run python -m examples.workflows.macro_panel --help. The workflow
accepts trusted, flat shell keywords. This is a narrow GUI pilot, not an arbitrary
command runner. Execution needs an explicit 4.13 installation and a new directory.
"""

import argparse
import hashlib
import json
import os
import re
import sys
import uuid
from pathlib import Path

from examples.workflows import _panel413
from examples.workflows.engineering_request import require
from examples.workflows.measure_mesh import reference
from examples.workflows.record_to_recipe import PAIR, measurement_log, pair
from ls_prepost_mcp.core.native_log import decode_with_info, native_errors
from ls_prepost_mcp.domain.model import KeywordDeck, geometry
from ls_prepost_mcp.domain.model.access import confined, root_guard
from ls_prepost_mcp.domain.model.fields import FieldSlot, is_free_format, read_text
from ls_prepost_mcp.jobs import atomic_json
from ls_prepost_mcp.native.versions import require_capability
from ls_prepost_mcp.native_macros import NAME, REFERENCE, comment, compile_macro, parse_blocks
from ls_prepost_mcp.programs import output_contract

FILENAME = r"[A-Za-z][A-Za-z0-9_-]{0,48}\.k"
SAVE = re.compile(r'save keyword "(' + FILENAME + r')"')
PREFIX = ["measure axes set 0", "measure scalefactor 1"]
CARDS = {
    "*KEYWORD",
    "*TITLE",
    "*NODE",
    "*ELEMENT_SHELL",
    "*PART",
    "*SECTION_SHELL",
    "*MAT_ELASTIC",
    "*SET_NODE_LIST",
    "*SET_SHELL_LIST",
    "*SET_PART_LIST",
    "*END",
}


def _read(path, limit):
    require(
        path.is_file()
        and path.resolve(strict=True) == path
        and path.stat().st_nlink == 1
        and 0 < path.stat().st_size <= limit,
        f"Expected bounded local file: {path.name}",
    )
    return path.read_bytes()


def _digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _input(path):
    roots = tuple(Path(v) for v in os.getenv("LSPP_ALLOWED_ROOTS", "").split(os.pathsep) if v)
    path = path.absolute()
    root_guard(roots or (path.parent,))(path)
    return path


def _shells(deck):
    """Read only plain four-corner shells using core slots, also without the PyDYNA extra."""
    shells = {}
    for block in deck.blocks("*ELEMENT_SHELL"):
        for number, line in block.data():
            if not line.strip():
                continue
            free = is_free_format(line)
            require(len(line.split(",")) <= 10 if free else not line[80:].strip(), "Extra shell data")
            cells = [
                read_text(line, FieldSlot(number, 8 * i, 8, i if free else None)).strip() for i in range(10)
            ]
            require(
                all(re.fullmatch(r"[0-9]{1,10}", v) for v in cells[:6])
                and all(not v or v == "0" for v in cells[6:]),
                "Expected plain four-corner shells",
            )
            eid, pid, *row = map(int, cells[:6])
            require(eid not in shells, "Duplicate shell ID")
            shells[eid] = [pid, *row]
    return shells


def _mesh(model):
    data = _read(model, 32 * 1024**2)
    require(data.isascii() and b"\0" not in data, "Expected an ASCII keyword deck")
    # Reject any include/opaque file card before the Include resolver can run.
    keywords = [line.strip().decode().upper() for line in data.splitlines() if line.strip().startswith(b"*")]
    require(
        keywords
        and keywords[0] == "*KEYWORD"
        and keywords[-1] == "*END"
        and keywords.count("*KEYWORD") == keywords.count("*END") == 1
        and set(keywords) <= CARDS,
        "Expected a single plain shell deck with supported cards",
    )
    with confined(root_guard((model.parent,))):
        deck = KeywordDeck.load(model, max_references=0)
        require(
            not deck.includes and not deck.warnings and deck.main.original == data, "Unexpected shell deck"
        )
        ids, coords = geometry.nodes(deck)
        nodes = {int(i): xyz.tolist() for i, xyz in zip(ids, coords, strict=True)}
        shells = _shells(deck)
        require(
            len(nodes) == len(ids)
            and nodes
            and shells
            and all(i > 0 and pid > 0 and set(row) <= nodes.keys() for i, (pid, *row) in shells.items()),
            "Invalid or ambiguous shell mesh",
        )
        return nodes, shells


def _commands(text):
    return [
        line.strip()
        for line in text.splitlines()
        if not comment(line) and not re.match(r"parameter\s", line.strip(), re.I)
    ]


def bind(source, selected, params, receipt):
    """Check every block, retaining native references instead of dispatching host expansion."""
    require(
        source.isascii() and all(c.isprintable() or c in "\t\n\r" for c in source),
        "Expected ASCII macro source",
    )
    require(not any(ch in str(receipt) for ch in '"\r\n;&'), "Unsupported receipt path")
    blocks = parse_blocks(source)
    require(
        selected in blocks
        and 1 <= len(blocks) <= 16
        and len(set(map(str.lower, blocks))) == len(blocks)
        and all(re.fullmatch(NAME, key) for key in blocks),
        "Expected a unique named block",
    )
    native, outputs, calls = [], [], {}
    for key, block in blocks.items():
        bindings = params if key == selected else {}
        cfile, raw, spec = compile_macro(source, bindings, key)
        values = spec["parameters"]
        require(
            not spec["pick_domains"]
            and len(set(map(str.lower, values))) == len(values)
            and all(
                type(v) is int and 1 <= v <= 2_000_000_000 or type(v) is str and re.fullmatch(FILENAME, v)
                for v in values.values()
            ),
            f"line {block['first_line']}: expected numeric user IDs or a plain relative keyword filename",
        )
        commands = [
            (n, line.strip())
            for n, line in enumerate(block["lines"], block["first_line"] + 1)
            if not comment(line) and not re.match(r"parameter\s", line.strip(), re.I)
        ]
        original = [line for n, line in commands]
        for i, (n, line) in enumerate(commands):
            valid = (
                line == PREFIX[i]
                if i < 2
                else (
                    i == 2 and line.startswith("measure dist ") or i == 3 and line.startswith("save keyword ")
                )
            )
            require(valid, f"line {n}: unsupported panel command or sequence")
        actual = _commands(cfile)
        require(
            len(original) == len(actual) == 4 and original[:2] == actual[:2] == PREFIX,
            f"line {block['last_line']}: expected axes, scale, one measurement, and one export",
        )
        refs = {m[1] or m[2] for line in original for m in REFERENCE.finditer(line)}
        require(refs == values.keys(), f"line {block['first_line']}: unexpected unused macro parameters")
        query, save = PAIR.fullmatch(actual[2]), SAVE.fullmatch(actual[3])
        operands = original[2].split(" ")
        require(
            query
            and save
            and len(operands) == 4
            and operands[:2] == ["measure", "dist"]
            and all(
                o.startswith("N") and (o[1:].isdigit() or REFERENCE.fullmatch(o[1:])) for o in operands[2:]
            )
            and (
                SAVE.fullmatch(original[3])
                or original[3].startswith('save keyword "')
                and original[3].endswith('"')
                and REFERENCE.fullmatch(original[3][14:-1])
            ),
            f"line {commands[2][0]} or {commands[3][0]}: expected two node operands and a quoted local export",
        )
        calls[key] = dict(parameters=pair(*map(int, query.groups())), output=save[1], bindings=values)
        outputs.append(dict(name=save[1], kind="keyword"))
        # Drop source comments/header; no ambiguous comment or separator reaches the panel.
        clean = [line.strip() for line in raw.removeprefix(block["header"]).splitlines() if not comment(line)]
        if key == selected:
            clean.insert(-1, f'runscript "{receipt}"')
        native.extend(clean)
    output_contract(outputs)
    return "\n".join(native) + "\n", dict(blocks=list(blocks), selected=selected, calls=calls)


def _script(path, token):
    escaped = str(path).replace("\\", "\\\\")
    return (
        "/*LS-SCRIPT*/\ndefine:\nvoid main(void){\nFILE *f;\nInt n;\n"
        'n=SCLGetDataCenterInt("num_nodes");\n'
        f'f=fopen("{escaped}","w");\nfprintf(f,"{token} %d\\n",n);\nfclose(f);\n}}\nmain();\n'
    )


def _verify(run, model, plan, ref, nonce):
    call = plan["calls"][plan["selected"]]
    saved = run / call["output"]
    require(
        [p.name for p in run.iterdir() if p.suffix.lower() == ".k"] == [saved.name],
        "Expected only the selected export",
    )
    require(_mesh(saved) == _mesh(model), "Saved coordinates, shell IDs, parts or connectivity differ")
    require(reference(saved, **call["parameters"])["node_count"] == ref["node_count"], "Wrong node count")
    log = run / "lspost.msg"
    text, coding = decode_with_info(_read(log, 16 * 1024**2))
    lines = [line.strip() for line in text.splitlines()]
    require(
        not coding["lossy"]
        and not native_errors(text)
        and " not open" not in text.lower()
        and [line for line in lines if line.lower().startswith("save ")] == [f'save keyword "{saved.name}"'],
        "Native log contains errors or an unexpected export",
    )
    measures = measurement_log(log, [call], [ref])
    receipts = {}
    for stage in ("ready", "receipt"):
        path = run / (stage + ".txt")
        require(
            _read(path, 128).decode().split() == [nonce + stage, str(ref["node_count"])],
            f"Invalid {stage} receipt",
        )
        receipts[stage] = _digest(path)
    return dict(
        measurements=measures,
        output=saved.name,
        output_sha256=_digest(saved),
        mesh_matches=True,
        receipts=receipts,
        native_log_sha256=_digest(log),
    )


def run(model, macro, name, parameters, output, exe=None, desktop=None):
    model, macro, output = _input(model), _input(macro), output.absolute()
    root_guard((output.parent,))(output)
    require(output.resolve() == output and not output.exists(), "Output must be a new local directory")
    if exe is not None:
        require(
            desktop is not None
            and re.fullmatch(r"[A-Za-z]:[\\/][A-Za-z0-9_.\\/-]+", str(output))
            and len(str(output)) <= 180,
            "Use a short private ASCII directory without spaces",
        )
        _panel413.check_desktop(desktop)
        capabilities = require_capability(exe, "visible_graphics")
        require(
            capabilities["version"] == "4.13"
            and capabilities["version_source"] == "file_version_resource"
            and not capabilities["resource_conflict"],
            "Native Macro controls require a 4.13 file resource",
        )
    data = _read(macro, 64 * 1024)
    work = output / "run"
    panel, plan = bind(data.decode("ascii"), name, parameters, work / "receipt.scl")
    nodes, shells = _mesh(model)
    selected = plan["calls"][name]
    ref = reference(model, **selected["parameters"])
    require(
        all(set(call["parameters"].values()) <= nodes.keys() for call in plan["calls"].values()),
        "Unknown macro node reference",
    )
    output.mkdir(parents=True)
    work.mkdir()
    fixture = output / "input.k"
    fixture.write_bytes(model.read_bytes())
    require(_digest(fixture) == ref["model_sha256"], "Input changed during snapshot")
    nonce = uuid.uuid4().hex
    files = {
        "panel.mac": panel,
        "start.cfile": f'open keyword "{fixture}"\nrunscript "{work / "ready.scl"}"\n',
    }
    for stage in ("ready", "receipt"):
        files[stage + ".scl"] = _script(work / (stage + ".txt"), nonce + stage)
    for filename, content in files.items():
        (work / filename).write_bytes(content.encode("utf8"))
    request = dict(
        plan=plan,
        reference=ref,
        shell_count=len(shells),
        macro_sha256=hashlib.sha256(data).hexdigest(),
        prepared_sha256={key: _digest(work / key) for key in files},
        nonce=nonce,
    )
    atomic_json(output / "request.json", request)
    if exe is None:
        return dict(status="preview", **request)
    trigger, prefs = _panel413.execute(exe, desktop, work, len(nodes), nonce, plan)
    require(_digest(Path(prefs["source"])) == prefs["source_sha256"], "Original preferences changed")
    require(
        _digest(fixture) == _digest(model) == ref["model_sha256"]
        and macro.read_bytes() == data
        and all(_digest(work / key) == digest for key, digest in request["prepared_sha256"].items()),
        "Input or prepared macro changed during execution",
    )
    observed = _verify(work, fixture, plan, ref, nonce)
    result = dict(
        status="verified",
        trigger=trigger,
        **observed,
        file_version=capabilities["file_version"],
        executable_sha256=_digest(exe),
        request_sha256=_digest(output / "request.json"),
    )
    atomic_json(output / "verified.json", result)
    return result


def main(argv=None, desktop=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--macro", type=Path, required=True)
    parser.add_argument("--name", required=True)
    parser.add_argument("--parameters", default="{}", help="JSON object overriding the selected block")
    parser.add_argument("--output", type=Path, required=True, help="Fresh local directory for all artifacts")
    parser.add_argument("--execute", type=Path, help="Run on this LS-PrePost 4.13 executable (Windows only)")
    args = parser.parse_args(argv)
    if args.execute is not None and desktop is None:
        require(not args.output.exists(), "Output must be new")
        _panel413.private_worker(
            [
                "--model",
                str(args.model.absolute()),
                "--macro",
                str(args.macro.absolute()),
                "--name",
                args.name,
                "--parameters",
                args.parameters,
                "--output",
                str(args.output.absolute()),
                "--execute",
                str(args.execute.absolute()),
            ]
        )
        result = json.loads((args.output / "verified.json").read_bytes())
    else:
        result = run(
            args.model, args.macro, args.name, json.loads(args.parameters), args.output, args.execute, desktop
        )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main(sys.argv[1:])
