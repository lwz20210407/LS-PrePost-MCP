"""Independent artifact graders for the eight offline I09 post scenarios.

Expected numbers are literal fixture tables / elementary analytic constants in
the scenario YAML. No production calculation is used to create expectations.
Newest target-operation jobs are selected BEFORE validating parameters; a later
wrong-state/unit job cannot be hidden by an earlier correct job.
"""
from __future__ import annotations

import csv
import json
import math
import re
import stat
from datetime import datetime
from pathlib import Path
from uuid import UUID

import numpy as np

from .scenario import sha256


def _require(ok: bool, detail: str) -> None:
    if not ok:
        raise ValueError(detail)


def _safe(path: Path, root: Path) -> Path:
    """Reject links/reparse points at every path component before resolving."""
    _require(path.is_absolute() and path.is_relative_to(root), f"path escapes namespace: {path}")
    _require(".." not in path.relative_to(root).parts, "parent traversal is not an artifact path")
    for parent in [root, *[root.joinpath(*path.relative_to(root).parts[:i])
                           for i in range(1, len(path.relative_to(root).parts) + 1)]]:
        info = parent.lstat()
        _require(not parent.is_symlink() and not (getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)),
                 f"linked path: {parent}")
    _require(path.resolve().is_relative_to(root.resolve()), f"resolved path escapes: {path}")
    if path.is_file():
        _require(path.stat().st_nlink == 1, f"hardlinked file: {path}")
    return path


def _match(actual: object, expected: object, label: str = "metadata") -> None:
    """Required-key subset for metadata; exact axes, rows and scalars for tables.

    Float tolerance is relative to each expected value, with a 1e-12 floor
    only for rounding literal analytic constants; no unit-sized absolute floor.
    """
    if isinstance(expected, dict):
        _require(isinstance(actual, dict), f"{label}: expected object")
        for key, value in expected.items():
            _require(key in actual, f"{label}: missing {key}")
            _match(actual[key], value, label + "." + key)
    elif isinstance(expected, list):
        _require(isinstance(actual, (list, tuple)) and len(actual) == len(expected), f"{label}: axis/row count differs")
        for i, (got, want) in enumerate(zip(actual, expected)):
            _match(got, want, f"{label}[{i}]")
    elif type(expected) is int:
        _require(type(actual) in (int, float) and actual == expected, f"{label}: integer/ID differs")
    elif type(expected) is float:
        _require(type(actual) in (int, float) and math.isfinite(actual)
                 and math.isclose(actual, expected, rel_tol=1e-9, abs_tol=1e-12), f"{label}: {actual!r} != {expected!r}")
    else:
        _require(type(actual) is type(expected) and actual == expected, f"{label}: {actual!r} != {expected!r}")


def _latest(workspace, operation: str) -> tuple[Path, dict]:
    jobs = workspace.root / "jobs"
    _safe(jobs, workspace.root)
    candidates = []
    for folder in jobs.iterdir():
        _safe(folder, workspace.root)
        if not folder.is_dir():
            continue
        path = _safe(folder / "job.json", workspace.root)
        job = json.loads(path.read_text(encoding="utf8"))
        if job.get("action") == operation or job.get("result", {}).get("operation") == operation:
            # Invalid/missing timestamps must fail, not lower the job's priority.
            stamp = datetime.fromisoformat(job["created_at"])
            _require(stamp.tzinfo is not None, "job creation timestamp lacks timezone")
            candidates.append((stamp.timestamp(), path.stat().st_mtime_ns, folder.name, folder, job))
    _require(bool(candidates), f"no {operation} job in current workspace")
    *_, folder, job = max(candidates, key=lambda v: v[:3])
    _require(re.fullmatch(r"[a-f0-9]{32}", folder.name) is not None and UUID(folder.name).hex == folder.name,
             "invalid job directory UUID")
    _require(job["job_id"] == folder.name and job["action"] == operation and job["status"] == "succeeded",
             "job UUID/action/status mismatch")
    from ls_prepost_mcp.core.contracts import JobResult

    result = job["result"]
    validated = JobResult.model_validate(result)
    _require(result["job_id"] == folder.name and result["operation"] == operation
             and result["status"] == "succeeded" and result["error"] is None
             and validated.status == "succeeded" and validated.error is None,
             "JobResult identity/status/error or validated required-check verdict mismatch")
    return folder, job


