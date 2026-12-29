"""Save a self-owned node-only deck only when the target's native order matches its definition.

The caller supplies an independent full-registry LIST in the same deck. The
target remains an ADD if supplied as ADD. This path never materializes a LIST.
"""
import argparse
import asyncio
import json
import os
from pathlib import Path

from examples.workflows import include_impact
from examples.workflows.engineering_request import call, connect, require
from examples.workflows.macro_pick import digest
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.domain.model import KeywordDeck, SourceFile, node_sets
from ls_prepost_mcp.domain.model.access import confined, root_guard
from ls_prepost_mcp.native.versions import require_installation
from ls_prepost_mcp.service import Service

BUILD = "ce76fdf75a2f14c0a3e94964809ddd178934d04381f7f31e1e1eb05592bd5414"
OUTPUT = "node-order.json"
PROGRAM = '''import json
import sys
import DataCenter as dc

if sys.version_info[:2] < (3, 10):
    raise ValueError("Unsupported vector ABI")
count = dc.get_data("num_nodes")
if type(count) is not int or count != NODE_COUNT:
    raise ValueError("Unexpected node count")
registry = list(dc.get_data("node_ids"))
if len(registry) != count or len(set(registry)) != count or any(
        type(uid) is not int or not 0 < uid <= 99999999 for uid in registry):
    raise ValueError("Invalid native user ID table")
mapping = []
for rank, uid in enumerate(sorted(registry)):
    internal = dc.get_data("internal_id", type=dc.Type.NODE, id=uid)
    if type(internal) is not int or internal != rank:
        raise ValueError("Native node mapping differs from the sorted complete registry")
    user = dc.get_data("user_id", type=dc.Type.NODE, id=internal)
    if type(user) is not int or user != uid:
        raise ValueError("Native node mapping does not round trip")
    mapping.append([uid, internal, user])
sets = []
for sid in (WITNESS_SID, TARGET_SID):
    slots = list(dc.get_data("ids_inset", type=dc.Type.NODE, id=sid))
    if any(type(slot) is not int for slot in slots):
        raise ValueError("Invalid native set member")
    sets.append([sid, slots])
with open("node-order.json", "w") as stream:
    json.dump(dict(registry=registry, mapping=mapping, sets=sets), stream, allow_nan=False)
'''


class OrderMismatch(ValueError):
    """The target's membership is intact, but its native order differs."""


def definition(model, sid, witness_sid, expected=None):
    require(all(type(v) is int and 0 < v <= 99_999_999 for v in (sid, witness_sid)) and sid != witness_sid,
            "Supply distinct positive target and witness set IDs")
    with confined(root_guard((model.parent,))):
        deck = KeywordDeck(SourceFile.read(model), [], max_files=1, network=False, max_references=0)
        allowed = {"*KEYWORD", "*END", "*NODE", "*SET_NODE_LIST", "*SET_NODE_ADD", "*SET_NODE_LIST_GENERATE"}
        require(not deck.includes and not deck.warnings and all(b.name in allowed for b in deck.iter_blocks())
                and not deck.references(True).dangling(), "Use a single node-only deck with simple node sets")
        index = node_sets.NodeSets(deck)
        nodes = index.ids.tolist()
        require(1 < len(nodes) <= 10_000 and nodes[-1] <= 99_999_999, "Use 2 to 10000 short-format node IDs")
        witness = index.definition(witness_sid)
        control = list(witness.operands)
        require(witness.kind == "list" and sorted(control) == nodes and control != nodes,
                "The witness must be a nonascending explicit LIST covering every node exactly once")
        target = index.definition(sid)
        require(target.kind in ("list", node_sets.ADD), "Only LIST and ADD targets are supported")
        members = index.resolve(sid)
        require(members and len(target.operands) == len(set(target.operands)), "Empty or repeated target entries")
        if expected is not None:
            require(isinstance(expected, list) and all(type(i) is int for i in expected) and expected == members,
                    "Expected user IDs differ from first occurrence in definition order")
        return dict(sid=sid, storage="ADD" if target.kind == node_sets.ADD else "LIST",
                    operands=list(target.operands), members=members, witness_sid=witness_sid, witness=control, nodes=nodes)


