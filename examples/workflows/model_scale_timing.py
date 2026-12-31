"""P01.4 offline first-response timing. See model_scale_timing.md for private input binding."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import platform
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path
from time import perf_counter_ns
from uuid import uuid4

from examples.workflows import model_inventory as mi
from examples.workflows.engineering_request import ROOT, require
from examples.workflows.include_impact import _local, _sha, _write
from examples.workflows.installation_audit import checksum, connect_inventory
from ls_prepost_mcp.domain.model import KeywordDeck
from ls_prepost_mcp.domain.model.access import confined, root_guard
from ls_prepost_mcp.domain.model.operations import inspect_loaded_deck

MIN_EXCLUSIVE = 300_000
LIMIT_NS = mi.LIMIT * 1_000_000_000


def external(value):
    path = Path(value)
    require(path.is_absolute(), "Supply an absolute local path")
    resolved = _local(path)
    require(resolved == path and not resolved.is_relative_to(ROOT), "Use an external, unredirected path")
    return resolved


def unique_keys(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "Duplicate configuration key")
    return result


def inputs(rehearsal, private_config):
    require((rehearsal is None) != (private_config is None), "Choose one input mode")
    binding = None
    if private_config is not None:
        raw = external(private_config).read_bytes()
        binding = json.loads(raw, object_pairs_hook=unique_keys)
        require(
            isinstance(binding, dict)
            and binding.keys() == {"corpus", "model", "files"}
            and binding["corpus"] == "large_private"
            and isinstance(binding["model"], str)
            and isinstance(binding["files"], dict)
            and Path(binding["model"]).name in binding["files"]
            and all(
                isinstance(v, str) and re.fullmatch("[0-9a-f]{64}", v) for v in binding["files"].values()
            ),
            "Expected an explicit large_private file manifest",
        )
        binding["config_sha256"] = hashlib.sha256(raw).hexdigest()
    source = binding["model"] if binding else rehearsal
    roots = tuple(Path(r) for r in os.getenv("LSPP_ALLOWED_ROOTS", "").split(os.pathsep) if r)
    if roots:
        root_guard(roots)(Path(source))
    model = external(source)
    require(
        model.is_file() and os.pathsep not in str(model.parent) and not ROOT.is_relative_to(model.parent),
        "Invalid input",
    )
    before = mi.snapshot(model)
    if binding:
        require(binding["files"] == {f["file"]: f["sha256"] for f in before}, "Manifest mismatch")
    # Distinct relative names can still refer to the very same file via hard links.
    stats = [(model.parent / f["file"]).stat() for f in before]
    require(len({(s.st_dev, s.st_ino) for s in stats}) == len(before), "Repeated file identity")
    return model, binding, before


class FirstRequest:
    """Capture the exact tool and arguments passed by the shared profile adapter."""

    def __init__(self, session, profile, model):
        self.session = session
        self.request = None
        params = {"model": str(model)}
        if profile == "compact":
            self.expected = (
                "lspp_run_operation",
                dict(operation="model_info", arguments=params, execution="direct"),
            )
        else:
            self.expected = ("model_info", params)

    async def call_tool(self, tool, arguments):
        require(self.request is None and (tool, arguments) == self.expected, "Unexpected MCP request")
        self.request = dict(tool=tool, arguments=arguments)
        return await self.session.call_tool(tool, arguments)


def inspect_response(result, model, before):
    """Bind the reply to a fresh, confined parse after the stdio server has exited."""
    require(result.error is None and result.stage == "execution" and result.job_id is None, "Backend error")
    info = result.data
    summary, refs = info["summary"], info["references"]
    require(
        summary["main"] == str(model)
        and summary["files"] == len(before)
        and not summary["warnings"]
        and not info.get("errors")
        and not info.get("error")
        and refs["mesh_checked"] is False,
        "Incomplete model_info summary",
    )
    elements = info["elements"]
    require(
        isinstance(elements, dict)
        and elements
        and set(elements) == {key for key in summary["keywords"] if key.startswith("*ELEMENT_")}
        and all(mi.natural(n) and n > 0 for n in elements.values()),
        "Ambiguous element counts",
    )
    for table in ("parameters", "parts", "materials", "sections", "sets", "contacts", "curves"):
        require(all(row.get("error") is None for row in info[table]), "Unreadable declaration")
    with confined(root_guard((model.parent,))):
        deck = KeywordDeck.load(model, max_references=20_000)
        require(
            {f.path: hashlib.sha256(f.original).hexdigest() for f in deck.files.values()}
            == {model.parent / f["file"]: f["sha256"] for f in before},
            "Source bytes changed",
        )
        require(checksum(inspect_loaded_deck(deck)) == checksum(info), "Reply differs from source")
        # model_info counts table rows. The layout falls back to row numbers for duplicate
        # or unreadable EIDs. Reject that fallback and collisions between blocks of a family.
        seen = defaultdict(set)
        counts = Counter()
        for block in deck.blocks("*ELEMENT_*"):
            layout = deck.layout(block)
            family = block.name.split("_", 2)[1]
            ids = seen[family]
            require(
                layout.key == "eid"
                and layout.rows
                and all(mi.natural(i) and i > 0 and i not in ids for i in layout.rows),
                "Ambiguous element IDs",
            )
            ids.update(layout.rows)
            counts[block.name] += len(layout.rows)
        require(dict(counts) == elements, "Element coverage mismatch")
    issues = [
        k
        for k in (
            "dangling",
            "duplicates",
            "unchecked_blocks",
            "unverified_dangling",
            "unverified_kinds",
            "load_issues",
            "node_set_cycles",
            "pid_conflicts",
        )
        if refs.get(k)
    ]
    return sum(counts.values()), issues


def disposition(bound, count, elapsed_ns, issues):
    require(
        type(bound) is bool and mi.natural(count) and mi.natural(elapsed_ns) and elapsed_ns > 0,
        "Invalid measurement",
    )
    if not bound:
        return "rehearsal"
    if count <= MIN_EXCLUSIVE or elapsed_ns > LIMIT_NS:
        return "outside_criteria"
    if issues:
        return "check_diagnostics"
    return "needs_independent_review"


async def run(output, profile, *, rehearsal=None, private_config=None):
    start = perf_counter_ns()
    started = datetime.now(timezone.utc).isoformat()
    require(profile in ("full", "compact"), "Unknown profile")
    model, binding, before = inputs(rehearsal, private_config)
    output = external(output)
    require(not output.is_relative_to(model.parent), "Keep receipts outside the input directory")
    output.mkdir(mode=0o700, parents=True, exist_ok=False)
    try:
        async with connect_inventory(output / "work", profile, output, model) as session:
            capture = FirstRequest(session, profile, model)
            ready = perf_counter_ns()
            result, first = await mi.measured(capture, profile, "model_info", model=str(model))
            elapsed = perf_counter_ns() - start
        require(capture.request is not None, "Missing model_info request")
        count, issues = inspect_response(result, model, before)
    finally:
        after = mi.snapshot(model)
        require(before == after, "Keyword inputs changed")
        if binding:
            require(_sha(external(private_config)) == binding["config_sha256"], "Configuration changed")
    checked = perf_counter_ns() - start
    require(0 <= ready - start < elapsed <= checked, "Inconsistent elapsed times")
    first["within_60s"] = first["seconds"] <= mi.LIMIT
    report = dict(
        schema="P01.4/v1",
        run_id=uuid4().hex,
        started_utc=started,
        profile=profile,
        binding=binding,
        before=before,
        after=after,
        request=capture.request,
        response=result.model_dump(mode="json"),
        elapsed_to_first_response_ns=elapsed,
        setup_ns=ready - start,
        model_info=first,
        elapsed_through_checks_ns=checked,
        elements=count,
        reference_issues=issues,
        over_300000=count > MIN_EXCLUSIVE,
        within_60s=elapsed <= LIMIT_NS,
        disposition=disposition(binding is not None, count, elapsed, issues),
        python=platform.python_version(),
        mcp=version("mcp"),
        pydyna=version("ansys-dyna-core"),
        sources={
            p.relative_to(ROOT).as_posix(): _sha(p)
            for p in (
                Path(__file__).resolve(),
                Path(mi.__file__).resolve(),
                ROOT / "src/ls_prepost_mcp/model_target_tools.py",
                ROOT / "src/ls_prepost_mcp/domain/model/operations.py",
            )
        },
    )
    # Publish only a complete receipt. Never replace a stale file, even on POSIX.
    pending = output / "timing.partial"
    _write(pending, report)
    os.link(pending, output / "timing.json")
    pending.unlink()
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--rehearsal", type=Path)
    source.add_argument("--private-config", type=Path)
    parser.add_argument("--profile", choices=("full", "compact"), required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        report = asyncio.run(run(**vars(args)))
    except (Exception, KeyboardInterrupt):
        print("Timing incomplete. Check local inputs, dependencies and output.", file=sys.stderr)
        return 1
    print("Local timing recorded. No automatic acceptance.")
    return 2 if report["disposition"] in ("outside_criteria", "check_diagnostics") else 0


if __name__ == "__main__":
    raise SystemExit(main())
