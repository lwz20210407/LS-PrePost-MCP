"""Reconcile installed keyword recipes over stdio MCP and rank filters against a local keyword model."""

import argparse
import asyncio
import hashlib
import json
import os
import sys
from contextlib import asynccontextmanager
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from examples.workflows.engineering_request import ROOT, call, require
from ls_prepost_mcp.domain.model.access import root_guard
from ls_prepost_mcp.jobs import fingerprint


@asynccontextmanager
async def connect_inventory(work, profile, template_root, model):
    # Explicit roots keep the model in place. Do not pass a native executable.
    env = dict(
        os.environ,
        LSPP_WORKSPACE=str(work),
        LSPP_TEMPLATE_ROOT=str(template_root),
        LSPP_ALLOWED_ROOTS=str(model.parent) if model else "",
        LSPP_TOOL_PROFILE=profile,
        PYTHONPATH=os.pathsep.join((str(ROOT / "src"), str(ROOT))),
    )
    for key in ("LSPP_EXECUTABLE", "LSPP_EXECUTABLES"):
        env.pop(key, None)
    host = StdioServerParameters(
        command=sys.executable, args=["-B", "-m", "ls_prepost_mcp.server"], cwd=str(work.parent), env=env
    )
    async with stdio_client(host) as (reader, writer), ClientSession(reader, writer) as session:
        await session.initialize()
        yield session


def checksum(data):
    raw = json.dumps(data, sort_keys=True, allow_nan=False, separators=(",", ":")).encode()
    return hashlib.sha256(raw).hexdigest()


def inventory(catalog, root):
    """Bind path-derived IDs and all discovery dependencies without copying vendor contents."""
    files = {}
    for kind in ("template", "filter"):
        for resource in catalog[kind + "s"]:
            ident = resource["id"]
            rel = resource["relative_path"]
            expected = kind + "-" + hashlib.sha256(rel.encode()).hexdigest()[:16]
            require(
                resource["kind"] == kind and ident == expected and ident not in files,
                "Invalid or duplicate catalog identity",
            )
            path = root / rel
            root_guard((root,))(path)
            require(
                path.resolve(strict=True) == Path(resource["path"]) and path.resolve() == path,
                "Catalog path must be a local resource inside the installation root",
            )
            sources = [fingerprint(path)]
            require(
                sources[0]["size"] == resource["bytes"] and sources[0]["sha256"], "Asset too large or changed"
            )
            if kind == "template":
                info = path.parent / "info.txt"
                root_guard((path.parent,))(info)
                if info.exists():
                    require(info == info.resolve(), "Usage file cannot be a link")
                    sources.append(fingerprint(info))
                    require(sources[-1]["sha256"], "Usage file too large")
            files[ident] = sources
    return files


async def discover(session, profile, ids):
    """The public search limit is 50. Split by kind if needed and fail on any missing row."""
    found = {}
    for query in ("installed", "filter", "template"):
        rows = await call(
            session, profile, "find_recipe", query=query, task_id="A08", include_candidates=True, limit=50
        )
        local = []
        for row in rows:
            if row.get("origin") != "installation":
                continue
            ident = row["resource"]["id"]
            require(
                ident in ids and ident not in local and found.setdefault(ident, row) == row,
                "Unexpected, duplicate or inconsistent installation candidate",
            )
            local.append(ident)
        if set(found) == ids:
            return found
    raise ValueError(f"Discovery incomplete ({len(found)}/{len(ids)}). Review the search limit and catalog")


def candidate(resource, sources, row):
    kind, ident = resource["kind"], resource["id"]
    require(
        row["resource"] == resource
        and row["id"] == "installed:" + ident
        and row["adapter_kind"] == "installed_" + kind
        and row["task_id"] == "A08"
        and row["tier"] == "candidate"
        and row["channel"] is None
        and row["versions_verified"] == []
        and row["l2_case"] is None,
        "Installation discovery changed identity or claimed native support",
    )
    state = row["support"]
    item = dict(asset_id=ident, kind=kind, sha256=sources[0]["sha256"], support=state)
    if len(sources) > 1:
        item["usage_sha256"] = sources[1]["sha256"]
    if state == "unsupported":
        require(
            row["reason"] and row["reference"] == "installed:" + ident, "Expected explicit unsupported reason"
        )
        return item
    pinned = "installed:" + ident + "@" + sources[0]["sha256"]
    require(
        state == "offline_adapter" and row["sources"] == sources and row["reference"] == pinned,
        "Candidate is not bound to the current installation resource",
    )
    item["reference"] = pinned
    return item


