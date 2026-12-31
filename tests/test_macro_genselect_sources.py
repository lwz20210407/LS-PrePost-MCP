"""A05. Verify the explicit Genselect source, which may differ from its target."""

import pytest

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.macro_picks import verify_domains
from ls_prepost_mcp.native_macros import compile_macro
from ls_prepost_mcp.service import Service
from tests.test_paired_macro_pick_jobs import MODEL, SETS


def verify(commands, kind, newline="\n"):
    # An unselected macro is outside the binding, even if it reuses the name.
    source = newline.join(["*macro begin other", "genselect node add node &k(n)", "*macro end",
                           "*macro begin inspect", *commands, "*macro end"])
    picks = {"k": {"entity_type": kind}}
    _, _, metadata = compile_macro(source, {"k": 100}, "inspect", bound_picks=picks)
    verify_domains({"picks": picks}, metadata, source)


@pytest.mark.parametrize("commands,kind,bad_line", [
    (["genselect shell add shell &k(e)"], "solid", 5),
    (["  GeNsElEcT\tSoLiD\tADD    SOLID\t&{k}(e)  "], "shell", 5),
    (["genselect shell add shell 12 &k(e) 55"], "solid", 5),
    (["genselect node add node &k(p)"], "part", 5),
    (["genselect shell add part &k(e)"], "shell", 5),
    (["genselect shell add shell &k(e)", "genselect solid add solid &{k}(e)"], "shell", 6),
    (["genselect shell add shell &k(e)", "$ comment", "genselect solid add solid &k"], "shell", 7),
    (["genselect solid add solid &k(e)", "genselect shell delete shell &k(e)"], "solid", 6),
    (["genselect beam add beam &k(e)"], "solid", 5),
])
@pytest.mark.parametrize("newline", ["\n", "\r", "\r\n"])
def test_explicit_sources_reject_other_families_in_selected_block(commands, kind, bad_line, newline):
    with pytest.raises(ValueError, match=rf"line {bad_line}: .*genselect.*k.*{kind}"):
        verify(commands, kind, newline)


@pytest.mark.parametrize("commands,kind", [
    (["genselect shell add part &k(p)"], "part"),
    (["genselect solid add part &{k}(p)"], "part"),
    (["genselect node add node &k(n)/0", "measure dist N&k(n) N3"], "node"),
    (["genselect shell add shell &k(e)", "genselect shell add shell &k"], "shell"),
    (["genselect solid add solid &k(e)", "$ genselect shell add shell &k(e)"], "solid"),
    (["label &k(e)"], "solid"),
])
def test_valid_cross_target_and_untyped_command_sources(commands, kind):
    verify(commands, kind)


def test_two_checked_element_jobs_cannot_swap_explicit_genselect_sources(tmp_path):
    pytest.importorskip("ansys.dyna.core")
    service = Service(Settings(tmp_path))
    path = tmp_path / "mixed.k"
    raw = MODEL.replace("*INCLUDE\nsets.k\n", SETS).encode()
    path.write_bytes(raw)
    jobs = {}
    for name, kind in [("A", "shell"), ("B", "solid")]:
        selector = dict(entity_type=kind, predicate=dict(kind="sets", set_type=kind, ids=[20]))
        query = service.query_entities(str(path), selector)
        assert query["status"] == "succeeded"
        jobs[name] = query["job_id"]
    code = ("*macro begin inspect\ngenselect shell add shell &A(e)\n"
            "genselect solid add solid &B(e)\n*macro end")
    positive = service.prepare_native_program("macro", code=code, macro_pick_jobs=jobs)
    assert positive["data"]["native_macro"]["parameters"] == {"A": 100, "B": 101}
    with pytest.raises(ValueError, match="line 2: .*genselect.*A.*solid"):
        service.prepare_native_program("macro", code=code, macro_pick_jobs={"A": jobs["B"], "B": jobs["A"]})
    assert path.read_bytes() == raw
