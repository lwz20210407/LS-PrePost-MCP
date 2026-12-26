"""Replay just the repository's archived bundle scale JSON through full and compact stdio MCP."""

import argparse
import asyncio
import hashlib
import json
import os
import re
from pathlib import Path

from examples.workflows.engineering_request import call, connect, require
from examples.workflows.include_impact import _local, _write
from examples.workflows.legacy_recipe_check import unique
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.jobs import fingerprint
from ls_prepost_mcp.native.versions import require_capability
from ls_prepost_mcp.program_bundle import checked_dependencies, identity, python_wrapper

# 699453fae22e7e731af8271c9cc06b83e1bdd216, tools/run_program_bundle_acceptance.py.
# Reconstruct only its reviewed JSON generator. No GUI session, user program, external model or extra import.
PROGRAM = (
    'from pkg.helper import calculate\nimport json\njson.dump(calculate({{factor}}),open("value.json","w"))'
)
HELPER = (
    'import json\ndef calculate(factor):\n    return json.load(open("data/config.json"))["base"]*factor\n'
)
ASSETS = {
    "pkg/helper.py": HELPER.replace("\n", os.linesep).encode("ascii"),
    "pkg/__init__.py": b"",
    "data/config.json": b'{"base":5}',
}
CHANGED = {**ASSETS, "data/config.json": b'{"base":99}'}
DEF = dict(
    name="bundle scale",
    language="python",
    code=PROGRAM,
    defaults=dict(factor=2),
    outputs=[dict(name="value.json", kind="json")],
    expected_counts=dict(nodes=8),
)
# Actual executable digests in docs/decisions/evidence/p11-shared-include/native.json.
BUILDS = {
    "4.10.11": "063e9ea35ae44b04ff08a03f5935fd84e9a18e030fb1145909df9a0c42891c24",
    "4.11.3": "5d9876e5cfe48d3f8e4748e5434a9ffdcd40a400e989811f84fb109aeffc97a8",
    "4.12.0": "9d10565d879502d312b98ab866001151ca2e918ce8d07a79cc9d3ea334fc19f6",
    "4.13.4": "ce76fdf75a2f14c0a3e94964809ddd178934d04381f7f31e1e1eb05592bd5414",
}
TOKENS = {
    2: "20b2b662aaf4a6004cce3ae6840f8086113a0f361d91a2fc7dc66f0d0af798f9",
    4: "0e6c33f6c1b11249edbc718c29366070a55107f76cb917fdd9241f16028ce9f1",
}
ROUTES = {"run_native_macro": "path", "run_recipe": "recipe"}
# Replace the historical in-session mesher side effect with a fixed independent keyword input.
MODEL = b"""*KEYWORD
*TITLE
Eight nodes, one 2 x 3 x 4 solid
*NODE
1,0,0,0
2,2,0,0
3,2,3,0
4,0,3,0
5,0,0,4
6,2,0,4
7,2,3,4
8,0,3,4
*ELEMENT_SOLID
1,1,1,2,3,4,5,6,7,8
*PART
Block
1,1,1
*SECTION_SOLID
1,1
*MAT_ELASTIC
1,1,100,0.3
*END
"""
COMMANDS = [
    "new",
    'open keyword "input_data"',
    'runpython "bootstrap.py"',
    'runscript "complete.scl"',
    "exit",
]


def sha(data):
    return hashlib.sha256(data).hexdigest()


def file_bytes(path):
    require(
        path.resolve(strict=True) == path
        and path.is_file()
        and path.stat().st_nlink == 1
        and path.stat().st_size < 1_000_000,
        "Expected a small unlinked local file",
    )
    return path.read_bytes()


def read(path):
    return json.loads(file_bytes(path), object_pairs_hook=unique)


def folder(work, uid):
    require(isinstance(uid, str) and re.fullmatch("[a-f0-9]{32}", uid), "Invalid job ID")
    directory = work / "jobs" / uid
    require(directory.resolve(strict=True) == directory and directory.is_dir(), "Invalid job path")
    return directory


