"""A08 recipe definitions, discovery and execution; legacy names delegate here."""

import hashlib
import json
import math
import re
import warnings
from pathlib import Path
from typing import Literal

import yaml
from jsonschema import Draft202012Validator, validators
from pydantic import Field, StrictInt

from ..core.contracts import SHA256, Contract, JobResult, Text
from ..core.script_parameters import render_cfile
from ..core.script_request import ScriptOutput
from ..jobs import atomic_json, check_artifact, fingerprint, now
from ..knowledge_index import terms
from ..native.versions import profile
from ..outcomes import normalize_outcome
from ..program_bundle import capture_dependencies, checked_dependencies, relative_name, write_dependencies
from ..programs import LANGUAGES, count_contract, numeric_parameters, output_contract, render
from . import contact_check

ROOT = Path(__file__).parents[1] / "native/recipes"
ParameterValidator = validators.extend(Draft202012Validator, type_checker=Draft202012Validator.TYPE_CHECKER.redefine_many({
    "integer": lambda checker, value: type(value) is int,
    "number": lambda checker, value: type(value) is int or type(value) is float and math.isfinite(value),
}))


class Recipe(Contract):
    schema_version: Literal[1] = 1
    id: Text
    name: Text
    task_id: Text
    channel: Literal["command", "cfile", "scl", "python"]
    template: Text
    description: Text
    parameters: dict = Field(default_factory=lambda: dict(type="object",properties={},additionalProperties=False))
    outputs: list[ScriptOutput]
    expected_counts: dict[str, StrictInt] = Field(default_factory=dict)
    versions_verified: list[str] = Field(default_factory=list)
    execution_modes: dict[str, dict]
    l2_case: str | None = None
    requires_model: bool = True
    contexts: list[Literal["batch", "session"]] = Field(default_factory=lambda: ["batch"])
    tags: list[str] = Field(default_factory=list)
    input_kind: Literal["keyword", "d3plot", "any"] = "keyword"
    dependencies: list[dict] = Field(default_factory=list)


def load_recipe(path, *, review_sha256=None):
    path = Path(path).resolve(strict=True)
    if path.stat().st_size > 1024 * 1024:
        raise ValueError("Recipe exceeds 1 MiB")
    definition_bytes = path.read_bytes()
    recipe = Recipe.model_validate(yaml.safe_load(definition_bytes))
    if not re.fullmatch(r"[a-z][a-z0-9_-]{0,79}", recipe.id) or not re.fullmatch(r"[A-Z]\d{2}", recipe.task_id):
        raise ValueError("Invalid recipe or task ID")
    source = (path.parent / recipe.template).resolve(strict=True)
    if not source.is_relative_to(path.parent) or not source.is_file() or source.stat().st_size > 1024*1024:
        raise ValueError("Recipe template must be a bounded local file")
    if set(recipe.execution_modes) != {"c_nographics", "runc"}:
        raise ValueError("Recipe must declare both native batch modes")
    for entry in recipe.execution_modes.values():
        if entry.get("status") not in ("verified", "failed", "unverified") or not entry.get("evidence"):
            raise ValueError("Execution modes require explicit status and evidence")
    template_bytes = source.read_bytes()
    if review_sha256 is not None:
        # Use the bytes actually parsed/rendered below. A second read for this
        # check could validate a different candidate after a concurrent edit.
        if recipe.task_id != "A07" or recipe.channel != "cfile" or recipe.dependencies:
            raise ValueError("review_sha256 is for dependency-free recorded cfile recipes only")
        if hashlib.sha256(definition_bytes + b"\0" + template_bytes).hexdigest() != review_sha256:
            raise ValueError("Recorded recipe or template differs from the reviewed SHA-256")
    identities = {name:dict(path=str(file),size=len(content),sha256=hashlib.sha256(content).hexdigest())
                  for name,file,content in (("definition",path,definition_bytes),("template",source,template_bytes))}
    return recipe, template_bytes.decode("utf-8-sig"), path, identities


