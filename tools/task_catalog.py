"""I06: build-time task catalog and actual MCP registry inspection (no native launch)."""

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


class _CatalogLoader(yaml.SafeLoader):
    """Keep both source locations when a catalog field is declared twice."""

    def construct_mapping(self, node, deep=False):
        mapping = super().construct_mapping(node, deep=deep)
        if len(mapping) != len(node.value):
            marks = {}
            for key_node, _ in node.value:
                key = self.construct_object(key_node, deep=deep)
                if key in marks:
                    raise yaml.constructor.ConstructorError(
                        "first declaration", marks[key], f"duplicate key {key}", key_node.start_mark
                    )
                marks[key] = key_node.start_mark
        return mapping


def read_catalog(path=None):
    with (path or ROOT / "tasks.yaml").open(encoding="utf-8") as stream:
        return yaml.load(stream, Loader=_CatalogLoader)


def registered_tools():
    from ls_prepost_mcp.config import Settings
    from ls_prepost_mcp.server import build_server

    # Server construction has no filesystem/native side effects. Read the actual
    # full MCP registration, including knowledge tools, instead of a second list.
    server = build_server(Settings(ROOT), tool_profile="full")
    return {tool.name: tool for tool in server._tool_manager.list_tools()}


def owners(catalog, name):
    return [task for task in catalog["tasks"] if name in task["existing"]]
