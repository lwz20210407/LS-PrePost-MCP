"""Q05 uses the Q06 owner and compares against the unmodified history samples."""

import csv
from pathlib import Path

import pytest

from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.domain.results import lasso_backend, mpp_shards
from ls_prepost_mcp.domain.results.lasso_backend import binout_curves as real_reader
from ls_prepost_mcp.domain.results.mpp_shards import catalog as real_catalog
from tests import test_binout_database_verification as binary_checks

binary_scene = binary_checks.scene

TIMES = [0.0, 1e-8, 1.0]


@pytest.fixture
def case(binary_scene, monkeypatch):
    scene = binary_scene
    scene.entries.update(matsum=[scene.owner.name], glstat=[scene.owner.name])
    scene.readbacks = []
    scene.curve = {
        "database": "matsum",
        "branch": None,
        "backend": "lasso-python",
        "component": "kinetic_energy",
        "shards": [scene.owner.name],
        "repeated_times_dropped": 0,
        "time": TIMES,
        "ids": [8, 31],
        "values": [[0.0, 0.0], [1.0, 2.0], [3.0, 6.0]],
        "entity_metadata": {},
    }
    scene.expected = {(8, -1): [0.0, 1.0, 3.0], (31, -1): [0.0, 2.0, 6.0]}

    def read(path, db, component, branch=None, shard=None):
        assert path == scene.source and db == scene.curve["database"] and component == "kinetic_energy"
        assert branch is None and shard is None
        scene.readbacks.append(db)
        return dict(scene.curve)

    monkeypatch.setattr(lasso_backend, "binout_curves", read)
    return scene


def extract(scene, *, domain="part", native=True):
    result = scene.service.extract_history(
        str(scene.source),
        domain,
        "kinetic_energy",
        [31, 8] if domain == "part" else None,
        source_kind="binout",
        units="J",
        time_units="ms",
        native_check=native,
    )
    JobResult.model_validate(result)
    assert scene.service.jobs.get(result["job_id"])["result"] == result
    return result


def failed(scene, reason):
    result = extract(scene)
    assert result["status"] == "failed" and result["artifacts"] == []
    assert reason in result["error"]["message"], result["error"]


def successful(scene, result, expected):
    assert result["status"] == "succeeded", result["error"]
    assert len(result["artifacts"]) == len(expected)
    for artifact, uid in zip(result["artifacts"], expected, strict=True):
        assert artifact["verification"] == "verified"
        meta = artifact["metadata"]
        assert meta["units"] == {"time": "ms", "value": "J"}
        assert meta["entity_id"] == uid and meta["merge"]["shards"] == [scene.owner.name]
        with Path(artifact["path"]).open(newline="", encoding="utf8") as stream:
            rows = list(csv.DictReader(stream))
        assert [float(row["value"]) for row in rows] == scene.expected[uid or 0, -1]
    return result["data"]["native_comparison"]


def test_mpp_part_orders_ids_and_matches_one_native_job_and_owner(case):
    result = extract(case)
    proof = successful(case, result, [31, 8])
    assert len(case.runs) == 1 and case.readbacks == ["matsum", "matsum"]
    assert (proof["curves"], proof["samples"]) == (2, 6)
    assert proof["symbol"] == "BINOUT_MATSUM_KINETIC_ENERGY"
    assert proof["owner"] == case.owner.name and proof["file_version"] == "4.13.0.1"
    assert set(proof["family_sha256"]) == {case.owner.name, case.source.name}
    assert proof["max_absolute_error"] == proof["max_time_absolute_error"] == 0
    assert proof["value_atol_by_entity"] == {"31": 6e-6, "8": 3e-6}
    parent = case.service.jobs.get(proof["database_job_id"])
    assert parent["parameters"]["time_units"] == "ms"
    assert [parent["native_job"]] == proof["job_ids"]


def test_mpp_global_has_no_fabricated_user_id(case):
    case.curve.update(database="glstat", ids=None, values=[0.0, 1.0, 3.0])
    case.expected = {(0, -1): [0.0, 1.0, 3.0]}
    proof = successful(case, extract(case, domain="global"), [None])
    assert proof["symbol"] == "BINOUT_GLSTAT_KINETIC_ENERGY"
    assert proof["curves"] == 1 and proof["value_atol_by_entity"] == {"None": 3e-6}


