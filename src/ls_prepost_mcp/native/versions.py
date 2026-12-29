"""Observed capability policy, not a claim that an executable name is verified.

Keep compatible with embedded Python 3.6+. Runtime output validation remains
mandatory even for a supported profile; unknown installations are best effort.
"""

import os
import re

if __package__:
    from ._version_resource import read_version_resource
else:
    import importlib.util

    _folder = os.path.dirname(os.path.abspath(__file__))
    _helper = os.path.join(_folder, "native__version_resource.py")
    if not os.path.isfile(_helper):
        _helper = os.path.join(_folder, "_version_resource.py")
    _spec = importlib.util.spec_from_file_location("_lspp_version_resource", _helper)
    _module = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(_module)
    read_version_resource = _module.read_version_resource

CAPABILITIES = {
    "4.13": {"policy": "primary", "batch": True, "queue_model_identity": True,
             "beam_axial_history": True, "spcforc_ascii_curves": True,
             "evidence": "I01: six native regression cases; KI-048 comparison"},
    "4.11": {"policy": "regression_subset", "batch": True, "queue_model_identity": False,
             "headless_only": True,
             "evidence": "I03: headless batch validation only; sessions and graphics unverified"},
    "4.10": {"policy": "regression_subset", "batch": True, "queue_model_identity": False,
             "spcforc_ascii_curves": True,
             "evidence": "I01: five batch callers passed; queue source identity rejected (KI-048)"},
    "4.8": {"policy": "best_effort", "batch": True, "queue_model_identity": False,
            "evidence": "Historical SCL subset; queue model identity unverified"},
}
DEPENDENCIES = {"lasso-python": "2.0.4", "ansys-dpf-core": "0.16.1"}
DPF_SERVER_MINIMUM = "7.1"
MINIMUM_VECTOR_ABI = (3, 10)

# Q01: these exact file resources returned invalid or unrelated strings via
# Python part_name. SCL plus the internal/user ID round trip is calibrated here.
SCL_PART_TITLE_BUILDS = frozenset(("4.10.0.1", "4.11.0.1", "4.12.0.1"))


def requires_scl_part_titles(file_version):
    """Select the title reader from a verified file resource, never a filename hint."""
    return file_version in SCL_PART_TITLE_BUILDS


# Q06: ID-sensitive SCLBinout selectors failed on these exact file resources.
# Each XY reader must also check its recorded database, column and owner layout.
BINOUT_XY_BUILDS = frozenset(("4.10.0.1", "4.11.0.1", "4.12.0.1", "4.13.0.1"))


def uses_binout_xy(file_version):
    """Permit calibrated binaski XY routes only for identified LS-PrePost builds."""
    return file_version in BINOUT_XY_BUILDS


def has_exact_version_resource(profile, expected):
    """Verify all version fields, including the fixed resource, for build-specific formats."""
    return (
        isinstance(expected, str) and re.fullmatch(r"[0-9]+(?:\.[0-9]+){3}", expected) is not None
        and profile.get("version_source") == "file_version_resource"
        and profile.get("resource_conflict") is False
        and profile.get("resource_string_conflict") is False
        and all(profile.get(key) == expected for key in ("file_version", "product_version", "fixed_file_version"))
    )


def rbdout_xy_layout(file_version):
    """Exact first-line layout of the single-body global_dy plot. Other databases retain their policy."""
    if uses_binout_xy(file_version):
        return "empty_title"
    if file_version == "4.14.0.1":
        return "component_only"
    return None


def require_rbdout_xy(profile):
    """Earlier builds keep their recorded resource policy, including the known 4.11 fixed-resource exception."""
    version = profile.get("file_version")
    layout = rbdout_xy_layout(version)
    if layout is None or profile.get("version_source") != "file_version_resource":
        raise ValueError("Unsupported RBDOUT XY build")
    if layout == "component_only" and not has_exact_version_resource(profile, version):
        raise ValueError("RBDOUT XY requires matching file, product and fixed version resources")


# PR #87: relative dependency names under an ASCII job root, UTF-8 cfile.
# Keyed by observed file resource, not an executable filename/family guess.
# True preserves that observation; it does not certify every Unicode filename.
BUNDLE_UNICODE_FILENAMES = {
    "4.13.0.1": {"import keyword": False, "open xydata": False, "runscript": True},
    "4.10.0.1": {"import keyword": False, "open xydata": False, "runscript": False},
}


def require_bundle_filename(operation, name, executable):
    """Guard only literal relative input names for the three observed readers.

    Resolve the executable lazily so ASCII bundles still prepare without an
    installation and session checks use the owned process, not the default.
    Unknown builds are unverified, not declared natively unsupported.
    """
    if name.isascii():
        return
    result = require_installation(executable())
    observed = BUNDLE_UNICODE_FILENAMES.get(result["file_version"], {}).get(operation)
    if result["version_source"] != "file_version_resource" or result["resource_conflict"]:
        observed = None
    if observed is True:
        return
    reason = "observed failure" if observed is False else "unverified build/operation"
    raise ValueError(
        "Native relative filename for {}: {} ({}). Use an explicit ASCII bundle "
        "name in dependencies and the same name in command references "
        "(including XY name~1); keep the original source path unchanged.".format(operation, name, reason))


def _path_version(executable):
    text = str(executable).replace("\\", "/")
    name = text.rsplit("/", 1)[-1]
    match = re.search(r"lsprepost[ _-]?(\d+\.\d+)", name, re.I)
    if match is None:
        match = re.search(r"LS-PrePost[^/]*?(\d+\.\d+)", text.rsplit("/", 1)[0], re.I)
    return match.group(1) if match else None


