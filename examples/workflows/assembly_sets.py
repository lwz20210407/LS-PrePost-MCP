"""Create non-node sets from a single-family transformed assembly verified by LS-PrePost.

Offsets only propose element, Part and node connectivity. No candidate may be
selected until both native geometry digests agree for the entire assembly.
Only the Set card leaves the geometry-only projection.
"""
import argparse
import asyncio
import json
import re
from hashlib import sha256
from pathlib import Path
from struct import pack

from examples.workflows.assembly_nodes import MODEL, read_nodes, source_files, write
from examples.workflows.engineering_request import call, connect, require
from ls_prepost_mcp.core.contracts import JobResult, Selector
from ls_prepost_mcp.domain.model import KeywordDeck
from ls_prepost_mcp.domain.model.blocks import SourceFile
from ls_prepost_mcp.domain.model.sets import SET_KINDS, set_text
from ls_prepost_mcp.native_transform import GEOMETRY_KEYS, TRANSFORM, _instance

SET_FILE = "assembly-sets.k"
DEFAULT = dict(entity_type="shell", predicate=dict(kind="parts", ids=[301]))
MATERIAL_WARNING = "Material user IDs are unavailable for one or more identified Parts; no numeric fallback was used"


def _numbers(line, count):
    if "," in line:
        fields = line.strip().split(",")
    else:
        fields = [line[n:n+8] for n in range(0, len(line.rstrip()), 8)]
    require(len(fields) >= count and all(re.fullmatch(r"[0-9]+", x.strip()) for x in fields[:count])
            and all(x.strip() in ("", "0") for x in fields[count:]), "Unsupported linear element card")
    return [int(x) for x in fields[:count]]


def candidates(main, original):
    """Build only local hypotheses. Reject mixed families, ambiguous IDs and incomplete corners."""
    elements = {}
    family = None
    source = SourceFile.read(main)
    require(source.original == original[main.name], "Main file changed during projection")
    for instance in source.keyword_blocks():
        require(not instance.name.startswith(("*NODE", "*PART", "*ELEMENT")),
                "Keep the structural model in direct transformed Includes")
        if instance.name != TRANSFORM:
            continue
        _, offsets = _instance(instance)
        dn, de, dp = offsets[:3]
        name = instance.data()[0][1].strip()
        require(name in original and name != main.name, "Only staged sibling templates are supported")
        source = SourceFile.read(main.with_name(name))
        require(source.original == original[name], "Template changed during projection")
        for block in source.keyword_blocks():
            if not block.name.startswith("*ELEMENT"):
                continue
            label = {"*ELEMENT_SHELL": "shell", "*ELEMENT_SOLID": "solid"}.get(block.name)
            require(label and family in (None, label), "Use one family of Quad4 shells or Hex8 solids")
            family = label
            corners = 4 if family == "shell" else 8
            for _, line in block.data():
                eid, pid, *conn = _numbers(line, corners + 2)
                require(min(eid, pid, *conn) > 0 and len(set(conn)) == corners, "Invalid element IDs or corners")
                uid, part, nodes = eid + de, pid + dp, [n + dn for n in conn]
                require(uid not in elements and all(0 < n <= 99_999_999 for n in [uid, part, *nodes]),
                        "Duplicate or out-of-range instance IDs")
                elements[uid] = (part, nodes)
    require(elements, "Missing element candidates")
    return family, elements


def _ids(*values):
    return pack("!" + "q" * len(values), *values)


def verified_projection(family, elements, nodes, inventory, identity):
    """Match the complete native connectivity and Part registries before creating a Selector target."""
    groups = {}
    registry = sha256()
    for kind in ("shell", "solid", "beam"):
        eids = sorted(elements) if kind == family else []
        registry.update(kind.encode("ascii") + _ids(len(eids)))
        for eid in eids:
            pid, conn = elements[eid]
            require(set(conn) <= nodes.keys(), "Connectivity references a node absent from the assembly")
            groups.setdefault(pid, []).append(eid)
            registry.update(_ids(eid, len(conn), *conn))
    parts = inventory["part_ids"]
    require(len(parts) == len(groups) and set(parts) == groups.keys()
            and inventory["counts"]["elements"] == len(elements), "Incomplete native structural inventory")
    membership = sha256(b"".join(_ids(pid, len(groups[pid]), *groups[pid]) for pid in parts))
    require(registry.hexdigest() == identity["connectivity"] and membership.hexdigest() == identity["part_membership"],
            "Native connectivity or Part ownership does not match the assembly candidates")
    lines = ["*KEYWORD", "$ Geometry only. Material and section IDs intentionally unavailable.", "*NODE"]
    lines.extend(",".join(map(str, (uid, *xyz))) for uid, xyz in nodes.items())
    lines.append("*ELEMENT_" + family.upper())
    for uid, (pid, conn) in sorted(elements.items()):
        lines.append(",".join(map(str, (uid, pid, *conn))))
    for pid in parts:
        lines.extend(["*PART", "Projected Part " + str(pid), f"{pid},0,0"])
    return ("\n".join([*lines, "*END"]) + "\n").encode("ascii")


