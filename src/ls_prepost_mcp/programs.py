"""Explicit user-directed native programs and numeric macro templates.

Scripts run with LS-PrePost's normal permissions. This is an execution interface,
not a sandbox for untrusted downloaded code.
"""

import hashlib
import json
import math
import re
from pathlib import Path

from .core.native_log import native_errors, read_delta
from .jobs import atomic_json, check_artifact, fingerprint, now
from .native import commands as nc
from .native_results import stage
from .program_bundle import (
    capture_dependencies,
    checked_dependencies,
    identity,
    python_wrapper,
    validate_script_references,
    write_dependencies,
)
from .runner import record_batch_result, run_batch

LANGUAGES = {"command": "cfile", "cfile": "cfile", "scl": "scl", "python": "py"}
PLACEHOLDER = re.compile(r"\{\{([A-Za-z][A-Za-z0-9_]*)\}\}")
RESERVED = {
    "program.cfile",
    "program.scl",
    "program.py",
    "commands.cfile",
    "complete.scl",
    "complete.txt",
    "python-result.json",
    "bootstrap.py",
    "job.json",
    "engine-result.json",
    "input_data",
    "d3plot",
    "contract.json",
    "macro.json",
    "source.mac",
    "bound.mac",
    "cwd.py",
    "gui-python.py",
    "before.json",
    "after.json",
    "commands.json",
    "native.log",
    "stdout.log",
    "stderr.log",
    "stdout.log.raw",
    "stderr.log.raw",
    "native-session.log",
    "native-session-log.json",
    "selection.scl",
    "selection.txt",
    "visibility.txt",
    "script-model.k",
    "native-echo.log",
    "script-result.json",
    "execution.cfile",
}


def numeric_parameters(values):
    if not isinstance(values, dict) or len(values) > 100:
        raise ValueError("Expected at most 100 named numeric parameters")
    for key, value in values.items():
        if (
            not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,63}", key)
            or type(value) not in (int, float)
            or not math.isfinite(value)
        ):
            raise ValueError("Macro parameters must be finite named numbers, not code or paths")
    return values


def render(code, parameters):
    numeric_parameters(parameters)
    names = set(PLACEHOLDER.findall(code))
    if names - parameters.keys():
        raise ValueError("Missing macro parameters: " + ", ".join(sorted(names - parameters.keys())))
    return PLACEHOLDER.sub(lambda m: repr(parameters[m[1]]), code)


def output_contract(outputs):
    outputs = [] if outputs is None else outputs
    if not isinstance(outputs, list) or len(outputs) > 50:
        raise ValueError("Expected at most 50 explicit output files")
    names = set()
    for item in outputs:
        if not isinstance(item, dict) or set(item) != {"name", "kind"}:
            raise ValueError("Outputs require name and kind")
        name = item["name"]
        if (
            not isinstance(name, str)
            or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_. -]{0,100}", name)
            or name.endswith((".", " "))
            or re.fullmatch(r"(?i)(con|prn|aux|nul|com[1-9]|lpt[1-9])", name.split(".")[0].rstrip())
            or name.lower() in RESERVED
            or name.lower().startswith("lspost.")
            or name.lower() in names
        ):
            raise ValueError("Output must be a unique, non-reserved job-local filename")
        if item["kind"] not in ("keyword", "csv", "json", "text", "png", "npz"):
            raise ValueError("Unsupported output validation kind")
        names.add(name.lower())
    return outputs


def count_contract(counts):
    counts = {} if counts is None else counts
    if not isinstance(counts, dict) or set(counts) - {"nodes", "elements", "states"}:
        raise ValueError("Expected counts support nodes, elements and states")
    if any(type(v) is not int or v < 0 for v in counts.values()):
        raise ValueError("Expected counts must be nonnegative integers")
    return counts


def gui_command(command):
    if (
        not isinstance(command, str)
        or not command.strip()
        or len(command) > 8192
        or any(x in command for x in "\r\n\x00")
    ):
        raise ValueError("Provide one finite native command line")
    head = command.strip().split()[0].lower()
    if head in {
        "new",
        "exit",
        "quit",
        "t",
        "system",
        "syscall",
        "runpython",
        "runscript",
        "open",
        "openc",
        "setpythonhome",
    }:
        raise ValueError(
            "Use the dedicated session/open/program tool for lifecycle, file or script commands; host shell/config changes are excluded"
        )
    return command


