"""Q02 developer tests. All data are synthetic and the batch boundary is replaced before capture."""

import csv
import json

import numpy as np
import pytest

from examples.workflows import shell_layer_samples as flow
from examples.workflows import tensor_sampling as tensor
from ls_prepost_mcp import native_results
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.native import commands as nc
from ls_prepost_mcp.native import versions

POINTS = {"mid": 4, "inner": 5, "outer": 2}


def data():
    # Alternate candidates differ by ID group. The only distinguishing component is signed zx.
    matrix = np.zeros((3, 5, 6))
    matrix[:, :, 0] = 10
    matrix[1, :, 1] = -7  # distinguish reversed CSV rows even at otherwise identical points
    matrix[:, :, -1] = [[1, 1, -1, 4, 5], [1, 1, -1, 4, 5], [-1, 1, 1, 4, 5]]
    chosen = flow.product.Selection([307, 19, 800], {307, 19, 800, 51}, matrix, {})
    samples = [
        (ids, {k: matrix[idx, v - 1].copy() for k, v in POINTS.items()})
        for ids, idx in [([19, 307], [1, 0]), ([800], [2])]
    ]
    return chosen, samples


def test_joint_match_needs_every_live_id_and_signed_components():
    chosen, samples = data()
    report = flow.reconcile(chosen, samples[::-1])
    assert report["mapping"] == POINTS
    assert [s["comparisons"]["outer"]["matches"] for s in report["samples"]] == [[2, 3], [1, 2]]
    assert report["full_part"]["outer"]["mismatched_entities"] == [1, 0, 2, 3, 3]


@pytest.mark.parametrize("count", [4, 7, 99])
def test_no_fixed_layer_order_even_at_point_count_boundaries(count):
    stored = np.arange(2 * count * 6, dtype=float).reshape(2, count, 6)
    mapping = {"outer": 1, "inner": count - 1, "mid": count}
    chosen = flow.product.Selection([71, 901], {71, 901}, stored, {})
    samples = [
        ([uid], {k: stored[i : i + 1, v - 1] for k, v in mapping.items()}) for i, uid in enumerate(chosen.ids)
    ]
    assert flow.reconcile(chosen, samples)["mapping"] == mapping


@pytest.mark.parametrize(
    "fault",
    [
        "tie",
        "zero",
        "different_point",
        "same_point",
        "component",
        "quiet_sample",
        "full_tie",
        "overlap",
        "deleted",
        "foreign",
        "missing",
        "duplicate",
        "bool",
        "partial_layers",
        "nonfinite",
    ],
)
def test_refuse_unsupported_inferences(fault):
    chosen, samples = data()
    stored = chosen.stored
    ids, first = samples[0]
    _, second = samples[1]
    if fault == "tie":
        stored[:, 0] = stored[:, 1]
    elif fault == "zero":
        stored[:] = 0
        for _, layers in samples:
            for values in layers.values():
                values[:] = 0
    elif fault == "different_point":
        second["outer"] = stored[2:3, 0]
        stored[0, 0, -1] = 7
    elif fault == "same_point":
        for _, layers in samples:
            layers["outer"] = layers["mid"]
    elif fault == "component":
        first["outer"][1, 3] = 1e-14
    elif fault == "quiet_sample":
        # Global atol would hide this mismatch. Local matching must reject it.
        stored[2, 1, 3] = second["outer"][0, 3] = 1e9
        first["outer"][1, 3] = 1
    elif fault == "full_tie":
        # Local matches intersect uniquely, but the product sees a second full-Part candidate.
        stored[2, 0] = stored[2, 1]
        stored[2, 0, 3] = 1
        stored[:2, :2, 3] = first["outer"][:, 3] = 1e9
    elif fault in {"overlap", "deleted", "foreign", "duplicate", "bool"}:
        ids[0] = {"overlap": 800, "deleted": 51, "foreign": 2, "duplicate": 307, "bool": True}[fault]
    elif fault == "missing":
        samples[0] = ([19], {k: v[:1] for k, v in first.items()})
    elif fault == "partial_layers":
        del first["inner"]
    elif fault == "nonfinite":
        second["outer"][0, 0] = np.nan
    with pytest.raises(ValueError):
        flow.reconcile(chosen, samples)


