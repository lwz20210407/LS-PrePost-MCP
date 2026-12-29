"""A05. Node query receipts may fill only exact measurement slots."""

import asyncio
from pathlib import Path

import pytest

from ls_prepost_mcp.native_macros import compile_macro

FIXTURE = Path(__file__).resolve().parents[1] / "examples/native/part_sets"
ORIGINAL = (FIXTURE / "panel.mac").read_text(encoding="utf8")
MEASURE = "measure dist N&mstart N&{mend}"
BOUND = "measure dist N&mstart(n) N&{mend}(n)"
VALUES = dict(mstart=23, mend=41)


@pytest.mark.parametrize(("line", "params", "jobs", "expected"), [
    (BOUND, VALUES, VALUES, "measure dist N23 N41"),
    (" MeASUre\tdist N&{mstart}(n)\tN&mend(n) ", VALUES, VALUES, " MeASUre\tdist N23\tN41 "),
    ("measure dist N&mstart(n) N23", dict(mstart=11), ["mstart"], "measure dist N11 N23"),
    ("measure dist N37 N&{mend}(n)", dict(mend=41), ["mend"], "measure dist N37 N41"),
    ("measure dist N&mstart(n) N&{mend}", dict(mstart=53), ["mstart"], "measure dist N53 N37"),
    ("measure dist N&mstart N&{mend}(n)", VALUES, ["mend"], "measure dist N23 N41"),
])
def test_bound_distances_match_an_explicit_native_macro(line, params, jobs, expected):
    code = ORIGINAL.replace(MEASURE, line)
    literal = compile_macro(code, params, "Inspect")
    result = compile_macro(code, params, "Inspect", bound_picks=jobs)
    assert result == literal
    commands, native, metadata = result
    assert expected in commands.splitlines() and line in native
    assert metadata["source_lines"][-2] == 13
    assert metadata["pick_domains"] == {key: "node" for key in jobs}


@pytest.mark.parametrize("line", [
    MEASURE, "measure dist N&mstart(e) N41", "measure dist N&mstart(p) N41",
    "measure dist N&mstart(n) N&{mend}(p)", "measure dist N11 N&mstart(n)0",
    "measure dist N1&mstart(n) N41", "measure dist N&mstart(n)/0 N41",
    "measure dist N&mstart(n) N41 extra", "measure dist N&mstart(n) N41+1",
    'measure dist "N&mstart(n)" N41', "measure dist NN&mstart(n) N41",
    "measure dist N&mstart(n) N0", "measure dist N&mstart(n) N01", "measure dist N&mstart(n) N2000000001",
    "measure dist N&mstart(n) N-11", "measure dist N&mstart(n) N2.5",
    "measure dist N&mstart(n) N&dst", "measure dist N&mstart(n) N&mend(n)1",
    "measure dist N&mstart(n) N&mstart", "measure dist N&mstart(n) N&{mend}/0",
    "measure dist N&mstart(n) 41", "measure dist N&mstart(n)", "measure dist N&mstart(n)\u00a0N41",
    "genselect node add node N&mstart(n)", "measure angle N&mstart(n) N41", "label N&mstart(n) N41",
])
def test_unsupported_distance_forms_keep_the_physical_line_in_the_rejection(line):
    with pytest.raises(ValueError, match="^line 13:"):
        compile_macro(ORIGINAL.replace(MEASURE, line), dict(mstart=23), "Inspect", bound_picks=["mstart"])


@pytest.mark.parametrize("other", [0, 2_000_000_001, True, 41.0, "41"])
def test_unbound_operand_must_still_be_a_node_id(other):
    code = ORIGINAL.replace(MEASURE, "measure dist N&mstart(n) N&mend")
    with pytest.raises(ValueError):
        compile_macro(code, dict(mstart=23, mend=other), "Inspect", bound_picks=["mstart"])


@pytest.mark.parametrize("profile", ["full", "compact"])
def test_two_actual_query_jobs_prepare_the_same_measurement_as_the_panel_macro(tmp_path, profile):
    pytest.importorskip("ansys.dyna.core")
    from examples.workflows.engineering_request import call, connect

    work = tmp_path / "work"
    work.mkdir()
    path = work / "panels.k"
    path.write_bytes((FIXTURE / "panels.k").read_bytes())

    async def check():
        async with connect(work, profile) as session:
            jobs = {}
            for key, node in VALUES.items():
                selector = dict(entity_type="node", predicate=dict(kind="ids", ids=[node]))
                query = await call(session, profile, "query_entities", path=str(path), selector=selector)
                assert query["status"] == "succeeded"
                assert [row["entity_id"] for row in query["data"]["entities"]] == [node]
                jobs[key] = query["job_id"]
            assert len(set(jobs.values())) == 2
            args = dict(language="macro", macro_name="Inspect")
            literal = await call(session, profile, "prepare_native_program", **args, code=ORIGINAL, parameters=VALUES)
            bound = await call(session, profile, "prepare_native_program", **args,
                               code=ORIGINAL.replace(MEASURE, BOUND), macro_pick_jobs=jobs)
            assert literal["status"] == bound["status"] == "prepared"
            result = bound["data"]
            assert result["rendered_source"] == literal["data"]["rendered_source"]
            assert "measure dist N23 N41" in result["rendered_source"].splitlines()
            assert result["source_sha256"] == literal["data"]["source_sha256"] != result["sha256"]
            assert result["macro_pick_binding"]["picks"] == {
                key: dict(job_id=job, entity_type="node", entity_id=VALUES[key]) for key, job in jobs.items()
            }

    asyncio.run(check())
    assert path.read_bytes() == (FIXTURE / "panels.k").read_bytes()
    assert not list(work.rglob("engine-result.json"))
