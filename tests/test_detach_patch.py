"""Host-only contract checks. No native executable is invoked."""

import json
import subprocess
from copy import deepcopy

import pytest

from examples.workflows import detach_checks as checks
from examples.workflows import detach_patch as workflow

FIXTURE = workflow.RECIPE / "panel.k"
INPUT_SHA = "835287c3170fe888d85f4d2f7376a488ea006e964d5fe40b7f1b6df4f9d05535"

@pytest.fixture(scope="module")
def panel():
    pytest.importorskip("ansys.dyna.core")
    return checks.inspect_deck(FIXTURE)


def test_program_is_the_complete_existing_gui_sequence_in_a_separate_external_recipe():
    params = {"shell_id": 3008, "first_node": 2060}
    files, program = workflow.definition(params)
    assert workflow.digest(FIXTURE.read_bytes().replace(b"\r\n", b"\n")) == INPUT_SHA
    old = workflow.RECIPE.with_name("detach_shell")
    assert files["template.cfile"] == (old / "template.cfile").read_bytes().replace(b"\r\n", b"\n")
    assert files["recipe.yaml"] != (old / "recipe.yaml").read_bytes().replace(b"\r\n", b"\n")
    assert program.splitlines() == [
        "detach select shell element", "genselect clear", "genselect target shell", "genselect shell add shell 3008",
        "detach apply 2060", "detach accept", 'save keyword "detached.k"',
    ]
    spec, _, _, _ = workflow.load_recipe(workflow.RECIPE / "recipe.yaml")
    assert spec.channel == "cfile" and spec.input_kind == "keyword" and spec.contexts == ["batch"]
    assert not spec.versions_verified and not spec.dependencies and not spec.l2_case
    assert all(v["status"] == "unverified" for v in spec.execution_modes.values())


@pytest.mark.parametrize("changed", ["recipe.yaml", "template.cfile"])
def test_altered_external_file_refused_before_dispatch(tmp_path, monkeypatch, changed):
    files, _ = workflow.definition(dict(shell_id=3008, first_node=2060))
    for name, raw in files.items():
        (tmp_path / name).write_bytes(raw + (b"exit\n" if name == changed else b""))
    monkeypatch.setattr(workflow, "RECIPE", tmp_path)
    with pytest.raises(ValueError, match="recipe changed"):
        workflow.definition(dict(shell_id=3008, first_node=2060))


@pytest.mark.parametrize("shell,first,old,new,free,corners", [
    (3008, None, [2017, 2019, 2029, 2031], 2060, 26, [2060, 2061, 2063, 2062]),
    (3003, 7100, [2005, 2007, 2017, 2019], 7100, 24, [7100, 7101, 7103, 7102]),
    (3001, None, [2003, 2013, 2015], 2060, 22, [2001, 2060, 2062, 2061]),
])
def test_plan_only_counts_shared_corners_individually(panel, shell, first, old, new, free, corners, tmp_path, monkeypatch):
    def forbid(*args, **kwargs):
        pytest.fail("The preview must not start a session")

    monkeypatch.setattr(workflow, "replay", forbid)
    target = tmp_path / "unused"
    result = workflow.run(FIXTURE, shell, first_node=first, destination=target)
    assert result["status"] == "plan_only" and not result["native_started"] and not target.exists()
    assert result["parameters"] == {"shell_id": shell, "first_node": new}
    assert result["mapping"] == dict(zip(old, range(new, new + len(old)), strict=True))
    assert result["connectivity"] == corners
    assert (result["free_before"], result["free_after"]) == (18, free)
    assert result["nodes_after"] == 30 + len(old) and result["shells"] == 20
    assert result["input_sha256"] == workflow.digest(FIXTURE.read_bytes())


@pytest.mark.parametrize("shell,first", [
    (True, None), (3008.0, None), (3008, 2059), (3008, 2002), (3008, -1), (3008, True),
    (3008, 99_999_997), (3008, "7100"), ("3008\nexit", 2060), ([], 2060), (3000, None),
])
def test_number_collisions_ranges_and_invalid_ids_are_rejected(panel, shell, first):
    with pytest.raises(ValueError):
        checks.plan(panel, shell, first)