def selected_ids(chosen, family, elements, nodes):
    requested = chosen.predicate
    require(chosen.entity_type in (family, "part"), "The selector must target the assembly element family or Parts")
    parts = {pid for pid, _ in elements.values()}
    if requested.kind == "box":
        require(chosen.entity_type == family, "A box selects element centroids")
        result = []
        for uid, (_, conn) in elements.items():
            center = [sum(nodes[k][i] for k in conn) / len(conn) for i in range(3)]
            if all(a <= x <= b for a, x, b in zip(requested.minimum, center, requested.maximum, strict=True)):
                result.append(uid)
    elif requested.kind == "parts" or chosen.entity_type == "part":
        wanted = set(requested.ids)
        require(wanted <= parts, "Expected assembled Part IDs")
        result = wanted if chosen.entity_type == "part" else [uid for uid, (pid, _) in elements.items() if pid in wanted]
    else:
        result = requested.ids
        require(set(result) <= elements.keys(), "Expected assembled element IDs")
    require(0 < len(result) <= 1000, "Select 1 to 1000 assembly entities per request")
    return sorted(result)


def check_selection(data, entity, ids, family, elements, nodes):
    rows = data["entities"]
    require(data["entity_type"] == entity and data["configuration"] == "reference" and len(rows) == data["count"]
            and [row["entity_id"] for row in rows] == ids, "Unexpected assembly selection or set membership")
    for row in rows:
        uid = row["entity_id"]
        require(row["entity_type"] == entity and row.get("material_id") is None and row.get("section_id") is None
                and row.get("material_ids") is None, "Unexpected entity family or projected metadata")
        if entity == "node":
            owners = sorted({pid for pid, conn in elements.values() if uid in conn})
            require(row["coordinates"] == nodes[uid] and row["part_ids"] == owners, "Wrong assembled node or owners")
        elif entity == "part":
            uses = [conn for pid, conn in elements.values() if uid == pid]
            points = [nodes[k] for conn in uses for k in conn]
            bounds = [[aggregate(axis) for axis in zip(*points, strict=True)] for aggregate in (min, max)]
            require(row["element_counts"][family] == len(uses) == sum(row["element_counts"].values())
                    and row["node_count"] == len({k for conn in uses for k in conn})
                    and row["bounds"] == bounds, "Unexpected Part geometry")
        else:
            owner, conn = elements[uid]
            require(row["part_id"] == owner and row["node_ids"] == conn
                    and row["node_coordinates"] == [nodes[k] for k in conn], "Unexpected element geometry")


def check_files(root, expected):
    require({p.name: p.read_bytes() for p in root.iterdir()} == expected, "Assembly files changed")


