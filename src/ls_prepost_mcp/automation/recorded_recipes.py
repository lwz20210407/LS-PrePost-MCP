"""A07. Convert a recording into a reviewable cfile recipe. Never execute during import."""

import hashlib
import json
import math
import re
from typing import Literal

import yaml
from pydantic import StrictInt

from ..core.contracts import JobResult
from ..core.script_parameters import PLACEHOLDER, parse_numeric_default, render_cfile
from ..jobs import atomic_json, now
from ..native import commands as nc
from ..programs import count_contract, output_contract
from .recipes import load_recipe, validate_parameters

ORIENTATIONS = frozenset(nc.VIEWS.values()) | {"isometric y", "isometric z"}
VIEWS = ORIENTATIONS | frozenset("home shad wire hide edge feat grid view ac parallel perspective rx ry rz".split())
NUMBER = r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:e[+-]?[0-9]+)?"
VIEW_NUMBERS = re.compile(rf"(?:rotang|zoom) {NUMBER}|pan {NUMBER} {NUMBER}|background {NUMBER} {NUMBER} {NUMBER}")
CAPTURE = re.compile(r"(print|movie|anim|save[ \t]+picture)\b", re.I | re.ASCII)


def _commands(line):
    """Recognize separators outside quotes without changing opaque source bytes."""
    quoted = False
    start = 0
    for pos, char in enumerate(line):
        if char == '"':
            quoted = not quoted
        elif char == ";" and not quoted:
            yield line[start:pos].strip()
            start = pos + 1
    yield line[start:].strip()


def _recording_scope(original, lines):
    """Only discard unobserved, superseded camera settings before a still capture."""
    # Unknown commands may use the current camera. Do not optimize across them.
    # A movie can record intermediate views, even between recognized commands.
    sensitive = animated = False
    removable = set()
    pending = None
    terminal = []
    for number, (raw, (kind, _)) in enumerate(zip(original, lines, strict=True), 1):
        if kind == "comment":
            continue
        text = " ".join(raw.lower().split())
        if kind == "terminal":
            terminal.append(number)
            continue
        if terminal:
            raise ValueError(f"Line {terminal[0]}: exit/quit precedes another command; review the recording")
        if kind == "view" and text in ORIENTATIONS:
            if pending is not None:
                removable.add(pending)
            pending = number
        elif kind != "view" or text not in {"wire", "shad", "edge", "feat", "hide"}:
            pending = None
        for part in _commands(raw):
            capture = CAPTURE.match(part)
            if capture:
                sensitive = True
                animated |= capture[1].lower() in {"movie", "anim"}
    if not sensitive:
        removable = {n for n, (kind, _) in enumerate(lines, 1) if kind == "view"}
    elif animated:
        removable.clear()
    return sensitive, removable, terminal


PAIR = re.compile(r"measure[ \t]+dist[ \t]+N([1-9][0-9]{0,9})[ \t]+N([1-9][0-9]{0,9})", re.I | re.ASCII)
SCALAR = re.compile(r"parameter[ \t]+[a-zA-Z][a-zA-Z0-9_]{0,63}[ \t]+"
                    r"([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[Ee][+-]?\d+)?)", re.I | re.ASCII)
PICK = re.compile(r"genselect[ \t]+[a-z]+[ \t]+add[ \t]+[a-z]+[ \t]+([1-9][0-9]{0,9})", re.I | re.ASCII)
# Native node history uses a literal /0 suffix. Bind only the ID, never a general slash expression.
HISTORY_PICK = re.compile(r"genselect[ \t]+node[ \t]+add[ \t]+node[ \t]+([1-9][0-9]{0,9})/0", re.I | re.ASCII)
RESULT = re.compile(r"(state|fringe)[ \t]+([1-9][0-9]{0,9})", re.I | re.ASCII)
PNG_ARGUMENTS = re.compile(r'"([^"\r\n]+\.[Pp][Nn][Gg])" (\w+) enlisted "([^"]+)"')

