"""Offline P02/P11 fixture checks, without a native process or third-party models."""

from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

import pytest

from examples.workflows import plate_parameters as plates


@pytest.mark.parametrize(
    "args",
    [
        ["0", "2", "1"],
        ["1", "1", "1"],
        ["1", "2", "1"],
        ["1", "3", "2"],
        ["1e4", "2", "1"],
        ["nan", "3", "1"],
        ["1", "2", "1.0"],
        ["100", "2", "1"],
        ["1.1111", "1.2", "1"],
        ["1", "2", "3"],
        ["1", "3", "1\nexit"],
    ],
)
def test_refuse_non_comparisons_or_unsafe_overrides(args):
    with pytest.raises(ValueError):
        plates.values("043", args)


def test_two_real_values_and_integer_mid():
    args = ["1.75", "2.125", "1"]
    assert plates.values("043", args) == (1.75, 2.125, 1)
    assert plates.values("072", None) == (3.25, 2.75, 2)


def test_only_parameter_value_columns_may_change():
    def root(first, second, material):
        return (
            b"x\n" * 5
            + f"RTHK1     {first:<10}RTHK2     {second:<10}IMAT      {material:<10}\n*END\n".encode()
        )

    before = root(2, 2, 2)
    expected = plates.DEFAULTS["043"]
    changed = root(*expected)
    plates.verify_changes(before, changed, expected)
    for candidate in (
        changed.replace(b"1.5", b"1.6"),
        changed.replace(b"THK2", b"THK3"),
        changed + b"\n",
        changed.replace(b"\n", b"\r\n"),
        changed.replace(b"*END", b"*BUG"),
    ):
        with pytest.raises(ValueError):
            plates.verify_changes(before, candidate, expected)


def test_private_copy_modifies_only_requested_boolean():
    source = b"else = 1\r\noutdyna_parameter = 1\r\nother = 1\r\n"
    expected = b"else = 1\r\noutdyna_parameter = 0\r\nother = 1\r\n"
    assert plates.numeric_pref(source) == plates.numeric_pref(expected) == expected
    for bad in (source + source, b"", b"outdyna_parameter = 10", b" outdyna_parameter = 1"):
        with pytest.raises(ValueError):
            plates.numeric_pref(bad)


def test_temporary_config_override_is_restored_on_failure(tmp_path, monkeypatch):
    class FakeJob:
        directory = tmp_path
        executable = Path("unused")

    def private_copy(_, prefs, batch):
        assert batch
        folder = prefs / "native-config"
        folder.mkdir()
        (folder / "lsppconf").write_bytes(b"outdyna_parameter = 1\n")
        return {}, dict(directory=folder)

    def stop(*_):
        assert Path(plates.os.environ["LSPP_CONFIG_SOURCE"]).read_bytes() == b"outdyna_parameter = 0\n"
        raise RuntimeError("offline rejection")

    monkeypatch.setenv("LSPP_CONFIG_SOURCE", "original")
    monkeypatch.setattr(plates, "isolate_preferences", private_copy)
    monkeypatch.setattr(plates.BatchEngine, "run", stop)
    with pytest.raises(RuntimeError, match="offline rejection"):
        plates.launch(FakeJob())
    assert plates.os.environ["LSPP_CONFIG_SOURCE"] == "original"


MESH = {34: (1, ()), 928: (2, ())}
HEADER = b"eid,pid,thickness\n"


def test_thickness_matches_user_id_even_when_reordered():
    raw = HEADER + b"928,2,2.5000001\n34,1,1.5\n"
    assert plates.thickness(raw, MESH, plates.DEFAULTS["043"]) == [
        dict(pid=1, shells=1),
        dict(pid=2, shells=1),
    ]


