"""Bounded I04 diagnostics; raw reports stay outside Git and never certify acceptance.

Uses the registered corpus and existing preflight/Service/readers. Native execution
requires --run-native plus an explicitly scheduled headless window.
"""

import argparse
import importlib.metadata
import json
import os
from pathlib import Path, PureWindowsPath

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.domain.model import access, preflight_includes
from ls_prepost_mcp.domain.model.includes import is_network
from ls_prepost_mcp.domain.results.lasso_backend import overview
from ls_prepost_mcp.jobs import atomic_json
from ls_prepost_mcp.service import Service
from tools.fetch_corpus import digest, entries, io_root, load_registry, plain_path, read_catalogs, resolve
from tools.keyword_diagnostics import source_diagnostics
from tools.native_regression import execution_identity
from tools.public_corpus_manifest import case_family, verify_case_inputs
from tools.public_corpus_preflight import directory_snapshot, input_classification, input_tree

ROOT = Path(__file__).resolve().parents[1]
CASE_IDS = ("extra-keyword-064", "extra-result-03")


def state_comparison(native, reader):
    """Retain every state and its 1-based position, including suspicious times."""
    left, right = native["state_times"], reader["state_times"]
    result = dict(native_count=native["counts"]["states"], reader_count=reader["state_count"],
                  native_times=left, reader_times=right)
    if len(left) != result["native_count"] or len(right) != result["reader_count"]:
        result["verdict"] = "incomplete_time_arrays"
    elif result["native_count"] != result["reader_count"]:
        result["verdict"] = "backend_state_count_mismatch"
    elif left != right:
        result["verdict"] = "backend_time_array_mismatch"
    else:
        result["verdict"] = "identical_state_metadata_only"
    result["reader_time_reversals"] = [i + 1 for i in range(1, len(right)) if right[i] < right[i - 1]]
    return result


def registered_cases():
    return json.loads((ROOT / "tests/corpus/public_cases.json").read_text(encoding="utf8"))["cases"]


def resolve_case(case_id, root):
    case = next(c for c in registered_cases() if c["id"] == case_id)
    registry = load_registry()
    catalog, manifests = read_catalogs(registry, root)
    base = resolve(entries(registry)[case["corpus"]], root)
    source = plain_path((base / case["member"] if case["member"] else base).resolve(strict=True))
    if not source.is_relative_to(plain_path(root)):
        raise ValueError("Corpus member escapes root")
    family = case_family(case, source)
    tree, identities = input_tree(source, family, keyword=case["kind"] == "keyword",
                                  allowed_roots=(plain_path(root) / "public-keyword", plain_path(root) / "public-results"))
    verify_case_inputs(root, catalog, family, identities)
    return case, source, tree, identities, manifests


def diagnose(service, source, kind, *, run_native):
    record = dict(status="offline_only", native_requested=run_native)
    if kind == "d3plot":
        record["metadata_reader"] = service.inspect_d3plot_database(str(source))
        full = overview(source)
        record["full_reader"] = {key: full[key] for key in ("backend", "states", "times")}
    if not run_native:
        return record
    native = service.inspect_model(str(source), kind)
    record["native_inventory"] = native
    if native["status"] != "succeeded":
        record["status"] = "native_inventory_failed"
        return record
    if kind == "d3plot":
        record["comparison"] = state_comparison(native["data"], record["metadata_reader"])
        record["status"] = record["comparison"]["verdict"]
    else:
        saved = service.save_model(str(source))
        record["save_keyword"] = saved
        record["status"] = "keyword_save_failed"
        if saved["status"] == "succeeded":
            observation = saved["data"]["observations"]["after_reopen"]
            reopened = {"status": observation["status"], "job_id": observation["job_id"],
                        "data": {"counts": observation["counts"], "part_ids": observation["part_ids"]}}
            record["reopen_inventory"] = reopened
            record["status"] = "keyword_reopen_failed"
            if reopened["status"] == "succeeded":
                same = native["data"]["counts"] == reopened["data"]["counts"]
                record["status"] = "identical_counts_only" if same else "reopen_count_mismatch"
    return record


def _input_directories(paths):
    """Local decks only need the immediate entries of directories containing inputs."""
    return {p: sorted(child.name for child in p.iterdir()) for p in {path.parent for path in paths}}


def preservation(identities, listing, *, snapshot=directory_snapshot, guard=None):
    result = dict(originals_unchanged=None, directory_listing_unchanged=None)
    if identities:
        try:
            if guard:
                for path in identities:
                    guard(path)
                    guard(path.parent)
            result["originals_unchanged"] = all(digest(p) == sha for p, sha in identities.items())
            result["directory_listing_unchanged"] = snapshot(identities) == listing
        except OSError as exc:
            result.update(originals_unchanged=False, preservation_error=str(exc))
    return result


