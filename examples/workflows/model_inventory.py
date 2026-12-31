"""Inspect shell/solid and beam endpoint geometry via MCP or trace source Part links."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import math
import os
import re
from collections import Counter
from pathlib import Path
from time import perf_counter

from examples.workflows.engineering_request import call, require
from examples.workflows.include_impact import _local, _sha, _tree, _write
from examples.workflows.installation_audit import checksum, connect_inventory
from ls_prepost_mcp.core.contracts import JobResult, Selector
from ls_prepost_mcp.domain.model import KeywordDeck, lists
from ls_prepost_mcp.domain.model.access import confined, root_guard
from ls_prepost_mcp.domain.model.operations import inspect_loaded_deck
from ls_prepost_mcp.domain.model.schema import block_format
from ls_prepost_mcp.entity_query import BEAM_SCOPE, keyword_part_rows

FAMILIES = {"shell": "*ELEMENT_SHELL", "solid": "*ELEMENT_SOLID"}
LINK_FAMILIES = {**FAMILIES, "beam": "*ELEMENT_BEAM"}
LIMIT = 60


def natural(n):
    return type(n) is int and n >= 0


def snapshot(model):
    _, hashes, edges = _tree(model.parent, model)
    visited = {}

    def visit(path, level, via):
        require(path not in visited and path in hashes, "Expected unique, plain relative INCLUDE files")
        visited[path] = dict(file=path, level=level, via=via, sha256=hashes[path])
        for kind, edge in edges.get(path, ()):
            require(kind == "file" and edge["keyword"] == "*INCLUDE", "Only plain INCLUDE is supported")
            visit(edge["destination"], level + 1, dict(file=path, line=edge["line"]))

    visit(model.name, 0, None)
    require(visited.keys() == hashes.keys(), "Unresolved input files")
    return list(visited.values())


def declarations(info, model, files, *, links_only=False):
    """Refuse partial inventories. Compare resolved Include edges against the preflight, not basename."""
    summary, refs = info["summary"], info["references"]
    paths = {str(model.parent / f["file"]): f["file"] for f in files}
    require(
        summary["main"] == str(model)
        and summary["files"] == len(files)
        and not summary["warnings"]
        and refs["mesh_checked"] is False,
        "Wrong or incomplete keyword summary",
    )
    for key in ("dangling", "duplicates", "unchecked_blocks", "unverified_dangling", "unverified_kinds"):
        require(not refs[key], f"Unresolved keyword inventory: {key}")

    def walk(branch, via=None):
        name = paths[branch["path"]]
        yield name, via
        for child in branch["includes"]:
            require(
                child["keyword"] == "*INCLUDE"
                and child["kind"] == "file"
                and all(child[k] is False for k in ("missing", "ambiguous", "cycle", "repeated")),
                "Unresolved or unsupported INCLUDE",
            )
            yield from walk(child, dict(file=name, line=child["line"]))

    require(
        list(walk(info["include_tree"])) == [(f["file"], f["via"]) for f in files],
        "INCLUDE edges differ from source",
    )
    families = LINK_FAMILIES if links_only else FAMILIES
    elements = info["elements"]
    require(
        elements and set(elements) <= set(families.values()) and all(natural(v) for v in elements.values()),
        "Unsupported element family for this inventory mode",
    )
    require(sum(elements.values()) > 0, "Expected a nonempty mesh")
    keywords = summary["keywords"]
    require(set(elements) == {k for k in keywords if k.startswith("*ELEMENT_")}, "Incomplete element types")
    rows = {}
    for table, key, family in (
        ("parts", "pid", "part"),
        ("materials", "mid", "material"),
        ("sections", "secid", "section"),
        ("sets", "sid", None),
    ):
        records = {}
        for row in info[table]:
            uid = row.get(key)
            require(
                natural(uid)
                and uid > 0
                and "error" not in row
                and row["file"] in paths
                and natural(row["line"])
                and row["line"] > 0,
                f"Incomplete {table} identity",
            )
            index = uid if family else (row["keyword"], uid)
            require(index not in records, f"Duplicate {table} identity")
            records[index] = dict(row, file=paths[row["file"]])
        if family:
            require(len(records) == refs["defined"].get(family, 0), f"Incomplete {table} coverage")
        rows[table] = records
    expected = Counter({k: n for k, n in keywords.items() if k.startswith("*SET_")})
    require(
        Counter(r["keyword"] for r in info["sets"]) == expected, "Unsupported or omitted set declarations"
    )
    for row in rows["parts"].values():
        require(
            all(
                natural(row[k]) and row[k] in rows[t]
                for k, t in (("mid", "materials"), ("secid", "sections"))
            ),
            "Missing Part material or section declaration",
        )
    return rows


def select(parts, filters):
    require(
        set(filters) <= {"pid", "mid", "secid"} and all(natural(i) and i > 0 for i in filters.values()),
        "Use positive user IDs",
    )
    ids = sorted(pid for pid, row in parts.items() if all(row[k] == v for k, v in filters.items()))
    require(0 < len(ids) <= 1000, "Select between 1 and 1000 declared Parts")
    return Selector.model_validate(dict(entity_type="part", predicate=dict(kind="ids", ids=ids)))


def source_links(info, model, files, filters):
    """Cross-check the MCP inventory against the same confined source tree. No native or geometry claim."""
    with confined(root_guard((model.parent,))):
        deck = KeywordDeck.load(model)
        require(
            {f.path: hashlib.sha256(f.original).hexdigest() for f in deck.files.values()}
            == {model.parent / f["file"]: f["sha256"] for f in files},
            "Source snapshot differs from preflight",
        )
        # Both interfaces use the same engine. This binds the response, not an independent native read.
        require(checksum(inspect_loaded_deck(deck)) == checksum(info), "MCP inventory differs from source")
        refs = deck.references(include_mesh=True)
        require(
            not any(v for k, v in refs.summary().items() if k != "defined"),
            "Incomplete or ambiguous mesh references",
        )
        types = {k for k in info["summary"]["keywords"] if k.startswith("*PART")}
        require(types <= {"*PART", "*PART_CONTACT"}, "Unsupported Part declaration")
        parts = keyword_part_rows(deck, info)
        rows = declarations(dict(info, parts=parts), model, files, links_only=True)
        for key, family in (("parts", "part"), ("materials", "material"), ("sections", "section")):
            require(rows[key].keys() == refs.defined[family], f"Missing {key} declarations")
        selected = select(rows["parts"], filters).predicate.ids
        counts, sets = ownership(deck, rows, info["elements"], refs)
        require(not deck.warnings, "Incomplete keyword links")
    entities = []
    for pid in selected:
        part = rows["parts"][pid]
        entities.append(
            dict(
                entity_id=pid,
                entity_type="part",
                material_id=part["mid"],
                section_id=part["secid"],
                part_set_ids=sorted(sets[pid]),
                element_counts=counts[pid],
                source=part["source"],
            )
        )
    return rows, dict(
        all_parts_selected=len(selected) == len(rows["parts"]),
        element_counts={k: sum(counts[i][k] for i in selected) for k in LINK_FAMILIES},
        parts=entities,
        scope="Keyword declarations, explicit Part lists and element ownership only",
        ownership_source="KeywordDeck.get, members and references(include_mesh=True)",
        geometry_verified=False,
        keyword_manager_verified=False,
    )


def ownership(deck, rows, totals, refs):
    """Resolve each EID to one declared PID and each explicit Part set to declared members."""
    parts = rows["parts"]
    counts = {pid: dict.fromkeys(LINK_FAMILIES, 0) for pid in parts}
    sets = {pid: set() for pid in parts}
    for family, keyword in LINK_FAMILIES.items():
        seen = set()
        for block in deck.blocks(keyword):
            for row in deck.layout(block).rows:
                eid, pid = (deck.get(block, key, row=row).value for key in ("eid", "pid"))
                require(
                    natural(eid) and eid > 0 and eid not in seen and natural(pid) and pid in parts,
                    "Invalid element identity or owner",
                )
                section = rows["sections"][parts[pid]["secid"]]["keyword"]
                require(
                    section.removesuffix("_TITLE") == "*SECTION_" + family.upper(),
                    "Element family differs from Part section",
                )
                seen.add(eid)
                counts[pid][family] += 1
        require(
            seen == refs.defined[family] and len(seen) == totals.get(keyword, 0),
            "Incomplete element coverage",
        )
    seen = set()
    for block in deck.blocks("*SET_PART*"):
        require(
            block.name.removesuffix("_TITLE") in {"*SET_PART", "*SET_PART_LIST"},
            "Unsupported Part set representation",
        )
        # The list reader accepts eight fields per card. Reject overflow before it can disappear.
        width = 160 if block_format(block, deck.format) == "long" else 80
        for i in lists.split(block)[2]:
            line = block.lines[i]
            require(
                line.count(",") < 8 if "," in line else not line[width:].strip(),
                "Extra Part set member columns",
            )
        sid = deck.get(block, "sid").value
        members = deck.members(block)
        require(
            sid not in seen
            and members
            and len(set(members)) == len(members)
            and all(natural(i) and i in parts for i in members)
            and len(members) == rows["sets"][block.name, sid]["members"],
            "Incomplete or duplicate Part set membership",
        )
        seen.add(sid)
        for pid in members:
            sets[pid].add(sid)
    require(seen == refs.defined["part_set"], "Incomplete Part set coverage")
    return counts, sets


def reconcile(data, rows, ids, totals):
    """Keep whole-model counts distinct from the selected Parts. Shared nodes cannot be added."""
    entities = data["entities"]
    require(
        data["source_kind"] == "keyword"
        and data["entity_type"] == "part"
        and data["configuration"] == "reference"
        and data["state"] is None
        and data["count"] == len(entities) == len(ids)
        and [r["entity_id"] for r in entities] == list(ids),
        "Unexpected Part selection",
    )
    families = LINK_FAMILIES if "*ELEMENT_BEAM" in totals else FAMILIES
    if "beam" in families:
        require(data.get("beam_scope") == BEAM_SCOPE, "Missing beam endpoint scope")
    counts = Counter()
    for item in entities:
        part = rows["parts"][item["entity_id"]]
        for k, p in (("entity_id", "pid"), ("material_id", "mid"), ("section_id", "secid")):
            require(natural(item[k]) and item[k] == part[p], "Inconsistent Part link")
        n, ec, box = item["node_count"], item["element_counts"], item["bounds"]
        require(
            item["entity_type"] == "part"
            and natural(n)
            and ec.keys() == families.keys()
            and all(natural(v) for v in ec.values()),
            "Invalid Part counts",
        )
        if sum(ec.values()):
            require(
                n > 0
                and box
                and len(box) == 2
                and all(len(v) == 3 for v in box)
                and all(type(x) in (float, int) and math.isfinite(x) for v in box for x in v)
                and all(lo <= hi for lo, hi in zip(*box, strict=True)),
                "Invalid Part bounds",
            )
        else:
            require(n == 0 and box is None, "Empty Part has geometry")
        counts.update(ec)
    whole = len(ids) == len(rows["parts"])
    for family, keyword in families.items():
        total = totals.get(keyword, 0)
        require(
            counts[family] == total if whole else counts[family] <= total, "Part and global counts differ"
        )
    return dict(
        all_parts_selected=whole,
        element_counts=dict(counts),
        parts=entities,
        coordinate_units=data["coordinate_units"],
        **({"beam_scope": BEAM_SCOPE} if "beam" in families else {}),
    )


def receipt(work, result, model, files, selector):
    job = result.job_id
    require(job and re.fullmatch("[a-f0-9]{32}", job), "Invalid query job identity")
    path = work / "jobs" / job / "job.json"
    require(path.resolve(strict=True) == path, "Redirected query receipt")
    record = json.loads(path.read_bytes())
    inputs = [dict(path=str(model.parent / f["file"]), sha256=f["sha256"]) for f in files]
    params = dict(
        path=str(model),
        selector=selector.model_dump(mode="json"),
        source_kind="keyword",
        state=None,
        quantity=None,
        units=None,
        stored_point=None,
    )
    require(
        record["action"] == "query_entities"
        and record["job_id"] == job
        and record["status"] == "succeeded"
        and record["parameters"] == params
        and record["result"] == result.model_dump(mode="json")
        and sorted(record["inputs"], key=lambda v: v["path"]) == sorted(inputs, key=lambda v: v["path"]),
        "Wrong query source, selector or receipt",
    )
    return dict(job_id=job, sha256=_sha(path))


async def measured(session, profile, operation, **params):
    start = perf_counter()
    payload = await call(session, profile, operation, **params)
    elapsed = perf_counter() - start
    size = len(json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode())
    result = JobResult.model_validate(payload)
    require(
        result.operation == operation
        and result.backend == "keyword-engine"
        and result.status == "succeeded"
        and result.data.get("read_only") is True
        and not result.warnings
        and not result.artifacts,
        f"Incomplete {operation}: {result.error}",
    )
    return result, dict(seconds=elapsed, payload_bytes=size)


async def inventory(source, destination, profile="compact", *, links_only=False, **filters):
    require(type(links_only) is bool, "links_only must be boolean")
    start = perf_counter()
    roots = tuple(Path(r) for r in os.getenv("LSPP_ALLOWED_ROOTS", "").split(os.pathsep) if r)
    if roots:
        root_guard(roots)(Path(source))
    model, output = _local(source), _local(destination)
    require(
        profile in ("compact", "full") and model.is_file(), "Expected a local keyword model and MCP profile"
    )
    inputs = snapshot(model)
    output.mkdir(parents=True, exist_ok=False)
    work = output / "work"
    async with connect_inventory(work, profile, output, model) as session:
        info, first = await measured(session, profile, "model_info", model=str(model))
        first["elapsed_since_entry"] = perf_counter() - start
        first["within_60s"] = first["seconds"] <= LIMIT
        linked = None
        if links_only or {"*PART_CONTACT", "*ELEMENT_BEAM"}.intersection(info.data["summary"]["keywords"]):
            first["data_sha256"] = checksum(info.data)
            rows, linked = source_links(info.data, model, inputs, filters)
        else:
            rows = declarations(info.data, model, inputs)
        if links_only:
            selected, query, second = linked, None, None
        else:
            selector = select(rows["parts"], filters)
            result, second = await measured(
                session, profile, "query_entities", path=str(model), selector=selector.model_dump(mode="json")
            )
    require(snapshot(model) == inputs, "Keyword inputs changed")
    if not links_only:
        query = receipt(work, result, model, inputs, selector)
        selected = reconcile(result.data, rows, selector.predicate.ids, info.data["elements"])
        if linked:
            for entity, expected in zip(selected["parts"], linked["parts"], strict=True):
                require(
                    entity["entity_id"] == expected["entity_id"]
                    and all(expected["element_counts"][k] == v for k, v in entity["element_counts"].items()),
                    "Part geometry and source ownership differ",
                )
            selected["source_links"] = linked
    overview = {k: list(v.values()) for k, v in rows.items()}
    overview.update(elements=info.data["elements"], mesh_checked=info.data["references"]["mesh_checked"])
    report = dict(
        profile=profile,
        inputs=inputs,
        model_info=first,
        query_entities=second,
        receipt=query,
        global_inventory=overview,
        filters=filters,
        selection=selected,
        elapsed_seconds=perf_counter() - start,
    )
    _write(output / "inventory.json", report)
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model", required=True, type=Path)
    p.add_argument("--output", required=True, type=Path)
    p.add_argument("--profile", default="compact", choices=["compact", "full"])
    p.add_argument(
        "--links-only",
        action="store_true",
        help="Trace Part, material, section, Part set and element ownership without geometry queries",
    )
    for name in ("pid", "mid", "secid"):
        p.add_argument("--" + name, type=int)
    args = vars(p.parse_args())
    report = asyncio.run(
        inventory(
            args.pop("model"),
            args.pop("output"),
            args.pop("profile"),
            **{k: v for k, v in args.items() if v is not None},
        )
    )
    print(
        json.dumps(
            dict(
                model_info=report["model_info"],
                query_entities=report["query_entities"],
                global_elements=report["global_inventory"]["elements"],
                selected_elements=report["selection"]["element_counts"],
                scope=report["selection"].get(
                    "scope", report["selection"].get("beam_scope", "Shell/solid reference geometry")
                ),
            )
        )
    )
    return 0 if report["model_info"]["within_60s"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
