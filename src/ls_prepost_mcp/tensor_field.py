"""Q03 six-component wrapper over shared LASSO field, validity math and exports."""
from __future__ import annotations

import csv
import hashlib
import sys
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from .core.contracts import Artifact, CheckResult, JobResult
from .domain.results import export as exp
from .domain.results import invariants as inv
from .domain.results import lasso_backend as lb
from .domain.results.family import reading_family
from .jobs import atomic_json
from .result_selector import subset_field


def _sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _native_agreement(service, source, raw, selector, *, snapshot=None, manifest=None):
    if raw["sampling"]["kind"] != "stored_point" and raw["sampling"]["count"] != 1:
        raise ValueError("Native comparison of stored-point means needs exactly one stored point; no shell layer equivalence is inferred")
    ids = [int(v) for v in raw["ids"]]
    if len(ids) > 1000 and snapshot is not None and manifest is not None:
        from .tensor_batches import compare

        return compare(service, snapshot, manifest, raw, selector)
    if not 1 <= len(ids) <= 1000:
        raise ValueError("Native field comparison requires 1..1000 explicitly returned entities")
    fields = ["stress_x", "stress_y", "stress_z", "stress_xy", "stress_yz", "stress_zx"]
    native = service.extract_native_fields(str(source), raw["family"], ids, [raw["state"]], fields, selector, raw["units"])
    if native.get("status") != "succeeded":
        raise ValueError((native.get("error") or {}).get("message") or "Native field export failed")
    artifact = next(a for a in native["artifacts"] if a["kind"] == "csv")
    path = service.settings.input_path(artifact["path"])
    if _sha(path) != artifact.get("sha256"):
        raise ValueError("Native comparison CSV identity differs from its manifest")
    with path.open(encoding="utf8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    observed = {int(r["entity_id"]): r for r in rows}
    if len(observed) != len(rows) or set(observed) != set(ids):
        raise ValueError("Native comparison must contain exactly the requested user IDs")
    values = []
    for uid in ids:
        row = observed[uid]
        if int(row["state"]) != raw["state"] or not np.isclose(float(row["time"]), raw["time"], rtol=1e-6, atol=0.0):
            raise ValueError("Native comparison state/time differs from reader selection")
        values.append([float(row[k]) for k in fields])
    values = np.asarray(values)
    atol = 1e-6 * np.max(np.abs(values), axis=0)
    if not np.all(np.isfinite(values)) or not np.allclose(values, raw["values"], rtol=2e-5, atol=atol):
        raise ValueError("Native/LASSO six-component stress disagreement; check sampling and frame")
    return {"backend": "lsprepost", "job_id": native["job_id"], "entities": len(ids),
            "components": list(lb.STRESS), "rtol": 2e-5, "atol": atol.tolist(),
            "time_rtol": 1e-6, "time_atol": 0.0, "time_reference": "reader state time; no time-unit floor",
            "atol_rule": "1e-6 times each native component's maximum absolute value; zero for zero components",
            "max_absolute_error": float(np.max(np.abs(values - raw["values"]))),
            "native_selector": selector, "reader_sampling": raw["sampling"],
            "sampling": "numerical agreement for this explicit selection; no general shell layer remapping"}


def _automatic_point(service, snapshot, state, parts, layer, manifest):
    """Use the same live-tensor check as Q02, independent of display or image layout."""
    from .fringe_sampling import resolve
    from .native.versions import require_capability
    from .tensor_batch_shell import resolve as resolve_batches

    executable = service.settings.native_executable().resolve(strict=True)
    profile = require_capability(executable, "batch")
    if profile["version_source"] != "file_version_resource" or not profile["file_version"]:
        raise ValueError("Automatic shell matching requires an executable file version resource")
    with service._guard():
        times = lb.state_times(snapshot.plan.source)
    state = len(times) if state == -1 else state
    if not 1 <= state <= len(times):
        raise ValueError("Expected a stored 1-based shell state")
    part = None if parts is None else parts[0]
    point = resolve_batches(service, snapshot, manifest, state, float(times[state - 1]), part, layer)
    if point is not None:
        return point
    return resolve(service, snapshot, executable, profile["file_version"], state, float(times[state - 1]),
                   part, layer, manifest["jobs"], averaged=False)


def _point_comparison(point, raw, population, layer, jobs):
    proof = point.proof
    sample = raw["sampling"]
    if not (proof["native_layer"] == layer and raw["family"] == "shell" and raw["quantity"] == "stress"
            and raw["components"] == list(lb.STRESS) and raw["state"] == proof["state"]
            and raw["time"] == proof["time"] and raw["deletion_data"] and raw["alive"].all()
            and raw["part_ids"] == (None if proof["part_id"] is None else [proof["part_id"]])
            and sample["kind"] == "stored_point" and sample["index"] == proof["point"]
            and sample["count"] == proof["compared_points"] and set(population.tolist()) == point.chosen.population
            and raw["ids"].tolist() == point.chosen.ids
            and np.array_equal(raw["values"], point.chosen.stored[:, proof["point"] - 1])):
        raise ValueError("Q03 tensor rows no longer match the unique shell point, population or state")
    references = (dict(job_id=jobs["tensor"]) if "tensor" in jobs else
                  dict(job_ids=jobs["tensor_batches"], batch_count=proof["batch_count"],
                       atol_by_batch=proof["atol_by_batch"]))
    return dict(backend="lsprepost", **references, entities=len(point.chosen.ids),
                components=list(lb.STRESS), native_selector=layer, reader_sampling=sample,
                max_absolute_error=proof["max_absolute_error"], rtol=proof["rtol"], atol=proof["atol"],
                sampling="Unique six-component match on this frame and live population only")


def tensor_field(service, path, family, state, mask, units, output_format, parts, native_check, stored_point, native_sampling,
                 source_identity=None, selector=None):
    if not isinstance(units, str) or not units.strip() or len(units) > 100:
        raise ValueError("Six-component stress extraction requires explicit units (up to 100 characters)")
    if native_check:
        from .field_contracts import SamplingSpec

        SamplingSpec.native_fields(family, native_sampling, ["stress_x"])
    elif native_sampling != "mid":
        raise ValueError("native_sampling requires native_check=true")
    source = service._result_source(path)
    with service._guard():
        service._result_family(str(source))
        source_identity = source_identity or service._result_plan(str(source)).capture()
        before = {row["path"]: row["sha256"] for row in source_identity.records}
    parameters = dict(path=str(source), family=family, quantity="stress", state=state, mask=mask,
                      units=units, output_format=output_format, part_ids=parts, native_check=native_check,
                      stored_point=stored_point, native_sampling=native_sampling)
    if selector is not None:
        parameters["selector"] = selector.model_dump(mode="json")
    directory, manifest = service.jobs.create("extract_field", parameters)
    manifest["inputs"] = [{"path": path, "sha256": sha} for path, sha in before.items()]
    artifacts, checks, data = [], [], {}
    reader_scope = ExitStack()
    staging = ExitStack()
    try:
        with service._guard():
            reader_scope.enter_context(reading_family(source, snapshot=source_identity))
        point = None
        if stored_point == "auto":
            jobs = manifest["jobs"] = {}
            point = _automatic_point(service, source_identity, state, parts, native_sampling, manifest)
            stored_point = point.proof["point"]
        with service._guard():
            raw = lb.field(source, family, "stress", state=-1 if state == -1 else state-1, mask=mask,
                           part_ids=parts, stored_point=stored_point)
            if selector is not None:
                raw = subset_field(source, selector, raw)
        ids = np.asarray(raw["ids"])
        values, alive = np.asarray(raw["values"], dtype=float), np.asarray(raw["alive"], dtype=bool)
        if (ids.ndim != 1 or ids.dtype.kind not in "iu" or len(set(map(int, ids))) != ids.size
                or np.any(ids <= 0) or values.shape != (ids.size, 6) or alive.shape != ids.shape):
            raise ValueError("Stress entity axes must contain aligned unique positive user IDs")
        if ids.size > 1_000_000:
            raise ValueError("Tensor export exceeds one million entities")
        keep = inv.masked(alive, mask)
        if not np.all(np.isfinite(values[keep])):
            raise ValueError("Nonfinite stress component in returned entities")
        raw = {**raw, "ids": ids[keep], "values": values[keep], "alive": alive[keep],
               "state": int(raw["state"])+1, "state_index_base": 1, "units": units,
               "coordinate_system": "as stored"}
        raw["extrema"] = {key: inv.extrema(raw["values"][:,i], raw["ids"], np.ones(keep.sum(), bool))
                          for i,key in enumerate(lb.STRESS)}
        raw["mask_policy"] = {"mode": mask, "rule": inv.MASKS[mask], "elements": int(ids.size),
                              "rows": int(keep.sum()), "excluded": int((~keep).sum()),
                              "deletion_status": "stored" if raw["deletion_data"] else "unknown"}
        if point is not None:
            raw["sampling"] = dict(raw["sampling"], native_layer=native_sampling, requested_stored_point="auto",
                                   native_layer_equivalence="unique six-component match for this state and live IDs")
        data = {k: raw[k] for k in ("backend", "family", "quantity", "components", "state", "time",
                                    "units", "sampling", "mask_policy", "extrema", "part_ids", "note")}
        data.update(shape=list(raw["values"].shape), row_count=int(keep.sum()), state_index_base=1,
                    coordinate_system=raw["coordinate_system"],
                    coordinate_system_note="No coordinate transform or inferred global/material frame; CMPFLG not interpreted",
                    active_count=int(raw["alive"].sum()) if raw["deletion_data"] else None,
                    alive_total_count=int(alive.sum()) if raw["deletion_data"] else None,
                    finite_count=int(np.all(np.isfinite(raw["values"]), axis=1).sum()),
                    count_policy={"active_count": "stored alive flags among returned rows; null when deletion status is unknown",
                                  "alive_total_count": "stored alive flags before the mask, within the selected parts; null when unknown",
                                  "finite_count": "returned rows with all six components finite"},
                    preview={"ids": raw["ids"][:20].tolist(), "values": raw["values"][:20].tolist()},
                    preview_truncated=int(keep.sum()) > 20, full_data="CSV/NPZ artifacts; no full tensor array in MCP")
        if selector is not None:
            data["selection"] = raw["selection"]
            checks.append(CheckResult(name="selector_resolved", status="passed"))
        if native_check:
            if point is None:
                data["native_comparison"] = _native_agreement(service, source, raw, native_sampling,
                                                               snapshot=source_identity, manifest=manifest)
            else:
                data["native_comparison"] = _point_comparison(point, raw, ids, native_sampling, jobs)
                data["point_resolution"] = point.proof
                checks.append(CheckResult(name="unique_shell_tensor_match", status="passed"))
            checks.append(CheckResult(name="native_components_agree", status="passed"))
        formats = ("csv", "npz") if output_format in ("both", "all") else (() if output_format == "none" else (output_format,))
        progress = manifest.get("native_batches")
        scratch = destination = directory
        if progress is not None:
            progress.update(stage="export")
            if formats:
                scratch = Path(staging.enter_context(TemporaryDirectory(dir=directory)))
                destination = directory / "tensor"
        for fmt in formats:
            output = scratch / ("stress." + fmt)
            exported = exp.export_field(raw, output, units=units, fmt=fmt)
            back = exp.read_field(output)
            if not (np.array_equal(back["ids"], raw["ids"]) and np.array_equal(back["values"], raw["values"])
                    and np.array_equal(back["alive"], raw["alive"])
                    and back["meta"]["sampling"] == raw["sampling"]):
                raise ValueError("Tensor export round trip changed entity IDs, values or validity")
            artifacts.append(Artifact(path=str(destination / output.name), kind=fmt, sha256=exported["sha256"],
                                      size_bytes=output.stat().st_size, verification="verified", metadata=exported["meta"]))
        if progress is not None:
            from .tensor_batches import verify

            verify(progress, service.settings.workspace, source_identity)
            for artifact in artifacts:
                candidate = scratch / Path(artifact.path).name
                if candidate.resolve(strict=True) != candidate or _sha(candidate) != artifact.sha256:
                    raise ValueError("Tensor export changed before publication")
        elif point is not None:
            for name, checksum in point.proof["sha256"].items():
                evidence = point.folder / name
                if evidence.resolve(strict=True) != evidence or _sha(evidence) != checksum:
                    raise ValueError("Native shell tensor evidence changed before export completed")
        with service._guard():
            reader_scope.close()
        checks.extend(CheckResult(name=name, status="passed") for name in ("input_family_unchanged", "mask_applied"))
        result = JobResult(operation="extract_field", status="succeeded", backend=lb.backend(),
                           job_id=manifest["job_id"], data=data, checks=tuple(checks), artifacts=tuple(artifacts),
                           scope="Six stored stress components; explicit sampling/frame in metadata; no coordinate transform")
        if progress is not None:
            if formats:
                scratch.rename(destination)
            progress.update(stage="complete")
    except Exception as error:
        with service._guard():
            reader_scope.__exit__(*sys.exc_info())
        detail = {"type": type(error).__name__, "message": str(error) or type(error).__name__}
        if "native_batches" in manifest:
            from .tensor_batches import failure

            failure(manifest["native_batches"], detail)
            data = {}
        result = JobResult(operation="extract_field", status="failed", backend=lb.backend(),
                           job_id=manifest["job_id"], data=data, error=detail)
    finally:
        staging.close()
        with service._guard():
            reader_scope.__exit__(*sys.exc_info())
    payload = result.model_dump(mode="json")
    atomic_json(directory / "job.json", {**manifest, "status": result.status, "result": payload})
    return payload
