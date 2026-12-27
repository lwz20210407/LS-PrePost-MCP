"""A08 tensile checks without vendor data, a local installation or a solver."""

import asyncio
import hashlib
import math
from contextlib import asynccontextmanager

import pytest

from examples.workflows import installed_tensile as tensile


@pytest.mark.parametrize(
    ("percent", "rate", "duration"),
    [(20, 10, 21), (10, 20, 5.25), (15, 25, 6.3), (30, 1, 315), (1, 100, 0.105)],
)
def test_nominal_parameters_are_converted_once(percent, rate, duration):
    values = tensile.parameters(percent, rate)
    assert values["SRATE"] == rate / 1000 and values["MAXE"] == percent / 100
    assert values["ENDTIM"] == pytest.approx(duration)
    assert values["ADT"] == pytest.approx(duration / 10000)
    assert values["NPLTC"] == 40 and values["MATID"] == 9999 and values["EOSID"] == 0


@pytest.mark.parametrize(
    ("percent", "rate"),
    [
        (True, 1),
        (0, 1),
        (-5, 1),
        (31, 1),
        (0.2, 1),
        (20, True),
        (20, 0),
        (20, -10),
        (20, 111),
        (25.1, 111),
        (20, math.nan),
        (10, math.inf),
        ("20", 10),
    ],
)
def test_invalid_settings_stop_before_any_file_access(percent, rate, tmp_path):
    with pytest.raises(ValueError):
        asyncio.run(tensile.run(tmp_path / "absent", tmp_path / "out", percent, rate))
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize(("stop", "expected"), [(1, 1), (2, 4), (3, 8), (4, 12)])
def test_velocity_area_stops_at_termination_even_in_ramp(stop, expected):
    # Synthetic unit ramp then hold. Scaled peak 4 mm/ms occurs at 2 ms.
    points = [(0, 0), (1, 2), (2, 2)]
    assert tensile.motion(points, 2, 2, stop) == expected


@pytest.mark.parametrize(
    ("points", "time_scale", "speed_scale", "stop"),
    [
        ([], 1, 1, 1),
        ([(0, 0)], 1, 1, 1),
        ([(1, 0), (2, 1)], 1, 1, 1),
        ([(0, 0), (1, 3)], 1, 1, 2),
        ([(0, 0), (1, 1), (1, 2)], 1, 1, 1),
        ([(0, 0), (2, 1), (1, 2)], 1, 1, 1),
        ([(0, 0), (1, math.nan)], 1, 1, 1),
        ([(0, 0), (math.inf, 1)], 1, 1, 1),
        ([(0, 0), (1, -1)], 1, 1, 1),
        ([(0, 0), (1, 1)], 0, 1, 1),
        ([(0, 0), (1, 1)], 1, -1, 1),
        ([(0, 0), (1, 1)], 1, 1, math.nan),
        ([(0, 0), (1, 0)], 1, 1, 1),
    ],
)
def test_bad_curves_do_not_produce_travel(points, time_scale, speed_scale, stop):
    with pytest.raises(ValueError):
        tensile.motion(points, time_scale, speed_scale, stop)


@pytest.mark.parametrize("normalized", [False, True])
def test_artifact_matches_path_size_validation_and_content(tmp_path, normalized):
    path = tmp_path / "jobs" / "run" / "model.k"
    path.parent.mkdir(parents=True)
    payload = b"*KEYWORD\n*END\n"
    path.write_bytes(payload)
    item = dict(path=str(path), kind="keyword", sha256=hashlib.sha256(payload).hexdigest())
    if normalized:
        item.update(verification="verified", size_bytes=len(payload))
    else:
        item.update(validated=True, size=len(payload))
    result = dict(job_id="run", artifacts=[item])
    assert tensile.artifact(tmp_path, result, "model.k") == path
    for mutation in (
        {"path": str(tmp_path / "model.k")},
        {"kind": "text"},
        {"sha256": "0" * 64},
        {"verification": "unverified"} if normalized else {"validated": False},
        {"size_bytes": 1} if normalized else {"size": 1},
    ):
        with pytest.raises(ValueError):
            tensile.artifact(tmp_path, dict(result, artifacts=[dict(item, **mutation)]), "model.k")


@pytest.mark.parametrize("changed", [0, 1])
def test_template_or_usage_change_stops_before_generation(monkeypatch, tmp_path, changed):
    @asynccontextmanager
    async def offline(*args):
        yield object()

    async def catalog_only(session, profile, operation):
        assert operation == "list_installation_assets"
        return {"templates": [{"id": tensile.ASSET}]}

    pins = [{"sha256": s} for s in tensile.PINS]
    pins[changed]["sha256"] = "0" * 64
    monkeypatch.setattr(tensile, "call", catalog_only)
    monkeypatch.setattr(tensile, "connect_inventory", offline)
    monkeypatch.setattr(tensile, "inventory", lambda *_: {tensile.ASSET: pins})
    with pytest.raises(ValueError, match="Template or usage"):
        asyncio.run(tensile.generate(tmp_path, tmp_path, "full", tensile.parameters(20, 10)))


def test_runtime_gate_accepts_the_reviewed_extra_build_only():
    sha = "7d3e6c93b531e439df1514922acadfc4d410831f83faa2c5a4bef1aecc427cd2"
    caps = {
        "version_source": "file_version_resource",
        "batch": True,
        "version": "4.14",
        "file_version": "4.14.0.1",
        "fixed_file_version": "4.14.0.1",
        "product_version": "4.14.0.1",
        "policy": "best_effort",
    }
    assert tensile.checked_runtime(caps, sha) == dict(
        file_version="4.14.0.1", sha256=sha, policy="best_effort"
    )
    with pytest.raises(ValueError, match="runtime"):
        tensile.checked_runtime(caps, "0" * 64)
    for changes in (
        dict(batch=False),
        dict(version_source="path_hint"),
        dict(version="4.15"),
        dict(file_version="4.14.1.1"),
        dict(product_version="4.14.0.2"),
        dict(fixed_file_version="4.12.0.1"),
    ):
        with pytest.raises(ValueError, match="runtime"):
            tensile.checked_runtime(dict(caps, **changes), sha)