MODEL = """*KEYWORD
*NODE
11,0,0,0
12,1,0,0
13,2,0,0
14,3,0,0
15,4,0,0
21,0,1,0
22,1,1,0
23,2,1,0
24,3,1,0
25,4,1,0
*PART
sheet
17,32,48
*MAT_ELASTIC
48,1,2,0.3
*SECTION_SHELL
32,2,1,5
1,1,1,1
*DATABASE_EXTENT_BINARY
0,0,5
*ELEMENT_SHELL
19,17,12,13,23,22
51,17,14,15,25,24
307,17,11,12,22,21
800,17,13,14,24,23
*END
"""


@pytest.fixture(scope="module")
def recorded(tmp_path_factory):
    with pytest.MonkeyPatch.context() as monkeypatch:
        yield _record(tmp_path_factory.mktemp("samples"), monkeypatch)


def _record(tmp_path, monkeypatch):
    pytest.importorskip("ansys.dyna.core")
    pytest.importorskip("lasso.dyna")
    from lasso.dyna import ArrayType, D3plot

    source = tmp_path / "results" / "d3plot"
    source.parent.mkdir()
    model = tmp_path / "model.k"
    model.write_text(MODEL, encoding="ascii")
    binary = tmp_path / "offline.exe"
    binary.write_bytes(b"inert")
    chosen, samples = data()
    state = 2
    plot = D3plot()
    a = plot.arrays
    a[ArrayType.global_timesteps] = np.array([0.0, 0.25])
    a[ArrayType.node_ids] = np.array([11, 12, 13, 14, 15, 21, 22, 23, 24, 25])
    a[ArrayType.node_coordinates] = np.array([[x, y, 0.0] for y in range(2) for x in range(5)])
    a[ArrayType.element_shell_ids] = np.array([*chosen.ids, 51])
    a[ArrayType.part_ids] = np.array([17])
    a[ArrayType.element_shell_part_indexes] = np.zeros(4, dtype=int)
    a[ArrayType.element_shell_node_indexes] = np.array([[i, i + 1, i + 6, i + 5] for i in range(4)])
    a[ArrayType.element_shell_is_alive] = np.array([[1, 1, 1, 1], [1, 1, 1, 0]], dtype=float)
    stress = np.zeros((2, 4, 5, 6))
    stress[1, :3] = chosen.stored
    stress[1, 3] = 1e10
    a[ArrayType.element_shell_stress] = stress
    a[ArrayType.element_shell_effective_plastic_strain] = np.zeros((2, 4, 5))
    plot.write_d3plot(str(source))
    version = "4.13.0.1"
    monkeypatch.setattr(
        versions,
        "read_version_resource",
        lambda _: dict(
            file_version=version,
            product_version=version,
            fixed_file_version=version,
            product_name="LS-PrePost",
        ),
    )
    calls = []

    def substitute(program, cfile, directory, *, timeout, graphics, operation):
        assert operation == "extract_native_fields" and program == binary and not graphics
        current, layer = divmod(len(calls), 3)
        ids, observed = samples[current]
        values = observed[tensor.LAYERS[layer]]
        calls.append(directory)
        with (directory / "native.csv").open("w", newline="", encoding="utf8") as stream:
            writer = csv.writer(stream)
            writer.writerow(["state", "time", "entity_id", *tensor.STRESS_KEYS])
            for uid, row in reversed(list(zip(ids, values, strict=True))):
                writer.writerow([state, 0.25, uid, *row])
        commands = cfile.read_text(encoding="utf8").splitlines()
        echo = [nc.run_script(cfile, "cfile", style="native"), *commands[:2], "ac", *commands[2:]]
        (directory / "lspost.msg").write_text("\n".join(echo), encoding="utf8")
        return JobResult(
            operation=operation,
            job_id=directory.name,
            status="unverified",
            data=dict(
                returncode=0,
                graphics=False,
                launch_mode="c",
                timed_out=False,
                diagnostics=[],
                argv=[str(binary), f"c={cfile}", "-nographics"],
                cwd=str(directory),
                capabilities=dict(file_version=version, version_source="file_version_resource"),
            ),
        )

    monkeypatch.setattr(native_results, "run_batch", substitute)
    roots = [tmp_path / "first", tmp_path / "second"]
    for root, (ids, _) in zip(roots, samples, strict=True):
        report = tensor.run(
            source, root, state=state, family="shell", part_id=17, entity_ids=ids, native_executable=binary
        )
        assert report["status"] == "rejected" and "mapping" not in report
    assert len(calls) == 6
    monkeypatch.setattr(native_results, "run_batch", lambda *a, **kw: pytest.fail("Unexpected launch"))
    return dict(
        source=source, model=model, state=state, part_id=17, samples=roots, version=version, binary=binary
    ), calls