L2_TEMPLATE = '''"""Review the template and inputs before explicitly enabling native replay.

Set LSPP_RECORDING_MODEL and LSPP_REVIEWED_RECORDING_SHA256 for this run.
LSPP_RECORDING_PARAMETERS may supply a JSON object of numeric overrides.
The digest covers the recipe and template only. Review model and overrides separately.
"""
import hashlib
import json
import os
from pathlib import Path

import pytest

from ls_prepost_mcp.automation.recipes import load_recipe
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
    spec, *_ = load_recipe(recipe, review_sha256=digest)
    model = os.getenv("LSPP_RECORDING_MODEL")
    if not model or not model.strip():
        pytest.skip("Set LSPP_RECORDING_MODEL to the reviewed input model")
    service = Service(Settings.from_env())
    result = JobResult.model_validate(service.run_recipe(
        str(recipe), parameters=params, model=model, {input_mode}review_sha256=digest
    ))
    assert not result.error, result.error
    if result.status == "unverified" and not spec.outputs and not spec.expected_counts:
        # No output contract was provided. Prove native completion only, never
        # promote this run to a verified measurement or a successful export.
        assert result.job_id
        assert result.data.get("declared_contract_verified") is False
        assert result.data.get("context") == "batch" and result.data.get("language") == "cfile"
        counts = result.data.get("counts", {})
        assert isinstance(counts, dict) and set(counts) == {"nodes", "elements", "states"}
        assert all(type(value) is int and value >= 0 for value in counts.values())
        logs = [item for item in result.evidence if item.kind == "native_log"]
        assert len(logs) == 1 and logs[0].verification == "verified"
        log = Path(logs[0].path)
        raw = log.read_bytes()
        assert raw and hashlib.sha256(raw).hexdigest() == logs[0].sha256
        marker = log.with_name("complete.txt")
        assert marker.is_file()
        assert marker.read_text().split() == [str(counts[key]) for key in ("nodes", "elements", "states")]
    else:
        assert result.status == "succeeded", result.error
    assert result.backend == "lsprepost" and not result.data["native_echo"]["decoding_lossy"]
    assert not result.data["native_echo"]["errors"]
    assert result.data["recipe"]["review_sha256"] == digest
    assert all(result.data["recipe"]["parameters"][key] == value for key, value in params.items())
    # Add independent domain assertions for each parameter set before claiming L2 evidence.
'''


def _digest(raw):
    return hashlib.sha256(raw).hexdigest()


def _png_output(line):
    """Infer only the exact native builder syntax and job-local PNG names."""
    text = line.strip(" \t\r\n")
    if not text.startswith("print png "):
        return None
    match = PNG_ARGUMENTS.fullmatch(text.split(" ", 2)[2])
    if match:
        try:
            if nc.print_png(*match.groups()) == text:
                return output_contract([dict(name=match[1], kind="png")])[0]
        except ValueError:
            pass
    return None


