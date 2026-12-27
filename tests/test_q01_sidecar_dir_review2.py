"""Q01 review2 regressions: sidecar binout / ASCII inventory must ignore directories."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.domain.results import lasso_backend as lb
from ls_prepost_mcp.domain.results import mpp_shards
from ls_prepost_mcp.service import Service

CUBE = np.array(
    [[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0], [0, 0, 1], [1, 0, 1], [1, 1, 1], [0, 1, 1]],
    dtype=float,
)
TIMES = [0.0, 1.0e-3, 2.0e-3]
EMPTY_BINOUT = {"files": [], "databases": [], "entries": {}, "split_over_shards": {}}


def _mock_d3plot(folder: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    source = folder / "d3plot"
    source.write_bytes(b"synthetic controlled d3plot fixture")
    arrays = {
        "timesteps": np.array(TIMES),
        "part_ids": np.array([1, 2]),
        "part_titles_ids": np.array([1, 2]),
        "part_titles": np.array([b"lower", b"upper"]),
    }
    header_words = {
        "neiph_solid": 0,
        "neips_shell_tshell": 0,
        "neipb_beam": 0,
        "strain_tensor_stored": False,
        "plastic_strain_tensor_stored": False,
        "thermal_strain_tensor_stored": False,
        "deletion_data_stored": True,
    }
    monkeypatch.setattr(lb, "_arrays", lambda path: dict(arrays))
    monkeypatch.setattr(lb, "header", lambda path: dict(header_words))
    return source


def _write_real_d3plot(folder: Path) -> Path:
    dyna = pytest.importorskip("lasso.dyna")
    folder.mkdir(parents=True, exist_ok=True)
    coords = np.vstack([CUBE, CUBE + [0, 0, 1]])
    plot = dyna.D3plot()
    a = plot.arrays
    a[dyna.ArrayType.node_coordinates] = coords
    a[dyna.ArrayType.node_ids] = np.arange(1, 17)
    a[dyna.ArrayType.element_solid_node_indexes] = np.array([np.arange(8), np.arange(8, 16)])
    a[dyna.ArrayType.element_solid_part_indexes] = np.array([0, 1])
    a[dyna.ArrayType.element_solid_ids] = np.array([10, 20])
    a[dyna.ArrayType.part_ids] = np.array([1, 2])
    a[dyna.ArrayType.part_titles_ids] = np.array([1, 2])
    a[dyna.ArrayType.part_titles] = np.array([b"lower".ljust(72), b"upper".ljust(72)])
    a[dyna.ArrayType.global_timesteps] = np.array(TIMES)
    a[dyna.ArrayType.node_displacement] = np.repeat(coords[None], 3, axis=0)
    a[dyna.ArrayType.element_solid_stress] = np.zeros((3, 2, 1, 6))
    a[dyna.ArrayType.element_solid_is_alive] = np.array([[1, 1], [1, 1], [1, 0]], dtype=float)
    plot.write_d3plot(str(folder / "d3plot"))
    return folder / "d3plot"


def _write_binout_shard(path: Path, database: str = "glstat") -> None:
    pytest.importorskip("lasso.dyna")
    from lasso.dyna.lsda_py3 import Lsda

    f = Lsda(str(path), "w")
    f.cd(f"/{database}/metadata", 1)
    f.write("date", Lsda.I1, [ord(c) for c in "synthetic"])
    f.cd(f"/{database}/d000001", 1)
    f.write("time", Lsda.R8, [0.0])
    f.write("kinetic_energy", Lsda.R8, [1.5])
    f.close()


def test_same_name_empty_ascii_and_binout_directories_are_ignored(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = _mock_d3plot(tmp_path / "run", monkeypatch)
    for name in ("glstat", "matsum", "rcforc", "secforc", "nodout", "binout", "binout0000", "d3hsp", "notes"):
        (source.parent / name).mkdir()
    before = sorted(p.name for p in source.parent.iterdir())

    overview = lb.overview(source)
    assert overview["ascii_files"] == []
    assert overview["binout_files"] == []
    assert overview["binout_databases"] == []
    assert overview["binout_entries"] == {}
    assert overview["binout_split"] == {}

    result = JobResult.model_validate(Service(Settings(tmp_path)).result_info("run/d3plot"))
    assert result.status == "succeeded", result.error
    assert result.data["ascii_files"] == []
    assert result.data["binout"] == EMPTY_BINOUT
    assert sorted(p.name for p in source.parent.iterdir()) == before


def test_nonempty_same_name_directories_are_ignored(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = _mock_d3plot(tmp_path / "run", monkeypatch)
    for name in ("glstat", "rcforc", "binout", "binout0000"):
        sub = source.parent / name
        sub.mkdir()
        (sub / "nested.txt").write_text("nested content\n", encoding="utf-8")

    result = JobResult.model_validate(Service(Settings(tmp_path)).result_info("run/d3plot"))
    assert result.status == "succeeded", result.error
    assert result.data["ascii_files"] == []
    assert result.data["binout"] == EMPTY_BINOUT


def test_only_directories_beside_d3plot_has_empty_sidecars(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = _mock_d3plot(tmp_path / "run", monkeypatch)
    for name in ("empty_a", "empty_b", "d3hsp", "d3plot01"):
        (source.parent / name).mkdir()

    result = JobResult.model_validate(Service(Settings(tmp_path)).result_info("run/d3plot"))
    assert result.status == "succeeded", result.error
    assert result.data["ascii_files"] == []
    assert result.data["binout"] == EMPTY_BINOUT


def test_mixed_valid_ascii_files_and_same_name_directories(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = _mock_d3plot(tmp_path / "run", monkeypatch)
    (source.parent / "glstat").write_text("ascii glstat\n", encoding="utf-8")
    (source.parent / "nodout").write_text("ascii nodout\n", encoding="utf-8")
    for name in ("matsum", "rcforc", "binout", "binout0000", "d3hsp", "other_dir"):
        (source.parent / name).mkdir()

    result = JobResult.model_validate(Service(Settings(tmp_path)).result_info("run/d3plot"))
    assert result.status == "succeeded", result.error
    assert result.data["ascii_files"] == ["glstat", "nodout"]
    assert result.data["binout"] == EMPTY_BINOUT


def test_mixed_real_binout_shard_and_same_name_directories(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = _mock_d3plot(tmp_path / "run", monkeypatch)
    _write_binout_shard(source.parent / "binout0001", "glstat")
    (source.parent / "matsum").write_text("ascii matsum\n", encoding="utf-8")
    for name in ("binout", "binout0000", "glstat", "rcforc", "d3hsp"):
        (source.parent / name).mkdir()

    result = JobResult.model_validate(Service(Settings(tmp_path)).result_info("run/d3plot"))
    assert result.status == "succeeded", result.error
    assert result.data["binout"]["files"] == ["binout0001"]
    assert result.data["binout"]["databases"] == ["glstat"]
    assert result.data["binout"]["entries"] == {"glstat": ["binout0001"]}
    assert result.data["binout"]["split_over_shards"] == {}
    assert result.data["ascii_files"] == ["matsum"]


@pytest.mark.parametrize("suffix", ["%002", "%003.backup"])
def test_continuation_directories_rejected_before_opening_any_shard(tmp_path: Path, suffix: str) -> None:
    base = tmp_path / "binout0000"
    base.write_bytes(b"must not be opened")
    (tmp_path / (base.name + suffix)).mkdir()
    with pytest.raises(lb.ResultsError, match="continuation.*not a regular file"):
        mpp_shards._open(lambda _: pytest.fail("reader must not run"), base)


def test_mpp_shards_lasso_reads_only_accepts_standard_continuations(tmp_path: Path) -> None:
    base = tmp_path / "binout0000"
    cont = tmp_path / "binout0000%001"
    base.write_bytes(b"base")
    cont.write_bytes(b"continuation")

    assert mpp_shards.lasso_reads(base) == [base, cont]

    # Counter-example: a nonstandard continuation *file* is still refused.
    (tmp_path / "binout0000%004.backup").write_bytes(b"not lsda")
    with pytest.raises(lb.ResultsError, match="continuation"):
        mpp_shards.lasso_reads(base)


def test_confinement_still_enforced_for_real_binout_files_and_continuations(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = _mock_d3plot(tmp_path / "run", monkeypatch)
    (source.parent / "binout").mkdir()
    (source.parent / "glstat").mkdir()
    (source.parent / "binout0000").write_bytes(b"x")
    (source.parent / "binout0000%001").write_bytes(b"x")
    (source.parent / "binout0000%notes").mkdir()

    checked: list[str] = []
    real_input_path = Settings.input_path

    def spy(self: Settings, value: str, **kwargs):
        name = Path(value).name
        checked.append(name)
        if name == "binout0000%001":
            raise ValueError("Input is outside the configured allowed roots")
        return real_input_path(self, value, **kwargs)

    monkeypatch.setattr(Settings, "input_path", spy)
    monkeypatch.setattr(lb, "overview", lambda *a, **k: pytest.fail("overview called before confinement"))
    with pytest.raises(ValueError, match="allowed roots"):
        Service(Settings(tmp_path)).result_info("run/d3plot")
    assert {"binout0000", "binout0000%001"} <= set(checked)
    assert "binout" not in checked and "binout0000%notes" not in checked


def test_symlinks_keep_security_boundary_and_ignore_directory_links(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = tmp_path / "ws"
    outside = tmp_path / "outside"
    outside.mkdir()
    secret = outside / "secret_binout"
    secret.write_bytes(b"outside")

    source = _mock_d3plot(workspace / "run", monkeypatch)
    target_dir = workspace / "real_dir"
    target_dir.mkdir()
    try:
        (source.parent / "glstat").symlink_to(target_dir, target_is_directory=True)
        (source.parent / "binout0000").symlink_to(target_dir, target_is_directory=True)
    except OSError:
        pytest.skip("symbolic links are not permitted on this host")

    result = JobResult.model_validate(Service(Settings(workspace)).result_info("run/d3plot"))
    assert result.status == "succeeded", result.error
    assert result.data["ascii_files"] == []
    assert result.data["binout"] == EMPTY_BINOUT

    (source.parent / "binout0001").symlink_to(secret)
    with pytest.raises((ValueError, PermissionError), match="outside"):
        Service(Settings(workspace)).result_info("run/d3plot")


def test_real_d3plot_with_same_name_sidecar_directories(tmp_path: Path) -> None:
    source = _write_real_d3plot(tmp_path / "run")
    (source.parent / "secforc").write_text("ascii secforc\n", encoding="utf-8")
    for name in ("glstat", "matsum", "rcforc", "binout", "binout0000", "d3hsp", "empty_sub"):
        (source.parent / name).mkdir()
    before = sorted(p.name for p in source.parent.iterdir())

    result = JobResult.model_validate(Service(Settings(tmp_path)).result_info("run/d3plot"))
    assert result.status == "succeeded", result.error
    assert result.data["states"] == 3
    assert result.data["ascii_files"] == ["secforc"]
    assert result.data["binout"] == EMPTY_BINOUT
    assert sorted(p.name for p in source.parent.iterdir()) == before