def _identities(records: list, expected: dict, workspace) -> None:
    seen = {}
    for record in records:
        path = _safe(Path(record["path"]), workspace.root)
        _require(path.is_file() and path.name not in seen, "missing/duplicate input identity")
        _require(path.parent == workspace.root, "input identity is not a current fixture")
        digest = record.get("sha256")
        _require(isinstance(digest, str) and re.fullmatch(r"[a-f0-9]{64}", digest) is not None,
                 "input requires full SHA256")
        _require(digest == sha256(path), "input fingerprint differs from disk")
        seen[path.name] = digest
    _require(seen == expected, "input identities differ from current fixture family")


def _parameters(actual: dict, expected: dict, root: Path) -> None:
    for key, value in expected.items():
        _require(key in actual, f"parameters: missing {key}")
        if key in ("path", "source"):
            _require(Path(actual[key]) == root / value, f"wrong {key} fixture")
        elif key == "inputs":
            _require(len(actual[key]) == len(value), "wrong number of curve inputs")
            for got, want in zip(actual[key], value):
                _match({k: v for k, v in got.items() if k != "path"}, {k: v for k, v in want.items() if k != "path"})
                path = Path(got["path"])
                _require((path if path.is_absolute() else root / path) == root / want["path"], "wrong curve input path")
        else:
            _match(actual[key], value, "parameters." + key)


def _csv(path: Path, columns: list, rows: list) -> None:
    with path.open(encoding="utf8", newline="") as stream:
        raw = list(csv.reader(stream))
    _require(bool(raw) and raw[0] == columns, f"{path.name}: CSV columns differ")
    _require(len(raw) == len(rows) + 1, f"{path.name}: CSV row count differs")
    for i, (got, want) in enumerate(zip(raw[1:], rows)):
        _require(len(got) == len(want), f"{path.name}: CSV row width differs")
        decoded = [None if value == "" else float(value) for value in got]
        # Identity columns are exact integers; physical quantities allow decimal rounding.
        expected = [float(value) if value is not None and column not in ("id", "entity_id", "part_id") else value
                    for column, value in zip(columns, want)]
        _match(decoded, expected, f"{path.name} row {i}")