def _classify(raw, file_type, states):
    text = raw.strip(" \t\r\n")
    command = re.sub("[ \t]+", " ", text.lower())
    if not text or text.startswith(("$", "#")) or command.split(" ", 1)[0] == "c":
        return "comment", {}
    if command in {"exit", "quit"}:
        return "terminal", {}
    if VIEW_NUMBERS.fullmatch(command):
        op, *args = command.split()
        values = [float(v) for v in args]
        if not all(math.isfinite(v) for v in values) or (op == "zoom" and values[0] <= 0):
            return "unverified", {}
        if op == "background" and not all(0 <= v <= 1 for v in values):
            return "unverified", {}
        return "view", {}
    if command in VIEWS or re.fullmatch("(showlegend|showtriad|timestamp|title toggle) [01]", command):
        return "view", {}
    if command in {"measure axes set 0", "measure scalefactor 1"}:
        return "measure_setting", {}
    offset = len(raw) - len(raw.lstrip(" \t"))
    if file_type == "d3plot":
        if command == nc.plot_fringe():
            return "plot_fringe", {}
        match = RESULT.fullmatch(text)
        if match:
            kind = match[1].lower()
            value = int(match[2])
            maximum = 9999 if kind == "fringe" else 2_000_000_000
            if value > maximum:
                return "unverified", {}
            if kind == "state" and states is not None:
                maximum = min(states, maximum)
                if value > maximum:
                    raise ValueError("Recorded state exceeds the declared state count")
            schema = dict(type="integer", minimum=1, maximum=maximum, default=value)
            return kind, {kind: (offset + match.start(2), offset + match.end(2), schema, kind)}
    for pattern, kind, names in ((PAIR, "distance", ("start_id", "end_id")),
                                 (HISTORY_PICK, "selection", ("entity_id",)),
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
                try:
                    default = parse_numeric_default(value)
                except ValueError:
                    return "unverified", {}
                schema = dict(type="number", default=default)
            else:
                if int(value) > 2_000_000_000:
                    return "unverified", {}
                schema = dict(type="integer", minimum=1, maximum=2_000_000_000, default=int(value))
            fields[name] = (offset + match.start(n), offset + match.end(n), schema, role)
        return kind, fields
    return "unverified", {}


def _bindings(bindings, lines, file_type):
    if bindings is None and file_type == "d3plot":
        # In a multi-frame recording the intended frame is ambiguous. Require
        # explicit line numbers rather than silently rebinding the first frame.
        bindings = []
        for key in ("state", "fringe"):
            matches = [n for n, (kind, _) in enumerate(lines, 1) if kind == key]
            if len(matches) == 1:
                bindings.append(dict(line=matches[0], field=key, name=key))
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


def _convert(raw, bindings, file_type="keyword", states=None):
    if file_type not in ("keyword", "d3plot"):
        raise ValueError("Recording file_type must be keyword or d3plot")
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
    lines = [_classify(line, file_type, states) for line in original]
    automatic = bindings is None
    bindings, params, edits = _bindings(bindings, lines, file_type)
    view_sensitive, removable, terminal = _recording_scope(original, lines)
    images = []
    removed, unverified, mapping, result = [], [], [], []
    for number, (line, (kind, fields)) in enumerate(zip(original, lines, strict=True), 1):
        if kind == "terminal":
            # The batch wrapper supplies exit after writing its completion marker.
            continue
        if number in removable:
            removed.append(number)
            continue
        if kind == "unverified" and (output := _png_output(line)):
            kind = "print_png"
            images.append(output)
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
    if terminal:
        audit["terminal_lines"] = terminal
    if file_type == "d3plot":
        audit.update(input_kind=file_type, recorded_images=images)
        if automatic:
            audit["ambiguous_fields"] = [name for name in ("state", "fringe")
                                         if sum(kind == name for kind, _ in lines) > 1]
    elif images:
        audit["recorded_images"] = images
    return "".join(result), dict(type="object", properties=params, additionalProperties=False), audit


class RecordingRecipeTools:
    def record_to_recipe(
        self,
        recording: str,
        bindings: list[dict] | None = None,
        outputs: list[dict] | None = None,
        expected_counts: dict[str, StrictInt] | None = None,
        file_type: Literal["keyword", "d3plot"] = "keyword",
    ) -> dict:
        """Convert a UTF-8 GUI .cfile to a batch candidate without execution. Preserve unknown lines as unverified. Remove superseded orientations before stills, preserve animation cameras and let batch handle terminal exit/quit. Default keyword binds start_id and end_id of the first measure dist. With file_type=d3plot, auto-bind a unique state and a unique fringe code. Infer distinct job-local PNG contracts for either model kind if outputs is omitted. Use bindings=[] for literal replay or [{line,field,name}] with original 1-based lines. Fields include start_id, end_id, selection entity_id, parameter value, and d3plot state or fringe. Repeat a name only for matching recorded values and kinds. Review commands, model and overrides before run_recipe with the same file_type and review_sha256. Includes audit and opt-in L2 test. Without counts or outputs the test checks native completion only."""
        source = self.settings.input_path(recording)
        if source.suffix.lower() != ".cfile" or source.stat().st_size > 1024**2:
            raise ValueError("Expected a local .cfile up to 1 MiB")
        raw = source.read_bytes()
        counts = count_contract(expected_counts)
        template, schema, audit = _convert(raw, bindings, file_type, counts.get("states"))
        images = audit.get("recorded_images", [])
        unique_images = {image["name"].casefold() for image in images}
        if outputs is None and 0 < len(images) <= 50 and len(images) == len(unique_images):
            outputs = images
        declared = output_contract(outputs)
        if any(item["name"].casefold() in unique_images and item["kind"] != "png" for item in declared):
            raise ValueError("A recorded PNG output must use the png contract")
        warnings = []
        if audit.get("terminal_lines"):
            warnings.append("Trailing exit/quit handled by the batch wrapper after completion checks.")
        if any(re.match(r"(?i)(?:runpython|runscript|openc?[ \t]+command)\b", part)
               for line, row in zip(template.splitlines(), audit["retained"], strict=True)
               if row["kind"] == "unverified" for part in _commands(line)):
            warnings.append("External scripts require declared dependencies. Review and bundle them through run_script.")
        if audit["unverified_lines"]:
            warnings.append("Unknown commands retained. Review all effects before trusted replay.")
        if audit.get("ambiguous_fields"):
            warnings.append("Set explicit line bindings for repeated commands: " + ", ".join(audit["ambiguous_fields"]))
        if any(item not in declared for item in images):
            warnings.append("Recorded images lack matching output checks. Review the declared outputs.")
        default = validate_parameters(schema, {})
        render_cfile(template, default)
        if source.read_bytes() != raw:
            raise ValueError("Recording changed while reading")
        directory, manifest = self.jobs.create("record_to_recipe", dict(recording=str(source), file_type=file_type,
            source_sha256=audit["source_sha256"], bindings=audit["bindings"], outputs=declared, expected_counts=counts))
        definition = dict(schema_version=1, id="recorded_" + directory.name, name="Recorded " + source.stem,
            task_id="A07", channel="cfile", template="template.cfile",
            description="Imported GUI recording. Review audit.json and all commands before trusted batch execution.",
            parameters=schema, outputs=declared, expected_counts=counts, versions_verified=[],
            contexts=["batch"], input_kind=file_type, requires_model=True, tags=["recording", "candidate"],
            execution_modes={k: dict(status="unverified", evidence="audit.json") for k in ("c_nographics", "runc")},
            l2_case="test_recording_l2.py::test_recorded_recipe")
        encoded = yaml.safe_dump(definition, sort_keys=False, allow_unicode=True).encode()
        content = template.encode()
        review = _digest(encoded + b"\0" + content)
        audit.update(review_sha256=review, template_sha256=_digest(content))
        input_mode = 'file_type="d3plot", ' if file_type == "d3plot" else ""
        files = {"source.cfile": raw, "template.cfile": content, "recipe.yaml": encoded,
                 "audit.json": json.dumps(audit, indent=2, ensure_ascii=False).encode(),
                 "test_recording_l2.py": L2_TEMPLATE.replace("{input_mode}", input_mode).encode()}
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
                      file_type=file_type, outputs=declared,
                      removed_view_lines=audit["removed_view_lines"], unverified_lines=audit["unverified_lines"],
                      review_sha256=review, executed=False, replay_status="unverified"),
            warnings=warnings,
            artifacts=artifacts).model_dump(mode="json", exclude={"comparison_data"})
        manifest.update(result, finished_at=now())
        atomic_json(directory / "job.json", manifest)
        return result