def read_order(raw, contract):
    """Require an exact reversible mapping and independently check every slot with the witness LIST."""
    ids = contract["nodes"]
    registry = raw["registry"]
    require(type(registry) is list and all(type(v) is int for v in registry) and sorted(registry) == ids,
            "Native registry differs from the input node IDs")
    mapping = raw["mapping"]
    require(type(mapping) is list and all(type(row) is list and all(type(v) is int for v in row) for row in mapping)
            and mapping == [[uid, rank, uid] for rank, uid in enumerate(ids)], "Invalid native ID round trip")
    inverse = {rank+1: user for _, rank, user in mapping}
    resolved = []
    for wanted, (sid, slots) in zip([contract["witness_sid"], contract["sid"]], raw["sets"], strict=True):
        require(type(sid) is int and sid == wanted and type(slots) is list and len(slots) == len(set(slots))
                and all(type(v) is int and v in inverse for v in slots), "Invalid set ID or member slots")
        resolved.append([inverse[v] for v in slots])
    control, members = resolved
    require(control == contract["witness"], "Native slot mapping failed the independent ordered LIST check")
    require(sorted(members) == sorted(contract["members"]), "Native set membership changed")
    return members


def code(contract):
    return (PROGRAM.replace("NODE_COUNT", str(len(contract["nodes"])))
            .replace("WITNESS_SID", str(contract["witness_sid"])).replace("TARGET_SID", str(contract["sid"])))


def write(path, body):
    with path.open("x", encoding="utf8") as stream:
        json.dump(body, stream, allow_nan=False, indent=2)


async def prepare(session, profile, contract):
    source = code(contract)
    counts = dict(nodes=len(contract["nodes"]), elements=0)
    outputs = [dict(name=OUTPUT, kind="json")]
    job = await call(session, profile, "prepare_native_program", language="python", code=source,
                     outputs=outputs, expected_counts=counts)
    data = job["data"]
    require(job["status"] == "prepared" and data["language"] == "python" and data["rendered_source"] == source
            and data["expected_counts"] == counts and data["outputs"] == outputs and not data["dependencies"],
            "Native verification program differs from the requested reader")
    return dict(job=job["job_id"], sha256=data["sha256"], counts=counts)


async def observe(session, profile, service, model, program, contract):
    token = digest(model)
    job = await call(session, profile, "execute_native_program", prepared_job_id=program["job"],
                     expected_sha256=program["sha256"], model=str(model), file_type="keyword", graphics=False,
                     launch_mode="c")
    require(job["status"] == "succeeded" and job["action"] == "execute_native_program"
            and job["data"]["bundle_sha256"] == program["sha256"] and job["data"]["declared_contract_verified"]
            and all(job["data"]["counts"][k] == n for k, n in program["counts"].items()),
            "Native set reader failed")
    folder = service.jobs.root / job["job_id"]
    artifact, = job["artifacts"]
    output = folder / OUTPUT
    require(digest(folder / "input_data") == digest(model) == token and Path(job["inputs"][0]["path"]) == model
            and job["inputs"][0]["sha256"] == token and artifact["validated"] and artifact["kind"] == "json"
            and Path(artifact["path"]) == output and digest(output) == artifact["sha256"],
            "Native input or artifact identity mismatch")
    raw = json.loads(output.read_bytes())
    members = read_order(raw, contract)
    return dict(job=job["job_id"], input_sha256=token, raw_sha256=artifact["sha256"], members=members,
                registry=raw["registry"], slots=raw["sets"])