async def select(session, profile, work, model, selector, sid, kind):
    chosen = Selector.model_validate(selector)
    entity = "shell" if kind == "segment" else kind
    require(kind in ("shell", "solid", "part", "segment") and chosen.entity_type == entity
            and chosen.configuration == "reference" and chosen.validity == "all"
            and chosen.predicate.kind in ("ids", "parts", "box")
            and not (entity == "part" and chosen.predicate.kind == "box"), "Use reference IDs, Parts or a centroid box")
    require(type(sid) is int and 0 < sid <= 99_999_999, "Expected a positive short-format set ID")
    before = source_files(model, work)
    require(SET_FILE not in (n.lower() for n in before), "Reserved assembly set file already in use")
    family, elements = candidates(model, before)
    require(entity in ("part", family), "The selector must target the assembly element family or Parts")
    calls = []

    async def request(operation, **args):
        reply = await call(session, profile, operation, **args)
        record = dict(operation=operation, job_id=reply["job_id"], status=reply["status"],
                      warnings=reply.get("warnings", []))
        require(not reply.get("error"), f"{operation} failed")
        if operation == "query_entities":
            # Structural projections intentionally have no material or section assignments.
            require(record["status"] == "partial" and record["warnings"] == [MATERIAL_WARNING],
                    "Only omitted material metadata is permitted for the structural projection")
        else:
            require(record["status"] == "succeeded", f"{operation} did not complete")
        calls.append(record)
        return reply

    async def reopen(name, files, expected=None):
        directory = work / name
        directory.mkdir()
        for filename, content in files.items():
            write(directory / filename, content)
        args = {} if expected is None else dict(expected_counts=expected["counts"], expected_part_ids=expected["part_ids"])
        reply = await request("save_model", model=str(directory / model.name), **args)
        result = JobResult.model_validate(reply)
        require(result.check_status == "passed" and any(c.name == "native_transform_geometry" and c.status == "passed"
                for c in result.checks), "Missing native transform check")
        data = reply["data"]
        saved = Path(data["main"]).resolve(strict=True)
        require(not data["differences"] and not data["external_unchanged"] and saved.name == model.name
                and saved.is_relative_to(work / "jobs" / reply["job_id"]), "Unexpected assembly output")
        check_files(saved.parent, files)
        check_files(directory, files)
        pair = [data["observations"][k] for k in ("before_save", "after_reopen")]
        opened = pair[1].get("input_open") or {}
        identity = pair[0]["mesh_digest"]
        require(opened.get("normalized") is False and Path(opened["resolved_main"]).resolve() == saved
                and all(v["status"] == "succeeded" for v in pair)
                and all(re.fullmatch("[0-9a-f]{64}", identity[k]) for k in GEOMETRY_KEYS)
                and pair[1]["mesh_digest"] == identity, "Native save/reopen identity differs")
        calls[-1]["native"] = [v["job_id"] for v in pair]
        return saved, data["expected"], identity

    saved, inventory, identity = await reopen("original", before)
    count = inventory["counts"]["nodes"]
    require(0 < count <= 10_000, "A complete native reference node page is required")
    listing = await request("list_nodes", model=str(saved), limit=count)
    nodes = read_nodes(listing["data"], identity, count)
    check_files(saved.parent, before)
    projection = verified_projection(family, elements, nodes, inventory, identity)
    ids = selected_ids(chosen, family, elements, nodes)
    temporary = work / "projection"
    temporary.mkdir()
    path = temporary / "reference.k"
    write(path, projection)
    query = await request("query_entities", path=str(path), selector=selector)
    check_selection(query["data"], entity, ids, family, elements, nodes)
    edit = dict(op="create_set", kind=kind, sid=sid, selector=selector)
    created = await request("create_entities", model=str(path), entities=[edit])
    result = Path(created["data"]["main"]).resolve(strict=True)
    require(result.is_relative_to(work / "jobs" / created["job_id"]), "Unexpected projected set output")
    members = [elements[uid][1] for uid in ids] if kind == "segment" else ids
    block, = KeywordDeck.load(result).blocks(SET_KINDS[kind][0])
    card = block.text().encode("ascii")
    require(card.replace(b"\r\n", b"\n") == set_text(kind, sid, members).encode("ascii"),
            "Projected card does not match ordered IDs or shell winding")
    files = dict(before)
    prefix, tail = before[model.name].rsplit(b"*END", 1)
    files[model.name] = prefix + b"*INCLUDE\n" + SET_FILE.encode("ascii") + b"\n*END" + tail
    files[SET_FILE] = card
    output, expected, confirmed = await reopen("augmented", files, inventory)
    require(expected == inventory and confirmed == identity, "Adding the set changed assembly identity")
    include = output.with_name(SET_FILE)
    write(temporary / SET_FILE, include.read_bytes())
    combined = projection.removesuffix(b"*END\n") + b"*INCLUDE\n" + SET_FILE.encode("ascii") + b"\n*END\n"
    readback = temporary / "readback.k"
    write(readback, combined)
    target = "node" if kind == "segment" else kind
    by_set = dict(entity_type=target, predicate=dict(kind="sets", set_type=kind, ids=[sid]))
    query = await request("query_entities", path=str(readback), selector=by_set)
    expected_ids = sorted({n for row in members for n in row}) if kind == "segment" else ids
    check_selection(query["data"], target, expected_ids, family, elements, nodes)
    check_files(temporary, {SET_FILE: card, path.name: projection, readback.name: combined})
    check_files(saved.parent, before)
    check_files(output.parent, files)
    check_files(work / "original", before)
    check_files(work / "augmented", files)
    require(source_files(model, work) == before, "Source assembly changed during verification")
    return dict(main=str(output), include=str(include), selector=selector, sid=sid, kind=kind, selected=ids,
                members=members, inventory=inventory, identity=identity, set_sha256=sha256(card).hexdigest(),
                inputs={n: sha256(b).hexdigest() for n, b in before.items()}, geometry_only=True, calls=calls)


async def run(work, profile, executable, model, selector, sid, kind):
    require(work.is_absolute() and model.is_absolute(), "Use absolute input and output paths")
    work.mkdir()
    async with connect(work, profile, executable) as session:
        result = await select(session, profile, work, model, selector, sid, kind)
    write(work / "selection.json", (json.dumps(result, indent=2) + "\n").encode())
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--executable", type=Path, required=True)
    parser.add_argument("--run-native", action="store_true", required=True)
    parser.add_argument("--profile", choices=("full", "compact"), default="full")
    parser.add_argument("--model", type=Path, default=MODEL)
    parser.add_argument("--selector", type=json.loads, default=DEFAULT)
    parser.add_argument("--sid", type=int, default=902)
    parser.add_argument("--kind", choices=("shell", "part", "segment", "solid"), default="shell")
    args = parser.parse_args()
    result = asyncio.run(run(args.work.resolve(), args.profile, args.executable, args.model.resolve(strict=True),
                             args.selector, args.sid, args.kind))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
