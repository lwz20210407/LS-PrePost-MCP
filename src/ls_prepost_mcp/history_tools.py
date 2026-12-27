"""Q05 recorded wrapper; result reading, ID resolution and MPP rules stay shared."""

from __future__ import annotations

import csv
import hashlib
import re
import sys
from contextlib import ExitStack

import numpy as np

from .core.contracts import Artifact, CheckResult, CurveSpec, FileIdentity, JobResult, ModelRef
from .core.validation import unit_label
from .domain.results import lasso_backend as lb
from .domain.results.family import reading_family
from .jobs import atomic_json
from .post_backend import write_csv
from .result_selector import for_domain, history_ids
from .units import Unit

DOMAINS = {"node", "solid", "shell", "tshell", "beam", "part", "global"}


def _sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _sources(service, path, kind):
    if kind == "d3plot":
        family = service._result_family(path)
        return family[0], family
    from .domain.results.mpp_shards import lasso_reads, shards

    source = service._database_source(path)
    return source, [
        service.settings.input_path(str(f)) for shard in shards(source) for f in lasso_reads(shard)
    ]


def _binout(source, domain, quantity, ids):
    database = "matsum" if domain == "part" else "glstat"
    raw = lb.binout_curves(source, database, quantity)
    times, values = np.asarray(raw["time"]), np.asarray(raw["values"])
    provenance = {
        "note": "stored binout component; no cross-model ID association",
        "time_policy": "shared MPP merger unites/sorts time samples and collapses identical duplicate samples; no interpolation",
        "merge": {"shards": raw["shards"], "repeated_times_dropped": raw["repeated_times_dropped"]},
        "entity_scope": "stored MATSUM IDs, not inferred from another model"
        if domain == "part"
        else "global scalar",
    }
    if domain == "global":
        if raw["ids"] is not None or values.shape != times.shape:
            raise ValueError("Global history must be one scalar column without entity IDs")
        return [{"entity": None, "time": times, "values": values, **provenance}]
    stored = raw["ids"]
    if stored is None or len(set(stored)) != len(stored):
        raise ValueError("Part histories require unique stored Part IDs")
    if values.ndim == 1 and len(stored) == 1:
        values = values[:, None]
    if values.shape != (times.size, len(stored)) or not set(ids) <= set(stored):
        raise ValueError("Requested Part IDs are missing or the history entity axis is invalid")
    return [
        {"entity": uid, "time": times, "values": values[:, stored.index(uid)], **provenance} for uid in ids
    ]


def _csv_curve(service, result):
    if result.get("status") != "succeeded":
        raise ValueError((result.get("error") or {}).get("message") or "Native history export failed")
    artifact = next(a for a in result["artifacts"] if a["kind"] == "csv")
    path = service.settings.input_path(artifact["path"])
    if _sha(path) != artifact.get("sha256"):
        raise ValueError("Native history CSV identity differs from its manifest")
    with path.open(newline="", encoding="utf8") as stream:
        return list(csv.DictReader(stream))