def compare_template(row, legacy):
    require(
        legacy == row["template_contract"] and legacy["source"] == row["sources"][0],
        "Legacy description and recipe disagree",
    )
    schema = row["parameters"]
    require(
        schema["required"] == ["units"] and schema["properties"]["native_check"]["default"] is False,
        "Installed template must declare units and default to offline generation",
    )
    props = schema["properties"]["values"]["properties"]
    require(
        set(props) == set(legacy["defaults"]) == {p["name"] for p in legacy["parameters"]},
        "Parameter names do not match",
    )
    for spec in legacy["parameters"]:
        prop = props[spec["name"]]
        require(
            prop["default"] == legacy["defaults"][spec["name"]]
            and prop["type"] == ("string" if spec["type"] == "S" else "number")
            and (spec["type"] != "I" or prop.get("multipleOf") == 1)
            and prop["description"] == spec["label"]
            and prop["expression"] == spec["expression"],
            "Legacy parameter metadata and candidate schema disagree",
        )
    return len(props)


async def audit(session, profile, root, model=None):
    source = fingerprint(model) if model else None
    require(not source or source["sha256"], "Use a keyword file of at most 64 MiB")
    catalog = await call(session, profile, "list_installation_assets")
    before = inventory(catalog, root)
    rows = await discover(session, profile, set(before))
    result = []
    for resource in catalog["templates"] + catalog["filters"]:
        ident = resource["id"]
        row = rows[ident]
        item = candidate(resource, before[ident], row)
        result.append(item)
        if item["support"] != "offline_adapter":
            continue
        if item["kind"] == "template":
            legacy = await call(session, profile, "describe_installed_template", template_id=ident)
            item["parameters"] = compare_template(row, legacy)
        elif model:
            legacy = await call(session, profile, "apply_keyword_filter", model=str(model), filter_id=ident)
            require(
                legacy["source"] == source
                and legacy["resource"] == resource
                and legacy["model_modified"] is False,
                "Filter source changed",
            )
            matches = legacy["matches"]
            indexes = [x["block_index"] for x in matches]
            require(
                indexes == sorted(set(indexes)) and all(type(i) is int and i >= 0 for i in indexes),
                "Invalid block indices",
            )
            item.update(match_count=len(matches), matches_sha256=checksum(matches))
    after = await call(session, profile, "list_installation_assets")
    require(after == catalog and inventory(after, root) == before, "Installation catalog or contents changed")
    require(not model or fingerprint(model) == source, "Model changed during filter lookup")
    result.sort(key=lambda r: (-r.get("match_count", 0), r["asset_id"]))
    return dict(
        profile=profile,
        scope="Discovery and legacy keyword-category matches only",
        status="empty" if not result else "reconciled",
        model_sha256=source["sha256"] if source else None,
        filters=len(catalog["filters"]),
        templates=len(catalog["templates"]),
        unsupported=sum(r["support"] == "unsupported" for r in result),
        matched_filters=sum(r.get("match_count", 0) > 0 for r in result) if model else None,
        records_sha256=checksum(result),
        records=result,
    )


async def run(template_root, output, model=None, profile="compact"):
    require(profile in ("full", "compact"), "Unknown tool profile")
    template_root, output = template_root.absolute(), output.absolute()
    roots = tuple(Path(x) for x in os.environ.get("LSPP_ALLOWED_ROOTS", "").split(os.pathsep) if x)
    root_guard((template_root.parent,))(template_root)
    root_guard((output.parent,))(output)
    require(
        template_root.is_dir() and not output.resolve().is_relative_to(template_root.resolve()),
        "Use a local templates directory and a separate new output directory",
    )
    if model:
        model = model.absolute()
        root_guard(roots or (model.parent,))(model)
        require(
            model.is_file() and model.suffix.lower() in (".k", ".key", ".dyn"),
            "Expected a local keyword file",
        )
        model = model.resolve(strict=True)
    output.mkdir(parents=True)
    work = output / "work"
    work.mkdir()
    async with connect_inventory(work, profile, template_root.resolve(), model) as session:
        result = await audit(session, profile, template_root.resolve(), model)
    require(not list(work.rglob("job.json")), "A read-only lookup unexpectedly created an execution job")
    (output / "inventory.json").write_text(
        json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )
    return result


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "--template-root", type=Path, required=True, help="Directory containing kwtemplate/kwfilter"
    )
    cli.add_argument(
        "--model", type=Path, help="Optional keyword file. Filter matches cover the file itself only"
    )
    cli.add_argument("--output", type=Path, required=True, help="New directory for inventory.json")
    cli.add_argument("--profile", choices=["compact", "full"], default="compact")
    report = asyncio.run(run(**vars(cli.parse_args())))
    print(json.dumps({k: v for k, v in report.items() if k != "records"}))


if __name__ == "__main__":
    main()
