"""History replay admission, real stdio previews and synthetic receipts. No native launch."""

import asyncio
import json

import numpy as np
import pytest

from examples.workflows import macro_history as mh
from ls_prepost_mcp.domain.results import lasso_backend as lb
from ls_prepost_mcp.engine import BatchEngine

SAMPLE = mh.template([11, 29], "xz")


def test_select_and_bind():
    text = SAMPLE + "*macro begin other\nopen keyword unselected.k\n*macro end\n"
    rendered, meta, curves, outputs = mh.plan(text, "positions", {"N1": 103})
    assert "open keyword" not in rendered and "103/0" in rendered
    assert meta["parameters"] == {"N1": 103, "N2": 29}
    assert curves == {
        "point1_x.csv": (103, "x"),
        "point1_z.csv": (103, "z"),
        "point2_x.csv": (29, "x"),
        "point2_z.csv": (29, "z"),
    }
    assert outputs == [{"name": name, "kind": "text"} for name in curves]
    with pytest.raises(ValueError, match="line"):
        mh.plan(text, "other", {})


@pytest.mark.parametrize(
    "name",
    [
        "../../x.csv",
        "/tmp/x.csv",
        "bad\\x.csv",
        "file:stream.csv",
        "LPT1.csv",
        "con.csv",
        "a/b.csv",
        "point2_x.csv",
        "Point2_X.csv",
        "a.k",
    ],
)
def test_output_paths(name):
    with pytest.raises(ValueError):
        mh.plan(SAMPLE.replace("point1_x.csv", name), "positions", {})


@pytest.mark.parametrize(
    "sub",
    [
        ("ntime 1", "ntime 4"),
        ("ntime 3", "ntime 1"),
        ("ntime 1", "ntime 1; exit"),
        ("deletewin 1", "open keyword changed.k"),
        ("deletewin 1", "runscript extra.scl"),
        ("clearpick", ""),
        ("node &N1/0", "node &N1/1"),
        ("genselect target node", "exit"),
        ("parameter N1 11", "parameter N1 1+10"),
        ("parameter N1 11", "parameter N1 0"),
        ("node &N2/0", "node &N1/0"),
        ("ntime 1", "ntime 1\nsave keyword output.k"),
        ("*macro end", "*macro end\nopen d3plot unintended"),
        ("point1_x.csv", "a\x00.csv"),
    ],
)
def test_reject_unreviewed_operations(sub):
    with pytest.raises(ValueError):
        mh.plan(SAMPLE.replace(*sub), "positions", {})


@pytest.mark.parametrize("value", [True, 0, -1, "12", 2.5, 2_000_000_001, float("nan")])
def test_strict_positive_ids(value):
    with pytest.raises(ValueError):
        mh.plan(SAMPLE, "positions", {"N1": value})
    with pytest.raises(ValueError):
        mh.template([value], "x")


def test_bounds():
    for nodes, axes in (([], "x"), ([1], "xx"), ([1], "r"), ([2, 2], "y"), (list(range(1, 18)), "xyz")):
        with pytest.raises(ValueError):
            mh.template(nodes, axes)
    assert len(mh.plan(mh.template(list(range(1, 17)), "xyz"), "positions", {})[-1]) == 48


def table(version):
    first = "Nodal History" if version == "4.10" else " " * 39
    return f"{first},X-coordinate\nTime,A11,\n0.000,2.0,\n0.125,3.5,\n0.5,4.0,\n"


def read(path, version="4.13"):
    return mh.read_curve(path, 11, "x", version, [0, 0.125, 0.5], [2, 3.5, 4])


@pytest.mark.parametrize("version", ["4.10", "4.11", "4.12", "4.13"])
def test_header_variant(tmp_path, version):
    path = tmp_path / "node.csv"
    path.write_text(table(version), encoding="ascii")
    assert read(path, version) == [2, 3.5, 4]
    with pytest.raises(ValueError):
        read(path, "4.13" if version == "4.10" else "4.10")