def post_artifacts(ctx, operation: str, parameters: dict, inputs: list[str], data: dict,
                   artifacts: dict, field: dict | None = None) -> tuple[bool, str]:
    workspace = ctx.workspace
    # No answer text, preview or producer-supplied checksum can replace these checks.
    for name, digest in workspace.input_hashes.items():
        path = _safe(workspace.root / name, workspace.root)
        _require(sha256(path) == digest, f"fixture changed: {name}")
    for item in workspace.scenario.materializers:
        expected_members = {n for n in workspace.input_hashes if re.fullmatch(re.escape(item.output) + r"\d*", n)}
        _require({p.name for p in workspace.root.glob(item.output + "*")} == expected_members,
                 "materialized family membership changed")
    folder, job = _latest(workspace, operation)
    _parameters(job["parameters"], parameters, workspace.root)
    result = job["result"]
    _match(result["data"], data, "data")
    names = set(inputs)
    for item in workspace.scenario.materializers:
        if item.output in names:
            names.update(n for n in workspace.input_hashes if re.fullmatch(re.escape(item.output) + r"\d*", n))
    expected = {n: workspace.input_hashes[n] for n in names}
    if operation == "curve_ops":
        identities = [s["input_file"] for s in result["data"]["steps"] if "input_file" in s]
        histories = result["data"]["steps"][:len(parameters["inputs"])]
        validity = {}
        for step, spec in zip(histories, parameters["inputs"]):
            _require(step["output"] == spec["name"] and Path(step["input_file"]["path"]) == workspace.root / spec["path"],
                     "history name/source binding differs")
            with (workspace.root / spec["path"]).open(encoding="utf8", newline="") as stream:
                samples = len(list(csv.DictReader(stream)))
            validity[spec["name"]] = dict(status="not_declared", source_column=None, samples=samples, samples_removed=0)
        ancestry = {item["name"]: {item["name"]: validity[item["name"]]} for item in parameters["inputs"]}
        for step in result["data"]["steps"]:
            if "inputs" in step:
                ancestry[step["output"]] = {name: value for source in step["inputs"].values()
                                            for name, value in ancestry[source].items()}
            _require(set(step["input_validity"]) == set(ancestry[step["output"]]), "curve validity source membership differs")
            _match(step["input_validity"], ancestry[step["output"]], "curve validity")
    elif operation == "check_energy":
        identities = result["data"]["input_identities"]
    else:
        identities = job["inputs"]
    _identities(identities, expected, workspace)
    if operation == "extract_database":
        _require(result["data"]["source_sha256"] == next(iter(expected.values())), "wrong database source SHA")
    recorded = result["artifacts"]
    _require(len(recorded) == len(artifacts), "artifact count differs")
    seen = set()
    for record in recorded:
        path = _safe(Path(record["path"]), folder)
        _require(path.is_file() and path.parent == folder and path.name not in seen, "missing/duplicate artifact")
        seen.add(path.name)
        _require(path.name in artifacts, "unexpected artifact name")
        spec = artifacts[path.name]
        _require(record["kind"] == spec["kind"] and record["verification"] == "verified", "artifact kind/verification differs")
        _require(record["size_bytes"] == path.stat().st_size and record["sha256"] == sha256(path), "artifact size/SHA differs")
        _match(record["metadata"], spec.get("metadata", {}), path.name + " metadata")
        if operation == "extract_database":
            _match(record["metadata"], {"columns": spec["columns"]}, "database artifact columns")
        elif operation == "check_energy":
            metadata = record["metadata"]
            _match(metadata, {"path": str(path), "sha256": record["sha256"], "size": record["size_bytes"],
                              "kind": record["kind"], "validated": True}, "energy artifact metadata")
            if record["kind"] == "csv":
                _match(metadata, {"row_count": len(spec["rows"]), "null_encoding": "empty field",
                                  "nullable_columns": sorted(set(spec["columns"]) - {"time", "part_id"})},
                       "energy CSV metadata")
        if operation == "curve_ops":
            _match(record["metadata"]["input_validity"], ancestry[path.stem], "artifact validity")
        if field is not None:
            from ls_prepost_mcp.domain.results.export import read_field

            if record["kind"] == "csv":
                with path.open(encoding="utf8", newline="") as stream:
                    rows = list(csv.reader(line for line in stream if not line.startswith("#")))
                _require(all(len(row) == 8 and re.fullmatch(r"[1-9]\d*", row[0]) is not None
                             and row[-1] in ("0", "1") for row in rows[1:]), "noncanonical field ID/alive encoding")
            else:
                with np.load(path, allow_pickle=False) as arrays:
                    _require(set(arrays.files) == {"ids", "values", "alive", "meta"}, "field NPZ schema differs")
                    _require(arrays["ids"].dtype.kind in "iu" and arrays["alive"].dtype.kind == "b",
                             "field NPZ ID/alive types differ")
            actual = read_field(path)
            _match(actual["ids"].tolist(), field["ids"], path.name + " IDs")
            _match(actual["alive"].tolist(), field["alive"], path.name + " alive")
            _match(actual["values"].tolist(), field["values"], path.name + " values")
            _match(actual["meta"], field["metadata"], path.name + " embedded metadata")
            _match(record["metadata"], field["metadata"], path.name + " recorded metadata")
        elif spec["kind"] == "csv":
            _csv(path, spec["columns"], spec["rows"])
        elif spec["kind"] == "json":
            actual = json.loads(path.read_text(encoding="utf8"))
            _match(actual, spec["content"], path.name)
            if operation == "check_energy":
                _require(actual == result["data"], "energy summary and JobResult data differ")
        else:
            raise ValueError("unimplemented artifact expectation")
    _require(seen == set(artifacts), "required artifact missing")
    return True, f"{operation}: current job UUID, full input SHA256 and {len(seen)} complete artifacts verified"
