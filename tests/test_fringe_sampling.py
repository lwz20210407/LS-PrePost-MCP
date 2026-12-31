"""Offline shell-layer matching. Only synthetic data, never a native executable."""
import csv
import shutil
from pathlib import Path

import numpy as np
import pytest

from ls_prepost_mcp import fringe_image, fringe_render, fringe_sampling, native_results
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import Artifact, JobResult
from ls_prepost_mcp.fringe_validation import digest
from ls_prepost_mcp.native import commands as nc
from ls_prepost_mcp.native import versions
from ls_prepost_mcp.native_results import STRESS_KEYS
from ls_prepost_mcp.service import Service


def arrays():
    return dict(timesteps=np.array([0., .25, 1.]), element_shell_ids=np.array([401, 402, 801, 802]),
                element_shell_part_indexes=np.array([0, 0, 1, 1]), part_ids=np.array([7, 55]),
                element_shell_is_alive=np.array([[1, 1, 2, 2], [1, 1, 2, 2], [1, 0, 2, 2]], dtype=float),
                element_shell_stress=np.arange(3*4*3*6).reshape(3, 4, 3, 6).astype(float))


def test_live_scope_and_unique_matching_consider_every_id_and_component():
    a = arrays()
    a["element_shell_stress"][2, 1] = np.nan  # The deleted row cannot select a point.
    sample = fringe_sampling.selection(a, 3, 1., None)
    assert sample.ids == [401, 801, 802] and sample.population == {401, 402, 801, 802}
    assert fringe_sampling.selection(a, 3, 1., 55).ids == [801, 802]
    del a["part_ids"]
    assert fringe_sampling.selection(a, 3, 1., None).ids == sample.ids
    with pytest.raises(ValueError, match="Part ID"):
        fringe_sampling.selection(a, 3, 1., 55)
    tensors = sample.stored
    tensors[:, 0] = tensors[:, 2]
    tensors[-1, 0, 5] += 5  # All other components, IDs and requested scalar values agree.
    observed = tensors[:, 2].copy()
    choice = fringe_sampling.match(tensors, observed)
    assert choice["point"] == 3 and choice["mismatched_entities"] == [1, 3, 0]
    observed[-1, 5] += 7
    with pytest.raises(ValueError, match=r"found \[\]"):
        fringe_sampling.match(tensors, observed)
    tensors[-1, 0, 5] -= 5
    with pytest.raises(ValueError, match=r"found \[1, 3\]"):
        fringe_sampling.match(tensors, tensors[:, 2])


@pytest.mark.parametrize("key, replacement", [
    ("element_shell_ids", [401, 402, 801, 801]), ("element_shell_ids", [401, 402, 0, 802]),
    ("element_shell_ids", [401, 402, 801, 2_000_000_001]), ("element_shell_part_indexes", [2, 0, 1, 1]),
    ("part_ids", [55, 55]), ("part_ids", [7, 9]), ("timesteps", [0., .3, 1.]),
    ("element_shell_is_alive", np.ones((3, 4))), ("element_shell_is_alive", np.zeros((3, 4))),
    ("element_shell_is_alive", np.ones((3, 4), dtype=bool)), ("element_shell_is_alive", np.ones((2, 4))),
    ("element_shell_stress", np.zeros((3, 4, 1, 6))), ("element_shell_stress", np.zeros((3, 4, 100, 6))),
    ("element_shell_stress", np.zeros((3, 4, 2, 5))), ("element_shell_stress", np.zeros((3, 4, 6))),
    ("element_shell_stress", np.full((3, 4, 2, 6), np.inf)),
])
def test_malformed_selection_cannot_choose_a_point(key, replacement):
    with pytest.raises(ValueError):
        fringe_sampling.selection({**arrays(), key: np.asarray(replacement)}, 2, .25, 55)


def test_auto_rejects_an_oversized_population_instead_of_sampling():
    a = arrays()
    a.update(element_shell_ids=np.arange(1, 1002), element_shell_part_indexes=np.zeros(1001, dtype=int),
             element_shell_is_alive=np.ones((3, 1001)), element_shell_stress=np.ones((3, 1001, 2, 6)))
    with pytest.raises(ValueError, match="1000"):
        fringe_sampling.selection(a, 2, .25, None)


