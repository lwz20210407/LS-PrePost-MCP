"""I03 grammar goldens, rejection cases and embedded bundle compatibility."""

import ast
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from ls_prepost_mcp.native import commands as nc
from ls_prepost_mcp.native import versions as nv
from ls_prepost_mcp.native.bundle import stage_bridge


@pytest.mark.parametrize("builder,args,expected", [
    (nc.selection, ("clear",), "genselect clear"),
    (nc.selection, ("whole",), "genselect whole"),
    (nc.selection, ("adjacent",), "genselect adjacent"),
    (nc.selection, ("reverse",), "genselect reverse"),
    (nc.selection_target, ("node",), "genselect target node"),
    (nc.selection_target, ("element",), "genselect target element"),
    (nc.selection_add, ("node", 91), "genselect node add node 91"),
    (nc.selection_add, ("shell", 305), "genselect shell add shell 305"),
    (nc.selection_add, ("shell", 7, "part"), "genselect shell add part 7"),
    (nc.selection_buffer, ("save", 0), "genselect save 0"),
    (nc.selection_buffer, ("load", 2), "genselect load 2"),
    (nc.selection_transfer, (0,), "genselect transfer 0"),
    (nc.selection_propagation, (True,), "genselect propagate on"),
    (nc.selection_propagation, (False, True), "genselect propagate adaptive off"),
    (nc.selection_surface, (False,), "genselect 3dsurf off"),
    (nc.feature_angle, (45.0,), "genselect propagate featang 45.0"),
    (nc.animation, ("stop",), "anim stop"),
    (nc.animation, ("first", 1), "anim first 1"),
    (nc.animation, ("last", 3), "anim last 3"),
    (nc.animation, ("incr", 2), "anim incr 2"),
    (nc.animation, ("forward",), "anim forward"),
    (nc.animation, ("backward",), "anim backward"),
    (nc.animation, ("cycle",), "anim cycle"),
    (nc.animation, ("start",), "anim start"),
    (nc.state, (3,), "state 3"),
    (nc.fringe, (9,), "fringe 9"),
    (nc.plot_fringe, (), "pfringe"),
    (nc.averaging, ("minmax",), "range avgfrng minmax"),
    (nc.averaging, ("nodal",), "range avgfrng node"),
    (nc.averaging, ("none",), "range avgfrng none"),
    (nc.reverse_signs, (False,), "range reversesigns off"),
    (nc.fringe_bounds, (-1.25, 2.5), "range userdef -1.25 2.5;"),
])
def test_native_command_goldens(builder, args, expected):
    assert builder(*args) == expected


@pytest.mark.parametrize("builder,args", [
    (nc.selection_target, ("node\nexit",)),
    (nc.selection_target, ("node/0",)),
    (nc.selection_add, ("node", True)),
    (nc.selection_add, ("node", "11")),
    (nc.selection_add, ("node", 0)),
    (nc.selection_add, ("node", 11, "shell")),
    (nc.selection_buffer, ("load", -1)),
    (nc.selection_buffer, ("load", 10)),
    (nc.selection_buffer, ("save", True)),
    (nc.selection_propagation, ("off",)),
    (nc.feature_angle, (float("nan"),)),
    (nc.feature_angle, (181,)),
    (nc.animation, ("last", 0)),
    (nc.animation, ("stop", 1)),
    (nc.animation, ("forward\nexit",)),
    (nc.state, (False,)),
    (nc.fringe, (1.0,)),
    (nc.averaging, ("minmax;exit",)),
    (nc.fringe_bounds, (0, float("inf"))),
    (nc.fringe_bounds, (2, 1)),
])
def test_command_rejects_ambiguous_or_injectable_arguments(builder, args):
    with pytest.raises(ValueError):
        builder(*args)


