"""Trace which registered keyword roots read a shared INCLUDE, optionally verify raw copies in LS-PrePost."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path, PureWindowsPath

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.domain.model.includes import is_network
from ls_prepost_mcp.service import Service

SCOPE = "Registered roots only. Other consumers are unknown. Occurrences are source paths, not expanded entities."


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _local(value):
    _require(not is_network(str(value)) and not PureWindowsPath(value).is_reserved(), "Use a local path")
    return Path(value).expanduser().resolve()


def _relative(value):
    _require(isinstance(value, str) and value and not PureWindowsPath(value).anchor
             and not Path(value).anchor and "\\" not in value and ":" not in value
             and all(part not in ("", ".", "..") for part in value.split("/")), "Use a relative path with /")
    return value


def _label(base, path):
    path = Path(path)
    _require(path.resolve(strict=True) == path and path.is_relative_to(base), "External or redirected file")
    return path.relative_to(base).as_posix()


def _sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _write(path, data):
    with path.open("x", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2, allow_nan=False)
        f.write("\n")


def _registry(registry):
    _require(isinstance(registry, list) and len(registry) > 0, "Supply explicit roots")
    for item in registry:
        _require(isinstance(item, dict) and "path" in item and
                 not set(item) - {"path", "expected_counts", "expected_part_ids"}, "Invalid root declaration")
        _relative(item["path"])
        if "expected_counts" in item:
            counts = item["expected_counts"]
            _require(isinstance(counts, dict) and counts and set(counts) <= {"nodes", "elements"}
                     and all(type(v) is int and v >= 0 for v in counts.values()), "Invalid expected counts")
        if "expected_part_ids" in item:
            parts = item["expected_part_ids"]
            _require(isinstance(parts, list) and all(type(v) is int and v > 0 for v in parts)
                     and len(set(parts)) == len(parts), "Invalid expected Part IDs")


def _tree(base, main):
    # Use the same path, reference-count and transform admission checks as save_model.
    report = Settings(base).native_keyword_report(main)
    _require(not any(p.get("hint") == "placeholder" for p in report["problems"]), "Unresolved template reference")
    files = {_label(base, f["path"]): f["sha256"] for f in report["files"]}
    _require(len(files) == len(report["files"]), "Duplicate file identity")
    children = {}
    for ref in report["references"]:
        _require(ref["kind"] in {"file", "path"} and not PureWindowsPath(ref["name"]).anchor,
                 "Only reviewed relative include trees are supported")
        owner = _label(base, ref["file"])
        dest = _label(base, ref["path"])
        children.setdefault(owner, []).append((ref["kind"], {
            "owner": owner, "keyword": ref["keyword"], "line": ref["line"], "name_line": ref["name_line"],
            "destination": dest, "rule": ref.get("rule")}))
    return report, files, children


def _paths(root, children, target, count):
    """Expand repeated occurrences, including descendants cached once in the source report."""
    paths, visited = [], 0
    stack = [(root, [])]
    while stack:
        owner, path = stack.pop()
        if owner == target:
            paths.append(path)
        for kind, edge in reversed(children.get(owner, [])):
            visited += 1
            _require(visited <= count, "Unexpected reference expansion")
            if kind == "file":
                stack.append((edge["destination"], [*path, edge]))
    _require(visited == count, "Incomplete traversal of registered references")
    return paths


def impact(base, registry, target):
    """Read every registered root and return path-bound impact, with no search outside this scope."""
    _registry(registry)
    base = _local(base)
    _require(base.is_dir(), "Missing registered directory")
    requested = _relative(target)
    files, roots = {}, {}
    for spec in registry:
        path = base / spec["path"]
        name = _label(base, path)
        _require(path.is_file() and all(not path.samefile(base / old) for old in roots), "Duplicate or invalid root")
        report, contents, children = _tree(base, path)
        for key, value in contents.items():
            _require(files.setdefault(key, value) == value, "Inconsistent bytes across registered roots")
        roots[name] = spec, report, contents, children
    if "/" in requested:
        matches = [key for key in files if Path(key) == Path(requested)]
    else:
        matches = [key for key in files if Path(key).name.casefold() == requested.casefold()]
    _require(len(matches) == 1, "Unknown or ambiguous filename. Supply the exact base-relative path")
    selected = matches[0]
    affected, unaffected = [], []
    for name, (spec, report, contents, children) in roots.items():
        paths = _paths(name, children, selected, report["reference_count"])
        row = {"root": name, "tree_sha256": report["tree_sha256"], "file_count": len(contents),
               "reference_count": report["reference_count"], "declaration": spec, "paths": paths,
               "preflight_warnings": [p["kind"] for p in report["problems"] if p["severity"] == "warning"]}
        (affected if paths else unaffected).append(row)
    _require(any(path for row in affected for path in row["paths"]), "The target is not an included file")
    _require(all(_sha(base / name) == digest for name, digest in files.items()), "Source tree changed")
    return {"scope": SCOPE, "target": selected, "target_sha256": files[selected], "registered": len(roots),
            "affected": affected, "unaffected_within_registry": unaffected,
            "occurrences": sum(len(row["paths"]) for row in affected)}


def _source_context(service, base, main):
    result = JobResult.model_validate(service.model_info(str(main)))
    _require(result.status == "succeeded", "Source model inspection failed")
    return {"scope": "Host card values. No solver or native parameter interpretation is inferred.",
            "parameters": [{**{k: p[k] for k in ("name", "value", "type", "line", "local", "expression", "error")},
                            "file": _label(base, p["file"])} for p in result.data["parameters"]],
            "part_cards": [{**{k: p.get(k) for k in ("pid", "mid", "secid", "line")},
                            "file": _label(base, p["file"])} for p in result.data["parts"]]}


def _verify(service, main, result, row):
    _require(result.status == "succeeded" and result.check_status == "passed"
             and result.error is None and not result.data["differences"] and not result.data["external_unchanged"],
             "Raw reopen did not certify all required checks")
    saved = Path(result.data["main"])
    expected = service.settings.workspace / "jobs" / result.job_id / "deck"
    _require(saved.resolve(strict=True) == expected / main.name and saved.name == main.name, "Wrong saved master")
    tree = service.settings.native_keyword_report(saved)
    _require(tree["tree_sha256"] == row["tree_sha256"] and tree["reference_count"] == row["reference_count"]
             and len(result.artifacts) == len(tree["files"]) == row["file_count"], "Saved tree mismatch")
    expected_files = {Path(f["path"]): f["sha256"] for f in tree["files"]}
    _require({Path(a.path): a.sha256 for a in result.artifacts} == expected_files and all(
        Path(a.path).is_relative_to(expected) and a.kind == "keyword" and a.verification == "verified"
        and a.metadata["modified"] is False and _sha(Path(a.path)) == a.sha256 for a in result.artifacts),
        "Saved artifact mismatch")
    before, after = (result.data["observations"][phase] for phase in ("before_save", "after_reopen"))
    opened = after["input_open"]
    _require(opened["normalized"] is False and opened["load_name"] == main.name
             and Path(opened["resolved_main"]) == saved and Path(opened["cwd"]) == saved.parent,
             "A raw saved-tree open is required")
    _require(before["job_id"] != after["job_id"] and before["counts"] == after["counts"]
             and before["part_ids"] == after["part_ids"], "Native inventory mismatch")
    jobs = []
    for obs, path in ((before, main), (after, saved)):
        job = service.jobs.get(obs["job_id"])
        process = job["process"]
        tree_hash = job.get("input_tree", {}).get("tree_sha256")
        bound = tree_hash == row["tree_sha256"] if tree_hash else row["reference_count"] == 0
        _require(job["action"] == "inspect_model" and job["status"] == obs["status"] == "succeeded"
                 and Path(job["input"]["path"]) == path and job["input"]["sha256"] == _sha(path) and bound
                 and process["returncode"] == 0 and process["graphics"] is process["timed_out"] is False
                 and "-nographics" in process["argv"] and process["configuration"]["source_modified"] is False
                 and job["data"]["counts"] == obs["counts"] and job["data"]["part_ids"] == obs["part_ids"],
                 "Native operation binding mismatch")
        jobs.append(obs["job_id"])
    return {"root": row["root"], "save_job": result.job_id, "native_jobs": jobs, "counts": after["counts"],
            "part_ids": after["part_ids"], "tree_sha256": row["tree_sha256"], "raw_reopen": True}


def _same_plan(one, two):
    def canonical(item):
        return json.dumps(item, sort_keys=True, ensure_ascii=False, allow_nan=False)

    _require(canonical(one) == canonical(two), "Registered roots, declarations, inputs or occurrence paths changed")


def run(base, registry, target, output, *, context=False, reviewed=None, native_executable=None):
    base, output = _local(base), _local(output)
    _require(not output.is_relative_to(base), "Use a fresh output outside the registered directory")
    plan = impact(base, registry, target)
    if reviewed is not None:
        _same_plan(reviewed, plan)
    _require(not native_executable or reviewed is not None, "Review a preview before native verification")
    output.mkdir(parents=True)
    _write(output / "plan.json", plan)
    service = Service(Settings(output / "work", native_executable, (base,), timeout=180))
    if context:
        info = {r["root"]: _source_context(service, base, base / r["root"]) for r in plan["affected"]}
        _same_plan(plan, impact(base, registry, target))
        _write(output / "source-context.json", info)
    if not native_executable:
        return {"status": "preview", **plan}
    checks = []
    for index, row in enumerate(plan["affected"]):
        _same_plan(plan, impact(base, registry, target))
        main = base / row["root"]
        params = {k: v for k, v in row["declaration"].items() if k != "path"}
        result = JobResult.model_validate(service.save_model(str(main), **params))
        _write(output / f"result-{index}.json", result.model_dump(mode="json"))
        _same_plan(plan, impact(base, registry, target))
        checks.append(_verify(service, main, result, row))
    proof = {"status": "verified", "scope": SCOPE, "target": plan["target"], "checks": checks}
    _write(output / "verified.json", proof)
    return proof


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, required=True)
    parser.add_argument("--registry", type=Path, required=True)
    parser.add_argument("--target", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--context", action="store_true", help="Report source parameter and Part cards per affected root")
    parser.add_argument("--reviewed", type=Path, help="Require an exact match to this earlier plan.json")
    parser.add_argument("--native-executable", type=Path, help="Save and reopen affected roots in isolated jobs")
    args = parser.parse_args()
    registry = json.loads(_local(args.registry).read_bytes())
    reviewed = json.loads(_local(args.reviewed).read_bytes()) if args.reviewed else None
    result = run(args.base, registry, args.target, args.output, context=args.context,
                 reviewed=reviewed, native_executable=args.native_executable)
    print(json.dumps(result, ensure_ascii=True))


if __name__ == "__main__":
    main()
