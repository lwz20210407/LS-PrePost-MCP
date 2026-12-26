"""I04: bind a public case's parsed input tree and current bytes to its catalog."""

import re

from tools.fetch_corpus import plain_path, verify_records


def case_family(case, source):
    """Enumerate the primary input or the result files read together."""
    if "mpp" in case["features"]:
        shards = sorted(p for p in source.parent.iterdir() if re.fullmatch(r"binout\d+", p.name))
        if len(shards) < 2 or source not in shards:
            raise ValueError("MPP case requires the selected binout and at least one other shard")
        return shards
    if case["kind"] == "d3plot":
        continuation = re.compile(re.escape(source.name) + r"\d+")
        return [source, *sorted(p for p in source.parent.iterdir() if p.is_file() and continuation.fullmatch(p.name))]
    return [source]


def verify_case_inputs(root, catalog, family, tree_identities):
    """Check the parsed snapshot, then re-read every selected file before use.

    The tree uses paths relative to its own common directory for publication.
    Only the private paths locate catalog entries relative to the corpus root.
    Keep primary files even when preflight returned an incomplete tree.
    """
    root = plain_path(root)
    names = [plain_path(path).relative_to(root).as_posix() for path in family]
    snapshots = dict.fromkeys(names)
    for path, sha in tree_identities.items():
        snapshots[plain_path(path).relative_to(root).as_posix()] = sha

    selected = {}
    for name, sha in snapshots.items():
        if name not in catalog:
            raise ValueError("Corpus member missing from external manifest: " + name)
        record = catalog[name]
        if sha is not None and sha != record["sha256"]:
            raise ValueError("Corpus differs from external manifest: " + name)
        selected[name] = record
    verify_records(root, selected)
    # Preserve the report's separate source-family and INCLUDE-tree fields.
    return {name: selected[name]["sha256"] for name in names}