@pytest.mark.parametrize("reason", ["multiple_shards", "duplicates", "continuation", "catalog", "time"])
def test_mpp_keeps_ambiguous_splits_ineligible_and_does_not_start_a_process(case, reason):
    if reason == "multiple_shards":
        case.curve["shards"].append(case.source.name)
    if reason == "duplicates":
        case.curve["repeated_times_dropped"] = 1
    if reason == "continuation":
        case.owner.with_name(case.owner.name + "%001").write_bytes(b"more")
    if reason == "catalog":
        case.entries["matsum"].append(case.source.name)
    if reason == "time":
        case.curve["time"] = [0.0, 0.0, 1.0]
    failed(
        case,
        {
            "multiple_shards": "one owning shard",
            "duplicates": "one owning shard",
            "continuation": "size continuations",
            "catalog": "uniquely owned",
            "time": "strictly increasing",
        }[reason],
    )
    assert not case.runs


def test_host_only_united_histories_keep_the_old_path(case):
    case.curve["shards"].append(case.source.name)
    result = extract(case, native=False)
    assert result["status"] == "succeeded" and result["data"]["native_comparison"] is None
    assert not case.runs and case.readbacks == ["matsum"]


@pytest.mark.parametrize(
    "mutation, reason",
    [
        ("changed_source", "changed before native"),
        ("changed_host", "history samples differ"),
        ("changed_raw", "changed MPP history"),
        ("changed_receipt", "receipt differs"),
        ("changed_values", "value differs"),
        ("changed_while_reading", "outputs changed"),
    ],
)
def test_mpp_history_does_not_trust_a_second_read_or_a_mutated_receipt(case, monkeypatch, mutation, reason):
    from ls_prepost_mcp import native_binout_database

    original = case.service.extract_database
    reader = lasso_backend.binout_curves
    compare = native_binout_database.compare
    if mutation == "changed_source":

        def change(*a, **kw):
            result = reader(*a, **kw)
            case.source.write_text("mutated before Q06")
            return result

        monkeypatch.setattr(lasso_backend, "binout_curves", change)
    if mutation == "changed_values":
        case.expected[31, -1][-1] += 0.1
    if mutation == "changed_while_reading":
        count = []

        def interfere(path, *a):
            result = compare(path, *a)
            count.append(1)
            if len(count) == 2:
                path.write_text("modified after comparison")
            return result

        monkeypatch.setattr(native_binout_database, "compare", interfere)

    def wrap(*a, **kw):
        if mutation == "changed_host":
            case.curve["values"][-1][1] += 1e-9
        result = original(*a, **kw)
        if mutation == "changed_raw":
            native_id = result["data"]["native_comparison"]["job_id"]
            (case.service.jobs.root / native_id / "database-native.csv").write_text("changed")
        elif mutation == "changed_receipt":
            result["data"]["native_comparison"]["owner"] = case.source.name
        return result

    monkeypatch.setattr(case.service, "extract_database", wrap)
    failed(case, reason)


def test_two_physical_lsda_files_dispatch_by_branch(case, monkeypatch):
    pytest.importorskip("lasso.dyna")
    from tests.test_results_target_tools import _shard

    _shard(case.owner, "matsum", [0.0, 1.0, 2.0], ids=[8, 31], component="kinetic_energy")
    _shard(case.source, "glstat", [0.0, 1.0, 2.0], component="internal_energy")
    monkeypatch.setattr(lasso_backend, "binout_curves", real_reader)
    monkeypatch.setattr(mpp_shards, "catalog", real_catalog)
    raw = real_reader(case.source, "matsum", "kinetic_energy")
    assert raw["shards"] == [case.owner.name] and raw["ids"] == [8, 31]
    assert extract(case, native=False)["status"] == "succeeded"
    # Native test double deliberately has a different time axis.
    failed(case, "time axis differs")
    assert len(case.runs) == 1