def _native(service, source, family, source_kind, domain, quantity, records, units, native_sampling="mid",
            *, input_sha256=None, time_units=None):
    expected = {r["entity"]: r for r in records}
    value_atol = {uid: 1e-6 * float(np.max(np.abs(r["values"]))) for uid, r in expected.items()}
    if source_kind == "binout":
        if len(family) != 1:
            from .native_history_mpp import verify

            return verify(service, source, family, domain, quantity, records, units, time_units, input_sha256)
        errors, time_errors, jobs = [], [], []
        for record in records:
            result = service.extract_native_binout_curve(
                str(source),
                "matsum" if domain == "part" else "glstat",
                quantity,
                units,
                entity_id=record["entity"],
            )
            rows = _csv_curve(service, result)
            actual = np.asarray([[float(row["time"]), float(row["value"])] for row in rows])
            wanted = np.column_stack((record["time"], record["values"]))
            if (
                actual.shape != wanted.shape
                or not np.allclose(actual[:, 0], wanted[:, 0], rtol=1e-6, atol=0.0)
                or not np.allclose(actual[:, 1], wanted[:, 1], rtol=2e-5, atol=value_atol[record["entity"]])
            ):
                raise ValueError("Native/LASSO binout history disagreement")
            errors.append(float(np.max(np.abs(actual[:, 1] - wanted[:, 1]))))
            time_errors.append(float(np.max(np.abs(actual[:, 0] - wanted[:, 0]))))
            jobs.append(result["job_id"])
        return {
            "backend": "lsprepost",
            "job_ids": jobs,
            "max_absolute_error": max(errors),
            "max_time_absolute_error": max(time_errors),
            "curves": len(records),
            "value_atol_by_entity": {str(k): v for k, v in value_atol.items()},
        }
    beam = domain == "beam"
    if domain not in {"node", "solid", "shell", "tshell", "beam"}:
        raise ValueError("Native Part/global history comparison requires explicit source_kind=binout")
    if any(re.search(r"mean of (?!1\b)\d+ stored points", r.get("note", "")) for r in records):
        raise ValueError("Native history comparison cannot infer equivalence to a multiple-point mean")
    times = np.asarray(records[0]["time"])
    if times.size > 1000:
        raise ValueError("Native history comparison supports at most 1000 states")
    if beam:
        if quantity != "axial_force" or native_sampling != "default" or input_sha256 is None:
            raise ValueError("Native beam comparison is unsupported for this request; only axial_force with native_sampling='default'")
        if any(not np.array_equal(r["time"], times) for r in records):
            raise ValueError("Beam entity histories have inconsistent state-time registries")
        from .native_beam_history import native_beam_history

        field = "axial_force"
        result = native_beam_history(service.settings, service.jobs, source, records, units, input_sha256)
    else:
        from .field_contract_adapter import NATIVE_NODE_MAP, NATIVE_STRESS_MAP

        if domain == "node":
            name, _, component = quantity.rpartition("_")
            field = NATIVE_NODE_MAP.get((name, component))
        else:
            field = NATIVE_STRESS_MAP.get(quantity[1:] if quantity in lb.STRESS else quantity)
        if field is None:
            raise ValueError(f"Native {domain} history comparison does not support quantity {quantity!r}")
        from .field_contracts import SamplingSpec

        SamplingSpec.native_fields(domain, native_sampling, [field])
        result = service.extract_native_fields(
            str(source), domain, list(expected), list(range(1, times.size + 1)), [field], native_sampling, units
        )
    rows = _csv_curve(service, result)
    seen, error, time_error = set(), 0.0, 0.0
    for row in rows:
        uid, state = int(row["entity_id"]), int(row["state"])
        key = (uid, state)
        if uid not in expected or not 1 <= state <= times.size or key in seen:
            raise ValueError("Native history has unexpected/duplicate state or user ID")
        seen.add(key)
        value, time = float(row[field]), float(row["time"])
        wanted = expected[uid]["values"][state - 1]
        if (
            not np.isclose(time, times[state - 1], rtol=1e-6, atol=0.0)
            or not np.isfinite(value)
            or not np.isclose(value, wanted, rtol=2e-5, atol=value_atol[uid])
        ):
            raise ValueError("Native/LASSO d3plot history disagreement")
        error = max(error, abs(value - wanted))
        time_error = max(time_error, abs(time - times[state - 1]))
    if len(seen) != len(expected) * times.size:
        raise ValueError("Native history omitted requested states/entities")
    comparison = {
        "backend": "lsprepost",
        "job_ids": [result["job_id"]],
        "max_absolute_error": error,
        "curves": len(records),
        "value_atol_by_entity": {str(k): v for k, v in value_atol.items()},
    }
    if beam:
        comparison.update(max_time_absolute_error=time_error, native_channel="embedded_python",
                          ipt=result["data"]["ipt"], coordinate_frame="as stored",
                          native_identity=result["data"]["native_identity"])
    return comparison


