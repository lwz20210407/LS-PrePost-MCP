"""Offline checks of Q03 shell batches. No native process or solver."""

import csv
import json
from contextlib import contextmanager
from types import SimpleNamespace

import numpy as np
import pytest

from examples.workflows import wide_shell as wide


@pytest.fixture
def arrays():
    n = 2004
    codes = np.full((2, n), 2)
    codes[:, 5] = 1
    codes[1, 9] = 0
    owners = np.ones(n, dtype=int)
    owners[5] = 0
    return dict(
        timesteps=np.array([0.0, 0.5]),
        part_ids=np.array([33, 6]),
        element_shell_ids=np.arange(n, 0, -1, dtype=np.int64) * 7,
        element_shell_part_indexes=owners,
        element_shell_is_alive=codes,
        element_shell_stress=np.arange(2 * n * 3 * 6, dtype=float).reshape(2, n, 3, 6),
    )


def test_sparse_ids_part_and_deletion_before_partition(arrays):
    time, total, ids, _ = wide.population(arrays, 2, 6)
    assert (time, total, len(ids)) == (0.5, 2003, 2002)
    pieces = [ids[part] for part in wide.groups(ids, 1000)]
    assert [len(chunk) for chunk in pieces] == [1000, 1000, 2]
    np.testing.assert_array_equal(np.concatenate(pieces), np.delete(arrays["element_shell_ids"], [5, 9]))
    assert wide.id_hash(ids) != wide.id_hash(ids[::-1])
    assert wide.id_hash(ids) == wide.id_hash(ids.astype(">u4"))
    with pytest.raises(ValueError):
        list(wide.groups(np.r_[ids, ids[0]], 1000))


@pytest.mark.parametrize("size", [0, -1, True, 3.0, 1001])
def test_native_limit_unchanged(size):
    with pytest.raises(ValueError):
        list(wide.groups(np.arange(1, 2000), size))


@pytest.mark.parametrize("error", ["missing", "codes", "unknown part", "id", "duplicate time", "close time"])
def test_require_physical_and_temporal_identity(arrays, error):
    if error == "missing":
        del arrays["element_shell_is_alive"]
    elif error == "codes":
        arrays["element_shell_is_alive"][1, 0] = 1
    elif error == "unknown part":
        arrays["part_titles_ids"] = arrays.pop("part_ids")
    elif error == "id":
        arrays["element_shell_ids"][0] = 2_000_000_001
    elif error == "duplicate time":
        arrays["timesteps"][0] = 0.5
    else:
        arrays["timesteps"][0] = 0.5 - 7.5e-7
    with pytest.raises(ValueError):
        wide.population(arrays, 2, 6)


def proofs(ids, stored, observed):
    return [
        dict(
            job_id=f"{i:032x}",
            version="4.13.0.1",
            count=len(ids[p]),
            ids_sha256=wide.id_hash(ids[p]),
            selector="outer",
            **wide.sampling.candidates(stored[p], observed[p]),
        )
        for i, p in enumerate(wide.groups(ids, 1000))
    ]


@pytest.mark.parametrize("issue", ["ambiguous", "quiet batch", "signed shear", "mixed layer", "zeros"])
def test_batch_and_whole_selection_must_both_resolve(arrays, issue):
    _, _, ids, stored = wide.population(arrays, 2, 6)
    observed = stored[:, 2].copy()
    if issue == "ambiguous":
        stored[-2:, 0] = observed[-2:]
    elif issue == "quiet batch":
        observed[0] *= 1e8
        stored[0, 2] = observed[0]
        observed[-1, 5] *= -1
    elif issue == "signed shear":
        observed[-1, 5] *= -1
    elif issue == "mixed layer":
        observed[-2:] = stored[-2:, 1]
    else:
        stored.fill(0)
        observed.fill(0)
    result, reason = wide.reconcile(ids, stored, observed, proofs(ids, stored, observed), 1000, "outer")
    assert reason
    if issue in ("ambiguous", "quiet batch"):
        assert result["matches"] == [3]
    elif issue == "zeros":
        assert result["matches"] == [1, 2, 3]
    else:
        assert not result["matches"]