def test_offline_archives(recorded):
    request, calls = recorded
    report = flow.run(**request)
    assert report["mapping"] == POINTS and report["surfaces"] == dict(
        top="outer", middle="mid", bottom="inner"
    )
    assert report["excluded_user_ids"] == [51] and report["live_user_ids"] == [307, 19, 800]
    assert report["state"] == 2 and report["time"] == 0.25 and report["native_executed"] is False
    assert report["stored_points"] == 5 and report["units"] == "as_stored"
    assert report["receipts"][1]["jobs"]["outer"]["job_id"] == calls[-1].name
    json.dumps(report, allow_nan=False)


@pytest.mark.parametrize(
    ("old", "new", "reason"),
    [
        ("32,2,1,5", "32,2,1,4", "NIP"),
        ("0,0,5", "0,0,6", "MAXINT"),
        ("11,12,22,21", "11,21,22,12", "connectivity"),
        ("51,17,", "52,17,", "IDs"),
        ("11,0,0,0", "11,0,1,0", "coordinates"),
        ("19,17,", "19,18,", "ownership"),
    ],
)
def test_deck_and_data_must_agree_even_for_deleted_shells(recorded, tmp_path, old, new, reason):
    request, _ = recorded
    model = tmp_path / "other.k"
    model.write_text(MODEL.replace(old, new), encoding="ascii")
    with pytest.raises(ValueError, match=reason):
        flow.run(**{**request, "model": model})


@pytest.mark.parametrize(
    ("key", "bad"),
    [
        ("family", "solid"),
        ("quantity", "strain"),
        ("coordinate_system", "global"),
        ("part_id", 1),
        ("state", 1),
        ("time", 0.0),
        ("excluded", 0),
        ("active", 4),
        ("selected_user_ids", [19, 51]),
        ("units", "MPa"),
        ("sources", {}),
        ("stored_points", 4),
        ("components", list(reversed(tensor.STRESS))),
        ("requested_selectors", ["mid"] * 3),
        ("status", "matched"),
    ],
)
def test_stale_scope_is_rejected(recorded, key, bad):
    request, _ = recorded
    path = request["samples"][0] / "comparison.json"
    before = path.read_bytes()
    report = json.loads(before)
    report[key] = bad
    try:
        path.write_text(json.dumps(report), encoding="utf8")
        with pytest.raises(ValueError):
            flow.run(**request)
    finally:
        path.write_bytes(before)


@pytest.mark.parametrize(
    "fault",
    [
        "build",
        "same_job",
        "same_sample",
        "frame",
        "projection",
        "mask",
        "script",
        "csv",
        "staged",
        "candidates",
        "tolerance",
        "job_ids",
    ],
)
def test_recheck_archived_artifacts_instead_of_trusting_matches(recorded, fault):
    request, calls = recorded
    first = request["samples"][0]
    if fault == "same_sample":
        with pytest.raises(ValueError, match="Reused job"):
            flow.run(**{**request, "samples": [first, first]})
        return
    files = dict(mask="physical-validity.json", script="extract.scl", csv="native.csv", staged="d3plot")
    if fault in files:
        path = calls[0] / files[fault]
        changed = b"{}"
    elif fault in ("frame", "projection", "job_ids"):
        path = calls[0] / "job.json"
        job = json.loads(path.read_bytes())
        if fault == "frame":
            job["data"]["frame"] = "global"
        elif fault == "projection":
            job["process"]["returncode"] = 1
        else:
            job["parameters"]["entity_ids"].reverse()
        changed = json.dumps(job).encode()
    else:
        path = first / "comparison.json"
        report = json.loads(path.read_bytes())
        row = report["native"][-1]
        if fault == "build":
            row["version"] = "4.10.0.1"
        elif fault == "same_job":
            row["job_id"] = report["native"][0]["job_id"]
        elif fault == "candidates":
            row["matches"] = [2]
        else:
            row["rtol"] = 1e-3
        changed = json.dumps(report).encode()
    before = path.read_bytes()
    try:
        path.write_bytes(changed)
        with pytest.raises(ValueError):
            flow.run(**request)
    finally:
        path.write_bytes(before)