@pytest.mark.parametrize("quantity, expected", [
    ("pressure", -2.), ("mean_stress", 2.), ("von_mises", 3.),
    *[(k, v) for k, v in zip(STRESS_KEYS, [4., 1., 1., 0., 0., 0.], strict=True)],
])
def test_all_supported_scalar_projections(quantity, expected):
    values = np.array([[4., 1., 1., 0., 0., 0.]])
    assert fringe_sampling._scalar(values, quantity).tolist() == pytest.approx([expected])


def fixture_plot(source, a):
    from lasso.dyna import ArrayType, D3plot

    plot = D3plot()
    for name, value in a.items():
        plot.arrays[getattr(ArrayType, "global_timesteps" if name == "timesteps" else name)] = value
    plot.arrays[ArrayType.node_ids] = np.arange(1, 17)
    plot.arrays[ArrayType.node_coordinates] = np.zeros((16, 3))
    plot.arrays[ArrayType.element_shell_node_indexes] = np.arange(16).reshape(4, 4)
    plot.arrays[ArrayType.element_shell_effective_plastic_strain] = np.zeros((3, 4, 3))
    plot.write_d3plot(str(source))


@pytest.mark.parametrize("fault", [
    None, "tie", "one_other_component", "wrong_time", "wrong_state", "missing_id", "duplicate_id", "staged",
    "version", "script", "mask", "manifest", "native_csv", "results_csv", "layer", "source", "after_export",
    "conflicting_scalar", "after_render", "inferred_build",
])
def test_explicit_auto_uses_one_native_tensor_and_an_explicit_scalar_point(tmp_path, monkeypatch, fault):
    """Use real d3plot read/write and native extraction checks. Substitute both batch launches."""
    pytest.importorskip("lasso.dyna")
    pytest.importorskip("PIL.Image")
    root = tmp_path / "model"
    root.mkdir()
    source = root / "d3plot"
    a = arrays()
    stress = a["element_shell_stress"]
    if fault == "tie":
        stress[:, :, 0] = stress[:, :, 1]
    fixture_plot(source, a)
    work, exe = tmp_path / "work", tmp_path / "fixture.exe"
    exe.write_bytes(b"offline")
    service = Service(Settings(work, exe, allowed_roots=(root, work)))
    build = "4.13.0.1"
    monkeypatch.setattr(versions, "read_version_resource", lambda _: dict(
        file_version=build, product_version=build, fixed_file_version=build, product_name="LS-PrePost"))
    calls = []
    overview = JobResult(operation="result_info", status="succeeded", job_id="c" * 32,
                         checks=[dict(name="backends_agree", status="passed")],
                         data=dict(state_index_base=1, times=[0., .25, 1.], states=3, parts=[dict(id=55)],
                                   part_id_scope="stored_user_ids"))
    monkeypatch.setattr(service, "result_info", lambda *a, **kw: overview)
    layer = "outer"

    def batch(program, cfile, directory, *, timeout, graphics, operation):
        assert operation == "extract_native_fields" and not graphics and program == exe
        calls.append("tensor")
        rows = [[2, .25, uid, *stress[1, i, 1]] for i, uid in ((3, 802), (2, 801))]
        if fault == "one_other_component":
            rows[0][-1] += 10
        elif fault == "wrong_time":
            rows[0][1] = .5
        elif fault == "wrong_state":
            rows[0][0] = 1
        elif fault == "missing_id":
            rows.pop()
        elif fault == "duplicate_id":
            rows.append(rows[0])
        with (directory / "native.csv").open("w", newline="", encoding="utf8") as stream:
            csv.writer(stream).writerows([["state", "time", "entity_id", *STRESS_KEYS], *rows])
        if fault == "staged":
            (directory / "d3plot").write_bytes(b"changed")
        elif fault == "script":
            (directory / "extract.scl").write_bytes(b"another selector")
        commands = cfile.read_text(encoding="utf8").splitlines()
        echo = [nc.run_script(cfile, "cfile", style="native"), *commands[:2], "ac", *commands[2:]]
        (directory / "lspost.msg").write_text("\n".join(echo), encoding="utf8")
        version = "4.11.0.1" if fault == "version" else build
        source_kind = "filename" if fault == "inferred_build" else "file_version_resource"
        return JobResult(operation=operation, job_id=directory.name, status="unverified",
                         data=dict(returncode=0, graphics=False, launch_mode="c", timed_out=False, diagnostics=[],
                                   argv=[str(exe), f"c={cfile}", "-nographics"], cwd=str(directory),
                                   capabilities=dict(file_version=version, version_source=source_kind)))

    monkeypatch.setattr(native_results, "run_batch", batch)
    real_extract = service.extract_native_fields
    history = []

    def tensor(*args, **kwargs):
        assert args[1:] == ("shell", [801, 802], [2], STRESS_KEYS, layer, "as_stored")
        assert kwargs == {"validity_policy": "alive"}
        job = real_extract(*args, **kwargs)
        folder = Path(job["job_directory"])
        history.append(folder)
        if fault == "mask":
            (folder / "physical-validity.json").write_text("{}")
        elif fault == "manifest":
            (folder / "job.json").write_text("{}")
        elif fault in {"native_csv", "results_csv"}:
            (folder / fault.replace("_", ".")).write_text("invalid")
        elif fault == "source":
            source.write_bytes(b"changed")
        elif fault == "layer":
            job["data"]["integration_point"] = "inner"
        return job

    monkeypatch.setattr(service, "extract_native_fields", tensor)
    real_field = service.extract_field

    def field(*args, **kwargs):
        assert kwargs["state"] == 2 and kwargs["stored_point"] == 2 and kwargs["part_ids"] == [55]
        if fault == "conflicting_scalar":
            # A consistent but displaced scalar export must not pass against point 2.
            kwargs["stored_point"] = 1
        calls.append(kwargs["mask"])
        result = real_field(*args, **kwargs)
        if fault == "conflicting_scalar":
            result["data"]["sampling"]["index"] = 2
        if fault == "after_export":
            (history[0] / "native.csv").write_text("changed")
        return result

    monkeypatch.setattr(service, "extract_field", field)

    def render_script(language, commands, **kwargs):
        calls.append("render")
        if fault == "after_render":
            (history[0] / "extract.scl").write_text("changed")
        directory, _ = service.jobs.create("run_script", {})
        for path in root.iterdir():
            shutil.copyfile(path, directory / path.name)
        (directory / "native.csv").write_text(
            "state,time,entity_id,part_id,stress_x\n2,0.25,801,55,114\n2,0.25,802,55,132\n")
        (directory / "field-ready.txt").write_text("4 2")
        (directory / "fringe.png").write_bytes(b"image placeholder")
        artifacts = [Artifact(path=str(directory / name), kind=kind, size_bytes=(directory / name).stat().st_size,
                              sha256=digest(directory / name), verification="verified")
                     for name, kind in fringe_render.OUTPUTS.items()]
        return JobResult(operation="run_script", job_id=directory.name, status="succeeded",
                         artifacts=artifacts, data={"rendered_source": commands})

    monkeypatch.setattr(service, "run_script", render_script)
    monkeypatch.setattr(fringe_render, "verify_batch", lambda *a, **kw: build)
    monkeypatch.setattr(fringe_render, "verify_titles", lambda *a, **kw: ({"quantity": "stress_x"}, {}))
    monkeypatch.setattr(fringe_image, "compare", lambda *a, **kw: [])
    result = JobResult.model_validate(service.render_fringe(
        str(source), family="shell", quantity="stress_x", units="MPa", time_units="s", part_id=55,
        time=.625, stored_point="auto", layer=layer, averaging="none"))
    manifest = service.jobs.get(result.job_id)
    assert manifest["parameters"]["stored_point"] == "auto"
    if fault:
        assert result.status == "failed" and not result.artifacts and not manifest["artifacts"]
        assert not (work / "jobs" / result.job_id / "fringe.png").exists()
        expected = ["tensor"]
        if fault in {"after_export", "conflicting_scalar", "after_render"}:
            expected += ["alive", "all"]
        if fault == "after_render":
            expected.append("render")
        assert calls == expected, result.error
        if fault == "conflicting_scalar":
            assert "Scalar field" in result.error["message"]
        if fault in {"tie", "one_other_component"}:
            assert "exactly one" in result.error["message"]
        return
    assert result.status == "succeeded", result.error
    assert calls == ["tensor", "alive", "all", "render"]
    assert result.data["requested_stored_point"] == "auto" and result.data["stored_point"] == 2
    assert result.data["point_resolution"]["mismatched_entities"] == [2, 0, 2]
    assert result.data["jobs"]["tensor"] == history[0].name and len(result.artifacts) == 1
    assert any(c.name == "unique_shell_tensor_match" and c.status == "passed" for c in result.checks)