def _command_literals(tree):
    # Reassemble f-strings so dynamic fringe codes / plot IDs cannot evade the
    # same check that covers literals, concatenation and .format() templates.
    pattern = re.compile(r"(?:^|[\n;])[ \t]*(?:genselect\s|anim\s|fringe\s|pfringe(?:$|[\n;])|range\s+(?:avgfrng|reversesigns|userdef)\s|open(?:c)?\s+(?:keyword|d3plot|command|xydata)\s|print\s+png\s|movie\s+MP4/H264\s|runpython\s|runscript\s|save\s+keyword\s|import\s+keyword\s|(?:xyplot\s+(?:\d+|\{[^}]*\})\s+)?savefile\s+xypair\s|modelcheck\s+writetofile\s)")
    parser_tokens = {id(node) for call in ast.walk(tree) if isinstance(call, ast.Call)
                     and isinstance(call.func, ast.Attribute) and call.func.attr in ("startswith", "endswith")
                     for arg in call.args for node in ast.walk(arg)}
    docstrings = {id(scope.body[0].value) for scope in ast.walk(tree)
                  if isinstance(scope, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
                  and scope.body and isinstance(scope.body[0], ast.Expr)
                  and isinstance(scope.body[0].value, ast.Constant)
                  and isinstance(scope.body[0].value.value, str)}
    for node in ast.walk(tree):
        if id(node) in parser_tokens | docstrings:
            continue
        if isinstance(node, ast.JoinedStr):
            value = "".join(part.value if isinstance(part, ast.Constant) else "{}" for part in node.values)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            value = node.value
        else:
            continue
        if pattern.search(value):
            yield node.lineno


@pytest.mark.parametrize("source", [
    'command = f"fringe {code}"',
    'command = "fringe " + str(code)',
    'command = f"xyplot {plot} savefile xypair {path} 1 all"',
    'command = "xyplot {} savefile xypair {} 1 all".format(plot, path)',
    'command = "top; anim stop"',
    'command = "top\\n  genselect clear"',
    'command = "  modelcheck writetofile " + path',
])
def test_command_guard_detects_dynamic_and_multiline_generation(source):
    assert list(_command_literals(ast.parse(source)))


def test_command_guard_allows_documentation_and_parser_prefixes():
    source = '\"\"\"fringe code documentation\"\"\"\nmatched = text.startswith(("fringe ", "anim "))'
    assert not list(_command_literals(ast.parse(source)))


SHELL_TEMPLATE = Path(nc.__file__).parent / "recipes/shell_patch/template.py"


def _shell_command_block():
    # No package imports are available in a standalone embedded recipe.
    # Render this one data block from the same builders that the host uses.
    def uid(kind):
        text = nc.selection_add(kind, 98765432)
        assert text.endswith(" 98765432")
        return text.removesuffix("98765432") + "%d"

    commands = {
        "clear": nc.selection("clear"),
        "shell": nc.selection_target("shell"),
        "node": nc.selection_target("node"),
        "add_shell": uid("shell"),
        "add_node": uid("node"),
        "import": nc.import_keyword("layer.k"),
        "save": nc.save_keyword("edited.k"),
    }
    literals = {k: repr(v) if '"' in v else json.dumps(v) for k, v in commands.items()}
    return "COMMANDS = {\n" + "".join(f'    "{k}": {v},\n' for k, v in literals.items()) + "}"


def _checked_source(source, text):
    tree = ast.parse(text)
    if source != SHELL_TEMPLATE:
        return tree
    tables = [n for n in tree.body if isinstance(n, ast.Assign) and len(n.targets) == 1
              and isinstance(n.targets[0], ast.Name) and n.targets[0].id == "COMMANDS"]
    assert len(tables) == 1
    table = tables[0]
    assert ast.get_source_segment(text, table) == _shell_command_block()
    known = ast.literal_eval(table.value)
    tree.body.remove(table)
    parents = {node: parent for parent in ast.walk(tree) for node in ast.iter_child_nodes(parent)}
    for item in ast.walk(tree):
        if not isinstance(item, ast.Name) or item.id != "COMMANDS":
            continue
        lookup = parents[item]
        assert isinstance(lookup, ast.Subscript) and isinstance(lookup.ctx, ast.Load)
        assert isinstance(lookup.slice, ast.Constant) and lookup.slice.value in known
        call = parents[lookup]
        if lookup.slice.value in ("add_node", "add_shell"):
            assert isinstance(call, ast.BinOp) and isinstance(call.op, ast.Mod)
            assert isinstance(call.right, ast.Name) and call.right.id == {"add_shell": "eid", "add_node": "n"}[lookup.slice.value]
            call = parents[call]
        assert isinstance(call, ast.Call) and len(call.args) == 1 and not call.keywords
        assert isinstance(call.func, ast.Attribute) and call.func.attr == "execute_command"
        assert isinstance(call.func.value, ast.Name) and call.func.value.id == "lp"
    return tree


def test_generated_shell_block_cannot_hide_commands_or_be_reused(tmp_path):
    text = SHELL_TEMPLATE.read_text(encoding="utf8")
    assert list(_command_literals(_checked_source(tmp_path / "template.py", text)))
    assert list(_command_literals(_checked_source(SHELL_TEMPLATE, text + '\ncmd = "genselect whole"')))
    for altered in (text.replace("genselect clear", "genselect whole"), text + "\n" + _shell_command_block(),
                    text + '\nCOMMANDS["clear"] = "exit"', text + "\nvalue = COMMANDS[key]",
                    text.replace('COMMANDS["add_node"] % n', 'COMMANDS["add_node"] % params["id"]')):
        assert altered != text
        with pytest.raises(AssertionError):
            _checked_source(SHELL_TEMPLATE, altered)


def test_command_grammar_is_not_reintroduced_in_domain_modules():
    root = Path(nc.__file__).parents[1]
    offenders = []
    for source in root.rglob("*.py"):
        if source == Path(nc.__file__) or source.name == "recording_compiler.py":
            continue  # The recorder parses grammar, it does not generate commands.
        tree = _checked_source(source, source.read_text(encoding="utf8"))
        offenders.extend((source.name, line) for line in _command_literals(tree))
    assert offenders == []


@pytest.mark.parametrize("path", ["job with spaces/model.k", "目录/模型.k", r"C:\目录 空格\模型.k"])
def test_path_builders_have_one_quoted_grammar(path, tmp_path):
    quoted = '"' + path.replace("\\", "/") + '"'
    assert nc.quoted_path(path) == quoted
    assert nc.quoted_path(path, "native") == '"' + path + '"'
    assert nc.open_model(path) == "open keyword " + quoted
    assert nc.open_model(path, "d3plot", openc=True) == "openc d3plot " + quoted
    assert nc.save_keyword(path) == "save keyword " + quoted
    assert nc.import_keyword(path) == "import keyword " + quoted
    assert nc.open_xydata(path) == "open xydata " + quoted
    assert nc.save_xypair(path, 3) == "xyplot 3 savefile xypair " + quoted + " 1 all"
    assert nc.modelcheck_report(path) == "modelcheck writetofile " + quoted
    assert nc.print_png(path) == "print png " + quoted + ' opaque enlisted "OGL1x1"'
    assert nc.movie(path, 640, 480, 5) == 'movie MP4/H264 640x480 "' + path + '" 5'
    assert nc.run_script(path, "scl") == 'runscript "' + path + '"'
    assert nc.run_script(path, "python") == "runpython " + quoted
    assert nc.run_script(path, "cfile") == "openc command " + quoted + " nodialog"
    target = tmp_path / "commands.cfile"
    nc.write_cfile(target, [nc.open_model(path), "exit"])
    assert target.read_bytes() == (nc.open_model(path)+"\nexit\n").encode("utf8")


@pytest.mark.parametrize("path", ['semi;colon.k', 'a"quote.k', "a\nexit", "a\rname", "a\x00name", "a\tname"])
def test_every_path_builder_rejects_ambiguous_characters(path):
    calls = [lambda: nc.quoted_path(path), lambda: nc.open_model(path), lambda: nc.save_keyword(path),
             lambda: nc.print_png(path), lambda: nc.movie(path,640,480,5),
             lambda: nc.run_script(path,"scl"), lambda: nc.run_script(path,"python"), lambda: nc.run_script(path,"cfile"),
             lambda: nc.import_keyword(path), lambda: nc.open_xydata(path), lambda: nc.save_xypair(path),
             lambda: nc.modelcheck_report(path)]
    for call in calls:
        with pytest.raises(ValueError):
            call()


def test_generated_cfile_writes_use_the_shared_encoding_writer():
    root = Path(nc.__file__).parents[1]
    offenders = []
    for source in root.rglob("*.py"):
        if source == Path(nc.__file__):
            continue
        for call in ast.walk(ast.parse(source.read_text(encoding="utf8"))):
            if not isinstance(call, ast.Call) or not isinstance(call.func, ast.Attribute) or call.func.attr != "write_text":
                continue
            destination = ast.unparse(call.func.value)
            if ".cfile" in destination or destination in {"cfile", "command_file", "close_script", "commands"}:
                offenders.append((source.name, call.lineno))
    assert not offenders


def test_generated_scl_writers_use_shared_encoding():
    root = Path(nc.__file__).parents[1]
    offenders = []
    for source in root.rglob("*.py"):
        if source == Path(nc.__file__):
            continue
        tree = ast.parse(source.read_text(encoding="utf8"))
        for scope in ast.walk(tree):
            if not isinstance(scope, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            scl_names = {target.id for node in ast.walk(scope) if isinstance(node, ast.Assign)
                         and any(isinstance(v, ast.Constant) and isinstance(v.value, str)
                                 and v.value.endswith(".scl") for v in ast.walk(node.value))
                         for target in node.targets if isinstance(target, ast.Name)}
            for node in ast.walk(scope):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "write_text":
                    value = node.func.value
                    if (isinstance(value, ast.Name) and value.id in scl_names or
                            any(isinstance(v, ast.Constant) and isinstance(v.value, str)
                                and v.value.endswith(".scl") for v in ast.walk(value))):
                        offenders.append((source.name, node.lineno))
    assert not offenders


@pytest.mark.parametrize("identifier", [True, False, 0, -1, "1", 1.5])
def test_xypair_plot_window_is_a_positive_integer(identifier):
    with pytest.raises(ValueError):
        nc.save_xypair("curve.xy", identifier)


def test_scl_writer_uses_bom_free_utf8_and_lf(tmp_path):
    path = tmp_path / "生成 脚本.scl"
    nc.write_scl(path, "/* 中文注释 */\r\ndefine:\rmain();\n")
    assert path.read_bytes() == "/* 中文注释 */\ndefine:\nmain();\n".encode("utf8")


def test_prepared_scl_uses_shared_writer_and_matching_identity(tmp_path):
    import hashlib

    from ls_prepost_mcp.config import Settings
    from ls_prepost_mcp.service import Service

    service = Service(Settings(tmp_path))
    result = service.prepare_native_program("scl", code="/* 中文 */\r\nmain();\r\n")
    path = Path(result["job_directory"]) / "program.scl"
    assert path.read_bytes() == "/* 中文 */\nmain();\n".encode("utf8")
    assert result["data"]["source_sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()


def test_staged_bridge_loads_without_the_host_package(tmp_path):
    bridge = stage_bridge(tmp_path)
    for filename in ("bridge.py", "native_commands.py", "native_versions.py", "native__version_resource.py"):
        ast.parse((tmp_path / filename).read_text(encoding="utf8"), feature_version=(3, 6))
    program = "import json,runpy; b=runpy.run_path({!r}); print(json.dumps([b['nc'].selection_add('node',91),b['nv'].profile(version='4.10')['policy']]))".format(str(bridge))
    result = subprocess.run([sys.executable, "-I", "-B", "-c", program], cwd=tmp_path,
                            capture_output=True, text=True, check=True, timeout=15)
    assert json.loads(result.stdout) == ["genselect node add node 91", "regression_subset"]


def _version_branches(tree):
    for node in ast.walk(tree):
        if isinstance(node, ast.Compare):
            expression = ast.unparse(node)
            native_family = any(isinstance(part, ast.Constant) and isinstance(part.value, str)
                                and re.fullmatch(r"4\.(?:8|10|11|13)(?:\.\d+)*", part.value)
                                for part in ast.walk(node))
            if native_family or any(token in expression for token in (
                    "version_info", "version('lasso-python')", "client_version")):
                yield node.lineno
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and node.func.attr == "meet_version" and any(isinstance(arg, ast.Constant) for arg in node.args)):
            yield node.lineno


@pytest.mark.parametrize("source", [
    'if installation_version(exe) == "4.10": pass',
    'if profile["version"] in ("4.8", "4.10"): pass',
    'if "4.13.4" != detected: pass',
    'if sys.version_info[:2] < (3, 10): pass',
    'if client_version != "0.16.1": pass',
    'server.meet_version("7.1")',
])
def test_version_guard_detects_native_and_dependency_policy_branches(source):
    assert list(_version_branches(ast.parse(source)))


def test_version_guard_allows_labels_and_capability_checks():
    tree = ast.parse('label = "4.13"\nif capabilities["batch"] is True: pass')
    assert not list(_version_branches(tree))


def test_runtime_version_comparisons_stay_in_capability_table():
    offenders = []
    for source in Path(nc.__file__).parents[1].rglob("*.py"):
        if source == Path(nv.__file__):
            continue
        tree = ast.parse(source.read_text(encoding="utf8"))
        offenders.extend((source.name, line) for line in _version_branches(tree))
    assert offenders == []


@pytest.mark.parametrize("resource, expected", [
    ("4.10.0.1", True), ("4.11.0.1", True), ("4.12.0.1", True),
    ("4.13.0.1", False), ("4.14.0.1", False), ("4.12", False),
    ("4.10.0.2", False), (None, False),
])
def test_part_title_reader_uses_the_calibrated_file_resources_only(resource, expected):
    assert nv.requires_scl_part_titles(resource) is expected


@pytest.mark.parametrize("path,expected", [
    ("/installed/lsprepost4.13.exe", "4.13"),
    ("/Ansys/LS-PrePost-2026R1[4.13]/lsprepost.exe", "4.13"),
    (r"C:\LSTC\LS-PrePost 4.10\lsprepost4.10_x64.exe", "4.10"),
    ("/lspp", None),
])
def test_installation_hint_is_explicitly_not_runtime_verification(path, expected):
    assert nv.installation_version(path) == expected
    assert nv.profile(path)["runtime_verified"] is False


def test_version_policy_blocks_unverified_queue_profiles_before_launch(tmp_path, monkeypatch):
    from ls_prepost_mcp.config import Settings
    from ls_prepost_mcp.sessions import Sessions

    exe = tmp_path / "lsprepost4.10.exe"
    exe.touch()
    monkeypatch.setattr("ls_prepost_mcp.sessions.subprocess.Popen", lambda *a, **kw: pytest.fail("Must not launch"))
    with pytest.raises(ValueError, match="KI-048"):
        Sessions(Settings(tmp_path, exe)).start(transport="queue")
    assert not (tmp_path / "sessions").exists()
    assert nv.require_capability(exe, "batch")["policy"] == "regression_subset"
    assert nv.require_installation(version="4.8")["policy"] == "best_effort"
    assert nv.require_capability("lsprepost4.13.exe", "queue_model_identity")


@pytest.mark.parametrize("transport", ["win32", "queue"])
def test_411_session_rejected_before_desktop_or_process_access(tmp_path, monkeypatch, transport):
    from ls_prepost_mcp.config import Settings
    from ls_prepost_mcp.sessions import Sessions, WindowsCommandTransport

    exe = tmp_path / "lsprepost4.11.exe"
    exe.touch()
    monkeypatch.setattr(WindowsCommandTransport, "require_interactive_desktop", lambda *_: pytest.fail("desktop"))
    monkeypatch.setattr("ls_prepost_mcp.sessions.subprocess.Popen", lambda *a, **kw: pytest.fail("launch"))
    with pytest.raises(ValueError, match="visible_graphics|queue_model_identity"):
        Sessions(Settings(tmp_path, exe)).start(transport=transport)
    assert not (tmp_path / "sessions").exists()


def test_411_graphics_batch_rejected_before_environment_or_process_creation(tmp_path, monkeypatch):
    from ls_prepost_mcp.engine import BatchEngine, BatchJob

    monkeypatch.setattr("ls_prepost_mcp.engine.batch.native_environment", lambda *a, **kw: pytest.fail("setup"))
    job = BatchJob(tmp_path / "lsprepost4.11.exe", tmp_path / "run.cfile", tmp_path, 1, graphics=True)
    result = BatchEngine().run(job)
    assert result.status == "failed" and "visible_graphics" in result.error["message"]
    assert result.data["pid"] is None


@pytest.mark.parametrize("version", ["4.8", "4.10", "4.12", "4.13"])
def test_visible_graphics_policy_keeps_previous_families(version):
    assert nv.require_capability("lsprepost" + version + ".exe", "visible_graphics")["version"] == version


def test_vector_abi_and_reader_dependencies_keep_existing_fail_closed_policy():
    with pytest.raises(RuntimeError, match="cross-checks"):
        nv.require_vector_abi((3, 9))
    nv.require_vector_abi((3, 10))
    assert nv.dependency_supported("lasso-python", "2.0.4")
    assert not nv.dependency_supported("lasso-python", "2.1.0")
    assert nv.dependency_supported("ansys-dpf-core", "0.16.1")
