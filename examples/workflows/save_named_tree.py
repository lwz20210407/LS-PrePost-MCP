"""Copy a reviewed relative keyword tree under a new master name and verify a native raw reopen."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
from pathlib import Path, PureWindowsPath

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.domain.model.includes import is_network
from ls_prepost_mcp.native_transform import GEOMETRY_KEYS
from ls_prepost_mcp.service import Service


def local(path):
    if is_network(str(path)) or PureWindowsPath(path).is_reserved():
        raise ValueError("Expected a local path")
    return Path(path).expanduser().absolute()


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def check_name(name):
    if (not isinstance(name, str) or not name.strip() or name.strip() != name
            or not re.fullmatch(r"[\w][\w .-]*\.(k|key|dyn)", name, re.I)
            or PureWindowsPath(name).is_reserved() or name.partition(".")[0].endswith(" ")):
        raise ValueError("Use a single safe .k, .key or .dyn master filename")


def relative(root, path):
    p = Path(path)
    # Retaining an external link, junction or symlink would make this copy non-portable.
    for ancestor in (p, *p.parents):
        if ancestor == root:
            break
        if ancestor.is_symlink() or getattr(ancestor.lstat(), "st_file_attributes", 0) & 0x400:
            raise ValueError("Linked tree entries are not supported")
    return p.resolve(strict=True).relative_to(root).as_posix()


def inspect(main, name):
    """Project the original ordered file/path graph under the requested new main name."""
    root = main.parent
    report = Settings(root).native_keyword_report(main)
    if any(p.get("hint") == "placeholder" for p in report["problems"]):
        raise ValueError("Unresolved template name")
    files = {}
    for item in report["files"]:
        rel = relative(root, item["path"])
        if rel == main.name:
            rel = name
        if rel in files or rel.casefold() == "lspost.db":
            raise ValueError("Master collision or reserved native output")
        files[rel] = item["sha256"]
    refs = []
    for ref in report["references"]:
        if (PureWindowsPath(ref["name"]).anchor or Path(ref["name"]).anchor
                or ref["kind"] not in {"file", "path"} or len(ref["candidates"]) > 1):
            raise ValueError("Only unambiguous relative INCLUDE trees are supported")
        origin = relative(root, ref["file"])
        target = relative(root, ref["path"])
        refs.append([name if origin == main.name else origin, ref["line"], ref["keyword"],
                     ref["kind"], ref["name"], ref.get("rule"), target])
    entries = [*files, *(r[-1] for r in refs if r[3] == "path")]
    if any(r != name and r.split("/")[0].casefold() == name.casefold() for r in entries):
        raise ValueError("Master collision with another tree entry")
    graph = {"files": files, "references": refs, "transformed": "transform_repeats" in report}
    return graph, report["tree_sha256"]


def check_copy(main, graph):
    if inspect(main, main.name)[0] != graph:
        raise ValueError("Ordered INCLUDE references or model bytes changed")
    files = {p.relative_to(main.parent).as_posix() for p in main.parent.rglob("*") if p.is_file()}
    if files != graph["files"].keys():
        raise ValueError("Unexpected files in copied tree")


def stage(source, name, out):
    check_name(name)
    source, out = local(source), local(out).resolve()
    if source.is_symlink() or not source.is_file():
        raise ValueError("Expected a regular source master file")
    source = source.resolve(strict=True)
    if out.is_relative_to(source.parent) or source.name.casefold() == name.casefold():
        raise ValueError("Use a new name and a new output directory outside the source tree")
    if (source.parent / name).exists():
        raise ValueError("Master collision with an existing source entry")
    graph, tree_sha256 = inspect(source, name)
    out.mkdir(parents=True, exist_ok=False)
    named = out / "named" / name
    for ref in graph["references"]:
        if ref[3] == "path":
            (named.parent / ref[-1]).mkdir(parents=True, exist_ok=True)
    for rel, expected in graph["files"].items():
        src = source if rel == name else source.parent / rel
        dst = named.parent / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        with src.open("rb") as original, dst.open("xb") as new:
            shutil.copyfileobj(original, new)
        if sha(dst) != expected:
            raise ValueError("Original file changed while staging")
    check_copy(named, graph)
    if inspect(source, name) != (graph, tree_sha256):
        raise ValueError("Input tree changed during copy")
    return source, named, {"source": source.name, "name": name, "source_tree_sha256": tree_sha256,
                           "graph": graph, "status": "preview"}


def verify(service, result, named, plan):
    if result.status != "succeeded" or result.data["differences"] or result.data["external_unchanged"]:
        raise ValueError(f"Native save failed or incomplete: {result.error or result.status}")
    graph = plan["graph"]
    saved = Path(result.data["main"])
    expected = service.settings.workspace / "jobs" / result.job_id / "deck" / named.name
    if saved != expected or saved.name != named.name:
        raise ValueError("Unexpected saved master path")
    check_copy(saved, graph)
    if (len(result.artifacts) != len(graph["files"]) or any(
        a.kind != "keyword" or a.verification != "verified" or a.metadata["modified"] is not False
        or a.sha256 != sha(Path(a.path)) for a in result.artifacts
    ) or {Path(a.path).relative_to(saved.parent).as_posix(): a.sha256
          for a in result.artifacts} != graph["files"]):
        raise ValueError("Saved artifact inventory mismatch")
    obs = result.data["observations"]
    before, after = obs["before_save"], obs["after_reopen"]
    opened = after["input_open"]
    if (opened["normalized"] is not False or opened["load_name"] != saved.name
            or Path(opened["cwd"]) != saved.parent or Path(opened["resolved_main"]) != saved):
        raise ValueError("Expected a direct raw open of the requested filename")
    if (before["counts"] != after["counts"] or before["part_ids"] != after["part_ids"]
            or before["job_id"] == after["job_id"]):
        raise ValueError("Expected two consistent observations from different jobs")
    if graph["transformed"] and (
        not any(c.name == "native_transform_geometry" and c.status == "passed" for c in result.checks)
        or before["mesh_digest"] != after["mesh_digest"] or set(after["mesh_digest"]) != set(GEOMETRY_KEYS)
    ):
        raise ValueError("Transformation fingerprints did not match")
    for item in [before, after]:
        job = service.jobs.get(item["job_id"])
        p = job["process"]
        if (job["status"] != "succeeded" or item["status"] != "succeeded" or p["returncode"] != 0
                or p["timed_out"] is not False or p["graphics"] is not False or "-nographics" not in p["argv"]):
            raise ValueError("Independent headless native inspections required")
    check_copy(named, graph)
    return {"status": "verified", "saved": str(saved), "observations": obs, "job_id": result.job_id}


def write(path, value):
    with path.open("x", encoding="utf-8") as f:
        json.dump(value, f, indent=2, ensure_ascii=False, allow_nan=False)
        f.write("\n")


def run(source, name, output, *, native_executable=None, reference=None):
    source, named, plan = stage(source, name, output)
    out = named.parents[1]
    write(out / "preview.json", plan)
    if reference is not None and reference["tree_sha256"] != plan["source_tree_sha256"]:
        raise ValueError("Source is different from the reference tree")
    if native_executable is None:
        return plan
    service = Service(Settings(out / "work", native_executable, (named.parent,), timeout=180))
    params = {}
    if reference is not None:
        params["expected_counts"] = {k: reference["counts"][k] for k in ("nodes", "elements")}
        params["expected_part_ids"] = reference["part_ids"]
    result = JobResult.model_validate(service.save_model(str(named), **params))
    write(out / "result.json", result.model_dump(mode="json"))
    if inspect(source, name) != (plan["graph"], plan["source_tree_sha256"]):
        raise ValueError("Source tree changed during native inspection")
    proof = verify(service, result, named, plan)
    if reference is not None:
        obs = proof["observations"]["after_reopen"]
        keys = ["counts", "part_ids"] + (["mesh_digest"] if plan["graph"]["transformed"] else [])
        if any(obs[k] != reference[k] for k in keys):
            raise ValueError("Reopened inventory or fingerprints do not match the reference")
    write(out / "verified.json", {**plan, **proof, "reference": reference})
    return proof


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("model", type=Path)
    cli.add_argument("--name", required=True)
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument("--reference", type=Path, help="Optional pinned source tree and expected native observations")
    cli.add_argument("--native-executable", type=Path, help="Explicitly enable two headless inspections")
    args = cli.parse_args()
    ref = json.loads(local(args.reference).read_text(encoding="utf-8-sig")) if args.reference else None
    report = run(args.model, args.name, args.output, native_executable=args.native_executable, reference=ref)
    print(json.dumps(report, ensure_ascii=True))


if __name__ == "__main__":
    main()
