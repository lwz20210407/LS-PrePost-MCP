"""Generate a shell display macro from a keyword mesh, optionally verify its native effect.

The CLI accepts no external macro or script. Use a fresh model with all parts
and shells displayed. Preview is offline. Only --execute starts LS-PrePost.
"""

import argparse
import hashlib
import json
import re
import sys
import uuid
from collections import defaultdict
from pathlib import Path

from examples.workflows import _panel413
from examples.workflows.engineering_request import require
from examples.workflows.macro_panel import _digest, _input, _mesh, _read
from ls_prepost_mcp.core.native_log import decode_with_info, native_errors
from ls_prepost_mcp.domain.model.access import root_guard
from ls_prepost_mcp.embedded import shell_orientation_cycle
from ls_prepost_mcp.engine.batch import BatchEngine
from ls_prepost_mcp.engine.jobs import BatchJob
from ls_prepost_mcp.gui_visibility import transitions
from ls_prepost_mcp.jobs import atomic_json
from ls_prepost_mcp.native.versions import require_capability
from ls_prepost_mcp.native_macros import compile_macro

NAME = "IsolateShellComponent"
BUDGET = 100_000


def select(shells, kind, seed, adjacency="node", complement=False):
    """Visit each node or unoriented edge once, even on a high-valence mesh."""
    require(kind in ("node", "shell", "part"), "Expected a node, shell or part seed")
    require(type(seed) is int and 0 < seed <= 2_000_000_000, "Expected a positive user ID")
    require(adjacency in ("node", "edge") and type(complement) is bool, "Invalid graph options")
    require(0 < len(shells) <= BUDGET, "Expected 1 to 100000 shells")
    owners = defaultdict(list)
    features = {}
    pending = []
    for uid, (pid, *nodes) in shells.items():
        cycle = shell_orientation_cycle(nodes)
        if adjacency == "node":
            keys = cycle
        else:
            keys = tuple(tuple(sorted((v, cycle[i - 1]))) for i, v in enumerate(cycle))
        features[uid] = keys
        for key in keys:
            owners[key].append(uid)
        if (
            kind == "shell"
            and uid == seed
            or kind == "node"
            and seed in cycle
            or kind == "part"
            and pid == seed
        ):
            pending.append(uid)
    require(pending, "The seed does not belong to any shell")
    reached = set(pending)
    while pending:
        for key in features[pending.pop()]:
            for other in owners.pop(key, ()):
                if other not in reached:
                    reached.add(other)
                    pending.append(other)
    return sorted(set(shells) - reached if complement else reached)


def macro(shells, selected):
    """Build native commands using the repository's existing Blank transition rules."""
    members = set(selected)
    require(members and members < set(shells), "Choose a proper nonempty subset for an observable change")
    initial = {("shell", uid): True for uid in shells}
    desired = {key: key[1] in members for key in initial}
    commands = transitions("shell", initial, desired)
    text = "\n".join([f"*macro begin {NAME}", *commands, "*macro end", ""])
    require(len(text) <= 64 * 1024, "Generated block exceeds 64 KiB. Narrow the model")
    cfile, native, _ = compile_macro(text, {}, NAME)
    require(native == text and cfile.splitlines() == commands, "Unexpected macro expansion")
    return text, cfile


def _capture(run, stage, nonce):
    """Read shell user identities, connectivity and active flags through SCL."""
    table = str(run / (stage + ".csv")).replace("\\", "\\\\")
    token = str(run / (stage + ".txt")).replace("\\", "\\\\")
    return f"""/*LS-SCRIPT*/
define:
void main(void){{
  Int count,i,id,part,n;
  Int *corners=NULL;
  FILE *out;
  count=SCLGetDataCenterInt("num_shell_elements");
  if(count<1 || count>{BUDGET} || count!=SCLGetDataCenterInt("num_elements"))return;
  corners=malloc(32*sizeof(Int));
  if(corners==NULL)return;
  out=fopen("{table}","w");
  if(out==NULL)return;
  fprintf(out,"shell,part,n1,n2,n3,n4,shell_active,part_active\\n");
  for(i=0;i<count;i=i+1){{
    id=SCLGetUserId(i,SHELL);
    part=SCLGetUserPartIDFromUserElementID(id,SHELL);
    n=SCLGetDataCenterIntArray("element_connectivity",&corners,SHELL,id);
    if(n!=3 && n!=4){{fclose(out);return;}}
    if(n==3)corners[3]=corners[2];
    fprintf(out,"%d,%d,%d,%d,%d,%d,%d,%d\\n",id,part,corners[0],corners[1],corners[2],corners[3],SCLCheckIfElementisActiveI(i,SHELL),SCLCheckIfPartIsActiveU(part));
  }}
  fclose(out);
  out=fopen("{token}","w");
  if(out==NULL)return;
  fprintf(out,"{nonce}{stage} %d\\n",SCLGetDataCenterInt("num_nodes"));
  fclose(out);
}}
main();
"""