@pytest.mark.parametrize(
    "sub",
    [
        ("A11", "A12"),
        ("X-coordinate", "Z-coordinate"),
        ("Time", "Step"),
        ("0.125,", "0.126,"),
        ("0.125,3.5,\n", ""),
        ("0.125,3.5,\n", "0.000,2.0,\n"),
        ("3.5,", "1.5,"),
        ("3.5,", "NaN,"),
        ("3.5,", "Inf,"),
        ("0.5,4.0,", "0.5,4.0,8"),
        ("0.5,4.0,", "0.5,4.0,\n0.5,4.0,"),
        ("0.5,4.0,\n", ""),
    ],
)
def test_reject_wrong_or_missing_coordinate(tmp_path, sub):
    filename = tmp_path / "raw.csv"
    filename.write_text(table("4.13").replace(*sub), encoding="ascii")
    with pytest.raises(ValueError):
        read(filename)


def synthetic(folder, ordered=True):
    d3plot = pytest.importorskip("lasso.dyna").D3plot()
    xyz = np.array([[2.0, 1.0, 0.0], [3.0, 1.0, 0.0], [3.0, 2.0, 0.0], [2.0, 2.0, 0.0]], dtype=np.float32)
    states = np.stack([xyz, xyz + 1.5, xyz + 2])
    d3plot.arrays.update(
        node_coordinates=xyz,
        node_ids=np.array([11, 29, 71, 97] if ordered else [11, 71, 29, 97]),
        part_ids=np.array([1]),
        element_shell_ids=np.array([801]),
        element_shell_node_indexes=np.array([[0, 1, 2, 3]]),
        element_shell_part_indexes=np.array([0]),
        timesteps=np.array([0, 0.125, 0.5], dtype=np.float32),
        node_displacement=states,
        element_shell_stress=np.zeros((3, 1, 3, 6), dtype=np.float32),
        element_shell_is_alive=np.ones((3, 1), dtype=np.float32),
    )
    folder.mkdir()
    path = folder / "d3plot"
    d3plot.write_d3plot(str(path))
    return path


@pytest.mark.parametrize("profile", ["compact", "full"])
def test_stdio_preview_preserves_inputs(tmp_path, profile, monkeypatch):
    monkeypatch.delenv("LSPP_ALLOWED_ROOTS", raising=False)
    monkeypatch.setattr(BatchEngine, "run", lambda *args: pytest.fail("No native invocation"))
    model = synthetic(tmp_path / "in")
    source = tmp_path / "user.mac"
    source.write_text(SAMPLE, encoding="ascii")
    out = tmp_path / "preview"
    before = {p.name: mh.digest(p) for p in model.parent.iterdir()}
    report = asyncio.run(mh.run(model, out, source=source, parameters={"N1": 71}, profile=profile))
    assert report["status"] == "prepared" and len(report["requests"]) == 4
    assert report["parameters"] == {"N1": 71, "N2": 29} and report["counts"] == {"nodes": 4, "states": 3}
    assert report["identification"]["job_id"] and set(report["displacements"]) == {"x", "z"}
    assert all(q["samples"] == 6 for q in report["displacements"].values())
    assert report["results"] == before == {p.name: mh.digest(p) for p in model.parent.iterdir()}
    assert (
        not (out / "coordinates.csv").exists() and json.loads((out / "summary.json").read_bytes()) == report
    )
    assert not list((out / "work" / "jobs").glob("*/script-result.json"))


def test_missing_or_disordered_nodes_are_rejected_before_mcp(tmp_path, monkeypatch):
    monkeypatch.delenv("LSPP_ALLOWED_ROOTS", raising=False)
    monkeypatch.setattr(mh, "connect", lambda *args: pytest.fail("Invalid model must stop before connecting"))
    model = synthetic(tmp_path / "ordered")
    with pytest.raises(lb.ResultsError, match="not in the result"):
        asyncio.run(mh.run(model, tmp_path / "preview", nodes=[9]))
    disordered = synthetic(tmp_path / "unsorted", False)
    with pytest.raises(ValueError, match="increasing"):
        asyncio.run(mh.run(disordered, tmp_path / "another", nodes=[11]))


def test_output_never_overwrites_existing_files(tmp_path):
    guard = tmp_path / "summary.json"
    guard.write_bytes(b"keep me")
    with pytest.raises(ValueError, match="new output"):
        asyncio.run(mh.run(guard, tmp_path, nodes=[11]))
    assert guard.read_bytes() == b"keep me"


