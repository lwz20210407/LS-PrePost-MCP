"""In-process developer checks for the bounded A09 CLI, with no job or server launch."""

import csv
import json
import subprocess
from decimal import Decimal
from pathlib import Path

import pytest

from examples.workflows import offline_sweep as cli
from ls_prepost_mcp.domain.model import KeywordDeck, controls

SEED = Path(__file__).resolve().parents[1] / "examples/native/quality/shells.k"
SHELL = b"id,thickness,density\nthin,1.5,7.85e-9\nzero,0,8e-9\nwide,1.234567890123,8e-9\nheavy,3,8e-9\n"
OUTPUT = b"id,dt\nfirst,0.004\nsame,0.001\nlarge,1\nlast,0.0005\n"


@pytest.fixture
def study(tmp_path, monkeypatch):
    pytest.importorskip("ansys.dyna.core")
    monkeypatch.delenv("LSPP_ALLOWED_ROOTS", raising=False)
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **kw: pytest.fail("Unexpected process launch"))
    source = tmp_path / "inputs"
    deck = KeywordDeck.load(SEED, max_references=0)
    controls.apply_recipe(deck, "termination", dict(endtim=0.02))
    controls.apply_recipe(deck, "d3plot", dict(dt=0.001))
    deck.save_as(source)
    model, cases, output = source / SEED.name, source / "study.csv", tmp_path / "result"

    def configure(family="output", table=None):
        if family == "shell":
            options = [
                "thickness-density",
                "--parts",
                "11",
                "22",
                "--mass-unit",
                "ton",
                "--length-unit",
                "mm",
            ]
            cases.write_bytes(SHELL if table is None else table)
        else:
            options = ["d3plot-dt", "--time-unit", "s"]
            cases.write_bytes(OUTPUT if table is None else table)
        return [
            family,
            "--operation",
            *options,
            "--model",
            str(model),
            "--cases",
            str(cases),
            "--output",
            str(output),
        ]

    return configure, model, cases, output


def read_rows(output):
    with (output / "summary.csv").open(encoding="utf8", newline="") as stream:
        return list(csv.DictReader(stream))


def snapshot(output):
    return {p.relative_to(output): p.read_bytes() for p in output.rglob("*") if p.is_file()}


def test_shell_50_serial_resume_no_replay(study, monkeypatch):
    configure, model, _, output = study
    original = model.read_bytes()
    table = b"id,thickness,density\n" + b"".join(
        f"p{i},{0 if i == 13 else i},8e-9\n".encode() for i in range(1, 51)
    )
    args = configure("shell", table)
    calls = []
    edit = cli.operations.edit_deck

    def count(*a, **kw):
        calls.append(a[1])
        return edit(*a, **kw)

    monkeypatch.setattr(cli.operations, "edit_deck", count)
    assert cli.main([*args, "--stop-after", "17"]) == 2
    assert len(calls) == 16
    first = read_rows(output)
    assert [r["status"] for r in first[17:]] == ["pending"] * 33
    assert cli.main([*args, "--resume"]) == 2
    rows = read_rows(output)
    assert rows[:17] == first[:17]
    assert len(rows) == 50 and len(calls) == 49
    assert "positive" in rows[12]["reason"] and not rows[12]["deck"]
    for i, row in enumerate(rows, 1):
        assert row["id"] == f"p{i}" and row["thickness"] == str(i if i != 13 else 0)
        if i == 13:
            continue
        assert Decimal(row["nominal_mass_per_area"]) == i * Decimal("8e-9")
        assert row["sha256"] == cli.digest(output / row["deck"])
        assert Decimal(json.loads(row["written"])["t4"]) == i
    assert model.read_bytes() == original
    assert (output / "comparison.svg").read_bytes().count(b"<circle ") == 49
    before = snapshot(output)
    assert cli.main([*args, "--resume"]) == 2 and len(calls) == 49
    assert snapshot(output) == before