def _readback(run, stage, nonce, nodes, shells):
    receipt = _read(run / (stage + ".txt"), 128)
    require(
        receipt.split() == [(nonce + stage).encode(), str(nodes).encode()], "Mismatched phase or node count"
    )
    payload = _read(run / (stage + ".csv"), 16 * 1024**2)
    header, *records = payload.decode("ascii").splitlines()
    require(
        header == "shell,part,n1,n2,n3,n4,shell_active,part_active" and len(records) == len(shells),
        "Incomplete shell readback",
    )
    flags = {}
    for line in records:
        require(re.fullmatch(r"(?:[0-9]{1,10},){6}[01],[01]", line), "Invalid shell record")
        uid, pid, a, b, c, d, active, part_active = map(int, line.split(","))
        require(uid in shells and uid not in flags, "Unexpected or duplicate shell")
        part, *corners = shells[uid]
        require(pid == part and part_active == 1, "Changed shell part or hidden part")
        require(
            shell_orientation_cycle((a, b, c, d)) == shell_orientation_cycle(corners), "Changed connectivity"
        )
        flags[uid] = active
    return sorted(uid for uid, active in flags.items() if active), hashlib.sha256(payload).hexdigest()


def verify(run, nonce, nodes, shells, selected):
    before, initial_sha = _readback(run, "ready", nonce, nodes, shells)
    after, final_sha = _readback(run, "receipt", nonce, nodes, shells)
    require(
        before == sorted(shells) and before != after,
        "Expected all shells initially visible and a display change",
    )
    require(after == selected, "Native shell visibility differs from the mesh component")
    raw = _read(run / "lspost.msg", 16 * 1024**2)
    text, info = decode_with_info(raw)
    require(text.strip() and not info["lossy"] and not native_errors(text), "Native diagnostics or lossy log")
    commands = [
        line.strip()
        for line in text.splitlines()
        if re.match(r"^\s*(?:runscript|genselect|blank|unblank)\b", line, re.I)
    ]
    _, expanded = macro(shells, selected)
    expected = [
        f'runscript "{run / "ready.scl"}"',
        *expanded.splitlines(),
        f'runscript "{run / "receipt.scl"}"',
    ]
    require(commands == expected, "Missing, repeated or out-of-order native commands")

    return dict(
        visible=after,
        before_sha256=initial_sha,
        after_sha256=final_sha,
        log_sha256=hashlib.sha256(raw).hexdigest(),
    )


def _dispatch(exe, mode, directory, desktop, nodes, nonce):
    if mode == "panel":
        return _panel413.execute(exe, desktop, directory, nodes, nonce, dict(blocks=[NAME], selected=NAME))
    job = BatchJob(exe, directory / "start.cfile", directory, timeout=90, launch_mode=mode)
    result = BatchEngine().run(job)
    require(result.status == "unverified" and not result.error, f"Batch process failed: {result.error}")
    process = result.data
    require(
        process["returncode"] == 0 and not process["timed_out"] and not process["diagnostics"],
        "Batch process failed",
    )
    return dict(mode=mode, returncode=process["returncode"], pid=process["pid"]), process["configuration"]


