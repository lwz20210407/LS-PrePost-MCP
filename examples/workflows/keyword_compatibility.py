"""Read installation metadata and optionally test a small flat shell model over MCP.

No application starts unless --run-native is supplied. Native checks use four
independent headless batches, never a session or solver. Use a trusted executable,
an existing matching configuration and a fresh folder outside the installation.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import re
import shutil
import sys
from contextlib import asynccontextmanager
from pathlib import Path

import numpy as np
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from examples.workflows.engineering_request import ROOT, call, require
from examples.workflows.force_history import digest
from ls_prepost_mcp.domain.model import KeywordDeck, geometry
from ls_prepost_mcp.domain.model.access import confined, root_guard
from ls_prepost_mcp.engine.environment import locate_config
from ls_prepost_mcp.jobs import fingerprint
from ls_prepost_mcp.native.versions import profile as read_profile
from ls_prepost_mcp.native.versions import require_capability

ALIAS = "reviewed"
PLATE = ROOT / "examples/native/macro_pick/plate.k"


def regular(path):
    p = Path(path).absolute()
    root_guard((p.parent,))(p)
    require(p.resolve(strict=True) == p and p.is_file(), "Use a plain local file")
    return p


def mesh(path):
    require(path.stat().st_size <= 64 * 1024**2, "Use a small keyword model")
    with confined(root_guard((path.parent,))):
        deck = KeywordDeck.load(path, max_files=1, max_references=0)
        require(not deck.includes and not deck.warnings, "Use a standalone, unambiguous input")
        require(
            all(b.name == "*ELEMENT_SHELL" for b in deck.blocks("*ELEMENT_*")), "Only ordinary shell elements"
        )
        ids, xyz = geometry.nodes(deck)
        eids, parts, corners = geometry.elements(deck, "*ELEMENT_SHELL", 4)
        actual = [f.value for p in deck.blocks("*PART") for f in deck.fields(p) if f.name == "pid"]
        require(
            0 < len(ids) == len(set(ids)) <= 10000
            and min(ids) > 0
            and np.isfinite(xyz).all()
            and 0 < len(eids) == len(set(eids))
            and min(eids) > 0
            and set(corners.flat) <= set(ids)
            and len(actual) == len(set(actual))
            and set(parts) == set(actual)
            and min(parts) > 0,
            "Incomplete mesh, duplicate IDs or unreferenced parts",
        )
        ni, ei = np.argsort(ids), np.argsort(eids)
        shells = np.column_stack((eids[ei], parts[ei], corners[ei]))
        return ids[ni], xyz[ni], shells


def describe(data):
    ids, xyz, shells = data
    encoded = ids.astype("<i8").tobytes() + shells.astype("<i8").tobytes()
    return dict(
        counts=dict(nodes=len(ids), elements=len(shells), states=1),
        part_ids=np.unique(shells[:, 1]).tolist(),
        topology_sha256=hashlib.sha256(encoded).hexdigest(),
        xyz_sha256=hashlib.sha256(xyz.astype("<f8").tobytes()).hexdigest(),
    )


def coordinates(observed, expected):
    require(
        observed.shape == expected.shape
        and np.isfinite(observed).all()
        and np.allclose(observed, expected, rtol=5e-6, atol=1e-8),
        "Reference coordinate mismatch",
    )
    return float(np.max(np.abs(observed - expected)))


def check_nodes(data, expected):
    ids, xyz, _ = expected
    rows = data["rows"]
    require(
        data["coordinate_configuration"] == "reference"
        and data["columns"] == ["node_id", "x", "y", "z"]
        and data["total"] == len(rows) == len(ids)
        and all(
            len(row) == 4 and type(row[0]) is int and all(type(x) in (float, int) for x in row[1:])
            for row in rows
        ),
        "Incomplete native node readback",
    )
    rows = sorted(rows, key=lambda r: r[0])
    require([row[0] for row in rows] == ids.tolist(), "Node IDs changed")
    return coordinates(np.asarray([row[1:] for row in rows]), xyz)


def banner(text, family):
    lines = [line for line in text.splitlines() if "LS-PrePost(R)" in line]
    require(len(lines) == 1, "Expected one LS-PrePost banner")
    found = re.search(r"\b[vV]?(4\.\d+(?:\.\d+)*)\b", lines[0])
    require(found and ".".join(found[1].split(".")[:2]) == family, "Native build disagrees with executable")
    return found[1]


@asynccontextmanager
async def server(work, mode, exe, config):
    # Declare only this alias to the child process. There is no default executable.
    env = {k: v for k, v in os.environ.items() if not k.startswith("LSPP_")}
    env.update(
        LSPP_EXECUTABLES=json.dumps({ALIAS: str(exe)}),
        LSPP_WORKSPACE=str(work),
        LSPP_TOOL_PROFILE=mode,
        PYTHONPATH=os.pathsep.join((str(ROOT / "src"), str(ROOT))),
    )
    if config:
        env["LSPP_CONFIG_SOURCE"] = str(config)
    host = StdioServerParameters(
        command=sys.executable, args=["-B", "-m", "ls_prepost_mcp.server"], env=env, cwd=str(work.parent)
    )
    async with stdio_client(host) as (reader, writer), ClientSession(reader, writer) as session:
        await session.initialize()
        yield session


def verify_job(work, reply, action, model, exe, caps, config, config_sha):
    uid = reply["job_id"]
    require(re.fullmatch("[a-f0-9]{32}", uid), "Invalid job ID")
    job = work / "jobs" / uid
    manifest = regular(job / "job.json")
    saved = json.loads(manifest.read_bytes())
    require(
        reply == saved
        and saved["action"] == action
        and saved["installation_profile"] == ALIAS
        and saved["status"] == "succeeded"
        and saved["backend"] == "lsprepost"
        and saved["native_channel"] == "embedded_python"
        and saved["execution_mode"] == "nographics"
        and Path(saved["job_directory"]) == job
        and saved["executable"] == fingerprint(exe)
        and Path(saved["input"]["path"]) == model
        and digest(regular(job / "input_data")) == saved["input"]["sha256"] == digest(model),
        "Wrong installation, model or job",
    )
    engine = json.loads(regular(job / "engine-result.json").read_bytes())
    p = saved["process"]
    require(
        engine == saved["engine_result"]
        and engine["operation"] == action
        and engine["job_id"] == uid
        and engine["data"]["pid"] == p["pid"] > 0
        and engine["data"]["argv"] == p["argv"]
        and p["returncode"] == 0
        and p["timed_out"] is False
        and not p["diagnostics"]
        and p["graphics"] is False
        and p["launch_mode"] == "c"
        and Path(p["argv"][0]) == exe
        and p["argv"][1:] == ["c=" + str(job / "commands.cfile"), "-nographics"]
        and Path(p["cwd"]) == job
        and p["capabilities"] == caps,
        "Unexpected process or runtime identity",
    )
    settings = p["configuration"]
    require(
        Path(settings["source"]) == config
        and settings["source_sha256"] == config_sha
        and settings["source_modified"] is False
        and Path(settings["directory"]) == job / "native-config"
        and regular(job / "native-config/lsppconf") != config,
        "Job did not use a private configuration",
    )
    build = banner(regular(job / "stdout.log").read_text(encoding="utf8", errors="replace"), caps["version"])
    return dict(
        operation=action,
        job_id=uid,
        build=build,
        manifest_sha256=digest(manifest),
        input_sha256=digest(model),
        launch="c= -nographics",
    )


async def run(executable, output, *, profile="compact", model=PLATE, config_source=None, run_native=False):
    require(profile in ("full", "compact") and type(run_native) is bool, "Bad profile or opt-in")
    exe, model = regular(executable), regular(model)
    root = Path(output).absolute()
    root_guard((root.parent,))(root)
    require(
        root == root.resolve() and not root.is_relative_to(exe.parent),
        "Keep outputs outside the installation",
    )
    caps = read_profile(exe)
    cfg = regular(config_source) if config_source else locate_config(exe, os.environ)
    config_sha = digest(regular(cfg)) if cfg else None
    exe_sha, model_sha = digest(exe), digest(model)
    trusted = caps["version_source"] == "file_version_resource" and bool(caps["file_version"])
    try:
        permitted = require_capability(exe, "batch") == caps
    except ValueError:
        permitted = False
    root.mkdir(parents=True, exist_ok=False)
    work = root / "work"
    work.mkdir()
    before = mesh(model)
    shape = describe(before)
    report = dict(
        profile=profile,
        transport="stdio",
        model_sha256=model_sha,
        reference=shape,
        runtime=caps,
        executable_sha256=exe_sha,
        configuration_sha256=config_sha,
        batch_allowed=permitted,
        file_resource_verified=trusted,
        session_requested=False,
        headless_status="unverified",
        jobs=[],
        client_sha256=digest(Path(__file__)),
    )

    def unchanged():
        require(
            digest(exe) == exe_sha and digest(model) == model_sha and (not cfg or digest(cfg) == config_sha),
            "Executable, model or original configuration changed",
        )

    try:
        async with server(work, profile, exe, cfg) as session:
            catalog = await call(session, profile, "list_installations")
            (entry,) = catalog["profiles"]
            require(
                catalog["default"] is None
                and entry["version"] == ALIAS
                and entry["exists"] is True
                and Path(entry["executable"]) == exe
                and entry["capabilities"] == caps,
                "MCP did not select the requested installation",
            )
            unchanged()
            if run_native:
                require(
                    trusted and permitted and cfg,
                    "Need verified executable, batch policy and initialized configuration",
                )
                source = work / "source.k"
                shutil.copyfile(model, source)
                require(digest(source) == model_sha, "Staged input changed")
                active = source
                for op in ("list_nodes", "export_keyword", "inspect_model", "list_nodes"):
                    unchanged()
                    params = dict(model=str(active))
                    if op == "list_nodes":
                        params.update(offset=0, limit=len(before[0]))
                    reply = await call(
                        session, profile, "run_on_version", version=ALIAS, action=op, parameters=params
                    )
                    proof = verify_job(work, reply, op, active, exe, caps, cfg, config_sha)
                    report["jobs"].append(proof)
                    data = reply["data"]
                    if op == "list_nodes":
                        proof["max_abs_coordinate_delta"] = check_nodes(data, before)
                    else:
                        require(
                            data["counts"] == shape["counts"]
                            and sorted(data["part_ids"]) == shape["part_ids"],
                            "Unexpected model counts or parts",
                        )
                        proof.update(
                            counts=data["counts"],
                            part_ids=sorted(data["part_ids"]),
                            embedded_python=data["python_version"].split()[0],
                        )
                    if op == "export_keyword":
                        (artifact,) = reply["artifacts"]
                        active = regular(work / "jobs" / reply["job_id"] / "model.k")
                        require(
                            Path(artifact["path"]) == active
                            and artifact["kind"] == "keyword"
                            and artifact["validated"] is True
                            and digest(active) == artifact["sha256"]
                            and active.stat().st_size == artifact["size"],
                            "Invalid exported keyword",
                        )
                        after = mesh(active)
                        require(
                            np.array_equal(before[0], after[0]) and np.array_equal(before[2], after[2]),
                            "Shell connectivity, parts or node IDs changed",
                        )
                        report.update(
                            exported_sha256=digest(active), max_export_delta=coordinates(after[1], before[1])
                        )
                require(
                    len({row["job_id"] for row in report["jobs"]}) == 4
                    and len({row["build"] for row in report["jobs"]}) == 1
                    and digest(active) == report["exported_sha256"]
                    and digest(source) == model_sha,
                    "Inconsistent build, input or job identity",
                )
                report["headless_status"] = "verified_flat_shell_roundtrip"
    finally:
        unchanged()
    with (root / "compatibility.json").open("x", encoding="utf8", newline="\n") as f:
        json.dump(report, f, indent=2, allow_nan=False)
        f.write("\n")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--executable", required=True, type=Path)
    parser.add_argument("--model", type=Path, default=PLATE)
    parser.add_argument("--config-source", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--profile", choices=("compact", "full"), default="compact")
    parser.add_argument("--run-native", action="store_true")
    options = parser.parse_args()
    report = asyncio.run(run(**vars(options)))
    print(report["runtime"]["file_version"], report["headless_status"], options.output / "compatibility.json")