def test_shared_shell_requires_both_parts(study):
    configure, _, _, output = study
    args = configure("shell")
    args.remove("22")
    assert cli.main(args) == 1 and not output.exists()


def test_output_dt_byte_oracle_and_failed_rows(study):
    configure, model, _, output = study
    args = configure()
    assert cli.main(args) == 2
    rows = read_rows(output)
    assert [r["status"] for r in rows] == ["succeeded", "failed", "failed", "succeeded"]
    assert all(r["reason"] and not r["deck"] and not r["sha256"] for r in rows[1:3])
    for row, ratio in ((rows[0], 5), (rows[3], 40)):
        original = model.read_bytes()
        token = b"0.001".rjust(10)
        assert original.count(token) == 1
        expected = original.replace(token, row["dt"].rjust(10).encode())
        assert (output / row["deck"]).read_bytes() == expected
        assert Decimal(row["endtim_over_dt"]) == ratio
    assert b"<polyline" not in (output / "comparison.svg").read_bytes()
    assert cli.main([*args, "--resume"]) == 2


@pytest.mark.parametrize("after", [False, True])
def test_interrupted_publication(study, monkeypatch, after):
    configure, _, _, output = study
    args = configure(table=b"id,dt\nonly,0.002\n")
    write = cli.atomic_write

    def interrupt(*a, **kw):
        if after:
            write(*a, **kw)
        raise KeyboardInterrupt

    monkeypatch.setattr(cli, "atomic_write", interrupt)
    with pytest.raises(KeyboardInterrupt):
        cli.main(args)
    monkeypatch.setattr(cli, "atomic_write", write)
    if after:
        monkeypatch.setattr(cli, "render", lambda *a: pytest.fail("Completed deck repeated"))
    assert cli.main([*args, "--resume"]) == 0
    assert read_rows(output)[0]["status"] == "succeeded"


@pytest.mark.parametrize("change", ["model", "table", "units", "checkpoint", "deck", "stray", "missing"])
def test_drift_stops_before_dispatch(study, monkeypatch, change):
    configure, model, cases, output = study
    args = configure()
    assert cli.main([*args, "--stop-after", "1"]) == 0
    deck = output / read_rows(output)[0]["deck"]
    if change == "model":
        model.write_bytes(model.read_bytes().replace(b"Shell faces", b"Shell Faces"))
    elif change == "table":
        cases.write_bytes(OUTPUT.replace(b"last", b"Last"))
    elif change == "units":
        args[args.index("s")] = "ms"
    elif change == "checkpoint":
        state = output / "state.json"
        state.write_bytes(state.read_bytes().replace(b"succeeded", b"failed"))
    elif change == "deck":
        deck.write_bytes(deck.read_bytes().replace(b"Shell faces", b"Shell Faces"))
    elif change == "missing":
        deck.rename(output / "missing.k")
    else:
        (output / "decks" / "unclaimed.k").write_bytes(b"x")
    before = snapshot(output)
    monkeypatch.setattr(cli, "render", lambda *a: pytest.fail("Unverified resume"))
    assert cli.main([*args, "--resume"]) == 1
    assert snapshot(output) == before


@pytest.mark.parametrize(
    "table",
    [
        b"id,dt\na,0.002\nA,0.003\n",
        b"id,dt\n../x,0.002\n",
        b"id,dt\na,=1+2\n",
        b"id,dt,script\na,0.002,anything\n",
        b"id,dt\n" + b"x" * 65536,
        b"id,dt\n" + b"".join(f"p{i},0.002\n".encode() for i in range(51)),
    ],
    ids=["duplicate", "traversal", "formula", "extra", "oversized", "row51"],
)
def test_bad_table_has_no_study(study, table):
    configure, _, _, output = study
    assert cli.main(configure(table=table)) == 1
    assert not output.exists()


@pytest.mark.parametrize(
    "extra",
    [
        ["--native-executable", "lspp"],
        ["--command", "cmd"],
        ["--operation", "other"],
        ["--parts", "11"],
        ["--stop-after", "0"],
        ["--res"],
    ],
)
def test_no_fallback_or_command_options(study, extra):
    configure, _, _, output = study
    with pytest.raises(SystemExit) as exc:
        cli.main([*configure(), *extra])
    assert exc.value.code == 2 and not output.exists()