@pytest.mark.parametrize("old,new", [
    ("*PART", "*INCLUDE\nmissing.k\n*PART"),
    ("*PART", "*SET_NODE_LIST\n505\n2001\n*PART"),
    ("*PART", "*ELEMENT_SOLID\n101,21,1,2,3,4,5,6,7,8\n*PART"),
    ("*NODE", "*NODE_TRANSFORM"),
    ("2001,0,0,0", "2001,0,0,0,0,0,77"),
    ("41,7.85e-9,210000,0.3", "41,7.85e-9,210000,0.3,0,0,3"),
    ("2001,0,0,0", "2001,0,0,0,1,0"),
    ("2001,0,0,0", "2001,0,0,0\n2001,0,0,0"),
    ("2001,0,0,0", "2001,0,nan,0"),
    ("3001,21,2001", "3001,22,2001"),
    ("3001,21,2001", "3001,21,2000"),
    ("3001,21,2001", "3001,21,2001.1"),
    ("3001,21,2001", "3001,21,2003"),
    ("3001,21,2001,2003,2015,2013", "3001,21,2001,2003,2015,2013,2005"),
    ("3001,21,2001,2003,2015,2013", "3001,21,2001,2003,2015,2015"),
    ("3002,21,2003,2005,2017,2015", "3002,21,2001,2003,2015,2013"),
    ("21,31,41", "21,31,42"),
    ("31,2\n1.25", "31,2\n0"),
    ("*END", "*END\n*NODE\n777,1,1,1"),
])
def test_reject_questionable_input_before_any_session(panel, tmp_path, monkeypatch, old, new):
    bad = tmp_path / "questionable.k"
    source = FIXTURE.read_text("ascii")
    assert old in source
    bad.write_text(source.replace(old, new, 1), encoding="ascii")
    original = bad.read_bytes()
    monkeypatch.setattr(workflow, "replay", lambda *args: pytest.fail("Unexpected native session"))
    monkeypatch.setattr(workflow, "definition", lambda *args: pytest.fail("Unexpected dispatch"))
    with pytest.raises((ValueError, PermissionError)):
        workflow.run(bad, 3008, execute=True)
    assert bad.read_bytes() == original and list(tmp_path.iterdir()) == [bad]


def test_existing_output_and_network_rejected(tmp_path):
    existing = tmp_path / "existing"
    existing.mkdir()
    old = existing / "detached.k"
    old.write_bytes(b"preserve")
    with pytest.raises(ValueError):
        workflow.local(existing, new=True)
    with pytest.raises(FileExistsError):
        workflow.write(old, b"overwrite")
    assert old.read_bytes() == b"preserve"
    with pytest.raises(ValueError):
        workflow.local("//server/share/new", new=True)


def test_single_quad_without_a_shared_edge_is_rejected(panel):
    isolated = deepcopy(panel)
    isolated.shells = {3008: isolated.shells[3008]}
    with pytest.raises(ValueError, match="shared edge"):
        checks.plan(isolated, 3008)


def test_detect_missing_new_coordinates_and_unrelated_changes(panel):
    expected = checks.plan(panel, 3001)
    detached = deepcopy(panel)
    detached.nodes.update({2060: panel.nodes[2003], 2061: panel.nodes[2013], 2062: panel.nodes[2015]})
    detached.shells[3001] = (2001, 2060, 2062, 2061)
    checks.verify_export(panel, detached, expected)
    for corrupt in (
        lambda d: d.nodes.pop(2061), lambda d: d.nodes.update({2060: panel.nodes[2001]}),
        lambda d: d.nodes.update({2001: panel.nodes[2003]}), lambda d: d.shells.pop(3011),
        lambda d: d.shells.update({3001: (2001, 2062, 2060, 2061)}),
        lambda d: d.shells.update({3002: panel.shells[3003]}),
        lambda d: d.properties[2].update(e=1.0), lambda d: d.properties[0].update(pid=22),
    ):
        wrong = deepcopy(detached)
        corrupt(wrong)
        with pytest.raises(ValueError):
            checks.verify_export(panel, wrong, expected)


EVIDENCE = workflow.ROOT / "docs/decisions/evidence/p08-detach-patch"


def audited():
    raw = (EVIDENCE / "evidence.json").read_bytes().replace(b"\r\n", b"\n")
    assert workflow.digest(raw) == "2a3c2021620b5c609c8bcebe0f3eb4afc8afec6a050d0a090c4f06b843448581"
    return json.loads(raw)