def dependency_versions():
    result = {}
    for name in ("lasso-python", "numpy", "pydantic", "ansys-dyna-core"):
        try:
            result[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            result[name] = None
    return result


def keyword_preflight(record, source, identities, roots):
    tree = record["input_tree"]
    if not tree["ok"] or any(p["kind"] == "ambiguous" for p in tree["problems"]):
        return
    if any(p.get("hint") == "placeholder" for p in tree["problems"]):
        record["preflight"] = "input_placeholder"
        return
    if any(f["role"] == "opaque" for f in tree["files"]):
        return
    record["input_diagnostics"] = source_diagnostics(source, identities, roots)
    # Apply the same snapshot gate to ordinary and transformed trees, without launching LS-PrePost.
    if tree["unsupported_native_variants"] not in ([], ["*INCLUDE_TRANSFORM"]):
        return
    try:
        admitted = Settings(roots[0], allowed_roots=roots).native_keyword_report(source)
    except (OSError, ValueError) as exc:
        record["snapshot_rejection"] = str(exc)
        record["preflight"] = "input_snapshot_rejected"
        return
    if admitted["tree_sha256"] != tree["tree_sha256"]:
        raise ValueError("Keyword tree changed after preflight")
    if tree["unsupported_native_variants"]:
        record["preflight"] = "transform_requires_round_trip"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    selection = parser.add_mutually_exclusive_group(required=True)
    selection.add_argument("--case", help="Registered keyword case or extra-result-03")
    selection.add_argument("--model", type=Path, help="Offline deck with includes below its parent")
    parser.add_argument("--corpus-root", type=Path, default=os.environ.get("LSPP_CORPUS_DIR"))
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--run-native", action="store_true")
    parser.add_argument("--executable", type=Path)
    args = parser.parse_args(argv)
    if args.case is not None and args.case not in CASE_IDS and not any(
        c["id"] == args.case and c["kind"] == "keyword" for c in registered_cases()
    ):
        parser.error("Unknown or unsupported case")
    if args.model is None and args.corpus_root is None:
        parser.error("Set --corpus-root or LSPP_CORPUS_DIR")
    if (args.run_native or args.executable) and args.case not in CASE_IDS:
        parser.error("This source is available for offline diagnostics only")
    if args.run_native and args.executable is None:
        parser.error("--run-native requires --executable and a scheduled headless window")
    if args.model and (is_network(str(args.model)) or PureWindowsPath(args.model).is_reserved()):
        parser.error("Use a local keyword file")
    if args.model:
        source = args.model.resolve(strict=True)
        if not source.is_file():
            parser.error("Use a local keyword file")
        root = source.parent
    else:
        root = args.corpus_root.resolve()
    output = args.output.resolve()
    if output.is_relative_to(ROOT) or output.is_relative_to(root):
        parser.error("Output must stay outside the repository and corpus")
    output.mkdir(parents=True, exist_ok=False)
    record = dict(case=args.case, scope="Diagnostic evidence, not acceptance", status="diagnostic_error",
                  execution_context=execution_identity(report_directory=output),
                  dependencies=dependency_versions())
    identities, listing = {}, None
    roots = (root,) if args.model else (root / "public-keyword", root / "public-results")
    guard = access.root_guard(roots)
    snapshot = _input_directories if args.model else directory_snapshot
    try:
        if args.model:
            case, manifests = {"kind": "keyword", "corpus": None}, []
            with access.confined(guard):
                bounded = preflight_includes(source, max_references=20_000)
            if any(p["kind"] == "reference_limit" for p in bounded["problems"]):
                raise ValueError("Local model exceeds the INCLUDE reference limit")
            tree, identities = input_tree(source, [source], keyword=True, allowed_roots=roots)
            if tree["tree_sha256"] != bounded["tree_sha256"]:
                raise ValueError("Local model changed during preflight")
        else:
            case, source, tree, identities, manifests = resolve_case(args.case, io_root(root))
        listing = snapshot(identities)
        record.update(corpus=case["corpus"], input_tree=tree, external_manifests=manifests,
                      preflight=input_classification(tree))
        record["native_requested"] = args.run_native
        if case["kind"] == "keyword":
            keyword_preflight(record, source, identities, roots)
        if record["preflight"] not in ("preflight_ok_requires_native_diagnosis", "transform_requires_round_trip"):
            record["status"] = "input_limited"
        elif case["kind"] == "keyword" and not args.run_native:
            diagnostics = record.get("input_diagnostics", {})
            record["status"] = "offline_only" if diagnostics.get("status") == "no_findings" else "needs_review"
        else:
            service = Service(Settings(output / "jobs", args.executable,
                                       (plain_path(root), output), timeout=120))
            record.update(diagnose(service, source, case["kind"], run_native=args.run_native))
    except Exception as exc:
        record["error"] = dict(type=type(exc).__name__, message=str(exc))
        raise
    finally:
        record.update(preservation(identities, listing, snapshot=snapshot, guard=guard))
        if record["originals_unchanged"] is False or record["directory_listing_unchanged"] is False:
            record["status"] = "input_preservation_failed"
        atomic_json(output / "diagnostic.json", record)
    return 0 if record["status"] in ("offline_only", "identical_state_metadata_only", "identical_counts_only") else 1


if __name__ == "__main__":
    raise SystemExit(main())