@pytest.mark.parametrize("problem", ["version", "job", "order", "candidate", "layer", "missing", "extra"])
def test_no_mixed_or_incomplete_receipts(arrays, problem):
    _, _, ids, stored = wide.population(arrays, 2, 6)
    observed = stored[:, 1]
    rows = proofs(ids, stored, observed)
    if problem == "version":
        rows[-1]["version"] = "4.11.0.1"
    elif problem == "job":
        rows[1]["job_id"] = rows[0]["job_id"]
    elif problem == "order":
        rows[0], rows[1] = rows[1], rows[0]
    elif problem == "candidate":
        rows[1]["matches"] = [1]
    elif problem == "layer":
        rows[0]["selector"] = "inner"
    elif problem == "missing":
        rows.pop()
    else:
        rows.append(dict(rows[0], job_id="a" * 32))
    with pytest.raises(ValueError):
        wide.reconcile(ids, stored, observed, rows, 1000, "outer")


@pytest.mark.parametrize("mode", ["reader", "matched", "zero", "changed", "wrong ID", "stop", "input"])
def test_pipeline_does_not_publish_partial_or_unresolved_fields(tmp_path, monkeypatch, arrays, mode):
    source = tmp_path / "input" / "d3plot"
    source.parent.mkdir()
    source.write_bytes(b"offline")
    output = tmp_path / "out"
    if mode == "zero":
        arrays["element_shell_stress"].fill(0)
    calls = []

    @contextmanager
    def reader(*_, **kwargs):
        header = SimpleNamespace(has_element_deletion_data=True, n_adapted_element_pairs=0)
        yield SimpleNamespace(open=lambda **k: SimpleNamespace(arrays=arrays, header=header))

    def point(service, src, work, family, state, time, part_id, total, ids, stored, n):
        folder = work / "jobs" / f"{n:032x}"
        folder.mkdir(parents=True)
        hashes = {}
        for name in ("stress.csv", "stress.npz"):
            (folder / name).write_bytes(bytes([n]))
            hashes[name] = wide.digest(folder / name)
        return dict(point=n, job_id=folder.name, sha256=hashes)

    def batch(service, src, work, exe, family, state, time, ids, stored, selector, staged):
        calls.append(ids)
        assert len(ids) <= 1000 and staged == {"d3plot": wide.digest(source)}
        if len(calls) == 2:
            if mode == "stop":
                raise ValueError("interrupted")
            if mode == "input":
                source.write_bytes(b"changed")
            if mode == "changed":
                (work / "jobs" / f"{101:032x}" / "results.csv").write_bytes(b"overwritten")
            if mode == "wrong ID":
                ids[0] = calls[0][0]
        path = work / "jobs" / f"{100 + len(calls):032x}" / "results.csv"
        path.parent.mkdir(parents=True)
        values = stored[:, 1]
        with path.open("w", encoding="utf8", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["state", "time", "entity_id", *wide.sampling.STRESS_KEYS])
            for uid, row in zip(ids[::-1], values[::-1], strict=True):
                writer.writerow([state, time, uid, *row])
        return dict(
            job_id=path.parent.name,
            version="4.13.0.1",
            selector=selector,
            sha256={"results.csv": wide.digest(path)},
            **wide.sampling.candidates(stored, values),
        )

    monkeypatch.setattr(wide, "reading_family", reader)
    monkeypatch.setattr(wide, "Service", lambda settings: object())
    monkeypatch.setattr(wide.sampling, "read_point", point)
    monkeypatch.setattr(wide.sampling, "native_point", batch)
    settings = dict(state=2, part_id=6, layer="outer", native_executable=None if mode == "reader" else source)
    if mode in ("changed", "wrong ID", "stop", "input"):
        with pytest.raises(ValueError):
            wide.run(source, output, **settings)
        assert not (output / "comparison.json").exists()
        return
    result = wide.run(source, output, **settings)
    assert json.loads((output / "comparison.json").read_bytes()) == result
    if mode == "reader":
        assert result["status"] == "reader_verified" and not calls and "verified" not in result
        return
    assert list(map(len, calls)) == [1000, 1000, 2]
    assert [uid for group in calls for uid in group] == wide.population(arrays, 2, 6)[2].tolist()
    if mode == "zero":
        assert result["status"] == "rejected" and "verified" not in result and "mapping" not in result
    else:
        assert result["status"] == "matched" and result["mapping"] == {"outer": 2}
        assert len(result["verified"]) == 2
        assert all((output / path).read_bytes() == b"\x02" for path in result["verified"].values())
    with pytest.raises(FileExistsError):
        wide.run(source, output, **settings)


def test_reject_adaptive_before_any_reader_or_native_work(tmp_path):
    src = tmp_path / "input" / "d3plot"
    src.parent.mkdir()
    src.write_bytes(b"ordinary")
    (src.parent / "d3plotaa01").write_bytes(b"adaptive")
    output = tmp_path / "out"
    with pytest.raises(ValueError, match="Adaptive"):
        wide.run(src, output, state=1, layer="inner")
    assert not output.exists()