def test_reject_result_family_change(tmp_path, monkeypatch):
    monkeypatch.delenv("LSPP_ALLOWED_ROOTS", raising=False)
    model = synthetic(tmp_path / "original")
    original, snapshot = mh.stage(model, tmp_path)
    snapshot.verify()
    original.verify()
    (model.parent / "d3plot02").write_bytes(b"extra")
    with pytest.raises(ValueError, match="membership"):
        original.verify()
    with (snapshot.plan.source.parent / "d3plot01").open("ab") as fp:
        fp.write(b"extra")
    with pytest.raises(ValueError, match="identity"):
        snapshot.verify()


@pytest.mark.parametrize(
    "fault",
    [
        "ok",
        "extra",
        "missing",
        "modified",
        "uid",
        "profile",
        "source",
        "model",
        "exe",
        "graphics",
        "returncode",
        "counts",
        "native_echo",
    ],
)
def test_native_receipt_and_complete_export_set(tmp_path, fault):
    from types import SimpleNamespace

    source = mh.template([11], "x")
    rendered, _, curves, _ = mh.plan(source, "positions", {})
    job_id = "f" * 32
    work = tmp_path / "work"
    directory = work / "jobs" / job_id
    directory.mkdir(parents=True)
    exe = tmp_path / "stand-in"
    exe.write_bytes(b"fixture only")
    staged = directory / "d3plot"
    staged.write_bytes(b"fixture data")
    snapshot = SimpleNamespace(records=[dict(path=str(work / "input" / "d3plot"), sha256=mh.digest(staged))])
    review = dict(
        macro="positions",
        bundle_sha256="a" * 64,
        counts=dict(nodes=1, states=3),
        version="4.13",
        executable_sha256=mh.digest(exe),
    )
    path = directory / "point1_x.csv"
    csv_text = table("4.13")
    if fault == "uid":
        csv_text = csv_text.replace("A11", "A12")
    path.write_text(csv_text, encoding="ascii")
    manifest = dict(
        job_id=job_id,
        action="execute_native_program",
        status="succeeded",
        parameters={"sha256": "a" * 64},
        process={
            "cwd": str(directory),
            "diagnostics": [],
            "launch_mode": "c",
            "capabilities": {"version": "4.13", "version_source": "file_version_resource"},
            "argv": [str(exe), f"c={directory / 'commands.cfile'}", "-nographics"],
            "pid": 123,
            "timed_out": False,
            "graphics": fault == "graphics",
            "returncode": int(fault == "returncode"),
            "configuration": {"source_modified": False},
        },
    )
    (directory / "program.cfile").write_text(rendered, encoding="utf8", newline="\n")
    (directory / "job.json").write_text(json.dumps(manifest), encoding="utf8")
    native = mh.JobResult.model_validate(
        dict(
            operation="run_script",
            backend="lsprepost",
            status="succeeded",
            job_id=job_id,
            data=dict(
                language="macro",
                context="batch",
                transport="compiled_cfile",
                requested_source=source,
                rendered_source=rendered if fault != "source" else "changed",
                native_macro={"name": "positions"},
                bundle_sha256="a" * 64,
                counts=dict(nodes=1, states=4 if fault == "counts" else 3),
                native_echo={
                    "errors": ["invalid"] if fault == "native_echo" else [],
                    "decoding_lossy": False,
                },
            ),
            artifacts=[
                dict(
                    path=str(path),
                    kind="text",
                    verification="verified",
                    sha256=mh.digest(path),
                    size_bytes=path.stat().st_size,
                )
            ],
        )
    )
    if fault == "extra":
        (directory / "unexpected.csv").write_bytes(b"unlisted")
    if fault == "missing":
        path.unlink()
    if fault == "modified":
        path.write_bytes(b"changed")
    if fault == "profile":
        review["version"] = "4.10"
    if fault == "model":
        staged.write_bytes(b"changed")
    if fault == "exe":
        exe.write_bytes(b"changed")
    positions = np.zeros((3, 1, 3))
    positions[:, 0, 0] = [2, 3.5, 4]
    args = (
        native,
        work,
        review,
        exe,
        snapshot,
        source,
        rendered,
        curves,
        {"node_displacement": positions},
        [0, 0.125, 0.5],
        {11: 0},
    )
    if fault == "ok":
        (record,) = mh.verify_native(*args)
        assert record["coordinates"] == [2, 3.5, 4] and record["max_abs_error"] == 0
    else:
        with pytest.raises(ValueError):
            mh.verify_native(*args)


