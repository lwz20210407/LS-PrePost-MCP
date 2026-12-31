"""A05 active-block syntax, pick bounds and original-file diagnostics."""

import pytest

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.native_macros import compile_macro
from ls_prepost_mcp.service import Service

PREFIX = "*macro begin other\nfront\n*macro end\n*macro begin inspect\n"


@pytest.mark.parametrize("command", ["pause", "  PAUSE wait", 'open macro "x.mac"', 'OpenC\tmacro "x.mac"'])
def test_pause_or_nested_macro_is_rejected_before_job_creation(tmp_path, command):
    service = Service(Settings(tmp_path))
    with pytest.raises(ValueError, match=r"^line 5:"):
        service.prepare_native_program("macro", code=PREFIX + command + "\n*macro end", macro_name="inspect")
    assert not service.jobs.root.exists()


@pytest.mark.parametrize("expression", ["&x+10", "-&x", "&x-10", "2*&x", "&{x}/2", "&x+&x"])
def test_inline_arithmetic_is_never_silently_compiled(expression):
    code = PREFIX + f"parameter x -5\ntranslate {expression} 0 0\n*macro end"
    with pytest.raises(ValueError, match=r"^line 6: .*expression"):
        compile_macro(code, {}, "inspect")


@pytest.mark.parametrize("entity", ["n", "e", "p"])
@pytest.mark.parametrize("value", [2_000_000_001, 10**100])
def test_literal_picks_use_the_same_bounded_id_domain_as_selector_picks(entity, value):
    source = PREFIX + f"ident &item({entity})\n*macro end"
    with pytest.raises(ValueError, match=r"^line 5: .*ID"):
        compile_macro(source, {"item": value}, "inspect")
    assert compile_macro(source, {"item": 2_000_000_000}, "inspect")[0].endswith("ident 2000000000\n")


def test_comment_tabs_and_unselected_body_do_not_affect_selected_block():
    comment = "C\tcomment &missing"
    source = PREFIX.replace("front", "range userdef 0 100;") + comment + "\nfront\n*macro end"
    commands, _, metadata = compile_macro(source, {}, "inspect")
    assert commands == comment + "\nfront\n"
    assert metadata["available_macros"] == ["other", "inspect"]
    with pytest.raises(ValueError, match=r"^line 2:"):
        compile_macro(source, {}, "other")


def test_file_labels_and_node_arguments_are_literals_not_arithmetic():
    source = PREFIX + 'parameter k 11\nlabel "part-&k+2"\nmeasure dist N&k N23\n*macro end'
    assert compile_macro(source, {}, "inspect")[0].endswith('label "part-11+2"\nmeasure dist N11 N23\n')


def test_failed_macro_diagnostic_points_to_original_source_and_keeps_compiled_line(tmp_path, monkeypatch):
    source = PREFIX + "parameter k 11\n$ retained\ninvalid_test &k\n*macro end"
    service = Service(Settings(tmp_path))

    def simulate(*args, **kwargs):
        folder, _ = service.jobs.create("execute_native_program", {})
        (folder / "lspost.msg").write_text("invalid_test 11\nInvalid command invalid_test!\n", "utf8")
        return dict(job_id=folder.name, job_directory=str(folder), status="failed", backend="lsprepost",
                    error={"message": "Invalid command invalid_test!"})

    monkeypatch.setattr(service, "execute_native_program", simulate)
    result = service.run_script("macro", source, macro_name="inspect")
    assert result["status"] == "failed"
    assert result["data"]["diagnostics"] == [
        dict(line=7, compiled_line=3, message="Invalid command invalid_test!")]


@pytest.mark.parametrize("token", ["&id", "&{id}", "&id(n)", "&{id}(n)"])
@pytest.mark.parametrize("value", [1, 103, 2_000_000_000])
def test_history_node_zero_suffix_is_a_selector_in_its_exact_slot(token, value):
    source = PREFIX + f"  GenSelect\tnode add node {token}/0  \n*macro end"
    commands, _, _ = compile_macro(source, {"id": value}, "inspect")
    assert commands.rstrip().endswith(f"node {value}/0")


@pytest.mark.parametrize("command", [
    "translate &id/0 0 0", "translate &{id}/0", "translate &id / 0", "translate &id/ 2",
    "genselect node add node &id/1", "genselect node add node &id/00", "genselect node add node &id/0.0",
    "genselect node add node &id/0+1", "genselect node add node &id/0/2", "genselect node add node &id/0 x",
    "genselect node add node &id /0", "genselect node add node N&id/0", "genselect node add node &id/0;exit",
    "genselect node add node &id(e)/0", "genselect node add node &id(p)/0", "genselect node add &id/0",
    "genselect node delete node &id/0", "other genselect node add node &id/0",
])
def test_zero_suffix_cannot_bypass_arithmetic_or_command_checks(command):
    with pytest.raises(ValueError, match=r"^line 5:"):
        compile_macro(PREFIX + command + "\n*macro end", {"id": 5}, "inspect")


@pytest.mark.parametrize("value", [0, -1, 2_000_000_001, 1.5, "42"])
def test_history_node_requires_a_positive_bounded_integer(value):
    with pytest.raises(ValueError, match=r"^line 5:"):
        compile_macro(PREFIX + "genselect node add node &id/0\n*macro end", {"id": value}, "inspect")