def _family(version):
    match = re.fullmatch(r"(\d+\.\d+)(?:\.\d+)*", (version or "").strip())
    return match.group(1) if match else None


def _is_lspp(resource):
    product = (resource or {}).get("product_name") or ""
    return "lsprepost" in product.lower().replace("-", "").replace(" ", "")


def _resource_family(resource):
    if not resource or resource.get("product_name") and not _is_lspp(resource):
        return None
    versions = [_family(resource.get(name)) for name in ("file_version", "product_version", "fixed_file_version")]
    return next((value for value in versions if value), None)


def installation_version(executable):
    """Resource family when identifiable, otherwise an unverified path hint."""
    resource = read_version_resource(executable)
    return _resource_family(resource) or _path_version(executable)


def profile(executable=None, version=None):
    resource = read_version_resource(executable) if executable is not None else None
    hint = _path_version(executable or "")
    resource_family = _resource_family(resource)
    detected = resource_family or hint
    requested = _family(version) if version is not None else None
    file_family = _family((resource or {}).get("file_version"))
    product_family = _family((resource or {}).get("product_version"))
    key = detected or requested
    data = CAPABILITIES.get(key, {"policy": "best_effort", "batch": True,
                                 "queue_model_identity": False, "evidence": "No verified profile"})
    source = "file_version_resource" if resource_family else "configured_label" if executable is None else "path_hint"
    return dict(data, version=key, version_source=source, runtime_verified=False,
                file_version=(resource or {}).get("file_version"), product_name=(resource or {}).get("product_name"),
                fixed_file_version=(resource or {}).get("fixed_file_version"),
                product_version=(resource or {}).get("product_version"),
                resource_conflict=len({_family(value) for name, value in (resource or {}).items()
                                       if name.endswith("version") and _family(value)}) > 1,
                resource_string_conflict=bool(file_family and product_family and file_family != product_family),
                requested_version=requested,
                configured_label_conflict=bool(requested is not None and detected and requested != detected),
                path_hint_version=hint, path_hint_conflict=bool(resource_family and hint and hint != detected))


def require_installation(executable=None, version=None):
    result = profile(executable, version)
    if result["product_name"] and not _is_lspp(result):
        raise ValueError("Executable version resource identifies a different product: " + result["product_name"])
    if result["resource_string_conflict"]:
        raise ValueError("Executable file/product version strings disagree")
    # The observed 4.11 build retains a 4.9 fixed resource. Keep reporting
    # that conflict, and refuse other mixed resources involving 4.11.
    reported = (result["file_version"], result["product_version"], result["fixed_file_version"])
    if (result["resource_conflict"] and any(_family(v) == "4.11" for v in reported)
            and reported != ("4.11.0.1", "4.11.0.1", "4.9.0.1")):
        raise ValueError("LS-PrePost 4.11 version resources disagree")
    if result["configured_label_conflict"]:
        raise ValueError("Configured version label conflicts with detected executable family")
    return result


def require_capability(executable, capability):
    result = require_installation(executable)
    if capability == "visible_graphics":
        available = result["batch"] and not result.get("headless_only", False)
    elif capability in ("batch", "queue_model_identity"):
        available = result[capability]
    else:
        raise ValueError("Unknown native capability")
    if available is not True:
        raise ValueError("Native capability {} is unavailable for {}: {}".format(
            capability, result["version"] or "unknown installation", result["evidence"]))
    return result


def require_beam_axial_history(executable):
    """Admit the scoped named beam reference by central policy and file resource."""
    result = require_capability(executable, "batch")
    policy = CAPABILITIES.get(result["version"], {})
    if (policy.get("beam_axial_history") is not True
            or result["version_source"] != "file_version_resource" or result["resource_conflict"]):
        raise ValueError("Native beam axial_force requires an unambiguous 4.13 version resource")
    return result


def require_spcforc_ascii_curves(executable):
    """Admit named raw SPCFORC curves through explicit central policy/resources."""
    result = require_capability(executable, "batch")
    version = result.get("version")
    policy = CAPABILITIES.get(version, {})
    file_version = result.get("file_version") or ""
    if (policy.get("spcforc_ascii_curves") is not True
            or policy.get("batch") is not True or result.get("batch") is not True
            or result.get("version_source") != "file_version_resource"
            or not re.fullmatch(r"\d+\.\d+(?:\.\d+)*", file_version)
            or _family(file_version) != version
            or result.get("resource_string_conflict")
            or result.get("configured_label_conflict")):
        raise ValueError("SPCFORC native_check requires a supported 4.13/4.10 file version resource and batch policy")
    # The central 4.10 subset permits a stale fixed resource, while file/product
    # string disagreement and configured-label conflicts remain inadmissible.
    return result


def require_vector_abi(python_version):
    if tuple(python_version[:2]) < MINIMUM_VECTOR_ABI:
        raise RuntimeError(
            "Native vector arrays on the older embedded Python ABI did not pass numerical cross-checks. "
            "Use the explicit LASSO/LS-Reader tools or the verified 4.13 profile.")


def dependency_supported(name, actual):
    if name not in DEPENDENCIES:
        raise ValueError("Unknown dependency capability")
    return actual == DEPENDENCIES[name]


def require_named_view(executable):
    """G01 orientation recall has been measured only on this exact Win32 build."""
    build = require_capability(executable, "visible_graphics")
    if (build["file_version"] != "4.13.0.1"
            or build["version_source"] != "file_version_resource" or build["resource_conflict"]):
        raise ValueError("Native view recall requires the verified 4.13.0.1 Win32 build")
    return build