@pytest.mark.parametrize(
    "data",
    [
        b"34,1,1.5\n",
        b"34,1,1.5\n34,1,1.5\n",
        b"928,2,2.5\n34,1,1.5\n98,1,1.5\n",
        b"34,2,2.5\n928,1,1.5\n",
        b"34,1,2.5\n928,2,1.5\n",
        b"34,1,NaN\n928,2,2.5\n",
        b"34,1,inf\n928,2,2.5\n",
        b"34,1,1.5\n929,2,2.5\n",
        b"34,1,1.5\n928,2,2.52\n",
        b"34,1,1.5\n928,2,2.5,x\n",
    ],
)
def test_reject_bad_shell_readback(data):
    with pytest.raises(ValueError):
        plates.thickness(HEADER + data, MESH, plates.DEFAULTS["043"])


def test_fail_before_opening_unknown_model(tmp_path, monkeypatch):
    def stop(*_, **__):
        pytest.fail("Unreviewed native path")

    monkeypatch.setattr(plates, "require_capability", stop)
    base = tmp_path / "inputs"
    for name in (*plates.SOURCE, *plates.INCLUDES):
        f = base / name
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(b"untrusted\n")
    output = tmp_path / "result"
    with pytest.raises(ValueError, match="changed plate tree"):
        plates.run(base, output, plates.DEFAULTS, Path("unused.exe"))
    assert not output.exists()
    with pytest.raises(ValueError, match="outside"):
        plates.run(base, base / "includes", plates.DEFAULTS)


def flat(tmp_path):
    """Generated test data with reordered shell IDs and the two explicitly supported section forms."""
    f = tmp_path / "test.k"
    rows = ["*KEYWORD"]
    for pid, t in [(1, 1.5), (2, 2.5)]:
        rows.extend(
            [
                "*PART",
                f"Part {pid}",
                f"{pid},{pid},1",
                "*SECTION_SHELL_TITLE",
                f"Section {pid}",
                f"{pid},12",
                f"{t},{t},{t},{t}",
            ]
        )
    rows.append("*ELEMENT_SHELL")
    rows.extend(f"{eid},{1 if eid % 2 else 2},1,2,3,4" for eid in reversed(range(1, 2432)))
    rows.append("*END")
    f.write_bytes(("\n".join(rows) + "\n").encode("ascii"))
    return f


def test_numeric_export_requires_two_complete_sections_and_no_symbolic_parameters(tmp_path):
    model = flat(tmp_path)
    try:
        version("ansys-dyna-core")
    except PackageNotFoundError:
        # The minimal install must fail closed on named SECTION_SHELL_TITLE fields.
        from ls_prepost_mcp.domain.model.layouts import Unsupported

        with pytest.raises(Unsupported, match="PyDYNA"):
            plates.fields(model, plates.DEFAULTS["043"], exported=True)
        return
    cards, mesh = plates.fields(model, plates.DEFAULTS["043"], exported=True)
    assert cards == [dict(pid=p, secid=p, mid=1, elform=12, t=[t] * 4) for p, t in ((1, 1.5), (2, 2.5))]
    assert len(mesh) == 2431 and mesh[2431][0] == 1
    source = model.read_bytes()
    for old, new in [
        (b"1,1,1\n", b"1,1,2\n"),
        (b"2,2,1\n", b"2,1,1\n"),
        (b"2,12\n", b"2,2\n"),
        (b"1.5,1.5,1.5,1.5", b"1.5,1.5,1.5,1.6"),
        (b"2431,1,", b"1,1,"),
        (b"*KEYWORD\n", b"*KEYWORD\n*PARAMETER\nIMAT,1\n"),
    ]:
        assert old in source
        model.write_bytes(source.replace(old, new, 1))
        with pytest.raises(ValueError):
            plates.fields(model, plates.DEFAULTS["043"], exported=True)