@pytest.mark.parametrize(
    "value", ["//server/share/x", r"\\?\C:\x", "C:relative", "folder/../x", "x:ads", "NUL.txt", "file."]
)
def test_unsafe_path_syntax(value):
    with pytest.raises((ValueError, PermissionError)):
        cli.direct(value, new=True)


def test_paths_roots_and_flat_model(study, monkeypatch):
    configure, model, _, output = study
    args = configure("shell")
    assert cli.main([*args[:-1], str(model.parent / "out")]) == 1
    monkeypatch.setenv("LSPP_ALLOWED_ROOTS", str(SEED.parent))
    assert cli.main(args) == 1
    monkeypatch.setenv("LSPP_ALLOWED_ROOTS", str(model.parent))
    model.write_bytes(model.read_bytes().replace(b"*END", b"*INCLUDE\nother.k\n*END"))
    assert cli.main(args) == 1 and not output.exists()


@pytest.mark.parametrize("item", [".lock", "summary.csv", "state.json", "decks/01_first.k"])
def test_linked_output_refused(study, item):
    configure, _, _, output = study
    args = configure()
    assert cli.main([*args, "--stop-after", "1"]) == 0
    outside = output.parent / "outside"
    outside.hardlink_to(output / item)
    content = outside.read_bytes()
    assert cli.main([*args, "--resume"]) == 1
    assert outside.read_bytes() == content


def test_existing_directory_and_lock(study):
    configure, _, _, output = study
    args = configure("shell")
    assert cli.main([*args, "--stop-after", "1"]) == 0
    assert cli.main(args) == 1
    with cli.sweep.exclusive(output / ".lock"):
        assert cli.main([*args, "--resume"]) == 1
    assert cli.main([*args, "--resume"]) == 2
    assert "round" in read_rows(output)[2]["reason"]


def test_unrelated_empty_lock_unchanged(study):
    configure, _, _, output = study
    args = configure()
    output.mkdir()
    (output / ".lock").touch()
    before = snapshot(output)
    assert cli.main([*args, "--resume"]) == 1 and snapshot(output) == before


def test_forged_summary_cannot_redirect_deck(study):
    configure, _, _, output = study
    args = configure()
    assert cli.main([*args, "--stop-after", "1"]) == 0
    journal = output / "state.json"
    record = json.loads(journal.read_bytes())
    record["state"]["rows"][0]["deck"] = "../other.k"
    record["sha256"] = cli.sweep.fingerprint(record["state"])
    journal.write_text(json.dumps(record), encoding="utf8")
    assert cli.main([*args, "--resume"]) == 1
    assert not (output.parent / "other.k").exists()


def test_post_edit_damage_blocks_aggregate(study, monkeypatch):
    configure, _, _, output = study
    original = cli.render

    def damage(*args):
        if decks := list((output / "decks").glob("*.k")):
            decks[0].write_bytes(b"damaged")
        return original(*args)

    monkeypatch.setattr(cli, "render", damage)
    assert cli.main(configure()) == 1
    assert not (output / "summary.json").exists()


def test_mid_edit_input_change_prevents_publication(study, monkeypatch):
    configure, _, cases, output = study
    original = cli.render

    def change(*args):
        cases.write_bytes(OUTPUT.replace(b"last", b"Last"))
        return original(*args)

    monkeypatch.setattr(cli, "render", change)
    assert cli.main(configure()) == 1
    assert not list((output / "decks").iterdir())


def test_linked_input_or_parent(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    link = tmp_path / "alias"
    try:
        link.symlink_to(source, target_is_directory=True)
    except OSError as exc:
        pytest.skip(f"Symlink creation unavailable: {exc}")
    with pytest.raises(ValueError):
        cli.direct(link / "output", new=True)
    assert not (source / "output").exists()
