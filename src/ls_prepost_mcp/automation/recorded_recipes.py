"""A07. Convert a recording into a reviewable cfile recipe. Never execute during import."""

import hashlib
import json
import math
import re

import yaml
from pydantic import StrictInt

from ..core.contracts import JobResult
from ..core.script_parameters import PLACEHOLDER, render_cfile
from ..jobs import atomic_json, now
from ..native import commands as nc
from ..programs import count_contract, output_contract
from .recipes import load_recipe, validate_parameters

VIEWS = frozenset("top bottom left right front back home shad wire hide edge feat grid view ac "
                  "parallel perspective".split()) | {"isometric x"}
PAIR = re.compile(r"measure[ \t]+dist[ \t]+N([1-9][0-9]{0,9})[ \t]+N([1-9][0-9]{0,9})", re.I | re.ASCII)
SCALAR = re.compile(r"parameter[ \t]+[a-zA-Z][a-zA-Z0-9_]{0,63}[ \t]+"
                    r"([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[Ee][+-]?\d+)?)", re.I | re.ASCII)
PICK = re.compile(r"genselect[ \t]+[a-z]+[ \t]+add[ \t]+[a-z]+[ \t]+([1-9][0-9]{0,9})", re.I | re.ASCII)

L2 = '''"""Review the template and inputs before explicitly enabling native replay.

Set LSPP_RECORDING_MODEL and LSPP_REVIEWED_RECORDING_SHA256 for this run.
LSPP_RECORDING_PARAMETERS may supply a JSON object of numeric overrides.
The digest covers the recipe and template only. Review model and overrides separately.
"""
import hashlib
import json
import os
from pathlib import Path

import pytest

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.service import Service


@pytest.mark.native
def test_recorded_recipe():
    here = Path(__file__).parent
    recipe = here / "recipe.yaml"
    digest = hashlib.sha256(recipe.read_bytes() + b"\\0" + (here / "template.cfile").read_bytes()).hexdigest()
    if os.getenv("LSPP_REVIEWED_RECORDING_SHA256") != digest:
        pytest.skip("Review recipe and cfile together before explicitly enabling this digest")

    def unique(pairs):
        values = dict(pairs)
        if len(values) != len(pairs):
            raise ValueError("Duplicate recording parameter")
        return values

    params = json.loads(os.getenv("LSPP_RECORDING_PARAMETERS", "{}"), object_pairs_hook=unique)
    if not isinstance(params, dict):
        raise ValueError("LSPP_RECORDING_PARAMETERS must be a JSON object")
    service = Service(Settings.from_env())
    result = JobResult.model_validate(service.run_recipe(
        str(recipe), parameters=params, model=os.environ["LSPP_RECORDING_MODEL"], review_sha256=digest
    ))
    assert result.status == "succeeded", result.error
    assert result.backend == "lsprepost" and not result.data["native_echo"]["decoding_lossy"]
    assert not result.data["native_echo"]["errors"]
    assert result.data["recipe"]["review_sha256"] == digest
    assert all(result.data["recipe"]["parameters"][key] == value for key, value in params.items())
    # Add independent domain assertions for each parameter set before claiming L2 evidence.
'''


def _digest(raw):
    return hashlib.sha256(raw).hexdigest()


