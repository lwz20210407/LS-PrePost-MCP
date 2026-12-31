"""A08 host-only receipts and reference equations for the reviewed installation."""

import hashlib
import json
import re
from pathlib import Path
from uuid import UUID

import pytest

from examples.workflows import installed_tensile as tensile

CLIENT = Path(tensile.__file__)
EVIDENCE = CLIENT.parents[2] / "docs/decisions/evidence/a08-installed-tensile/observations.json"


def sha(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def test_complete_host_grid_and_request_units():
    data = json.loads(EVIDENCE.read_bytes())
    assert sha(EVIDENCE) == "8cd04a0a4bbfe934d0ed17b06739a01b7f0ced16269b043637a8fce9c397ea90"
    assert data["source_commit"] == "b017fa74d917a125c60bd52605eeee14b0807165"
    assert data["asset"] == tensile.ASSET
    assert data["client_sha256_lf"] == "9114901e438f0303f71248566132cffc8c118a17f05e50adb155d96ffa7ae1fa"
    grid = data["grid"]
    assert grid["count"] == grid["unique_models"] == 240 and grid["failures"] == 0
    assert grid["rates_per_s"] == list(tensile.RATES) and grid["strains_percent"] == [1, 30]
    assert re.fullmatch("[0-9a-f]{64}", grid["model_table_sha256"])
    settings = set()
    for percent in range(1, 31):
        for rate in tensile.RATES:
            values = tensile.parameters(percent, rate)
            settings.add((values["MAXE"], values["SRATE"]))
            assert values["ENDTIM"] == pytest.approx(10.5 * percent / rate, rel=1e-12)
            assert values["ADT"] == pytest.approx(0.00105 * percent / rate, rel=1e-12)
    assert len(settings) == grid["count"]


def test_independent_nominal_input_and_grip_opening():
    rows = json.loads(EVIDENCE.read_bytes())["stdio"]
    assert (
        len({UUID(r["generation"]) for r in rows}) == len({r["model_sha256"] for r in rows}) == len(rows) == 2
    )
    expected = {"compact": (20, 10, 10.773), "full": (10, 20, 5.3865)}
    for row in rows:
        percent, rate, opening = expected.pop(row["profile"])
        assert (row["template_sha256"], row["usage_sha256"]) == tensile.PINS
        assert row["strain_percent"] == percent and row["rate_per_s"] == rate and row["units"] == "mm-ms-kg"
        assert row["parameters"] == tensile.parameters(percent, rate)
        assert row["solver_validated"] is False and row["native"] is None
        fields = row["host"]
        assert fields["end_ms"] == 10.5 * percent / rate and fields["curve_end_ms"] == 2 * fields["end_ms"]
        assert fields["prescribed_opening_mm"] == pytest.approx(opening, rel=1e-12)
        assert fields["prescribed_travel_mm"] == pytest.approx(opening / 2, rel=1e-12)
        assert fields["mesh_sha256"] == tensile.MESH and fields["grip_sizes"] == {"1": 15, "2": 15}
        assert fields["nodes"] == 769 and fields["shells"] == 662
    assert not expected


def test_two_real_grip_cases_per_version_and_old_refusal():
    path = EVIDENCE.with_name("native.json")
    assert sha(path) == "d01e8ec6d02fcb387c11c99914998f1a4884b1829933704bd03ba9ce7f65f6da"
    host, data = (json.loads(p.read_bytes()) for p in (EVIDENCE, path))
    assert data["observations_sha256_lf"] == sha(EVIDENCE)
    assert data["source_commit"] == "c2c26ff3e1dbb299c0ad536a7e4790727daa1249"
    assert data["client_sha256_lf"] == sha(CLIENT)
    assert data["initial_client_sha256_lf"] == host["client_sha256_lf"]
    first = data["rejected_before_launch"]
    assert first["client_sha256_lf"] == data["initial_client_sha256_lf"]
    assert first["file_version"] == "4.14.0.1" and first["jobs"] == 0
    assert first["diagnostic"] == "Unrecognized batch runtime"
    by_profile = {r["profile"]: r for r in host["stdio"]}
    versions = {
        "4.13.0.1": ("primary", data["initial_client_sha256_lf"]),
        "4.14.0.1": ("best_effort", data["client_sha256_lf"]),
    }
    pending = {(v, p) for v in versions for p in by_profile}
    jobs = {UUID(row["generation"]) for row in by_profile.values()}
    runtime = {}
    for row in data["runs"]:
        version, profile = row["file_version"], row["profile"]
        pending.remove((version, profile))
        assert row["client_sha256_lf"] == versions[version][1] and row["policy"] == versions[version][0]
        assert runtime.setdefault(version, row["executable_sha256"]) == row["executable_sha256"]
        jobs.add(UUID(row["generation"]))
        assert row["model_sha256"] == by_profile[profile]["model_sha256"]
        assert row["parameters_sha256"] == by_profile[profile]["parameters_sha256"]
        assert row["max_coordinate_error_mm"] == 0
        assert re.fullmatch("[a-f0-9]{64}", row["exported_sha256"])
        assert [item["action"] for item in row["native"]] == ["inspect_model", "export_keyword"]
        for item in row["native"]:
            jobs.add(UUID(item["job_id"]))
            assert item["status"] == "succeeded" and item["counts"] == dict(nodes=769, elements=662, states=1)
            assert item["parts"] == [1] and re.fullmatch("[a-f0-9]{64}", item["manifest_sha256"])
    assert len(jobs) == 14 and not pending
    assert runtime["4.14.0.1"] == "7d3e6c93b531e439df1514922acadfc4d410831f83faa2c5a4bef1aecc427cd2"