class ProgramTools:
    def prepare_native_program(
        self,
        language: str,
        code: str | None = None,
        path: str | None = None,
        parameters: dict | None = None,
        outputs: list[dict] | None = None,
        expected_counts: dict | None = None,
        dependencies: list[dict] | None = None,
        macro_name: str | None = None,
        script_parameters: dict | None = None,
        macro_pick_jobs: dict[str, str] | None = None,
    ) -> dict:
        """Prepare command/cfile/SCL/application-Python or macro without execution. For language=macro select one *macro block with macro_name, bind literal parameters and optionally map (n/e/p) names to single-entity query_entities job IDs in macro_pick_jobs. Use reference geometry on one flat keyword or d3plot family in batch. Review rendered_source, source.mac, bound.mac and the execution SHA256. Interactive picks are rejected. Dependencies {path,name} are frozen. Macro execution uses compiled cfile, not native Macro/Exec."""
        if language not in {*LANGUAGES, "macro"} or (code is None) == (path is None):
            raise ValueError("Choose command/cfile/scl/python/macro and exactly one of code/path")
        if language != "macro" and macro_name is not None:
            raise ValueError("macro_name only applies to native macro source")
        if language != "macro" and macro_pick_jobs is not None:
            raise ValueError("macro_pick_jobs requires macro source")
        if script_parameters is not None:
            if language != "python" or not isinstance(script_parameters, dict):
                raise ValueError("Script parameters require a Python JSON object")
            if parameters:
                raise ValueError("Choose Python data parameters, not source interpolation")
            serialized = json.dumps(script_parameters, allow_nan=False)
            if len(serialized.encode("utf8")) > 1024 * 1024:
                raise ValueError("Python parameters exceed 1 MiB")
        source = self.settings.input_path(path) if path else None
        if source:
            if source.stat().st_size > 1024 * 1024:
                raise ValueError("Program exceeds 1 MiB")
            code = source.read_text(encoding="utf-8-sig")
        if (
            not isinstance(code, str)
            or not code.strip()
            or len(code.encode("utf8")) > 1024 * 1024
            or "\x00" in code
        ):
            raise ValueError("Expected nonempty source up to 1 MiB")
        if language == "command" and len(code.strip().splitlines()) != 1:
            raise ValueError("Use cfile for multiple command lines")
        params = parameters if language == "macro" and parameters is not None else numeric_parameters(parameters or {})
        native_macro = binding = None
        if language == "macro":
            from .macro_picks import bind_jobs, verify_domains
            from .native_macros import compile_macro, macro_parameters

            if macro_pick_jobs is not None:
                binding = bind_jobs(self, macro_pick_jobs, macro_parameters(params))
                params = {**params, **{k: v["entity_id"] for k, v in binding["picks"].items()}}
            rendered, bound_macro, native_macro = compile_macro(
                code, params, macro_name, bound_picks=macro_pick_jobs or ())
            if binding:
                verify_domains(binding, native_macro, code)
                target = ("reference d3plot geometry only. Missing keyword links remain unverified"
                          if binding["model"].get("source_kind") == "d3plot" else "the input keyword")
                native_macro["scope"] = (f"Only query-bound IDs were checked against {target}. "
                                         "Compiled cfile, no native Macro/Exec or interactive picks.")
            language = "cfile"
        elif script_parameters is not None:
            rendered = code
        else:
            rendered = render(code, params)
        outputs, counts = output_contract(outputs), count_contract(expected_counts)
        captured = capture_dependencies(self.settings, dependencies, outputs)
        graph = validate_script_references(rendered.encode("utf8"), language, captured,
                                           filename_executable=lambda: self.settings.executable)
        directory, manifest = self.jobs.create(
            "prepare_native_program", dict(language=language, parameters=params)
        )
        program = directory / ("program." + LANGUAGES[language])
        if language in ("command", "cfile"):
            nc.write_cfile(program, rendered)
        elif language == "scl":
            nc.write_scl(program, rendered)
        else:
            program.write_text(rendered, encoding="utf8")
        if native_macro is not None:
            (directory / "source.mac").write_text(code, encoding="utf8")
            (directory / "bound.mac").write_text(bound_macro, encoding="utf8")
            native_macro["source_text_sha256"] = hashlib.sha256(code.encode("utf8")).hexdigest()
        write_dependencies(directory, captured)
        contract = dict(
            language=language,
            program=program.name,
            source_sha256=hashlib.sha256(program.read_bytes()).hexdigest(),
            dependencies=[item for item, _ in captured],
            script_references=graph,
            outputs=outputs,
            expected_counts=counts,
        )
        if script_parameters is not None:
            contract["python_parameters"] = json.loads(serialized)
        if native_macro is not None:
            contract["native_macro"] = native_macro
        if binding:
            contract["macro_pick_binding"] = binding
        contract["sha256"] = identity(program.read_bytes(), contract)
        atomic_json(directory / "contract.json", contract)
        manifest.update(
            status="prepared",
            job_directory=str(directory),
            data={**contract, "rendered_source": rendered},
            artifacts=[check_artifact(program, "text")],
            finished_at=now(),
            execution_scope="Trusted user-directed native code; normal application permissions, no security sandbox",
        )
        if source:
            manifest["source"] = fingerprint(source)
        if native_macro is not None:
            manifest["artifacts"].extend(check_artifact(directory / name, "text") for name in ("source.mac", "bound.mac"))
        atomic_json(directory / "job.json", manifest)
        return manifest

    def execute_native_program(
        self,
        prepared_job_id: str,
        expected_sha256: str,
        model: str | None = None,
        file_type: str = "keyword",
        graphics: bool = False,
        session_id: str | None = None,
        capture_model: bool = False,
        inspect_selection: bool = False,
        allow_owned_output_context: bool = False,
        launch_mode: str = "c",
        private_desktop: bool = False,
    ) -> dict:
        """Execute a verified prepared source/dependency bundle. Without session_id, use an isolated native process and optional staged model; with session_id, use the current owned GUI and omit model. GUI scripts must retain its model context; keyword baseline is checkpointed, raw effects invalidate cached selections/fringes. For Windows graphics=True, private_desktop=True isolates the window on a separate desktop. Requires the prepared execution SHA256. No declared output/count contract means completed_unverified."""
        if type(private_desktop) is not bool or private_desktop and (
                session_id is not None or graphics is not True or launch_mode != "c"):
            raise ValueError("A private desktop requires explicit batch graphics")
        prepared = self.jobs.get(prepared_job_id)
        if type(capture_model) is not bool or capture_model and (file_type != "keyword" or session_id is not None):
            raise ValueError("Model capture requires an explicit keyword batch context")
        if type(inspect_selection) is not bool:
            raise ValueError("inspect_selection must be Boolean")
        if type(allow_owned_output_context) is not bool:
            raise ValueError("allow_owned_output_context must be Boolean")
        if launch_mode not in ("c", "runc") or session_id is not None and launch_mode != "c":
            raise ValueError("Choose c/runc for batch; session has no launch mode")
        if prepared["action"] != "prepare_native_program":
            raise ValueError("Expected a prepared native program")
        prepared_dir = self.jobs.root / prepared_job_id
        contract = json.loads((prepared_dir / "contract.json").read_text(encoding="utf8"))
        language = contract["language"]
        if language not in LANGUAGES or contract["program"] != "program." + LANGUAGES[language]:
            raise ValueError("Invalid program contract")
        program = prepared_dir / contract["program"]
        content = program.read_bytes()
        if identity(content, contract) != expected_sha256 or contract["sha256"] != expected_sha256:
            raise ValueError("Source changed since preparation; inspect and prepare again")
        binding = contract.get("macro_pick_binding")
        if binding:
            from .macro_picks import check_model

            if session_id is not None or not model or file_type != binding["model"].get("source_kind", "keyword"):
                raise ValueError("Macro pick jobs require their original model and file_type in batch")
            check_model(self, self.settings.input_path(model), binding["model"])
        outputs, counts = output_contract(contract["outputs"]), count_contract(contract["expected_counts"])
        if capture_model:
            if any(item["name"] == "script-model.k" for item in outputs):
                raise ValueError("script-model.k is reserved for the requested model snapshot")
            outputs = [*outputs, dict(name="script-model.k", kind="keyword")]
        captured = checked_dependencies(prepared_dir, contract)
        validate_script_references(content, language, captured, filename_executable=lambda: (
            self._session_manager().read(session_id)["executable"]["path"]
            if session_id is not None else self.settings.executable))
        if session_id is not None:
            if model is not None:
                raise ValueError("GUI programs use the current model; open it separately and omit model")
            from .gui_programs import execute_prepared

            return execute_prepared(self, session_id, prepared_job_id, expected_sha256, contract, content, captured,
                                    allow_owned_output_context=allow_owned_output_context)
        if file_type not in ("keyword", "d3plot"):
            raise ValueError("Unsupported input type")
        if file_type == "d3plot" and any(re.fullmatch(r"d3plot\d+", item["name"], re.I) for item in outputs):
            raise ValueError("Output cannot overlap a staged d3plot continuation")
        source = self.settings.input_path(model) if model else None
        if source and file_type == "keyword":
            self.settings.check_keyword_includes(source)
            if any(
                s.strip().upper().startswith("*INCLUDE")
                for s in source.read_text(errors="replace").splitlines()
            ):
                raise ValueError("Program staging requires a flattened keyword model")
        exe = self.settings.native_executable()
        directory, manifest = self.jobs.create(
            "execute_native_program",
            dict(prepared_job_id=prepared_job_id, sha256=expected_sha256, language=language),
        )
        manifest.update(
            backend="lsprepost",
            native_channel=language,
            executable=fingerprint(exe),
            job_directory=str(directory),
        )
        try:
            sources, before = (
                stage(self.settings, source, directory, file_type == "d3plot") if source else ([], [])
            )
            manifest["inputs"] = before
            if binding:
                staged_model = directory / ("d3plot" if file_type == "d3plot" else "input_data")
                check_model(self, source, binding["model"])
                check_model(self, staged_model, binding["model"], staged=True)
                manifest["macro_pick_binding"] = binding
            (directory / contract["program"]).write_bytes(content)
            write_dependencies(directory, captured)
            atomic_json(directory / "contract.json", contract)
            commands = ["new"]
            if source:
                commands.append(
                    nc.open_model("d3plot", "d3plot", openc=True) if file_type == "d3plot" else nc.open_model("input_data")
                )
            if language in ("command", "cfile"):
                commands.append(content.decode("utf8"))
            elif language == "scl":
                commands.append(nc.run_script("program.scl", "scl"))
            else:
                wrapper = python_wrapper(directory, [item["name"] for item, _ in captured], contract.get("python_parameters"))
                (directory / "bootstrap.py").write_text(wrapper, encoding="utf8")
                commands.append(nc.run_script("bootstrap.py"))
            # A preceding SCLBinoutOpen can leave the process in the input
            # directory. Write the completion marker only to this job.
            marker = nc.scl_string((directory / "complete.txt").absolute())
            nc.write_scl(directory / "complete.scl",
                "/*LS-SCRIPT*/\ndefine:\nvoid main(void){\nFILE *fp;\nInt n,e,s;\n"
                'n=SCLGetDataCenterInt("num_nodes");\ne=SCLGetDataCenterInt("num_elements");\n'
                f's=SCLGetDataCenterInt("num_states");\nfp=fopen({marker},"w");\n'
                'if(fp==NULL){return;}\n'
                'fprintf(fp,"%d %d %d\\n",n,e,s);\nfclose(fp);\n}\nmain();\n',
            )
            if capture_model:
                commands.append(nc.save_keyword("script-model.k"))
            if inspect_selection:
                nc.write_scl(directory / "selection.scl",
                    '/*LS-SCRIPT*/\ndefine:\nvoid main(void){\nInt n,k,i; Int *ids=NULL; FILE *fp;\n'
                    'n=SCLGetDataCenterInt("num_selection");\nfp=fopen("selection.txt","w");\nfprintf(fp,"%d\\n",n);\n'
                    'if(n>0 && n<=10000){ids=malloc(n*sizeof(Int)); k=SCLGetDataCenterIntArray("selection_ids",&ids,0,0);\n'
                    'if(k!=n){fprintf(fp,"ERROR\\n");}else{for(i=0;i<n;i=i+1){fprintf(fp,"%d\\n",ids[i]);}} free(ids);}\n'
                    'fclose(fp);\nn=SCLGetDataCenterInt("num_validparts");\n'
                    'fp=fopen("visibility.txt","w");fprintf(fp,"%d\\n",n);\n'
                    'if(n>0 && n<=10000){ids=malloc(n*sizeof(Int)); k=SCLGetDataCenterIntArray("validpart_ids",&ids,0,0);\n'
                    'if(k!=n){fprintf(fp,"ERROR\\n");}else{for(i=0;i<n;i=i+1){fprintf(fp,"%d %d\\n",ids[i],SCLCheckIfPartIsActiveU(ids[i]));}} free(ids);}\n'
                    'fclose(fp);\n}\nmain();\n')
                commands.append(nc.run_script("selection.scl", "scl"))
            commands += [nc.run_script("complete.scl", "scl"), "exit"]
            command_file = directory / "commands.cfile"
            nc.write_cfile(command_file, commands)
            manifest.update(status="running", started_at=now())
            atomic_json(directory / "job.json", manifest)
            options = {"private_desktop": True} if private_desktop else {}
            execution = run_batch(exe, command_file, directory, timeout=self.settings.timeout, graphics=graphics,
                                  launch_mode=launch_mode, operation=manifest["action"], **options)
            record_batch_result(execution, manifest, directory)
            if language == "python":
                reply = json.loads((directory / "python-result.json").read_text())
                if not reply.get("ok"):
                    raise RuntimeError(reply.get("error", "Embedded Python failed"))
            actual = dict(
                zip(
                    ("nodes", "elements", "states"),
                    [int(x) for x in (directory / "complete.txt").read_text().split()],
                    strict=True,
                )
            )
            if any(actual[k] != v for k, v in counts.items()):
                raise ValueError("Native model counts do not match the declared contract")
            artifacts = []
            for item in outputs:
                output = directory / item["name"]
                if output.resolve().parent != directory.resolve():
                    raise ValueError("Output escaped job directory")
                if item["kind"] == "json":
                    json.loads(output.read_text(encoding="utf8"))
                artifacts.append(check_artifact(output, item["kind"]))
            if [fingerprint(p) for p in sources] != before:
                raise RuntimeError("Original input changed during execution")
            if binding:
                check_model(self, source, binding["model"])
                check_model(self, staged_model, binding["model"], staged=True)
            checked_dependencies(directory, contract)
            manifest.update(
                status="succeeded" if outputs or counts else "completed_unverified",
                artifacts=artifacts,
                data=dict(
                    counts=actual,
                    dependency_count=len(captured),
                    bundle_sha256=expected_sha256,
                    declared_contract_verified=bool(outputs or counts),
                    scope="Completion plus declared file/count checks only; no proof of every command or physical validity",
                ),
            )
            if binding:
                manifest["data"]["macro_pick_binding"] = binding
            if inspect_selection:
                values = (directory / "selection.txt").read_text().split()
                total = int(values[0])
                selected = [int(value) for value in values[1:]] if total <= 10000 else None
                if total < 0 or selected is not None and len(selected) != total:
                    raise ValueError("Native selection readback is incomplete")
                manifest["data"]["selection"] = dict(count=total, user_ids=selected)
                values = (directory / "visibility.txt").read_text().split()
                total = int(values[0])
                flags = [int(value) for value in values[1:]] if total <= 10000 else None
                if total < 0 or flags is not None and (len(flags) != total * 2 or any(v not in (0, 1) for v in flags[1::2])):
                    raise ValueError("Native part visibility readback is incomplete")
                manifest["data"]["part_visibility"] = None if flags is None else {str(flags[i]): bool(flags[i + 1]) for i in range(0, len(flags), 2)}
        except Exception as exc:
            manifest.update(status="failed", error=dict(type=type(exc).__name__, message=str(exc)))
        manifest.update(
            finished_at=now(),
            logs=[str(p) for p in directory.glob("*.log")] + [str(p) for p in directory.glob("lspost.*")],
        )
        atomic_json(directory / "job.json", manifest)
        return manifest

    def execute_gui_command(
        self,
        session_id: str,
        command: str,
        outputs: list[dict] | None = None,
        expected_counts: dict | None = None,
        initial_node_ids: list[int] | None = None,
        capture_model: bool = False,
    ) -> dict:
        """Run one original LS-PrePost command through the owned GUI command-entry/cfile bridge. Record raw source, native inventory and explicit output checks; unspecified semantics remain unverified."""
        command, outputs, counts = (
            gui_command(command),
            output_contract(outputs),
            count_contract(expected_counts),
        )
        if type(capture_model) is not bool:
            raise ValueError("capture_model must be Boolean")
        if initial_node_ids is not None:
            if len(initial_node_ids) > 10000 or len(set(initial_node_ids)) != len(initial_node_ids):
                raise ValueError("Initial node IDs must be unique and bounded")
            for uid in initial_node_ids:
                nc.selection_add("node", uid)
        manager = self._session_manager()
        with manager.lock(session_id):
            meta = manager.read(session_id)
            if capture_model:
                if meta["model_kind"] != "keyword":
                    raise ValueError("Model capture requires a keyword session")
                outputs = [*outputs, dict(name="script-model.k", kind="keyword")]
            if meta.get("bridge_protocol", 1) < 2:
                raise ValueError("This session predates the raw-command bridge; save a checkpoint and start a new session")
            if meta["state"] == "uncertain":
                raise ValueError("Resolve/restore the uncertain session before raw commands")
            parameters = dict(command=command, expected_counts=counts, output_names=[o["name"] for o in outputs],
                              initial_node_ids=initial_node_ids, capture_model=capture_model)
            log = manager.directory(session_id) / "lspost.msg"
            offset = log.stat().st_size if log.exists() else 0
            result = manager.dispatch(
                session_id, "raw_command", parameters, artifacts=[(o["name"], o["kind"]) for o in outputs]
            )
            meta = manager.read(session_id)
            meta["dirty"] = True
            if meta.get("managed_fringe") is not None:
                meta["managed_fringe"]["status"] = "changed_by_raw_command"
            if log.exists():
                diagnostics = native_errors(read_delta(log, offset, existed=True))
                if diagnostics:
                    result.update(
                        status="failed",
                        error=dict(
                            message="Native command diagnostics reported errors", diagnostics=diagnostics
                        ),
                    )
                    meta["state"] = "uncertain"
            manager.save(session_id, meta)
            if result["status"] == "succeeded" and not outputs and not counts:
                result["status"] = "completed_unverified"
            result["verification_scope"] = (
                "Declared outputs/counts only; no inferred semantics for raw commands"
            )
            atomic_json(Path(result["job_directory"]) / "operation.json", result)
            manager.journal(
                session_id,
                dict(
                    action="execute_gui_command",
                    parameters=dict(command=command, outputs=outputs, expected_counts=counts),
                    result=result,
                ),
            )
            return result

    def create_native_macro(
        self,
        name: str,
        language: str,
        code: str,
        defaults: dict,
        outputs: list[dict] | None = None,
        expected_counts: dict | None = None,
        dependencies: list[dict] | None = None,
    ) -> dict:
        """Legacy JSON recipe alias retained through v0.6; not a native .mac interface."""
        return self._create_recipe_legacy(name, language, code, defaults, outputs, expected_counts, dependencies)

    def run_native_macro(
        self,
        path: str,
        parameters: dict | None = None,
        model: str | None = None,
        file_type: str = "keyword",
        graphics: bool = False,
        session_id: str | None = None,
    ) -> dict:
        """Legacy JSON recipe alias retained through v0.6; not a native .mac interface."""
        return self._run_recipe_legacy(path, parameters, model, file_type, graphics, session_id)
