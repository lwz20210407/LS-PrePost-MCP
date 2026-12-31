"""A05. Output filenames can coincide with native syntax on a GUI command line."""

import pytest

from ls_prepost_mcp.native.commands import bind_output_paths


@pytest.mark.parametrize("line", [
    "genselect target node",
    "genselect node add node 11",
    "measure dist N11 N23",
    "parameter path node",
    "C\tcomment node",
    "$ save keyword node",
    "open keyword node",
    "node",
])
def test_output_declaration_does_not_rewrite_commands_or_readers(line):
    assert bind_output_paths(line, ["node", "genselect", "N11", "11"], "/job") == line


@pytest.mark.parametrize("line,expected", [
    ('parameter dst "node"', 'parameter dst "/job/node"'),
    ('save keyword node', 'save keyword "/job/node"'),
    ('save keyword keyword', 'save keyword "/job/keyword"'),
    ('print png "node" opaque enlisted "OGL1x1"', 'print png "/job/node" opaque enlisted "OGL1x1"'),
    ('xyplot 1 savefile xypair node 1 all', 'xyplot 1 savefile xypair "/job/node" 1 all'),
    ('genselect target node; save keyword node;', 'genselect target node; save keyword "/job/node";'),
    ('save keyword "other;node";save keyword node', 'save keyword "other;node";save keyword "/job/node"'),
])
def test_bind_only_the_output_argument_preserving_all_other_bytes(line, expected):
    names = ["node", "keyword", "print", "save", "opaque", "png", "enlisted", "OGL1x1", "1", "all", "xypair"]
    assert bind_output_paths(line, names, "/job") == expected