def validate_parameters(schema, values):
    if values is not None and (not isinstance(values,dict) or any(not isinstance(key,str) for key in values)):
        raise ValueError("Recipe parameters must be an object with string keys")
    if schema.get("type") != "object" or schema.get("additionalProperties") is not False:
        raise ValueError("Recipe parameter schema must forbid unknown properties")
    def local_refs(item):
        if isinstance(item, dict):
            if any(key in item and not str(item[key]).startswith("#") for key in ("$ref","$dynamicRef","$recursiveRef")):
                raise ValueError("Recipe parameter schema cannot fetch external references")
            for child in item.values():
                local_refs(child)
        elif isinstance(item, list):
            for child in item:
                local_refs(child)
    local_refs(schema)
    ParameterValidator.check_schema(schema)
    # Boolean JSON Schemas permit or forbid a property but cannot supply a default.
    parameters = {name: entry["default"] for name, entry in schema.get("properties", {}).items()
                  if isinstance(entry, dict) and "default" in entry}
    parameters.update(values or {})
    errors = sorted(ParameterValidator(schema).iter_errors(parameters), key=lambda error: str(error.path))
    if errors:
        raise ValueError("Recipe parameters: " + "; ".join(error.message for error in errors))
    json.dumps(parameters, allow_nan=False)
    return parameters


