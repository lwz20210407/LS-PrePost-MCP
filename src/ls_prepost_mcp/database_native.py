"""Q06 independent native check of named ASCII force curves; no alternate force parser."""

import csv
import hashlib
import re
from collections import defaultdict

import numpy as np

FORCE_COMPONENTS = {"x_force": 1, "y_force": 2, "z_force": 3}
SPC_COMPONENTS = {**FORCE_COMPONENTS, "x_moment": 5, "y_moment": 6, "z_moment": 7}


def require_spc_profile(settings):
    """Admit finite SPC command-file profiles through the central batch policy."""
    from .native import versions

    profile = versions.require_capability(settings.native_executable(), "batch")
    version = profile.get("version")
    file_version = profile.get("file_version") or ""
    if (version not in ("4.13", "4.10")
            or versions.CAPABILITIES.get(version, {}).get("batch") is not True
            or profile.get("batch") is not True
            or profile.get("version_source") != "file_version_resource"
            or not re.fullmatch(r"\d+\.\d+(?:\.\d+)*", file_version)
            or ".".join(file_version.split(".")[:2]) != version
            or profile.get("resource_string_conflict")
            or profile.get("configured_label_conflict")):
        raise ValueError("SPCFORC native_check requires a supported 4.13/4.10 file version resource and batch policy")
    # A fixed-resource disagreement is permitted by the central 4.10 subset;
    # file/product string or configured-label conflicts remain inadmissible.
    return profile


def spc_executable_identity(settings):
    """Sample full executable bytes/stat; this is not an atomic binary lock."""
    path = settings.native_executable()
    before = path.stat()
    digest = sha(path)
    after = path.stat()
    if (before.st_size, before.st_mtime_ns, before.st_ino) != (after.st_size, after.st_mtime_ns, after.st_ino):
        raise ValueError("SPCFORC native executable identity changed while hashing")
    return dict(path=str(path), size=after.st_size, mtime_ns=after.st_mtime_ns,
                inode=after.st_ino, sha256=digest)


def _spc_reader_groups(data, groups):
    ids = data["ids"]
    if (not isinstance(ids, list) or not ids or len(ids) != len(set(ids))
            or any(type(uid) is not int or uid <= 0 for uid in ids)
            or list(groups) != [(uid, None) for uid in ids]
            or data["row_count"] != sum(len(rows) for rows in groups.values())):
        raise ValueError("SPCFORC reader curves do not match the requested printed node IDs")
    for rows in groups.values():
        points = np.asarray(rows, dtype=float)
        if (points.shape != (data["state_count"], 2) or not np.isfinite(points).all()
                or not np.all(np.diff(points[:, 0]) > 0)):
            raise ValueError("SPCFORC reader curve has missing/duplicate states or nonfinite values")