def check_build(path):
    require(os.name == "nt", "This historical replay is limited to four measured Windows installations")
    path = _local(path)
    require(path.is_file() and path.stat().st_size < 512 * 1024**2, "Unknown native installation")
    with path.open("rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    version = next((v for v, h in BUILDS.items() if h == digest), None)
    require(version, "This binary was not reviewed for the batch harness")
    caps = require_capability(path, "batch")
    require(
        caps["version_source"] == "file_version_resource" and caps["version"] == version.rsplit(".", 1)[0],
        "Installation mismatch",
    )
    return path, version


def assets(root, expected):
    require(root.resolve(strict=True) == root and root.is_dir(), "Missing or redirected bundle")
    children = {path.relative_to(root).as_posix() for path in root.rglob("*")}
    require(
        children == set(expected) | {"pkg", "data"}
        and {n: file_bytes(root / n) for n in expected} == expected,
        "Unexpected dependency or changed asset",
    )


def descriptors(root):
    return [dict(name=k, source=str(root / k), size=len(b), sha256=sha(b)) for k, b in ASSETS.items()]


def dependencies(root):
    return [dict(name=k, path=str(root / k)) for k in ASSETS]


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def frozen(work, legacy):
    spec = dict(schema_version=1, kind="native_macro", **DEF, dependencies=descriptors(work / "sources"))
    require(canonical(read(legacy)) == canonical(spec), "The frozen JSON differs from the reviewed generator")
    assets(work / "sources", CHANGED)
    assets(legacy.parent / "assets", ASSETS)
    require(file_bytes(work / "box.k") == MODEL, "The eight-node input changed")
    return fingerprint(legacy)


def expected_contract(root, factor):
    require(type(factor) is int and factor in TOKENS, "Only the two archived factors are supported")
    program = PROGRAM.replace("{{factor}}", str(factor)).replace("\n", os.linesep).encode("ascii")
    contract = dict(
        language="python",
        program="program.py",
        source_sha256=sha(program),
        dependencies=descriptors(root),
        script_references={k: [] for k in ("program.py", *ASSETS)},
        outputs=DEF["outputs"],
        expected_counts=DEF["expected_counts"],
    )
    contract["sha256"] = identity(program, contract)
    if os.name == "nt":
        require(contract["sha256"] == TOKENS[factor], "The archived Windows execution token changed")
    return contract, program


def verify_program(directory, root, factor):
    contract, program = expected_contract(root, factor)
    require(
        canonical(read(directory / "contract.json")) == canonical(contract)
        and file_bytes(directory / "program.py") == program,
        "Unreviewed program or contract",
    )
    require(
        {entry["name"]: data for entry, data in checked_dependencies(directory, contract)} == ASSETS
        and all(file_bytes(directory / name) == data for name, data in ASSETS.items()),
        "Staging changed the bundle",
    )
    return contract["sha256"]


def verify_prepared(work, uid, root, factor):
    directory = folder(work, uid)
    manifest = read(directory / "job.json")
    token = verify_program(directory, root, factor)
    require(
        manifest["job_id"] == uid
        and manifest["status"] == "prepared"
        and manifest["action"] == "prepare_native_program"
        and manifest["data"]["sha256"] == token
        and manifest["data"]["rendered_source"] == PROGRAM.replace("{{factor}}", str(factor)),
        "The prepared job differs from the reviewed source",
    )
    return token


def result_value(directory, factor):
    raw = file_bytes(directory / "value.json")
    require(
        type(factor) is int and factor in TOKENS and raw == str(5 * factor).encode("ascii"),
        "Expected the frozen base 5 times the selected factor",
    )
    return int(raw)


def verify_process(directory, manifest, exe, version):
    result = JobResult.model_validate(read(directory / "engine-result.json"))
    proc = result.data
    require(
        read(directory / "engine-result.json") == manifest["engine_result"]
        and result.job_id == directory.name
        and result.operation == "execute_native_program"
        and result.status == "unverified"
        and not result.error
        and not proc["diagnostics"]
        and proc["returncode"] == 0
        and proc["graphics"] is proc["timed_out"] is False
        and proc["process_isolation"] == "windows_job"
        and proc["launch_mode"] == "c"
        and proc["argv"] == [str(exe), "c=" + str(directory / "commands.cfile"), "-nographics"]
        and proc["configuration"]["source_modified"] is False
        and proc["capabilities"]["version"] == version.rsplit(".", 1)[0]
        and manifest["executable"] == fingerprint(exe),
        "Unexpected process, version or native error",
    )
    executed = file_bytes(directory / "lspost.cfile").decode("latin1").splitlines()
    require(
        file_bytes(directory / "commands.cfile").decode("ascii").splitlines() == COMMANDS
        and version in executed[0]
        and executed[2:] == COMMANDS,
        "Expected the isolated keyword, Python and count commands only",
    )
    require(
        file_bytes(directory / "bootstrap.py").decode("utf8").replace("\r\n", "\n")
        == python_wrapper(directory, list(ASSETS))
        and read(directory / "python-result.json") == {"ok": True}
        and file_bytes(directory / "complete.txt").split() == [b"8", b"1", b"1"],
        "Missing Python or SCL completion",
    )


def verify_run(work, legacy, source, exe, version, factor, operation, reply):
    require(
        reply["status"] == "succeeded" and not reply.get("error"),
        f"{operation} failed at {reply.get('job_id')}",
    )
    directory = folder(work, reply["job_id"])
    raw = read(directory / "job.json")
    require(
        raw["status"] == "succeeded"
        and raw["action"] == "execute_native_program"
        and raw["native_channel"] == "python"
        and raw["job_id"] == directory.name
        and raw["macro_source"] == source == frozen(work, legacy)
        and raw["recipe_parameters"] == {"factor": factor},
        "Unexpected recipe or parameter source",
    )
    root = legacy.parent / "assets"
    prepared = raw["parameters"]["prepared_job_id"]
    token = verify_prepared(work, prepared, root, factor)
    require(
        token
        == verify_program(directory, root, factor)
        == raw["parameters"]["sha256"]
        == raw["data"]["bundle_sha256"]
        and raw["inputs"] == [fingerprint(work / "box.k")]
        and file_bytes(directory / "input_data") == MODEL,
        "Input staging or program identity mismatch",
    )
    verify_process(directory, raw, exe, version)
    data = reply["data"]
    if operation == "run_recipe":
        require(
            reply["operation"] == "run_recipe"
            and data["recipe"]
            == dict(origin="legacy_json", tier="candidate", source=source, parameters={"factor": factor}),
            "Missing candidate provenance",
        )
    else:
        require(
            operation == "run_native_macro" and reply["macro_source"] == source, "Missing legacy provenance"
        )
    require(
        raw["data"]["counts"] == data["counts"] == dict(nodes=8, elements=1, states=1)
        and data["dependency_count"] == 3
        and data["bundle_sha256"] == token
        and data["declared_contract_verified"] is True,
        "Model counts or artifact contract failed",
    )
    value = result_value(directory, factor)
    for payload in (reply, raw):
        (artifact,) = payload["artifacts"]
        require(
            Path(artifact["path"]) == directory / "value.json"
            and artifact["kind"] == "json"
            and artifact["sha256"] == sha(str(value).encode("ascii")),
            "Artifact mismatch",
        )
    return dict(
        operation=operation,
        factor=factor,
        value=value,
        prepared=prepared,
        job=directory.name,
        token=token,
        counts=data["counts"],
        output_sha256=artifact["sha256"],
    )


async def exercise(output, profile, exe=None, version=None):
    work = output / profile
    for name, data in ASSETS.items():
        target = work / "sources" / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    model = work / "box.k"
    model.write_bytes(MODEL)
    async with connect(work, profile, exe) as session:
        created = await call(
            session, profile, "create_native_macro", **DEF, dependencies=dependencies(work / "sources")
        )
        legacy = folder(work, created["job_id"]) / "macro.json"
        require(
            created["status"] == "succeeded"
            and len(created["artifacts"]) == 1
            and Path(created["artifacts"][0]["path"]) == legacy
            and created["artifacts"][0]["sha256"] == sha(file_bytes(legacy)),
            "Recipe creation failed",
        )
        assets(work / "sources", ASSETS)
        (work / "sources/data/config.json").write_bytes(CHANGED["data/config.json"])
        source = frozen(work, legacy)
        rows = await call(
            session,
            profile,
            "find_recipe",
            channel="python",
            task_id="A08",
            limit=50,
            include_candidates=True,
        )
        (match,) = [row for row in rows if row["reference"] == str(legacy)]
        require(
            match["tier"] == "candidate"
            and match["versions_verified"] == []
            and match["l2_case"] is None
            and match["outputs"] == DEF["outputs"]
            and match["parameters"] == DEF["defaults"],
            "Unexpected discovery",
        )
        results = dict(
            profile=profile, created=created["job_id"], definition_sha256=source["sha256"], review=[], runs=[]
        )
        root = legacy.parent / "assets"
        for factor in TOKENS:
            params = {"factor": factor}
            preview = await call(
                session,
                profile,
                "prepare_native_program",
                language="python",
                code=PROGRAM,
                dependencies=dependencies(root),
                parameters=params,
                outputs=DEF["outputs"],
                expected_counts=DEF["expected_counts"],
            )
            token = verify_prepared(work, preview["job_id"], root, factor)
            require(preview["status"] == "prepared" and preview["data"]["sha256"] == token, "Unbound preview")
            results["review"].append(dict(factor=factor, job=preview["job_id"], token=token))
            if exe is None:
                continue
            for operation, field in ROUTES.items():
                require(
                    frozen(work, legacy) == source
                    and verify_prepared(work, preview["job_id"], root, factor) == token,
                    "Inputs changed after review",
                )
                args = {
                    field: str(legacy),
                    "model": str(model),
                    "file_type": "keyword",
                    "parameters": {} if factor == 2 else params,
                }
                reply = await call(session, profile, operation, **args)
                _write(work / f"{operation}-{factor}.json", reply)
                verified = verify_run(work, legacy, source, exe, version, factor, operation, reply)
                results["runs"].append(verified)
                print(profile, operation, factor, verified["value"], verified["job"], flush=True)
        require(frozen(work, legacy) == source, "Legacy package changed")
        return results


async def run(output, executable=None):
    exe, version = check_build(executable) if executable else (None, None)
    output = _local(output)
    output.mkdir(parents=True)
    report = dict(
        mode="batch" if exe else "prepared",
        version=version,
        model_sha256=sha(MODEL),
        assets={k: sha(v) for k, v in ASSETS.items()},
        profiles=[await exercise(output, p, exe, version) for p in ("full", "compact")],
    )
    if exe:
        require(check_build(exe) == (exe, version), "Executable changed")
        ids = [r[k] for row in report["profiles"] for r in row["runs"] for k in ("job", "prepared")]
        require(len(set(ids)) == len(ids) == 16, "Incomplete or repeated execution")
    _write(output / ("verified.json" if exe else "prepared.json"), report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--native-executable", type=Path, help="Opt into eight serial, headless jobs")
    args = parser.parse_args()
    print(asyncio.run(run(args.output, args.native_executable))["mode"])


if __name__ == "__main__":
    main()
