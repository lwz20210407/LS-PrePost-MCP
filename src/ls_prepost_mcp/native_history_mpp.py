"""Q05 native history comparison for a uniquely owned MPP GLSTAT or MATSUM branch."""

from pathlib import Path

import numpy as np

from . import native_binout_database as binary
from .domain.results.mpp_shards import lasso_reads


def verify(service, source, family, domain, quantity, records, units, time_units, input_sha256):
    """Require Q06 to authorize the owner, then compare its output to the original Q05 curves."""
    merge = records[0]["merge"]
    if (
        len(merge["shards"]) != 1
        or merge["repeated_times_dropped"]
        or any(record["merge"] != merge for record in records)
    ):
        raise ValueError("Native MPP history requires one owning shard and no duplicate times")
    owner = source.with_name(merge["shards"][0])
    if owner not in family or lasso_reads(owner) != [owner]:
        raise ValueError("Native MPP history cannot verify an owner with size continuations")
    if (
        not input_sha256
        or len(set(family)) != len(family)
        or input_sha256 != {str(path): binary.digest(path) for path in family}
    ):
        raise ValueError("MPP history inputs changed before native comparison")

    database = "matsum" if domain == "part" else "glstat"
    ids = [r["entity"] for r in records] if domain == "part" else None
    columns = [(uid, -1) for uid in ids] if ids else [(0, -1)]
    times = records[0]["time"]
    if not np.all(np.diff(times) > 0) or any(not np.array_equal(r["time"], times) for r in records):
        raise ValueError("Native MPP history requires aligned, strictly increasing times")
    reference = np.stack([r["values"] for r in records])
    # Keep the caller's filename. Q06 inventories the entire family independently
    # and must select the same owner, even when the request points to another rank.
    request = dict(database=database, component=quantity, entity_ids=ids, units=units, time_units=time_units)
    result = service.extract_database(str(source), **request, native_check=True)
    if result["status"] != "succeeded":
        reason = (result.get("error") or {}).get("message") or "missing Q06 verification"
        raise ValueError("Native MPP history comparison failed: " + reason)
    data = result["data"]
    proof = data["native_comparison"]
    parent = service.jobs.get(result["job_id"])
    child = service.jobs.get(proof["job_id"])
    if (
        parent["result"] != result
        or parent["native_job"] != proof["job_id"]
        or parent["parameters"]
        != dict(request, source=str(source), branch=None, shard=None, native_check=True)
        or {item["path"]: item["sha256"] for item in parent["inputs"]} != input_sha256
        or proof["family_sha256"] != {p.name: input_sha256[str(p)] for p in family}
        or proof["owner"] != owner.name
        or data["shards"] != [owner.name]
        or data["ids"] != ids
        or data["state_count"] != len(times)
        or proof["status"] != "verified"
        or child["status"] != "succeeded"
        or child["action"] != "verify_binout_database"
        or child["job_id"] != proof["job_id"]
        or child["data"]["csv_sha256"] != proof["csv_sha256"]
    ):
        raise ValueError("Native MPP history receipt differs from the requested curves or file family")

    (artifact,) = result["artifacts"]
    reader = service.jobs.root / result["job_id"] / "database.csv"
    native = service.jobs.root / proof["job_id"] / "database-native.csv"
    if (
        Path(artifact["path"]) != reader
        or artifact["verification"] != "verified"
        or reader.resolve(strict=True) != reader
        or native.resolve(strict=True) != native
        or binary.digest(reader) != artifact["sha256"]
        or binary.digest(native) != proof["csv_sha256"]
    ):
        raise ValueError("Missing or changed MPP history comparison output")
    saved_times, saved_values = binary._reference(reader, data, columns)
    if not (np.array_equal(saved_times, times) and np.array_equal(saved_values, reference)):
        raise ValueError("MPP database reader and history samples differ")
    comparison = binary.compare(native, columns, times, reference)
    if (
        any(proof[k] != v for k, v in comparison.items())
        or binary.digest(reader) != artifact["sha256"]
        or binary.digest(native) != proof["csv_sha256"]
    ):
        raise ValueError("MPP history comparison outputs changed during readback")
    return {
        "backend": "lsprepost",
        "job_ids": [proof["job_id"]],
        "database_job_id": result["job_id"],
        "file_version": proof["file_version"],
        "executable_sha256": proof["executable_sha256"],
        "owner": owner.name,
        "family_sha256": proof["family_sha256"],
        "symbol": proof["symbol"],
        "max_absolute_error": comparison["max_abs_error"],
        "max_time_absolute_error": comparison["max_time_error"],
        "curves": comparison["series"],
        "samples": comparison["samples"],
        "value_atol_by_entity": {
            str(r["entity"]): tol for r, tol in zip(records, comparison["value_atol_by_curve"], strict=True)
        },
    }