def run(model, output, kind, seed, adjacency="node", complement=False, mode="c", execute=None, desktop=None):
    require(mode in ("c", "runc", "panel"), "Invalid execution route")
    model = _input(model)
    output = output.absolute()
    root_guard((output.parent,))(output)
    require(output.resolve() == output and not output.exists(), "Use a fresh local directory")
    if execute is not None:
        require(
            re.fullmatch(r"[A-Za-z]:[\\/][A-Za-z0-9_.\\/-]+", str(output)) and len(str(output)) <= 170,
            "Choose a short Windows working path without spaces",
        )
        if mode == "panel":
            require(desktop is not None, "Macro/Exec requires a private desktop")
            _panel413.check_desktop(desktop)
        execute = execute.resolve(strict=True)
        profile = require_capability(execute, "visible_graphics" if mode == "panel" else "batch")
        require(
            profile["version_source"] == "file_version_resource"
            and (mode != "panel" or profile["version"] == "4.13" and not profile["resource_conflict"]),
            "Require an installed LS-PrePost file version and 4.13 for Macro/Exec",
        )
    content = _read(model, 32 * 1024**2)
    nodes, shells = _mesh(model)
    require(
        all(max(row) <= 2_000_000_000 and uid <= 2_000_000_000 for uid, row in shells.items()),
        "Unsupported ID",
    )
    selected = select(shells, kind, seed, adjacency, complement)
    native, cfile = macro(shells, selected)
    require(_read(model, 32 * 1024**2) == content, "Model changed during preparation")
    output.mkdir(parents=True)
    work = output / "run"
    work.mkdir()
    fixture = output / "input.k"
    fixture.write_bytes(content)
    # Keep the standalone block free of job-specific paths and scripts.
    standalone = output / "component.mac"
    standalone.write_bytes(native.encode("ascii"))
    summary = dict(
        model_sha256=hashlib.sha256(content).hexdigest(),
        macro_sha256=_digest(standalone),
        node_count=len(nodes),
        shell_count=len(shells),
        kind=kind,
        seed=seed,
        adjacency=adjacency,
        complement=complement,
        expected_visible=selected,
        mode=mode,
    )
    atomic_json(output / "plan.json", summary)
    if execute is None:
        return dict(status="preview", **summary)
    nonce = uuid.uuid4().hex
    files = {stage + ".scl": _capture(work, stage, nonce) for stage in ("ready", "receipt")}
    start = f'open keyword "{fixture}"\nrunscript "{work / "ready.scl"}"\n'
    marker = f'runscript "{work / "receipt.scl"}"\n'
    if mode == "panel":
        files["panel.mac"] = native.removesuffix("*macro end\n") + marker + "*macro end\n"
    else:
        start += cfile + marker + "exit\n"
    files["start.cfile"] = start
    for name, text in files.items():
        (work / name).write_bytes(text.encode("ascii"))
    prepared = {name: _digest(work / name) for name in files}
    atomic_json(
        output / "request.json",
        dict(nonce=nonce, prepared=prepared, plan_sha256=_digest(output / "plan.json")),
    )
    trigger, prefs = _dispatch(execute, mode, work, desktop, len(nodes), nonce)
    require(_digest(Path(prefs["source"])) == prefs["source_sha256"], "Preferences changed")
    require(
        _digest(model) == _digest(fixture) == summary["model_sha256"]
        and _digest(standalone) == summary["macro_sha256"]
        and all(_digest(work / name) == sha for name, sha in prepared.items()),
        "Model or prepared file changed",
    )
    observed = verify(work, nonce, len(nodes), shells, selected)
    result = dict(
        status="verified",
        trigger=trigger,
        file_version=profile["file_version"],
        executable_sha256=_digest(execute),
        **summary,
        **observed,
    )
    atomic_json(output / "verified.json", result)
    return result


def main(argv=None, desktop=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model", type=Path, required=True)
    p.add_argument("--kind", choices=("node", "part", "shell"), required=True)
    p.add_argument("--seed", type=int, required=True)
    p.add_argument("--adjacency", choices=("node", "edge"), default="node")
    p.add_argument("--complement", action="store_true")
    p.add_argument("--mode", choices=("c", "runc", "panel"), default="c")
    p.add_argument("--execute", type=Path, help="Explicit installed LS-PrePost executable")
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args(argv)
    if args.execute is not None and args.mode == "panel" and desktop is None:
        require(not args.output.exists(), "Output must be new")
        options = [
            "--model",
            str(args.model.absolute()),
            "--output",
            str(args.output.absolute()),
            "--execute",
            str(args.execute.absolute()),
            "--mode",
            args.mode,
            "--kind",
            args.kind,
            "--seed",
            str(args.seed),
            "--adjacency",
            args.adjacency,
        ]
        if args.complement:
            options.append("--complement")
        _panel413.private_worker(options, workflow="shell_component_macro")
        result = json.loads(_read(args.output.absolute() / "verified.json", 16 * 1024**2))
    else:
        result = run(**vars(args), desktop=desktop)
    print(json.dumps(result, allow_nan=False))


if __name__ == "__main__":
    main(sys.argv[1:])