def load_legacy(path):
    path = Path(path)
    if path.stat().st_size > 1024 * 1024:
        raise ValueError("Legacy recipe exceeds 1 MiB")

    def unique(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise ValueError("Duplicate keys in legacy JSON recipe")
        return obj

    definition = json.loads(path.read_text(encoding="utf8"), object_pairs_hook=unique)
    required = {"name", "language", "code", "defaults", "outputs", "expected_counts"}
    if (not isinstance(definition, dict) or not required.issubset(definition)
            or type(definition.get("schema_version")) is not int or definition["schema_version"] != 1
            or definition.get("kind") != "native_macro"):
        raise ValueError("Unsupported legacy JSON recipe")
    numeric_parameters(definition["defaults"])
    output_contract(definition["outputs"])
    count_contract(definition["expected_counts"])
    return definition


def execute_prepared(service, prepared, model, file_type, graphics, session_id, *, action, arguments, launch_mode="c", adopt=False):
    if session_id is not None:
        if model is not None or launch_mode != "c":
            raise ValueError("Session recipes use the current model and have no batch launch mode")
        from ..gui_programs import execute_prepared as in_session
        folder = service.jobs.root / prepared["job_id"]
        contract = json.loads((folder / "contract.json").read_text(encoding="utf8"))
        return in_session(service, session_id, prepared["job_id"], prepared["data"]["sha256"], contract,
                          (folder/contract["program"]).read_bytes(), checked_dependencies(folder,contract),
                          journal_action=action,journal_parameters=arguments,allow_owned_output_context=adopt)
    if launch_mode == "c":
        return service.execute_native_program(prepared["job_id"],prepared["data"]["sha256"],model,file_type,graphics)
    return service.execute_native_program(prepared["job_id"],prepared["data"]["sha256"],model,file_type,graphics,launch_mode=launch_mode)


def _installed_launch_modes(recipe, installed):
    """Select exact file-resource observations. Never extrapolate a version or consult the aggregate."""
    version = installed.get("file_version") if installed.get("version_source") == "file_version_resource" else None
    modes = {"file_version": version}
    for launch, key in (("c", "c_nographics"), ("runc", "runc")):
        observed = recipe.execution_modes[key].get("by_version")
        state = observed.get(version) if version and isinstance(observed, dict) else None
        modes[launch] = state if state in ("verified", "failed") else "unverified"
    return modes


def _check_recipe_mode(recipe, installed, launch_mode):
    modes = _installed_launch_modes(recipe, installed)
    if launch_mode not in ("c", "runc") or modes[launch_mode] != "failed":
        return
    other = "runc" if launch_mode == "c" else "c"
    message = (f"Recipe {recipe.id} has a recorded failure for LS-PrePost file_version={modes['file_version']}, "
               f"launch_mode={launch_mode!r}. Native execution was not started.")
    if modes[other] == "verified":
        message += f" The verified alternative requires explicitly selecting launch_mode={other!r}."
    raise ValueError(message)


def _requested_yaml(path, key):
    """Recover identity for diagnostics only. Never use a damaged definition for execution."""
    if key == "recorded_" + path.parent.name:
        return True
    if not re.fullmatch(r"[a-z][a-z0-9_-]{0,79}", key):
        return False
    # A migrated folder may have any name. The sidecar retains its ID even if
    # recipe.yaml is truncated. Only inspect small local files in this folder.
    for source, field in ((path, "id"), (path.with_name("migration.json"), "recipe_id")):
        try:
            if source.resolve(strict=True) != source or not source.is_file():
                continue
            with source.open("rb") as stream:
                raw = stream.read(1024**2 + 1)
            if len(raw) > 1024**2:
                continue
            text = raw.decode("utf-8-sig")
            try:
                data = yaml.safe_load(text) if source == path else json.loads(text)
            except (yaml.YAMLError, ValueError):
                # Preserve a generated top-level ID when a later line is partial.
                if re.search(rf"(?m)^{field}:[ \t]+{re.escape(key)}[ \t]*\r?$", text):
                    return True
                continue
            if isinstance(data, dict) and data.get(field) == key:
                return True
        except (OSError, UnicodeError, RuntimeError):
            continue
    return False


def _candidate_issue(path, error, requested):
    # Parser errors may quote private input lines. Share only a workspace-relative
    # file name and error class in MCP results and logs.
    location = path.relative_to(path.parent.parent).as_posix()
    diagnosis = f"jobs/{location} ({type(error).__name__})"
    if requested:
        raise ValueError(f"Cannot read requested recipe candidate {diagnosis}") from error
    return diagnosis


class RecipeTools:
    def find_recipe(self, query: str = "", task_id: str | None = None, channel: str | None = None, limit: StrictInt = 20,
                    include_candidates: bool = False) -> list[dict]:
        """Find verified recipes or set include_candidates=true for contact: creation and other candidates. Search
        by ID, keyword, task or language. Candidates also include mesh: edits, model: keyword
        recipes, recordings and installed templates.

        To create a contact, query the exact family (e.g. automatic_single_surface), its
        *CONTACT keyword or contact: ID with include_candidates=true. These keyword candidates
        require units and a model. Pass the returned pinned reference and parameters to run_recipe.
        For a read-only native check, search for contact_check instead.

        Generated recorded_, legacy_, user-, contact:, mesh: and model: IDs/references match
        exactly with include_candidates. Pass the returned reference to run_recipe. An exact
        bundled ID query adds installed_launch_modes with c/runc evidence for the installed
        file_version only. A failed mode is blocked before launch. Installed templates/filters
        and model: host keyword recipes expose their parameter contracts. model: candidates
        provide a source-version-pinned reference, use channel=keyword/backend=keyword/L1, and
        make no native-version claim."""
        if type(limit) is not int or not 1 <= limit <= 50:
            raise ValueError("Recipe limit must be 1..50")
        if type(include_candidates) is not bool:
            raise ValueError("include_candidates must be Boolean")
        from . import contact_recipes

        key = query.strip().casefold()
        # A precise creation request must not be tokenized into loose matches
        # on "surface" and suggest unrelated native penetration checks.
        family, marker, pin = key.partition("@")
        for name, keyword in contact_recipes.RECIPES.items():
            if family in (name, keyword.casefold(), keyword.lstrip("*").casefold()):
                key = "contact:" + name + marker + pin
                break
        if key.startswith("contact:"):
            if not include_candidates:
                return []
            return [row for _, row in contact_recipes.candidates(set(), task_id, channel, exact=key)][:limit]
        if key.startswith("mesh:"):
            if not include_candidates:
                return []
            from .mesh_recipes import candidates as mesh_candidates

            return [row for _, row in mesh_candidates(set(), task_id, channel, exact=key)][:limit]
        if key.startswith("model:"):
            if not include_candidates:
                return []
            from ..model_recipes import candidates as model_candidates

            return [row for _, row in model_candidates(set(terms(query)), task_id, channel, exact_query=key)][:limit]
        # Generated IDs identify a specific recording, migration or legacy job.
        # Tokenizing one as prose would also match every other "recorded" or
        # "legacy" job, including when the requested candidate has disappeared.
        generated = re.fullmatch(r"(?:recorded_[a-f0-9]{32}|legacy_[a-f0-9]{20}|user-[a-f0-9]{32})", key)
        wanted = set(terms(query))
        hits = []
        skipped = []
        paths = list(ROOT.glob("*/recipe.yaml"))
        bundled_key = any(item.parent.name == key for item in paths)
        if include_candidates:
            paths += list(self.jobs.root.glob("*/recipe.yaml"))
        for path in sorted(paths):
            if generated and (key.startswith("user-") or (
                key.startswith("recorded_") and key != "recorded_" + path.parent.name
            )):
                continue
            try:
                recipe, _, _, _ = load_recipe(path)
            except (OSError, ValueError, yaml.YAMLError, RecursionError) as exc:
                if path.is_relative_to(ROOT):
                    raise
                # A damaged user copy cannot mask a bundled ID of the same name.
                skipped.append(_candidate_issue(path, exc, not bundled_key and _requested_yaml(path, key)))
                continue
            if generated and key != recipe.id:
                continue
            verified = path.is_relative_to(ROOT) and bool(recipe.versions_verified and recipe.l2_case)
            if not include_candidates and not verified:
                continue
            if task_id and recipe.task_id != task_id or channel and recipe.channel != channel:
                continue
            score = len(wanted & set(terms(recipe.name + " " + recipe.description + " " + " ".join(recipe.tags))))
            exact = key == recipe.id
            bundled = path.is_relative_to(ROOT)
            if exact:
                score = len(wanted) + (2 if bundled else 1)
            if wanted and not score:
                continue
            row = recipe.model_dump(mode="json")
            row.update(reference=recipe.id if path.is_relative_to(ROOT) else str(path), tier="T2" if verified else "candidate")
            if exact and bundled:
                try:
                    installed = profile(self.settings.executable)
                except (OSError, ValueError):
                    installed = {}  # Discovery is also available offline.
                row["installed_launch_modes"] = _installed_launch_modes(recipe, installed)
            hits.append((score,row))
        if include_candidates and not generated:
            from ..model_recipes import candidates as model_candidates
            from .installed_recipes import candidates
            from .mesh_recipes import candidates as mesh_candidates

            hits.extend(contact_recipes.candidates(wanted, task_id, channel))
            hits.extend(mesh_candidates(wanted, task_id, channel))
            hits.extend(model_candidates(wanted, task_id, channel))
            hits.extend(candidates(self, wanted, task_id, channel))
        if include_candidates:
            for path in sorted(self.jobs.root.glob("*/macro.json")):
                identifier = "user-" + path.parent.name
                if generated and key != identifier:
                    continue
                try:
                    definition = load_legacy(path)
                    if not isinstance(definition["name"], str) or definition["language"] not in LANGUAGES:
                        raise ValueError("Invalid legacy metadata")
                except (OSError, ValueError, KeyError, AttributeError, TypeError, OverflowError, RecursionError) as exc:
                    skipped.append(_candidate_issue(path, exc, key == identifier))
                    continue
                if task_id and task_id != "A08" or channel and channel != definition["language"]:
                    continue
                score = len(wanted & set(terms(definition["name"] + " legacy JSON template")))
                if key == identifier:
                    score = len(wanted) + 1
                if wanted and not score:
                    continue
                hits.append((score,dict(id=identifier,name=definition["name"],task_id="A08",
                                        channel=definition["language"],reference=str(path),tier="candidate",
                                        parameters=definition["defaults"],outputs=definition["outputs"],
                                        versions_verified=[],l2_case=None)))
        rows = [row for _,row in sorted(hits,key=lambda item:(-item[0],item[1]["id"]))[:limit]]
        if skipped:
            message = f"Skipped {len(skipped)} unreadable workspace recipe(s). " + " | ".join(skipped[:5])
            if not rows:
                # An empty list would incorrectly suggest that every candidate was searched.
                raise ValueError("Recipe search is incomplete. " + message)
            warnings.warn(message, RuntimeWarning, stacklevel=2)
            rows[0] = dict(rows[0], discovery_warnings=[message])
        return rows

    def run_recipe(self, recipe: str, parameters: dict | None = None, model: str | None = None,
                   file_type: Literal["keyword", "d3plot"] = "keyword", session_id: str | None = None,
                   launch_mode: Literal["c", "runc"] = "c", review_sha256: SHA256 | None = None) -> dict:
        """Validate and run a bundled ID, authorized YAML/JSON path, installed: reference, model: host recipe or pinned mesh: or contact: edit. mesh: requires explicit units and IDs and runs on a keyword copy. For a trusted record_to_recipe candidate, pass review_sha256 after reviewing the YAML and cfile to reject changes before execution. The digest does not cover the model or supplied parameters. Batch mode rejects an exact recorded bundled recipe failure without switching launch modes. Use a discovered model:id@hash to pin its contract; a bare model:id explicitly selects latest. model: requires explicit units/IDs and a keyword model, rejects sessions/runc/d3plot, and submits one atomic edit_keywords transaction without native execution. Installed templates take values, required units and Boolean native_check (default false); filters require a keyword model and no parameters. Return JobResult with source identity and verification scope."""
        if review_sha256 is not None and (not isinstance(recipe, str) or recipe.startswith(("model:", "installed:"))
                                          or Path(recipe).suffix.lower() not in (".yaml", ".yml")):
            raise ValueError("review_sha256 requires a recorded recipe YAML path")
        if isinstance(recipe, str) and recipe.startswith("contact:"):
            from .contact_recipes import run as run_contact_recipe

            return run_contact_recipe(self, recipe, parameters, model, file_type, session_id, launch_mode)
        if isinstance(recipe, str) and recipe.startswith("mesh:"):
            from .mesh_recipes import run as run_mesh_recipe

            return run_mesh_recipe(self, recipe, parameters, model, file_type, session_id, launch_mode)
        if isinstance(recipe, str) and recipe.startswith("model:"):
            from ..model_recipes import run as run_model_recipe

            return run_model_recipe(self, recipe, parameters, model, file_type, session_id, launch_mode)
        if recipe.startswith("installed:"):
            from .installed_recipes import run

            return run(self, recipe, parameters, model, file_type, session_id, launch_mode)
        bundled = bool(re.fullmatch(r"[a-z][a-z0-9_-]{0,79}", recipe)) and (ROOT/recipe/"recipe.yaml").is_file()
        if recipe in contact_check.FAMILIES and not bundled:
            raise ValueError("Bundled Contact Check definition is unavailable")
        path = ROOT/recipe/"recipe.yaml" if bundled else self.settings.input_path(recipe)
        if path.suffix.lower() == ".json":
            result = self._run_recipe_legacy(str(path),parameters,model,file_type,False,session_id,launch_mode)
            result.setdefault("data",{})["recipe"] = dict(origin="legacy_json",tier="candidate",
                                                           source=result["macro_source"],parameters=result["recipe_parameters"])
            outcome = normalize_outcome("run_recipe", result)
            return outcome.model_dump(mode="json",exclude={"comparison_data"})
        spec, code, source, identities = load_recipe(path, review_sha256=review_sha256)
        context = "session" if session_id else "batch"
        if context not in spec.contexts or spec.requires_model and context=="batch" and model is None:
            raise ValueError("Recipe needs a supported context and explicit model")
        actual_kind = self._session_manager().read(session_id)["model_kind"] if session_id else file_type
        if spec.input_kind != "any" and actual_kind != spec.input_kind:
            raise ValueError("Recipe has not been verified for this model kind")
        values = validate_parameters(spec.parameters,parameters)
        if context == "batch" and (bundled or source.is_relative_to(ROOT)):
            _check_recipe_mode(spec, profile(self.settings.executable), launch_mode)
        before = identities["definition"]
        template_identity = identities["template"]["sha256"]
        trusted = bundled and recipe == spec.id and source == ROOT / recipe / "recipe.yaml"
        if bundled and (recipe in contact_check.FAMILIES or spec.id in contact_check.FAMILIES):
            if (not trusted or source.resolve(strict=True) != source or spec.task_id != "P06"
                    or spec.channel != "cfile" or spec.input_kind != "keyword" or spec.contexts != ["batch"]
                    or not spec.requires_model or spec.outputs or spec.dependencies
                    or Path(identities["template"]["path"]) != source.parent / "template.cfile"):
                raise ValueError("Bundled Contact Check identity or execution contract mismatch")
        audit = None
        if trusted and recipe == "model_audit":
            from .model_audit import prepare as prepare_audit

            audit = prepare_audit(self, model, values, code)
        if spec.channel == "cfile":
            rendered = render_cfile(code, {} if audit is not None else values)
        elif spec.channel in ("command", "scl"):
            rendered = render(code, numeric_parameters(values))
        else:
            rendered = code
        dependencies=[]
        for item in spec.dependencies:
            if set(item) not in ({"path","name"}, {"path","name","sha256"}):
                raise ValueError("Recipe dependencies require path and name")
            if "sha256" in item:
                relative_name(item["path"])
                if not isinstance(item["sha256"], str) or not re.fullmatch(r"[0-9a-f]{64}", item["sha256"]):
                    raise ValueError("Recipe dependency sha256 must be a lowercase hexadecimal digest")
            dependency=(source.parent/item["path"]).resolve(strict=True)
            if not dependency.is_relative_to(source.parent):
                raise ValueError("Recipe dependency escaped its directory")
            dependencies.append({**item, "path":str(dependency)})
        if trusted and recipe in contact_check.FAMILIES:
            result = contact_check.run(self, recipe, model, values, rendered, launch_mode)
        else:
            result = self.run_script(spec.channel, rendered, context=context, session_id=session_id, model=model,
                                     file_type=file_type, outputs=[item.model_dump() for item in spec.outputs],
                                     expected_counts=spec.expected_counts, parameters=values if spec.channel=="python" else None,
                                     launch_mode=launch_mode, dependencies=dependencies)
        try:
            unchanged = True
            for identity in identities.values():
                current = fingerprint(Path(identity["path"]))
                unchanged = unchanged and all(current[key] == value for key,value in identity.items())
        except OSError:
            unchanged = False
        if not unchanged:
            result.update(status="failed",error=dict(message="Recipe definition changed during execution"))
        result["operation"] = "run_recipe"
        outcome = JobResult.model_validate(result)
        data = dict(outcome.data,recipe=dict(id=spec.id,source=before,parameters=values,
                    template_sha256=template_identity,
                    versions_verified=spec.versions_verified,execution_modes=spec.execution_modes,
                    installed_profile=profile(self.settings.executable),origin="bundled" if bundled else "user_definition_unverified"))
        if review_sha256 is not None:
            data["recipe"]["review_sha256"] = review_sha256
        outcome = JobResult(**{**outcome.model_dump(exclude={"comparison_data"}),"data":data})
        if trusted and recipe in ("keyword_check", "model_audit"):
            from .keyword_check import interpret

            outcome = interpret(self, outcome, model)
            if audit is not None:
                from .model_audit import merge

                outcome = merge(audit, outcome)
        if outcome.evidence:
            directory = Path(outcome.evidence[-1].path).parent
            atomic_json(directory/"recipe-result.json",outcome.model_dump(mode="json"))
        return outcome.model_dump(mode="json")

    def _create_recipe_legacy(self,name,language,code,defaults,outputs=None,expected_counts=None,dependencies=None):
        if not isinstance(name,str) or not name.strip() or len(name)>120 or language not in LANGUAGES:
            raise ValueError("Invalid macro name/language")
        if not isinstance(code,str) or not code.strip() or len(code.encode("utf8"))>1024*1024 or "\x00" in code:
            raise ValueError("Expected nonempty source up to 1 MiB")
        render(code,numeric_parameters(defaults))
        definition=dict(schema_version=1,kind="native_macro",name=name,language=language,code=code,defaults=defaults,
                        outputs=output_contract(outputs),expected_counts=count_contract(expected_counts))
        directory,manifest=self.jobs.create("create_native_macro",dict(name=name,language=language))
        captured=capture_dependencies(self.settings,dependencies,definition["outputs"])
        write_dependencies(directory/"assets",captured)
        definition["dependencies"]=[item for item,_ in captured]
        atomic_json(directory/"macro.json",definition)
        manifest.update(status="succeeded",job_directory=str(directory),artifacts=[check_artifact(directory/"macro.json","json")],finished_at=now())
        atomic_json(directory/"job.json",manifest)
        return manifest

    def _run_recipe_legacy(self,path,parameters=None,model=None,file_type="keyword",graphics=False,session_id=None,launch_mode="c"):
        source=self.settings.input_path(path)
        source_identity=fingerprint(source)
        definition=load_legacy(source)
        if fingerprint(source) != source_identity:
            raise ValueError("Legacy recipe changed while it was read")
        if isinstance(parameters, dict) and not all(isinstance(name, str) for name in parameters):
            raise ValueError("Legacy parameter names must be strings")
        parameters = numeric_parameters({} if parameters is None else parameters)
        if set(parameters)-definition["defaults"].keys():
            raise ValueError("Unknown macro parameters")
        checked_dependencies(source.parent/"assets",definition)
        prepared=self.prepare_native_program(definition["language"],code=definition["code"],
            parameters={**definition["defaults"],**parameters},outputs=definition["outputs"],expected_counts=definition["expected_counts"],
            dependencies=[dict(path=str(source.parent/"assets"/item["name"]),name=item["name"]) for item in definition.get("dependencies",[])])
        expected={item["name"]:(item["sha256"],item["size"]) for item in definition.get("dependencies",[])}
        actual={item["name"]:(item["sha256"],item["size"]) for item in prepared["data"].get("dependencies",[])}
        if expected != actual:
            raise ValueError("Legacy recipe dependencies changed while staging")
        result=execute_prepared(self,prepared,model,file_type,graphics,session_id,action="run_native_macro",arguments=dict(path=path,parameters=parameters),launch_mode=launch_mode)
        result["macro_source"]=source_identity
        result["recipe_parameters"]={**definition["defaults"],**parameters}
        try:
            unchanged=fingerprint(source)==source_identity
        except OSError:
            unchanged=False
        if not unchanged:
            result.update(status="failed",error=dict(message="Legacy recipe changed during execution",previous=result.get("error")))
        atomic_json(Path(result["job_directory"])/"job.json",result)
        return result