def _classify(raw):
    text = raw.strip(" \t\r\n")
    command = re.sub("[ \t]+", " ", text.lower())
    if not text or text.startswith(("$", "#")):
        return "comment", {}
    if command in VIEWS or re.fullmatch("(showlegend|showtriad|timestamp|title toggle) [01]", command):
        return "view", {}
    if command in {"measure axes set 0", "measure scalefactor 1"}:
        return "measure_setting", {}
    offset = len(raw) - len(raw.lstrip(" \t"))
    for pattern, kind, names in ((PAIR, "distance", ("start_id", "end_id")),
                                 (PICK, "selection", ("entity_id",)), (SCALAR, "parameter", ("value",))):
        match = pattern.fullmatch(text)
        if not match:
            continue
        role = "node" if kind == "distance" else "parameter"
        if kind == "selection":
            _, target, _, role, _ = command.split()
            try:
                nc.selection_add(target, int(match[1]), role)
            except ValueError:
                return "unverified", {}
        fields = {}
        for n, name in enumerate(names, 1):
            value = match[n]
            if kind == "parameter":
                default = float(value)
                if not math.isfinite(default):
                    return "unverified", {}
                schema = dict(type="number", default=default)
            else:
                if int(value) > 2_000_000_000:
                    return "unverified", {}
                schema = dict(type="integer", minimum=1, maximum=2_000_000_000, default=int(value))
            fields[name] = (offset + match.start(n), offset + match.end(n), schema, role)
        return kind, fields
    return "unverified", {}


def _bindings(bindings, lines):
    if bindings is None:
        first = next((n for n, (kind, _) in enumerate(lines, 1) if kind == "distance"), None)
        bindings = [dict(line=first, field=k, name=k) for k in ("start_id", "end_id")] if first else []
    if not isinstance(bindings, list) or len(bindings) > 100:
        raise ValueError("Expected at most 100 explicit bindings")
    params, roles, edits = {}, {}, {}
    for binding in bindings:
        if not isinstance(binding, dict) or set(binding) != {"line", "field", "name"}:
            raise ValueError("Bindings require line, field and name")
        number, field, name = binding["line"], binding["field"], binding["name"]
        if type(number) is not int or not 1 <= number <= len(lines):
            raise ValueError("Invalid source line")
        fields = lines[number-1][1]
        if not isinstance(field, str) or field not in fields or field in edits.get(number, {}):
            raise ValueError(f"Line {number}: unknown or duplicate numeric field")
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,63}", name):
            raise ValueError(f"Line {number}: invalid parameter name")
        start, end, schema, role = fields[field]
        # One explicit name can link repeated uses of a recorded value. Never
        # merge unlike entity kinds or silently change another line's default.
        if name in params and (params[name] != schema or roles[name] != role):
            raise ValueError(f"Line {number}: shared parameter requires matching recorded value and kind")
        params[name] = schema
        roles[name] = role
        edits.setdefault(number, {})[field] = (start, end, "{{" + name + "}}")
    return bindings, params, edits


def _convert(raw, bindings):
    if not 0 < len(raw) <= 1024**2 or b"\0" in raw:
        raise ValueError("Expected a nonempty UTF-8 recording up to 1 MiB")
    text = raw.decode("utf-8-sig")
    if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\x85\u2028\u2029]", text):
        raise ValueError("Unexpected recording control character")
    # Avoid silently interpolating an opaque line or a comment using a new binding.
    if PLACEHOLDER.search(text):
        raise ValueError("Existing cfile template placeholders cannot be safely rebound")
    original = text.splitlines(keepends=True)
    if len(original) > 10000:
        raise ValueError("Recording exceeds 10000 lines")
    lines = [_classify(line) for line in original]
    bindings, params, edits = _bindings(bindings, lines)
    view_sensitive = bool(re.search(r"(?im)^[ \t]*(?:print|movie|anim|save[ \t]+picture)\b", text))
    removed, unverified, mapping, result = [], [], [], []
    for number, (line, (kind, fields)) in enumerate(zip(original, lines, strict=True), 1):
        if kind == "view" and not view_sensitive:
            removed.append(number)
            continue
        if kind == "unverified":
            unverified.append(number)
        mapping.append(dict(source_line=number, template_line=len(result)+1, kind=kind, fields=list(fields)))
        for start, end, replacement in sorted(edits.get(number, {}).values(), reverse=True):
            line = line[:start] + replacement + line[end:]
        result.append(line)
    if not any(row["kind"] not in ("view", "comment") for row in mapping):
        raise ValueError("Recording contains no executable non-view commands")
    audit = dict(bindings=bindings, removed_view_lines=removed, unverified_lines=unverified,
                 retained=mapping, source_sha256=_digest(raw), view_sensitive=view_sensitive)
    return "".join(result), dict(type="object", properties=params, additionalProperties=False), audit


