"""Standard MCP stdio entrypoint; service construction has no native side effects."""
import os

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.utilities.func_metadata import FuncMetadata

from . import knowledge
from .compact_server import CompactTools
from .config import Settings
from .knowledge_mcp import reference_tool
from .operation_registry import (
    KNOWLEDGE_TOOLS,
    MIGRATION_META_NAMESPACE,
    bind_alias,
    migration_description,
    migration_metadata,
)
from .registry import SERVICE_TOOLS
from .service import Service


class _ExplicitMetadata(FuncMetadata):
    def pre_parse_json(self, data):
        # Preserve explicit JSON argument values: "null" must not become None,
        # and JSON-encoded strings must not be silently coerced into lists/dicts.
        return data


class _CompatibilityMetadata(FuncMetadata):
    def pre_parse_json(self, data):
        # Keep the legacy schema and FastMCP's conversion of known inputs
        # (e.g. JSON-encoded lists). Never discard safety options such as
        # dry_run or native_contact when the alias has no such parameter.
        accepted = {field.alias or key for key, field in self.arg_model.model_fields.items()}
        unknown = data.keys() - accepted
        if unknown:
            raise ValueError(f"Unknown compatibility arguments: {sorted(unknown)}")
        return super().pre_parse_json(data)


def _enforce_explicit_contract(server: FastMCP, name: str, *, compatibility_alias: bool = False) -> None:
    """Reject unknown fields in all profiles. Canonical arguments also prohibit type coercion."""
    tool = server._tool_manager.get_tool(name)
    if compatibility_alias:
        tool.fn_metadata = _CompatibilityMetadata(**tool.fn_metadata.model_dump())
        return
    model = tool.fn_metadata.arg_model
    model.model_config["extra"] = "forbid"
    model.model_config["strict"] = True
    model.model_rebuild(force=True)
    tool.parameters = model.model_json_schema(by_alias=True)
    tool.fn_metadata = _ExplicitMetadata(**tool.fn_metadata.model_dump())


def build_server(settings: Settings | None = None, tool_profile: str | None = None) -> FastMCP:
    profile = tool_profile or os.environ.get("LSPP_TOOL_PROFILE", "full")
    if profile not in ("full", "compact"):
        raise ValueError("LSPP_TOOL_PROFILE must be full or compact")
    service = Service(settings or Settings.from_env())
    server = FastMCP("LS-PrePost-MCP")
    if profile == "compact":
        compact = CompactTools(service)
        for name in ("lspp_find_operations", "lspp_describe_operation", "lspp_run_operation"):
            function = getattr(compact, name)
            server.tool(name=name)(reference_tool(function) if name == "lspp_run_operation" else function)
            _enforce_explicit_contract(server, name)
        return server
    for name in SERVICE_TOOLS:
        function = bind_alias(getattr(service, name), name)
        metadata = migration_metadata(name)
        server.tool(name=name, description=migration_description(function, name),
                    meta={MIGRATION_META_NAMESPACE: metadata})(function)
        _enforce_explicit_contract(server, name, compatibility_alias=metadata["compatibility_alias"])
    for name in KNOWLEDGE_TOOLS:
        function = bind_alias(getattr(knowledge, name), name)
        metadata = migration_metadata(name)
        server.tool(name=name, description=migration_description(function, name),
                    meta={MIGRATION_META_NAMESPACE: metadata})(reference_tool(function))
        _enforce_explicit_contract(server, name, compatibility_alias=metadata["compatibility_alias"])
    return server


def main():
    build_server().run(transport="stdio")


if __name__ == "__main__":
    main()