def test_readback_opens_relative_master_from_complete_cwd(tmp_path, monkeypatch):
    # LS-PrePost 4.10 resolves these relative includes against the process directory.
    source = tmp_path / "source"
    output = tmp_path / "readback"
    (source / "includes").mkdir(parents=True)
    output.mkdir()
    model = source / "root.k"
    child = source / "includes" / "data.k"
    model.write_bytes(b"*KEYWORD\n*INCLUDE\nincludes/data.k\n*END\n")
    child.write_bytes(b"*KEYWORD\n*END\n")
    hashes = {p.relative_to(source).as_posix(): plates.digest(p.read_bytes()) for p in (model, child)}

    def check(job):
        assert job.graphics is False and job.directory.parent == output
        assert (job.directory / model.name).read_bytes() == model.read_bytes()
        assert (job.directory / "includes" / "data.k").read_bytes() == child.read_bytes()
        commands = job.cfile.read_text(encoding="utf-8").splitlines()
        assert commands[0] == 'open keyword "root.k"'
        assert commands[1].startswith('runscript "')
        assert commands[2:] == ['save keyword "numeric.k"', "exit"]
        assert str(source) not in "\n".join(commands)
        raise RuntimeError("checked without launching LS-PrePost")

    monkeypatch.setattr(plates, "launch", check)
    with pytest.raises(RuntimeError, match="checked without launching"):
        plates.observe(tmp_path / "unused.exe", output, model, hashes, plates.DEFAULTS["043"], None)
    child.write_bytes(b"changed")
    with pytest.raises(ValueError, match="changed plate tree"):
        plates.observe(tmp_path / "unused.exe", output, model, hashes, plates.DEFAULTS["043"], None)


def test_archived_physical_checks_cover_both_roots_with_distinct_jobs():
    import json
    import re

    path = Path(__file__).resolve().parents[1] / "docs/decisions/evidence/p11-physical/readback.json"
    raw = path.read_text(encoding="utf-8")
    assert not re.search(r"(?<![a-zA-Z])[a-zA-Z]:[\\/]|\\\\|/Users/|/home/", raw)
    report = json.loads(raw)
    assert report["working_tree_dirty"] is False
    assert report["files_sha256"] == {**plates.SOURCE, **plates.INCLUDES}
    assert report["counts"] == {"nodes": 2546, "elements": 2431, "states": 1}
    assert report["shells_by_part"] == {"1": 1216, "2": 1215}
    assert report["units"] == "mm"
    assert report["audit"] == dict(
        edit_jobs=8,
        save_jobs=8,
        inspect_processes=16,
        readback_processes=24,
        scl_rows=58344,
        numeric_parts=48,
        numeric_corner_slots=192,
        raw_reopened_trees=8,
        unique_job_ids=56,
    )
    assert [r["version"] for r in report["runs"]] == ["4.10.11", "4.11.3", "4.12.0", "4.13.4"]
    assert len({r["executable_sha256"] for r in report["runs"]}) == 4
    assert {f["reason"] for f in report["failures"]} == {
        "temporary_filename_prefix_on_absolute_path",
        "five_relative_includes_not_found",
    }
    assert all(f["returncode"] == 0 and f["status"] == "failed" for f in report["failures"])
    for key, values in report["parameters"].items():
        assert tuple(values["original"]) == plates.ORIGINAL[key]
        assert tuple(values["changed"]) == plates.DEFAULTS[key]
        assert values["main"] == plates.ROOTS[key]
        assert values["changed_sha256"] != plates.SOURCE[values["main"]]
    ids = []
    for run in report["runs"]:
        assert run["master_relative_to_cwd"] is True and run["cases"].keys() == plates.ROOTS.keys()
        for case in run["cases"].values():
            ids.extend((case["edit_job"], case["save_job"]))
            for phase in ("original", "before_save", "after_reopen"):
                obs = case[phase]
                ids.append(obs["job"])
                if phase != "original":
                    ids.append(obs["inspect_job"])
                for k in ("numeric_sha256", "scl_csv_sha256", "process_sha256"):
                    assert re.fullmatch("[0-9a-f]{64}", obs[k])
            assert case["before_save"]["scl_csv_sha256"] == case["after_reopen"]["scl_csv_sha256"]
            assert case["original"]["scl_csv_sha256"] != case["after_reopen"]["scl_csv_sha256"]
    assert len(set(ids)) == len(ids) == 56 and all(re.fullmatch("[0-9a-f]{32}", i) for i in ids)
