"""Q12. Explicit direct GLSTAT comparison through one staged LS-PrePost batch."""

import os

from . import native_glstat as curves
from .core.contracts import JobResult
from .domain.results.energy import ENERGIES
from .engine.environment import locate_config
from .native.versions import require_capability
from .native_energy import identity


def verify(service, source, records, inputs, manifest):
    if service._native_context.executor is not None:
        raise ValueError("Native ASCII energy comparison requires direct batch execution")
    if set(inputs) != {source} or inputs[source]["size"] > 64 * 1024**2:
        raise ValueError("Native ASCII energy comparison requires a single GLSTAT file up to 64 MiB")
    reference = curves.expected(records)
    time, _, selected = reference
    keys = [curves.CHANNELS[i - 1][0] for i in selected]
    omitted = [key for key in ENERGIES if key not in keys and records.get(key) is not None]
    sha256 = inputs[source]["sha256"]
    request = curves.program(source, sha256, list(selected))
    exe = service.settings.native_executable().resolve(strict=True)
    version = require_capability(exe, "batch")
    if version["version_source"] != "file_version_resource" or not version["file_version"]:
        raise ValueError("Native ASCII energy comparison requires executable file version evidence")
    config = locate_config(exe, os.environ)
    if config is None:
        raise ValueError("Native ASCII energy comparison requires an initialized LS-PrePost configuration")
    binary, preferences = identity(exe), identity(config)
    manifest.update(executable=binary, native_jobs=[])
    if identity(source) != inputs[source]:
        raise ValueError("GLSTAT input changed before native comparison")
    result = JobResult.model_validate(service.run_script(**request))
    if result.job_id:
        manifest["native_jobs"].append(result.job_id)
    if result.status != "succeeded":
        raise ValueError(f"Native GLSTAT batch failed in {result.job_id}: {result.error}")
    proof = curves.readback(result, service.settings.workspace, source, sha256, reference, exe, config)
    if (proof["version"] != version["file_version"] or identity(exe) != binary
            or identity(config) != preferences or identity(source) != inputs[source]):
        raise ValueError("GLSTAT input, executable or configuration changed during native comparison")
    branch = dict(entity_ids=[], components=keys, states=len(time), samples=proof["sample_count"],
                  stored_components_not_compared=omitted)
    return dict(status="verified_subset", backend="lsprepost", file_version=proof["version"],
                executable_sha256=binary["sha256"], sample_count=proof["sample_count"],
                series_count=len(selected), jobs=[proof], branches={"glstat": branch},
                scope="Stored ASCII GLSTAT energy columns only. One named CSV and one XY curve per channel. "
                      "No independent verification of derived totals, ratios, residuals, limits or MATSUM. "
                      "Zero curves verify exported labels and zeros, not nonzero behavior.")
