"""Q12 JobResult wrapper over shared energy readers and dimensionless checks."""
import os
from pathlib import Path

from pydantic import StrictBool

from .core.contracts import Artifact, CheckResult, JobResult
from .core.validation import unit_label
from .domain.results import energy, energy_readers, mpp_shards
from .domain.results.lasso_backend import MissingComponentError, ResultsError
from .domain.results.lasso_backend import backend as reader_backend
from .jobs import atomic_json, check_artifact, fingerprint
from .post_backend import write_csv


def _failed(error, job_id=None):
    return JobResult(operation="check_energy", status="failed", backend="energy-readers",
                     job_id=job_id, error={"type": type(error).__name__,
                                          "message": str(error) or type(error).__name__}).model_dump(mode="json")


def _binary(source):
    with source.open("rb") as stream:
        raw = stream.read(8)
    return (len(raw) == 8 and raw[0] >= 8 and all(size in (1, 2, 4, 8) for size in raw[1:5])
            and raw[5] <= 1)


class EnergyTools:
    def check_energy(self, path: str, units: str, include_parts: bool = True, matsum_path: str | None = None,
                     input_format: str = "auto", kinetic_ratio_limit: float | None = None,
                     hourglass_ratio_limit: float | None = None, residual_ratio_limit: float | None = None,
                     sliding_ratio_limit: float | None = None, ratio_floor: float = 1e-3,
                     relative_floor: float = 1e-12, time_units: str = "model_time",
                     native_check: StrictBool = False) -> dict:
        """Q12: GLSTAT energy report plus optional MATSUM decomposition.

        No native process by default. native_check=true with include_parts=false also accepts
        one ASCII GLSTAT up to 64 MiB. Compares every complete supported printed energy column
        to named CSV and XY exports at native single precision in a single batch. Rejects gaps
        within a recorded column and times that collapse at native precision. No ASCII MATSUM check.

        For binary input, native_check=true runs a direct SCLBinout batch on staged copies
        of uniquely owned binout branches. Compares stored kinetic, internal, hourglass,
        eroded kinetic and eroded internal energy. GLSTAT additionally covers total energy, external work,
        sliding, damping, spring/damper and eroded hourglass energy if present. All stored Part IDs are
        checked when include_parts=true. No interpolation, derived metric or threshold validation.
        Other stored fields are explicitly reported as outside this comparison. Reject split target
        branches, continuations of target branches and more than one million compared scalar values.

        Missing quantities/CSV cells stay null/empty. No threshold means metrics
        only. Ratios exclude |IE| below ratio_floor*max|IE| and report undefined
        counts. Balance requires recorded TE and external work, using their initial
        values as the reference. Nonstandard binary names are refused; binout reads
        use the existing confined standard MPP family, never a neighbour fallback.
        matsum_path selects an ASCII companion explicitly; otherwise use the sibling
        matsum for ASCII or the same binary family. Units are declarations only.
        """
        directory = manifest = None
        try:
            units, time_units = unit_label(units), unit_label(time_units)
            energy.validate_parameters(units, dict(kinetic_energy=kinetic_ratio_limit,
                hourglass_energy=hourglass_ratio_limit, energy_balance=residual_ratio_limit,
                sliding_energy=sliding_ratio_limit), ratio_floor, relative_floor)
            if type(native_check) is not bool:
                raise ValueError("native_check must be Boolean")
            if type(include_parts) is not bool or input_format not in ("auto", "ascii", "binout"):
                raise ValueError("include_parts must be Boolean and input_format auto/ascii/binout")
            if matsum_path is not None and (not isinstance(matsum_path, str) or not matsum_path.strip()):
                raise ValueError("matsum_path must be a non-blank path or None")
            if matsum_path is not None and not include_parts:
                raise ValueError("matsum_path requires include_parts=True")
            source = self.settings.input_path(path)
            kind = input_format
            if kind == "auto":
                kind = "binout" if source.name.lower().startswith("binout") or _binary(source) else "ascii"
            if native_check and kind == "ascii":
                if include_parts:
                    raise ValueError("Native MATSUM comparison requires a standard binout family. "
                                     "Use include_parts=false for an ASCII GLSTAT comparison.")
                if source.stat().st_size > 64 * 1024**2:
                    raise ValueError("Native ASCII energy comparison requires a GLSTAT file up to 64 MiB")
            part_source, sources = None, [source]
            if kind == "binout":
                if matsum_path is not None:
                    raise ValueError("Binary MATSUM must use the same confined binout family")
                if not mpp_shards.SHARD.fullmatch(source.name):
                    raise ValueError("check_energy requires a standard binout or binoutNNNN filename for binary input")
                source = self._database_source(str(source))
                sources = sorted({self.settings.input_path(str(p))
                                  for shard in mpp_shards.shards(source) for p in mpp_shards.lasso_reads(shard)})
            elif include_parts:
                candidate = Path(matsum_path) if matsum_path is not None else source.with_name("matsum")
                if matsum_path is not None or os.path.lexists(candidate):
                    part_source = self.settings.input_path(str(candidate))
                    sources.append(part_source)
            stamp = fingerprint
            if native_check:
                from . import native_energy

                stamp = native_energy.identity
            identities = {p: stamp(p) for p in sources}
            directory, manifest = self.jobs.create("check_energy", dict(path=str(source), units=units, time_units=time_units,
                input_format=kind, include_parts=include_parts, kinetic_ratio_limit=kinetic_ratio_limit,
                hourglass_ratio_limit=hourglass_ratio_limit, residual_ratio_limit=residual_ratio_limit,
                sliding_ratio_limit=sliding_ratio_limit, ratio_floor=ratio_floor, relative_floor=relative_floor,
                native_check=native_check))
            manifest["inputs"] = list(identities.values())
            data = energy_readers.read_binout_glstat(source) if kind == "binout" else energy_readers.read_ascii_glstat(source)
            parts, part_error, unmapped = {}, None, set()
            if include_parts:
                try:
                    if kind == "binout":
                        parts = energy_readers.read_binout_matsum(source)
                    elif part_source:
                        parts = energy_readers.read_ascii_matsum(part_source, unmapped=unmapped)
                    else:
                        raise ValueError("ASCII MATSUM companion not supplied or present")
                except (ValueError, OSError, KeyError, IndexError) as error:
                    if matsum_path is not None:
                        raise ValueError(f"Cannot read explicitly requested MATSUM: {error}") from error
                    if isinstance(error, ResultsError) and not isinstance(error, MissingComponentError):
                        raise ValueError(f"Cannot read MATSUM: {error}") from error
                    part_error = str(error) or type(error).__name__
            report = energy.calculate_energy_balance(data, parts, units, kinetic_ratio_limit,
                hourglass_ratio_limit, residual_ratio_limit, sliding_ratio_limit, ratio_floor, relative_floor)
            summary = report["summary"]
            incomplete_parts = (summary["parts_time_monotonic"] is False
                                or summary["parts_overlap_global_time"] is False)
            summary.update(backend=reader_backend() if kind == "binout" else "lsdyna-ascii",
                           input_format=kind, time_units=time_units, input_identities=list(identities.values()),
                           input_identity_policy="full SHA256" if native_check else "SHA256 up to 64 MiB; size/mtime otherwise",
                           parts_time_axis="stored MATSUM times; no interpolation to GLSTAT",
                           part_status=("not_requested" if not include_parts else "unavailable" if part_error
                                        else "incomplete" if incomplete_parts else "read"))
            if "eroded_he" in unmapped:
                summary["warnings"].append(
                    "MATSUM eroded_he is unmapped. Only eroded_hg supplies eroded_hourglass_energy."
                )
            if any(not identity.get("sha256") for identity in identities.values()):
                summary["warnings"].append("Large source identities use size/mtime, not full content hashes")
            if part_error:
                summary["warnings"].append("MATSUM could not be read: " + part_error)
                summary["part_error"] = part_error
                if summary["verdict"] == "passed":
                    summary.update(global_verdict="passed", verdict="incomplete", passed=None)
            native_checks = []
            if native_check:
                if part_error:
                    raise ValueError("Cannot verify the requested MATSUM input: " + part_error)
                if kind == "ascii":
                    from . import native_ascii_energy

                    comparison = native_ascii_energy.verify(self, source, data, identities, manifest)
                    check_name = "native_ascii_glstat_energy_subset"
                else:
                    comparison = native_energy.verify(self, source, data, parts, identities, manifest)
                    check_name = "native_binout_energy_subset"
                summary["native_comparison"] = comparison
                native_checks.append(CheckResult(name=check_name, status="passed"))
            if kind == "binout":
                current = {self.settings.input_path(str(p))
                           for shard in mpp_shards.shards(source) for p in mpp_shards.lasso_reads(shard)}
                if current != set(identities):
                    raise ValueError("Energy input family membership changed while being read")
            artifacts = [write_csv(directory / "energy_balance.csv", list(energy.SERIES_HEADER),
                                   report["series_rows"], set(energy.SERIES_HEADER) - {"time"})]
            if report["part_series_rows"]:
                artifacts.append(write_csv(directory / "part_energy.csv", list(energy.PART_HEADER),
                    report["part_series_rows"], set(energy.PART_HEADER) - {"time", "part_id"}))
            if any(stamp(p) != identity for p, identity in identities.items()):
                raise ValueError("Energy input family changed while being read")
            atomic_json(directory / "summary.json", summary)
            artifacts.append(check_artifact(directory / "summary.json", "json"))
            unassessed = any(check["limit"] is not None and check["status"] == "not_applicable"
                             for check in summary["checks"].values())
            incomplete = (summary["verdict"] == "incomplete" or unassessed or part_error is not None
                          or not summary["time_monotonic"] or incomplete_parts)
            result = JobResult(operation="check_energy", status="partial" if incomplete else "succeeded",
                backend=summary["backend"], job_id=manifest["job_id"], data=summary,
                warnings=summary["warnings"], checks=native_checks + [CheckResult(name=name, status=check["status"], required=False)
                    for name, check in summary["checks"].items()], artifacts=[Artifact(
                        path=a["path"], kind=a["kind"], sha256=a.get("sha256"), size_bytes=a["size"],
                        verification="verified" if a.get("sha256") else "unverified", metadata=a)
                        for a in artifacts]).model_dump(mode="json")
        except Exception as error:
            result = _failed(error, manifest["job_id"] if manifest else None)
        if manifest:
            try:
                atomic_json(directory / "job.json", {**manifest, "status": result["status"], "result": result})
            except (OSError, ValueError) as error:
                result = _failed(error, manifest["job_id"])
        return result
