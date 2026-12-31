"""Check name selection in two orderings of a two-block LS-PrePost macro via MCP.

Run python -m examples.workflows.macro_order --model examples/native/macro_pick/plate.k
    --node 79 --part 7 --alternate-node 137 --output <fresh-folder> --profile compact

Supply a trusted flat keyword model. The two named blocks share both parameter
names. Only their order changes. Preview prepares six requests. Explicit
--native-executable runs six serial headless jobs, each in a fresh job folder.
The host selects the block. LS-PrePost reads a command file with that block's
parameter references. This does not exercise Macro/Exec or interactive picking.
"""

import argparse
import asyncio
import json
import shutil
from pathlib import Path

from examples.workflows import mcp_macro_replay as replay
from examples.workflows.native_macro_replay import digest, reference, require, verify_run

HEADER = "*lsprepost macro command file\n"
KINDS = {"joint": "pick_node", "panel": "shells_of_part"}
ORDERS = {"AB": ("joint", "panel"), "BA": ("panel", "joint")}


def block(name, probe, target):
    target_type, pick = {
        "joint": ("node", "node &{probe}(n)"),
        "panel": ("shell", "part &probe(p)"),
    }[name]
    return (
        f"*macro begin {name}\n"
        f"parameter probe {probe}\n"
        f'parameter target "{target}"\n'
        "genselect clear\n"
        f"genselect target {target_type}\n"
        f"genselect {target_type} add {pick}\n"
        "save keyword &target\n"
        "*macro end\n"
    )


def design(node, part, alternate_node):
    require(
        all(type(uid) is int and 1 <= uid <= 2_000_000_000 for uid in (node, part, alternate_node)),
        "Use positive integer user IDs",
    )
    require(len({node, part, alternate_node}) == 3, "Use distinct IDs to expose parameter leakage")
    defaults = {"joint": (node, "joint.k"), "panel": (part, "panel.k")}
    blocks = {name: block(name, *params) for name, params in defaults.items()}
    sources = {key: HEADER + "".join(blocks[name] for name in names) for key, names in ORDERS.items()}
    requests = [("joint", {}, *defaults["joint"]), ("panel", {}, *defaults["panel"])]
    requests.append(
        ("joint", dict(probe=alternate_node, target="alternate.k"), alternate_node, "alternate.k")
    )
    return sources, requests


def check_trace(text, name, uid, target):
    """Check actual parameter expansion and rule out an extra command in the recorded batch."""
    lines = [s.strip() for s in text.splitlines() if s.strip() and not s.startswith("$#")]
    mode, entity, suffix = {"joint": ("node", "node", "(n)"), "panel": ("shell", "part", "(p)")}[name]
    pick = f"genselect {mode} add {entity} {uid}"
    require(
        len(lines) == 14
        and lines[:9]
        == [
            "new",
            'open keyword "input_data"',
            "genselect clear",
            'runscript "ready.scl"',
            "openc",
            f"parameter probe {uid}",
            f'parameter target "{target}"',
            "genselect clear",
            f"genselect target {mode}",
        ]
        and lines[9] in (pick, pick + suffix)
        and lines[10] in (f"save keyword {target}", f'save keyword "{target}"')
        and lines[11:] == ['runscript "selection.scl"', 'runscript "complete.scl"', "exit"],
        "Unexpected native command trace",
    )
    return replay.sha("\n".join(lines).encode("ascii"))


def check_exports(root, expected):
    """Only the staged input and one declared export per executed job may exist under this run."""
    actual = {p for p in root.rglob("*") if p.suffix.casefold() == ".k"}
    require(
        actual == expected.keys()
        and all(p.resolve(strict=True) == p and p.is_file() and digest(p) == expected[p] for p in actual),
        "Missing, extra or changed keyword file",
    )