def test_measured_sources_and_later_offline_checks_stay_distinct():
    proof = audited()
    source = proof["source"]
    head = source["head"]
    assert head == "c8bf3998b8ae968bae8eeb64727ed2dea5487edd"
    assert source["snapshot"] == "1e31f71b6da8722b8af26d77302b6feed91aa3bd8bf7b7dd665cdd714db6ab9e"
    assert source["source_files"] == 1467
    old, new = proof["measured_external_files"], proof["checked_external_files"]
    assert set(old) == set(new) and len(new) == 5
    assert {k for k in new if old[k] != new[k]} == {
        "examples/workflows/detach_patch.py", "examples/workflows/detach_checks.py",
    }
    for path, checksum in new.items():
        assert workflow.digest((workflow.ROOT / path).read_bytes().replace(b"\r\n", b"\n")) == checksum

    def git(*arguments):
        return subprocess.check_output(["git", "--no-optional-locks", *arguments], cwd=workflow.ROOT, timeout=30)

    if git("rev-parse", "--is-shallow-repository").strip() == b"true":
        pytest.skip("Checking historic product files requires complete Git history")
    assert git("rev-parse", head + "^{tree}").strip().decode() == source["tree"]
    assert len(source["bindings"]) == 9
    for path, checksum in source["bindings"].items():
        assert workflow.digest(git("show", head + ":" + path).replace(b"\r\n", b"\n")) == checksum


def test_recorded_three_jobs_preserve_numbering_and_complete_programs():
    proof = audited()
    assert proof["task"] == "P08.4" and proof["status"] == "partial" and not proof["accepted"] and not proof["solver"]
    assert proof["file_version"] == "4.13.0.1"
    runs = proof["runs"]
    assert [(r["profile"], r["case"]) for r in runs] == [("full", "inner"), ("compact", "side"), ("full", "corner")]
    assert len({r[key] for r in runs for key in ("job_sha256", "prepared_sha256")}) == 6
    for row in runs:
        assert row["returncode"] == row["diagnostics"] == 0 and not row["timed_out"] and not row["graphics"]
        assert row["origin"] == "user_definition_unverified" and row["engine_status"] == "unverified"
        assert row["private_desktop"] and row["guards_unchanged"] and not row["config_source_modified"]
        assert row["launch_mode"] == "c" and row["process_isolation"] == "windows_job"
        assert row["recipe_status"] == "succeeded" and row["verified_export"] == "verified_export"
        _, program = workflow.definition(row["parameters"])
        records = row["source_records"]
        assert records["program.cfile"] == workflow.digest(program.encode())
        commands = 'new\nopen keyword "input_data"\n' + program + '\nrunscript "complete.scl"\nexit\n'
        assert records["commands.cfile"] == workflow.digest(commands.encode())
        marker = "{nodes} {elements} {states}\r\n".format(**row["counts"])
        assert records["complete.txt"] == workflow.digest(marker.encode())
        body = (EVIDENCE / f"{row['case']}.k").read_bytes().replace(b"\r\n", b"\n")
        assert body.startswith(b"*KEYWORD\n") and workflow.digest(body) == row["body_sha256"]


@pytest.mark.parametrize("case", ["inner", "side", "corner"])
def test_recheck_actual_keyword_exports(panel, case):
    row, = [r for r in audited()["runs"] if r["case"] == case]
    after = checks.inspect_deck(EVIDENCE / f"{case}.k")
    expected = checks.plan(panel, **row["parameters"])
    assert {str(k): v for k, v in expected["mapping"].items()} == row["mapping"]
    checks.verify_export(panel, after, expected)
    assert row["counts"] == {"nodes": len(after.nodes), "elements": 20, "states": 1}
    assert list(after.shells[row["parameters"]["shell_id"]]) == row["connectivity"]
    assert row["free_before"] == panel.free() == 18 and row["free_after"] == after.free()
    for i in range(30):
        assert panel.nodes[2001 + 2*i] == after.nodes[2001 + 2*i] == (15*(i % 6), 10*(i // 6), 0)
    for i in range(20):
        n = 2001 + 2*(i % 5 + 6*(i // 5))
        assert panel.shells[3001 + i] == (n, n+2, n+14, n+12)
        if 3001 + i != row["parameters"]["shell_id"]:
            assert after.shells[3001 + i] == panel.shells[3001 + i]


@pytest.mark.parametrize("field,extra", [
    ("program.cfile", "exit\n"), ("commands.cfile", "delete all\n"), ("complete.scl", "unknown\n"),
])
def test_unexpected_program_line_fails_even_when_a_keyword_was_saved(tmp_path, field, extra):
    _, program = workflow.definition(dict(shell_id=3008, first_node=2060))
    commands = 'new\nopen keyword "input_data"\n' + program + '\nrunscript "complete.scl"\nexit\n'
    for name, text in [("program.cfile", program), ("commands.cfile", commands), ("complete.scl", "")]:
        (tmp_path / name).write_bytes((text + (extra if field == name else "")).encode())
    (tmp_path / "detached.k").write_bytes((EVIDENCE / "inner.k").read_bytes())
    with pytest.raises(ValueError, match="program mismatch|script mismatch|Completion script"):
        workflow.check_scripts(tmp_path, program, {}, {})