class RecordingRecipeTools:
    def record_to_recipe(
        self,
        recording: str,
        bindings: list[dict] | None = None,
        outputs: list[dict] | None = None,
        expected_counts: dict[str, StrictInt] | None = None,
    ) -> dict:
        """Import one UTF-8 GUI .cfile into a candidate keyword batch recipe. Never executes. Remove isolated view noise, preserve unknown commands verbatim as unverified. By default bind start_id and end_id of the first measure dist. Supply [] for literal replay or [{line,field,name}] with 1-based original lines and distance start_id/end_id, selection entity_id or numeric parameter value. Review template and all file effects before explicitly calling run_recipe on a trusted candidate. Native permissions apply. Includes audit and opt-in L2 test skeleton."""
        source = self.settings.input_path(recording)
        if source.suffix.lower() != ".cfile" or source.stat().st_size > 1024**2:
            raise ValueError("Expected a local .cfile up to 1 MiB")
        raw = source.read_bytes()
        template, schema, audit = _convert(raw, bindings)
        declared = output_contract(outputs)
        counts = count_contract(expected_counts)
        default = validate_parameters(schema, {})
        render_cfile(template, default)
        if source.read_bytes() != raw:
            raise ValueError("Recording changed while reading")
        directory, manifest = self.jobs.create("record_to_recipe", dict(recording=str(source),
            source_sha256=audit["source_sha256"], bindings=audit["bindings"], outputs=declared, expected_counts=counts))
        definition = dict(schema_version=1, id="recorded_" + directory.name, name="Recorded " + source.stem,
            task_id="A07", channel="cfile", template="template.cfile",
            description="Imported GUI recording. Review audit.json and all commands before trusted batch execution.",
            parameters=schema, outputs=declared, expected_counts=counts, versions_verified=[],
            contexts=["batch"], input_kind="keyword", requires_model=True, tags=["recording", "candidate"],
            execution_modes={k: dict(status="unverified", evidence="audit.json") for k in ("c_nographics", "runc")},
            l2_case="test_recording_l2.py::test_recorded_recipe")
        encoded = yaml.safe_dump(definition, sort_keys=False, allow_unicode=True).encode()
        content = template.encode()
        review = _digest(encoded + b"\0" + content)
        audit.update(review_sha256=review, template_sha256=_digest(content))
        files = {"source.cfile": raw, "template.cfile": content, "recipe.yaml": encoded,
                 "audit.json": json.dumps(audit, indent=2, ensure_ascii=False).encode(),
                 "test_recording_l2.py": L2.encode()}
        artifacts = []
        for name, data in files.items():
            path = directory / name
            path.write_bytes(data)
            if path.read_bytes() != data:
                raise ValueError("Recording artifact readback failed")
            artifacts.append(dict(path=str(path), kind=path.suffix[1:], verification="verified",
                                  sha256=_digest(data), size_bytes=len(data)))
        recipe = directory / "recipe.yaml"
        spec, reloaded, _, _ = load_recipe(recipe)
        if reloaded != template or validate_parameters(spec.parameters, {}) != default:
            raise ValueError("Generated recipe readback failed")
        result = JobResult(operation="record_to_recipe", status="succeeded", job_id=directory.name,
            stage="preparation", backend="host", scope="Converted only. Recipe execution remains unverified.",
            data=dict(recipe=str(recipe), parameters=default, bindings=audit["bindings"],
                      removed_view_lines=audit["removed_view_lines"], unverified_lines=audit["unverified_lines"],
                      review_sha256=review, executed=False, replay_status="unverified"),
            warnings=["Unknown commands retained. Review all effects before trusted replay."] if audit["unverified_lines"] else [],
            artifacts=artifacts).model_dump(mode="json", exclude={"comparison_data"})
        manifest.update(result, finished_at=now())
        atomic_json(directory / "job.json", manifest)
        return result
