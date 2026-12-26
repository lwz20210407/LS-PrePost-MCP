"""Strict script requests; no I02 contract fields are changed."""

from typing import Literal

from pydantic import Field, StrictInt, model_validator

from .contracts import Contract, Ids, Text


class ScriptOutput(Contract):
    name: Text
    kind: Literal["keyword", "csv", "json", "text", "png", "npz"]


class ScriptDependency(Contract):
    path: Text
    name: Text


class ScriptRequest(Contract):
    language: Literal["command", "cfile", "scl", "python", "macro"]
    code: Text
    context: Literal["batch", "session"] = "batch"
    session_id: str | None = None
    model: str | None = None
    file_type: Literal["keyword", "d3plot"] = "keyword"
    outputs: list[ScriptOutput] = Field(default_factory=list)
    expected_counts: dict[str, StrictInt] = Field(default_factory=dict)
    capture_model: bool = False
    initial_node_ids: Ids | None = None
    parameters: dict = Field(default_factory=dict)
    dependencies: list[ScriptDependency] = Field(default_factory=list)
    launch_mode: Literal["c", "runc"] = "c"
    macro_name: Text | None = None
    macro_pick_jobs: dict[Text, Text] | None = None

    @model_validator(mode="after")
    def execution_context(self):
        if self.context == "batch" and self.session_id is not None:
            raise ValueError("Batch context cannot consume a session_id")
        if self.context == "session" and (not self.session_id or self.model is not None):
            raise ValueError("Session context requires session_id and uses its current model")
        if self.context == "session" and self.launch_mode != "c":
            raise ValueError("Session scripts do not have a batch launch mode")
        if self.initial_node_ids is not None and (len(self.initial_node_ids) > 10000 or len(set(self.initial_node_ids)) != len(self.initial_node_ids)):
            raise ValueError("Initial node selection requires at most 10000 unique user IDs")
        if len(self.code.encode("utf8")) > 1024 * 1024 or "\x00" in self.code:
            raise ValueError("Script requires nonempty source up to 1 MiB")
        if self.language == "macro":
            if self.initial_node_ids is not None or self.capture_model:
                raise ValueError("Macro declares its own selections and output commands")
            if self.macro_pick_jobs is not None and (
                self.context != "batch" or not self.model or self.file_type != "keyword"
            ):
                raise ValueError("Macro pick jobs require their original keyword model in batch")
            return self
        if self.macro_name is not None or self.macro_pick_jobs is not None:
            raise ValueError("macro_name and macro_pick_jobs require macro source")
        if self.language == "python":
            if self.initial_node_ids is not None or self.capture_model:
                raise ValueError("Python declares its own selection and output commands")
            return self
        if self.dependencies and self.language == "command":
            raise ValueError("Dependency bundles require cfile, SCL or Python")
        if self.language == "cfile":
            if self.initial_node_ids is not None or self.capture_model:
                raise ValueError("Cfile declares its own selection and output commands")
            return self
        if self.language == "scl":
            if self.parameters or self.initial_node_ids is not None or self.capture_model:
                raise ValueError("SCL declares its own data and outputs")
            return self
        if self.parameters:
            raise ValueError("Parameter interpolation is available for cfile")
        if any(c in self.code for c in "\r\n;"):
            raise ValueError("Command requires one nonempty native line")
        tokens = self.code.lower().split()
        if not tokens:
            raise ValueError("Command requires one nonempty native line")
        head = tokens[0]
        if head in {"exit", "quit", "new", "system", "runpython", "runscript"}:
            raise ValueError("Use the dedicated lifecycle or script-language interface")
        if tokens[:2] in (["openc", "command"], ["open", "command"]):
            raise ValueError("Use the cfile language for command streams")
        return self