async def run(model, node, part, alternate_node, output, *, profile="compact", native_executable=None):
    sources, requests = design(node, part, alternate_node)
    require(profile in ("compact", "full"), "Unsupported MCP profile")
    model = replay.checked_path(model)
    exe = replay.checked_path(native_executable) if native_executable is not None else None
    exe_sha = digest(exe) if exe else None
    checksum = digest(model)
    root = Path(output).resolve()
    root.mkdir(parents=True, exist_ok=False)
    work = root / "work"
    work.mkdir()
    snapshot = work / "model.k"
    shutil.copyfile(model, snapshot)
    expected_files = {snapshot: checksum}
    scripts = {}
    for order, text in sources.items():
        script = work / order / "probe.mac"
        script.parent.mkdir()
        script.write_bytes(text.encode("ascii"))
        scripts[order] = script

    def check_inputs():
        require(
            digest(model) == digest(snapshot) == checksum
            and all(scripts[key].read_bytes() == text.encode("ascii") for key, text in sources.items()),
            "Model or paired macro changed",
        )
        check_exports(root, expected_files)

    check_inputs()
    # Establish expected selections before allowing any native process to start.
    picks = {target: reference(snapshot, KINDS[name], uid)[2] for name, _, uid, target in requests}
    require(len({tuple(ids) for ids in picks.values()}) == 3, "Ambiguous selection readbacks")
    prepared, bindings, traces, rows, jobs = [], {}, {}, [], set()
    async with replay.connect(work, profile, exe) as session:
        for order, text in sources.items():
            for name, params, uid, target in requests:
                summary, geometry, deps = await replay.prepare(
                    session, profile, text, name, params, None, scripts[order], snapshot, work
                )
                check_inputs()
                macro = summary["macro_job_id"]
                entry = summary["prepared_job_id"]
                folder = work / "jobs"
                require(
                    jobs.isdisjoint((macro, entry))
                    and (folder / macro / "source.mac").read_bytes().replace(b"\r\n", b"\n")
                    == text.encode("ascii")
                    and digest(folder / entry / "replay.mac") == summary["replay_sha256"]
                    and summary["bound_source"] == HEADER + block(name, uid, target)
                    and summary["parameters"] == dict(probe=uid, target=target)
                    and summary["export_name"] == target
                    and summary["entity_id"] == uid
                    and summary["selection_kind"] == KINDS[name]
                    and summary["expected_selection"] == picks[target]
                    and summary["model_sha256"] == checksum,
                    "The requested block, parameters or reference selection changed",
                )
                jobs.update((macro, entry))
                binding = summary["replay_sha256"], summary["bundle_sha256"]
                require(binding == bindings.setdefault(target, binding), "Block order changed the replay")
                summary.update(
                    launch_mode="c",
                    order=order,
                    position=ORDERS[order].index(name) + 1,
                    overrides=params,
                    source_sha256=digest(scripts[order]),
                )
                prepared.append((summary, geometry, deps))

        for summary, geometry, deps in prepared:
            if exe:
                check_inputs()
                result = await replay.call(
                    session,
                    profile,
                    "execute_native_program",
                    prepared_job_id=summary["prepared_job_id"],
                    expected_sha256=summary["bundle_sha256"],
                    model=str(snapshot),
                    file_type="keyword",
                    graphics=False,
                    inspect_selection=True,
                    launch_mode="c",
                )
                name, uid, target = summary["macro"], summary["entity_id"], summary["export_name"]
                summary = verify_run(
                    result,
                    summary,
                    work,
                    model,
                    snapshot,
                    geometry,
                    deps,
                    exe,
                    export_name=target,
                    selection_kind=KINDS[name],
                )
                job = summary["native_job_id"]
                require(job not in jobs, "Duplicate native job")
                jobs.add(job)
                folder = work / "jobs" / job
                expected_files[folder / target] = summary["export_sha256"]
                trace = folder / "lspost.cfile"
                require(trace.resolve(strict=True) == trace and trace.is_file(), "Missing recorded batch")
                commands = check_trace(trace.read_text(encoding="ascii"), name, uid, target)
                require(
                    commands == traces.setdefault(target, commands), "Block order changed native commands"
                )
                summary.update(
                    commands_sha256=commands,
                    trace_sha256=digest(trace),
                    file_version=result["process"]["capabilities"]["file_version"],
                )
                check_inputs()
            rows.append({k: v for k, v in summary.items() if k not in ("export", "bound_source", "command")})

    check_inputs()
    require(exe is None or digest(exe) == exe_sha, "Executable changed")
    report = dict(
        status="succeeded" if exe else "prepared",
        profile=profile,
        executable_sha256=exe_sha,
        model_sha256=checksum,
        client_sha256=digest(Path(__file__)),
        runs=rows,
    )
    (root / "summary.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--model", required=True, type=Path)
    parser.add_argument("--node", required=True, type=int)
    parser.add_argument("--part", required=True, type=int)
    parser.add_argument("--alternate-node", required=True, type=int)
    parser.add_argument("--profile", choices=("full", "compact"), default="compact")
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--native-executable", type=Path, help="Opt into six serial LS-PrePost batch jobs")
    report = asyncio.run(run(**vars(parser.parse_args())))
    print(report["status"], len(report["runs"]), report["profile"], report["model_sha256"])