async def verify(session, profile, service, source, output, contract, program):
    result = dict(profile=profile, definition=contract, program=program, binary_sha256=BUILD)
    model = source
    token = digest(source)
    for phase in ("before_save", "after_reopen"):
        row = await observe(session, profile, service, model, program, contract)
        require(row["input_sha256"] == token and digest(source) == token, "Input or saved file changed")
        result[phase] = row
        if row["members"] != contract["members"]:
            write(output / "rejected.json", dict(result, phase=phase))
            raise OrderMismatch(f"{contract['storage']} {contract['sid']} native order differs at {phase}. "
                                "See rejected.json. Use an explicit LIST for a fixed sequence.")
        if phase == "before_save":
            tree = service.settings.native_keyword_report(source)
            require(len(tree["files"]) == 1 and not tree["reference_count"], "Expected one local keyword file")
            expected = dict(root=source.name, tree_sha256=tree["tree_sha256"], reference_count=0, file_count=1)
            saved = JobResult.model_validate(await call(session, profile, "save_model", model=str(source),
                                                         expected_counts=program["counts"], expected_part_ids=[]))
            result["save"] = include_impact._verify(service, source, saved, expected)
            model = Path(saved.data["main"])
            require(digest(model) == token and definition(model, contract["sid"], contract["witness_sid"]) == contract,
                    "Definition changed on reopen")
    require(result["before_save"]["slots"] == result["after_reopen"]["slots"]
            and result["before_save"]["registry"] == result["after_reopen"]["registry"],
            "Native set slots or node registry changed on reopen")
    return dict(result, main=model.relative_to(output).as_posix())


async def checked_session(work, profile, executable, service, source, output, contract):
    """Surface a domain rejection directly after clean MCP shutdown."""
    async with connect(work, profile, executable) as session:
        program = await prepare(session, profile, contract)
        try:
            return await verify(session, profile, service, source, output, contract, program)
        except OrderMismatch as error:
            # Let the stdio task groups finish normally. Any independent
            # transport or shutdown failure must still propagate unchanged.
            mismatch = error
    raise mismatch


async def run(*, model, sid, witness_sid, expected, output, executable, profile):
    require(profile in ("full", "compact"), "Use a full or compact MCP profile")
    exe = executable.resolve(strict=True)
    require(digest(exe) == BUILD, "Use the verified LS-PrePost 4.13 build")
    install = require_installation(exe, version="4.13")
    require(install["version_source"] == "file_version_resource" and not install["resource_conflict"],
            "LS-PrePost installation identity mismatch")
    allowed = tuple(Path(p) for p in os.environ.get("LSPP_ALLOWED_ROOTS", "").split(os.pathsep) if p)
    if allowed:
        root_guard(allowed)(model)
    root_guard((output.absolute().parent,))(output.absolute())
    require(0 < model.stat().st_size <= 64 * 1024**2, "Use a local keyword deck up to 64 MiB")
    raw = model.read_bytes()
    output = output.resolve()
    output.mkdir()
    work = output / "work"
    work.mkdir()
    source = work / "source.k"
    with source.open("xb") as stream:
        stream.write(raw)
    contract = definition(source, sid, witness_sid, expected)
    service = Service(Settings(work, exe))
    try:
        result = await checked_session(work, profile, exe, service, source, output, contract)
    finally:
        require(model.read_bytes() == raw == source.read_bytes() and digest(exe) == BUILD,
                "Input or installation changed during verification")
    write(output / "summary.json", result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-native", action="store_true", required=True)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--sid", type=int, required=True)
    parser.add_argument("--witness-sid", type=int, required=True)
    parser.add_argument("--expected", type=int, nargs="+")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--executable", type=Path, required=True)
    parser.add_argument("--profile", choices=("full", "compact"), default="compact")
    args = vars(parser.parse_args())
    args.pop("run_native")
    print(json.dumps(asyncio.run(run(**args)), indent=2))


if __name__ == "__main__":
    main()