def test_duplicate_parameters_rejected():
    with pytest.raises(ValueError, match="Duplicate"):
        mh.parameter_object('{"N1":10,"N1":11}')


def test_reject_redirected_output_and_traversal(tmp_path, monkeypatch):
    from pathlib import Path

    with pytest.raises(ValueError, match="local paths"):
        mh.local(tmp_path / "a" / ".." / "out", output=True)
    candidate = tmp_path / "alias" / "output"
    resolve = Path.resolve
    monkeypatch.setattr(
        Path,
        "resolve",
        lambda p, *args, **kwargs: tmp_path / "elsewhere" if p == candidate else resolve(p, *args, **kwargs),
    )
    with pytest.raises(ValueError, match="Links"):
        mh.local(candidate, output=True)


def test_published_history_matrix_preserves_scope():
    import hashlib
    from pathlib import Path

    folder = Path(__file__).resolve().parents[1] / "docs" / "decisions" / "evidence" / "a05-macro-history"
    report = json.loads((folder / "verified.json").read_bytes())
    assert report["service_commit"] == "6101b1989e563b864760452e253db94e09db0b39"
    assert report["mode"] == "c -nographics" and report["named_macro_exec_verified"] is False
    module_text = Path(mh.__file__).read_text(encoding="utf8")
    assert report["client_lf_sha256"] == hashlib.sha256(module_text.encode()).hexdigest()
    fixtures = report["fixtures"]
    runs = report["runs"]
    versions = {"4.10", "4.11", "4.12", "4.13"}
    assert set(fixtures) == {"hat", "tiny"} and len(runs) == 8
    assert report["material_identification"] == "partial"
    assert report["mechanism"] == "run_script macro compiled_cfile"
    assert sum(r["observed"] for r in runs) == 168
    for case, fixture in fixtures.items():
        source = mh.template(fixture["ids"], "xyz")
        code, _, curves, _ = mh.plan(source, "positions", {})
        assert hashlib.sha256(source.encode()).hexdigest() == fixture["template"]
        assert hashlib.sha256(code.encode()).hexdigest() == fixture["compiled"]
        group = [r for r in runs if r["case"] == case]
        assert {r["version"] for r in group} == versions
        assert {r["aggregate_sha256"] for r in group} == {
            {
                "hat": "171d2b13e520c8e0f43f5fe850e2024883205b4fb6690812ce04fee163f98a77",
                "tiny": "7b665f18ba67b5ad550a2b5b99735c53eecbeaab93bb13c77db34308b2cfbb63",
            }[case]
        }
        assert all(r["q05_sha256"] == group[0]["q05_sha256"] for r in group)
        assert {k: len(v) for k, v in group[0]["q05_sha256"].items()} == {"x": 2, "y": 2, "z": 2}
        for record in group:
            assert record["profile"] == fixture["profile"]
            assert record["query_status"] == "partial" and record["pid"] > 0
            assert record["observed"] == fixture["counts"][2] * len(curves)
            assert record["max_abs_error"] < 1e-8 and record["max_abs_error"] >= 0
            assert set(record["csv_sha256"]) == set(curves)
            assert set(record["q05_job_ids"]) == set("xyz")
            assert record["resource_conflict"] == (record["version"] in {"4.10", "4.11"})
    for version in versions:
        pair = [r for r in runs if r["version"] == version]
        assert len({r["executable_sha256"] for r in pair}) == 1
        assert all(r["file_version"].startswith(version + ".") for r in pair)
    job_keys = ("job_id", "preview_job_id", "compiled_job_id", "query_job_id")
    job_ids = [r[k] for r in runs for k in job_keys] + [v for r in runs for v in r["q05_job_ids"].values()]
    assert len(set(job_ids)) == 56


@pytest.mark.parametrize(
    "candidate",
    [
        SAMPLE.replace("parameter N1 11", "parameter UNUSED 1\nparameter N1 11"),
        SAMPLE.replace("node &N1/0", "node 2&N1/0"),
        SAMPLE.replace("ntime 1", "ntime &N1"),
        SAMPLE.replace("point1_x.csv", "point&N1_x.csv"),
        SAMPLE.replace("N2", "n1"),
    ],
)
def test_only_complete_node_parameter_references(candidate):
    with pytest.raises(ValueError):
        mh.plan(candidate, "positions", {"N1": 1})