def extract_history(service, path, domain, quantity, ids, units, time_units, source_kind, native_check,
                    stored_point=None, native_sampling="mid", *, selector=None):
    units, time_units = unit_label(units), unit_label(time_units)
    if not isinstance(domain, str) or domain not in DOMAINS or source_kind not in ("d3plot", "binout"):
        raise ValueError("Unknown history domain/source_kind")
    if not isinstance(quantity, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,63}", quantity):
        raise ValueError("quantity must be a named stored/engineering component")
    if type(native_check) is not bool:
        raise ValueError("native_check must be Boolean")
    if stored_point is not None and (type(stored_point) is not int or stored_point < 1
            or source_kind != "d3plot" or domain not in lb.FAMILIES):
        raise ValueError("stored_point must be a positive 1-based index for d3plot element histories")
    beam_force = source_kind == "d3plot" and domain == "beam" and quantity == "axial_force"
    unit_validation = {}
    if beam_force:
        if stored_point is not None:
            raise ValueError("stored_point is not applicable to scalar beam axial_force")
        for key, label, dimension in (("value", units, (1, 1, -2)), ("time", time_units, (0, 0, 1))):
            try:
                parsed = Unit.parse(label)
            except ValueError:
                unit_validation[key] = "caller_declared_unverified"
            else:
                if parsed.dimensions != dimension:
                    raise ValueError("Beam axial_force requires a force value unit and a time unit")
                unit_validation[key] = "dimension_checked; scale not converted"
    if not isinstance(native_sampling, str) or (native_sampling != "mid" and (not native_check or source_kind != "d3plot" or domain not in lb.FAMILIES)):
        raise ValueError("native_sampling requires native_check on a d3plot element history")
    if selector is not None:
        if source_kind != "d3plot" or domain == "global":
            raise ValueError("Selector requires d3plot entity histories; global curves have no selection")
        if ids is not None:
            raise ValueError("Pass selector or entity_ids, not both")
        selector = for_domain(selector, domain)
    elif domain == "global":
        if ids is not None:
            raise ValueError("Global history has no entity IDs; omit entity_ids")
    elif (
        not isinstance(ids, list)
        or not 1 <= len(ids) <= 100
        or any(type(v) is not int or not 1 <= v <= 2_000_000_000 for v in ids)
        or len(set(ids)) != len(ids)
    ):
        raise ValueError("History needs 1..100 unique positive user entity IDs")
    if source_kind == "binout" and domain not in ("part", "global"):
        raise ValueError("Binout history supports explicit Part/MATSUM or global/GLSTAT modes")
    beam_native = source_kind == "d3plot" and domain == "beam" and native_check
    preview_times = None
    if beam_native:
        # Validate the requested resource without enumerating or hashing its family.
        with service._guard():
            admitted_source = service._result_source(path)
        if not beam_force:
            raise ValueError("Native beam history comparison is unsupported for this quantity; only axial_force is admitted")
        if native_sampling != "default":
            raise ValueError("Native beam history comparison is unsupported without explicit native_sampling='default'")
        # LASSO 2.0.4 interpolates this basename into an unescaped regex.
        # With no regex syntax its discovered numeric continuations are literal;
        # otherwise they could bypass our allowed-family budget and SHA list.
        if any(char in admitted_source.name for char in r".^$*+?{}[]\|()"):
            raise ValueError("Native beam history basename contains regex metacharacters; this reader layout is unsupported")
        from .native_beam_history import require_profile

        require_profile(service.settings)
    with service._guard():
        source, family = _sources(service, path, source_kind)
        if beam_native:
            from .native_results import exceeds_staging_limit

            if exceeds_staging_limit(family):
                raise ValueError("Native read-only staging limit: 1000 files / 2 GiB")
            preview_times = np.asarray(lb._admission_state_times(source), dtype=float)
            if preview_times.ndim != 1 or not 1 <= preview_times.size <= 1000:
                raise ValueError("Native history comparison supports 1..1000 states")
            if not np.all(np.isfinite(preview_times)) or np.any(np.diff(preview_times) < 0):
                raise ValueError("History requires finite nondecreasing state times")
        source_identity = service._result_plan(str(source)).capture() if source_kind == "d3plot" else None
        before = ({row["path"]: row["sha256"] for row in source_identity.records} if source_identity
                  else {str(p): _sha(p) for p in family})
        identities = tuple(
            FileIdentity(path=str(p), sha256=before[str(p)], size_bytes=p.stat().st_size) for p in family
        )
        if selector is not None:
            with reading_family(source, snapshot=source_identity):
                ids, selection = history_ids(source, selector)
    spec = CurveSpec(
        source=ModelRef(kind=source_kind, files=identities),
        database=source_kind if source_kind == "d3plot" else ("matsum" if domain == "part" else "glstat"),
        entity_type=domain,
        entity_ids=tuple(ids or ()),
        component=quantity,
        units=units,
        time_units=time_units,
        stored_point=stored_point,
    )
    parameters = dict(
        path=str(source),
        domain=domain,
        quantity=quantity,
        entity_ids=ids,
        units=units,
        time_units=time_units,
        source_kind=source_kind,
        native_check=native_check,
        stored_point=stored_point,
        native_sampling=native_sampling,
    )
    if selector is not None:
        parameters["selector"] = selector.model_dump(mode="json")
    directory, manifest = service.jobs.create("extract_history", parameters)
    manifest["parameters"]["curve_spec"] = spec.model_dump(mode="json")
    manifest["inputs"] = [{"path": p, "sha256": h} for p, h in before.items()]
    data, artifacts, warnings = {}, [], []
    if "caller_declared_unverified" in unit_validation.values():
        warnings.append("Custom beam force/time unit labels retained without dimensional verification or conversion")
    reader_scope = ExitStack()
    try:
        with service._guard():
            if source_identity is not None:
                reader_scope.enter_context(reading_family(source, snapshot=source_identity))
            records = (
                (lb.history(source, domain, quantity, ids) if stored_point is None else
                 lb.history(source, domain, quantity, ids, stored_point=stored_point))
                if source_kind == "d3plot"
                else _binout(source, domain, quantity, ids)
            )
        if [r["entity"] for r in records] != (ids if ids is not None else [None]):
            raise ValueError("History reader omitted, reordered or duplicated requested entity IDs")
        total = 0
        for record in records:
            t, y = np.asarray(record["time"], dtype=float), np.asarray(record["values"], dtype=float)
            if (
                t.ndim != 1
                or y.shape != t.shape
                or t.size == 0
                or not np.all(np.isfinite(t))
                or not np.all(np.isfinite(y))
                or np.any(np.diff(t) < 0)
            ):
                raise ValueError("History requires finite aligned samples and nondecreasing original times")
            total += t.size
            if total > 1_000_000:
                raise ValueError("History exceeds one million total samples")
            record.update(time=t, values=y)
            if beam_native and not np.array_equal(t, preview_times):
                raise ValueError("Beam history state times changed after native admission")
            if source_kind == "d3plot" and domain in lb.FAMILIES:
                flags = record.get("alive")
                if record.get("deletion_status") == "stored":
                    if (not isinstance(flags, list) or len(flags) != t.size
                            or any(type(flag) is not bool for flag in flags)):
                        raise ValueError("Stored history alive flags do not match its samples")
                    deleted = [n + 1 for n, flag in enumerate(flags) if not flag]
                    if record.get("deleted_from_state") != (deleted[0] if deleted else None):
                        raise ValueError("History first-deleted state disagrees with its alive samples")
                    if deleted:
                        warnings.append(f"{domain} {record['entity']}: deleted samples start at state {deleted[0]}; "
                                        "raw values are retained and are not valid active-element measurements")
                else:
                    record.update(alive=None, deletion_status="unknown", deleted_from_state=None)
                    warnings.append(f"{domain} {record['entity']}: deletion status unknown; no alive data stored")
        comparison = (
            _native(service, source, family, source_kind, domain, quantity, records, units, native_sampling,
                    input_sha256=before, time_units=time_units)
            if native_check
            else None
        )
        if comparison is not None:
            comparison["native_sampling"] = native_sampling
            comparison["tolerances"] = {
                "time": {"rtol": 1e-6, "atol": 0.0, "units": time_units, "reference": "reader time; no time-unit floor"},
                "value": {"rtol": 2e-5, "atol_rule": "1e-6 * max(abs(reference curve)); zero curve has zero atol",
                          "atol_by_entity": comparison["value_atol_by_entity"], "units": units},
            }
        summaries = []
        for record in records:
            name = (
                domain
                + "_"
                + (str(record["entity"]) if record["entity"] is not None else "global")
                + "_"
                + quantity
            )
            output = directory / (name + ".csv")
            element_validity = source_kind == "d3plot" and domain in lb.FAMILIES
            rows = list(zip(record["time"].tolist(), record["values"].tolist()))
            columns = ["time", "value"]
            if element_validity:
                flags = record["alive"]
                columns.append("alive")
                rows = [(*row, int(flags[n]) if flags is not None else None) for n, row in enumerate(rows)]
            exported = write_csv(output, columns, rows, nullable=("alive",) if element_validity else ())
            with output.open(newline="", encoding="utf8") as stream:
                csv_rows = list(csv.DictReader(stream))
                saved = np.asarray([[float(r["time"]), float(r["value"])] for r in csv_rows])
            if not np.array_equal(saved, np.column_stack((record["time"], record["values"]))):
                raise ValueError("Saved history CSV differs from the original reader samples")
            if element_validity and [r["alive"] for r in csv_rows] != [str(row[2]) if row[2] is not None else "" for row in rows]:
                raise ValueError("Saved history alive flags differ from the reader samples")
            meta = {
                "domain": domain,
                "entity_id": record["entity"],
                "quantity": quantity,
                "backend": lb.backend(),
                "source_kind": source_kind,
                "units": {"time": time_units, "value": units},
                "samples": int(record["time"].size),
                "columns": columns,
                "sampling": record.get("note", "as stored; no interpolation"),
                "stored_point": stored_point,
                "sampling_spec": record.get("sampling"),
                "validity": record.get("validity", "raw stored history; no deletion filtering"),
                "time_policy": record.get(
                    "time_policy", "original order and duplicate times retained; no sorting/resampling"
                ),
                "entity_scope": record.get("entity_scope", "user IDs stored in this d3plot"),
                "merge": record.get("merge"),
            }
            if element_validity:
                meta.update(deletion_status=record["deletion_status"], deleted_from_state=record["deleted_from_state"],
                            alive_column="1=active, 0=deleted, empty=unknown; no samples removed or backfilled")
            if beam_force:
                meta.update(source_array=record["source_array"], coordinate_frame=record["coordinate_frame"],
                            quantity_dimension="force", unit_validation=unit_validation)
            artifacts.append(
                Artifact(
                    path=str(output),
                    kind="csv",
                    sha256=exported["sha256"],
                    size_bytes=output.stat().st_size,
                    verification="verified",
                    metadata=meta,
                )
            )
            summaries.append(
                {
                    **meta,
                    "time_range": [float(record["time"][0]), float(record["time"][-1])],
                    "artifact": str(output),
                }
            )
        with service._guard():
            if source_identity is not None:
                reader_scope.close()
                after = before  # scope verified membership, resolved targets, metadata and SHA
            else:
                _, after_family = _sources(service, path, source_kind)
                after = {str(p): _sha(p) for p in after_family}
        if before != after or any(_sha(service.settings.input_path(a.path)) != a.sha256 for a in artifacts):
            raise ValueError("History inputs or outputs changed during extraction")
        data = dict(
            curves=summaries,
            source_kind=source_kind,
            backend=lb.backend(),
            total_samples=int(total),
            native_comparison=comparison,
            full_samples="CSV artifacts; no full arrays in MCP",
            request_contract="core.contracts.CurveSpec",
            full_request="job.parameters.curve_spec",
        )
        checks = [
            CheckResult(name=n, status="passed")
            for n in ("input_family_unchanged", "output_identity", "entities_complete")
        ]
        if selector is not None:
            data["selection"] = selection
            checks.append(CheckResult(name="selector_resolved", status="passed"))
        if native_check:
            checks.append(CheckResult(name="native_histories_agree", status="passed"))
        result = JobResult(
            operation="extract_history",
            status="succeeded",
            backend=lb.backend(),
            job_id=manifest["job_id"],
            data=data,
            artifacts=tuple(artifacts),
            checks=tuple(checks),
            warnings=tuple(warnings),
            scope="Stored histories; shared merge policy reported; no unit conversion or added resampling",
        )
    except Exception as error:
        with service._guard():
            reader_scope.__exit__(*sys.exc_info())
        result = JobResult(
            operation="extract_history",
            status="failed",
            backend=lb.backend(),
            job_id=manifest["job_id"],
            data=data,
            error={"type": type(error).__name__, "message": str(error) or type(error).__name__},
        )
    finally:
        with service._guard():
            reader_scope.__exit__(*sys.exc_info())
    payload = result.model_dump(mode="json")
    atomic_json(directory / "job.json", {**manifest, "status": result.status, "result": payload})
    return payload