def _spc_receipt(native, source, data, code, uid, samples, executable):
    receipt = native.get("data", {})
    if (receipt.get("database") != "spcforc" or type(receipt.get("component_code")) is not int
            or receipt["component_code"] != code or type(receipt.get("entity_id")) is not int
            or receipt["entity_id"] != uid or receipt.get("side") is not None
            or type(receipt.get("row_count")) is not int or receipt["row_count"] != samples):
        raise ValueError("SPCFORC native response has a different database/component/node/state count")
    params = dict(database="spcforc", component=code, entity_id=uid, units=data["units"], side=None)
    if any(native.get("parameters", {}).get(key) != value for key, value in params.items()):
        raise ValueError("SPCFORC native parameter receipt differs from the requested component/node/unit declaration")
    inputs = native.get("inputs", [])
    if (len(inputs) != 1 or inputs[0].get("path") != str(source)
            or inputs[0].get("sha256") != data["source_sha256"]):
        raise ValueError("SPCFORC native source identity differs from the reader source")
    receipt_exe = native.get("executable", {})
    if (any(receipt_exe.get(key) != executable[key] for key in ("path", "size", "mtime_ns"))
            or receipt_exe.get("sha256") not in (None, executable["sha256"])):
        raise ValueError("SPCFORC native executable receipt differs from the sampled installation identity")


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def compare_ascii_forces(service, source, result, *, native_profile=None, native_identity=None):
    data = result["data"]
    database = data["database"]
    spc = source.name == "spcforc"
    components = SPC_COMPONENTS if spc else FORCE_COMPONENTS
    if (
        source.name not in ("rcforc", "secforc", "spcforc")
        or database != source.name
        or data["component"] not in components
    ):
        raise ValueError(
            "native_check supports explicit ASCII RCFORC/SECFORC x/y/z_force or SPCFORC x/y/z_force and x/y/z_moment only"
        )
    artifact = result["artifacts"][0]
    path = service.settings.input_path(artifact["path"])
    if sha(path) != artifact["sha256"]:
        raise ValueError("Reader curve identity changed before native comparison")
    groups = defaultdict(list)
    with path.open(encoding="utf8", newline="") as stream:
        reader = csv.DictReader(stream)
        if spc and reader.fieldnames != ["time", "entity_id", data["component"]]:
            raise ValueError("SPCFORC reader CSV columns differ from the selected named component")
        for row in reader:
            if spc and (None in row or None in row.values()):
                raise ValueError("SPCFORC reader CSV has a malformed row")
            key = (int(row["entity_id"]), int(row["side"]) if database == "rcforc" else None)
            groups[key].append((float(row["time"]), float(row[data["component"]])))
    if not 1 <= len(groups) <= 16:
        raise ValueError(
            "Native force comparison requires 1..16 explicit entity/side curves; select entity_ids"
        )
    if spc:
        _spc_reader_groups(data, groups)
        if native_identity is None:
            raise ValueError("SPCFORC native comparison requires a sampled executable identity")
    comparisons = []
    for (uid, side), rows in groups.items():
        expected = np.asarray(rows, dtype=float)
        if spc and (source.stat().st_size > 64 * 1024**2 or sha(source) != data["source_sha256"]):
            raise ValueError("SPCFORC source identity/64 MiB native receipt budget changed before native comparison")
        native = service.extract_native_ascii_curve(
            str(source),
            database,
            components[data["component"]],
            data["units"],
            entity_id=uid,
            side=side,
        )
        if native.get("status") != "succeeded":
            raise ValueError((native.get("error") or {}).get("message") or "Native force curve export failed")
        if native.get("data", {}).get("entity_id") != uid:
            raise ValueError("Native force response belongs to another user ID")
        if database == "rcforc" and native.get("data", {}).get("side") != side:
            raise ValueError("Native force response belongs to another contact side")
        if spc:
            _spc_receipt(native, source, data, components[data["component"]], uid, len(rows), native_identity)
            if len([a for a in native["artifacts"] if a["kind"] == "csv"]) != 1:
                raise ValueError("SPCFORC native export requires exactly one CSV curve")
        csv_artifact = next((a for a in native["artifacts"] if a["kind"] == "csv"), None)
        if csv_artifact is None:
            raise ValueError("Native force export returned no CSV artifact")
        output = service.settings.input_path(csv_artifact["path"])
        if sha(output) != csv_artifact.get("sha256"):
            raise ValueError("Native force curve identity differs from its manifest")
        with output.open(newline="", encoding="utf8") as stream:
            native_reader = csv.DictReader(stream)
            if spc and native_reader.fieldnames != ["time", "value"]:
                raise ValueError("SPCFORC native CSV requires exactly time/value columns")
            native_rows = []
            for row in native_reader:
                if spc and (None in row or None in row.values()):
                    raise ValueError("SPCFORC native CSV has a malformed row")
                native_rows.append((float(row["time"]), float(row["value"])))
            observed = np.asarray(native_rows, dtype=float)
        if sha(output) != csv_artifact.get("sha256"):
            raise ValueError("Native force CSV changed while reading")
        if (
            observed.shape != expected.shape
            or not np.isfinite(observed).all()
            or not np.isfinite(expected).all()
        ):
            raise ValueError("Native force curve shape/nonfinite values disagree with reader output")
        if not np.allclose(observed[:, 0], expected[:, 0], rtol=1e-6, atol=0.0):
            raise ValueError(
                "Native force curve time axis differs; no interpolation or alignment was applied"
            )
        value_atol = 1e-6 * float(np.max(np.abs(expected[:, 1])))
        if not np.allclose(observed[:, 1], expected[:, 1], rtol=2e-5, atol=value_atol):
            raise ValueError("Native force values disagree with reader output; no replacement was applied")
        comparisons.append(
            dict(
                entity_id=uid,
                side=side,
                native_job_id=native["job_id"],
                samples=len(rows),
                value_atol=value_atol,
                max_time_absolute_error=float(np.abs(observed[:, 0] - expected[:, 0]).max()),
                max_value_absolute_error=float(np.abs(observed[:, 1] - expected[:, 1]).max()),
            )
        )
    if sha(path) != artifact["sha256"]:
        raise ValueError("Reader curve changed during native comparison")
    if spc and (native_profile is None or require_spc_profile(service.settings) != native_profile):
        raise ValueError("SPCFORC native installation profile changed during comparison")
    if spc and spc_executable_identity(service.settings) != native_identity:
        raise ValueError("SPCFORC native executable identity changed during comparison")
    comparison = dict(
        backend="lsprepost",
        component=data["component"],
        curves=comparisons,
        tolerances=dict(time=dict(rtol=1e-6, atol=0.0, reference="reader time; no time-unit floor"),
                        value=dict(rtol=2e-5, atol_rule="1e-6 * max(abs(reader curve)); zero curve has zero atol",
                                   atol_by_curve=[dict(entity_id=c["entity_id"], side=c["side"], atol=c["value_atol"]) for c in comparisons])),
        scope="Same source component, entity ID and written side; no coordinate/unit transform or native backfill",
    )
    if spc:
        comparison.update(profile=native_profile, component_code=components[data["component"]],
                          executable_identity=native_identity,
                          executable_identity_scope="Full SHA256 and stat/inode sampled before/after; no atomic binary lock",
                          coordinate_frame="local as printed; basis unidentified; no transform",
                          units=data["units"], time_units=data["time_units"], units_verified=False,
                          scope="Same source, printed node ID and raw local component; setid is not a CSID; "
                                "unknown deletion validity; declared units only; no transform or native backfill")
    return comparison
