"""Q06 binary ID axes and native verification through the public dispatcher, no process launch."""

import csv
from pathlib import Path
from types import SimpleNamespace

import pytest

from ls_prepost_mcp import native_binout_database as binary
from ls_prepost_mcp import native_binout_scl as scripts
from ls_prepost_mcp import native_results
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.domain.results import lasso_backend
from ls_prepost_mcp.service import Service


@pytest.fixture
def scene(tmp_path, monkeypatch):
    folder = tmp_path / "public"
    folder.mkdir()
    source, owner = (folder / f"binout{n:04d}" for n in (7, 4))
    source.write_text("source requested by the caller")
    owner.write_text("unique owner of target branch")
    binary_path = tmp_path / "versioned-test-double"
    binary_path.write_bytes(b"unexecutable")
    state = SimpleNamespace(
        source=source,
        owner=owner,
        exe=binary_path,
        service=Service(Settings(tmp_path / "work", binary_path, (folder,))),
        entries={},
        runs=[],
        version="4.13.0.1",
        mutate=None,
        expected=None,
        curve=None,
    )
    monkeypatch.setattr(Settings, "native_executable", lambda _: binary_path)
    monkeypatch.setattr(
        binary,
        "require_capability",
        lambda *_: dict(file_version=state.version, version_source="file_version_resource"),
    )
    monkeypatch.setattr(
        binary.mpp_shards, "catalog", lambda _: dict(entries=state.entries, shards=[owner.name, source.name])
    )

    def reader(path, name, component, branch, shard):
        assert path == source and name == state.curve["database"] and component == state.curve["component"]
        assert branch == state.curve["branch"] and shard in (None, owner.name)
        return state.curve

    def capture(exe, command, directory, *, timeout, graphics, operation):
        assert exe == binary_path and operation == "verify_binout_database" and not graphics
        assert (
            command == directory / "commands.cfile"
            and (directory / "input_data").read_bytes() == owner.read_bytes()
        )
        script = (directory / "database.scl").read_text(encoding="utf8")
        state.runs.append(script)
        rows = [list(scripts.HEADER)]
        for (uid, side), values in reversed(list(state.expected.items())):
            assert f"={uid};" in script
            rows.extend(
                [uid, side, i, t, v] for i, (t, v) in enumerate(zip([0.0, 1e-8, 1.0], values, strict=True), 1)
            )
        if state.mutate:
            state.mutate(directory, rows)
        with (directory / "database-native.csv").open("w", newline="", encoding="utf8") as fp:
            csv.writer(fp).writerows(rows)
        return JobResult(operation=operation, status="unverified", job_id=directory.name, backend="mock")

    monkeypatch.setattr(lasso_backend, "binout_curves", reader)
    monkeypatch.setattr(native_results, "run_batch", capture)
    return state


def run(
    scene,
    db="rcforc",
    field="x_force",
    ids=None,
    *,
    branch=None,
    native=True,
    curve=None,
    expected=None,
    split=False,
    **opts,
):
    scene.entries[(db if not branch else db + "/" + branch)] = (
        [scene.owner.name, scene.source.name] if split else [scene.owner.name]
    )
    base = dict(
        database=db,
        branch=branch,
        backend="lasso-python",
        component=field,
        shards=[scene.owner.name],
        repeated_times_dropped=0,
        time=[0.0, 1e-8, 1.0],
        ids=[33, 33],
        values=[[0.0, 0.0], [2.0, -2.0], [3.0, -3.0]],
        entity_metadata=dict(side=[0, 1]),
    )
    scene.curve = {**base, **(curve or {})}
    scene.expected = expected or {(33, 0): [0.0, 2.0, 3.0], (33, 1): [0.0, -2.0, -3.0]}
    payload = scene.service.extract_database(
        str(scene.source), db, field, "as_stored", branch=branch, entity_ids=ids, native_check=native, **opts
    )
    if payload["job_id"]:
        assert scene.service.jobs.get(payload["job_id"])["result"] == payload
    return payload


def successful(payload):
    assert payload["status"] == "succeeded", payload.get("error")
    JobResult.model_validate(payload)
    assert payload["artifacts"][0]["verification"] == "verified"
    assert {c["name"] for c in payload["checks"] if c["status"] == "passed"} == {
        "native_binout_agreement",
        "input_bytes_unchanged",
    }
    proof = payload["data"]["native_comparison"]
    assert proof["status"] == "verified" and proof["owner"] == "binout0004"
    assert set(proof["family_sha256"]) == {"binout0004", "binout0007"}
    assert proof["max_abs_error"] == proof["max_time_error"] == 0
    return proof


def failed(payload, reason):
    assert payload["status"] == "failed" and not payload["artifacts"]
    assert reason.casefold() in payload["error"]["message"].casefold(), payload["error"]


def test_contacts_require_the_actual_side_and_preserve_both_series(scene):
    result = run(scene, ids=[33])
    proof = successful(result)
    (script,) = scene.runs
    assert proof["symbol"] == "BINOUT_RCFORC_FORCE_X"
    assert proof["series"] == 2 and proof["samples"] == 6
    assert "p.idtype=BINOUT_RCFORC_ID_MASTER" in script and "p.idtype=BINOUT_RCFORC_ID_SLAVE" in script
    assert script.count("if(p.idtype!=BINOUT_IDTYPE_NONE)") == 2
    assert script.count("SCLBinoutReadFloatArray(h,BINOUT_RCFORC_FORCE_X") == 4
    assert script.count("SCLBinoutReadFloatArray(h,BINOUT_RCFORC_X") == 4
    assert "t[i]=-987.125;probe[i]=654.25;" in script
    assert "v[i]=-987.125;probe[i]=654.25;" in script
    assert "if(v[i]!=probe[i])" in script and "if(t[i]!=probe[i])" in script
    assert "for(j=0;j<ni;j=j+1)uids[j]=-1;" in script
    assert result["data"]["ids"] == [33, 33] and result["data"]["stored_columns"] == [0, 1]
    with Path(result["artifacts"][0]["path"]).open(newline="") as stream:
        rows = list(csv.reader(stream))
    assert rows[0] == ["time", "entity_id", "side", "x_force"]
    assert rows[-1] == ["1.0", "33", "1", "-3.0"]
    assert scene.service.jobs.get(result["job_id"])["native_job"] == proof["job_id"]


@pytest.mark.parametrize(
    "component,axis,uid,token",
    [
        ("x_force", "force_ids", 2, "BINOUT_SPCFORC_FORCE_X"),
        ("z_moment", "moment_ids", 100, "BINOUT_SPCFORC_MOMENT_Z"),
    ],
)
def test_spcforc_reads_the_component_specific_stored_registry(scene, component, axis, uid, token):
    curve = dict(ids=None, entity_metadata=dict(force_ids=[2, 4], moment_ids=[100, 200], spc_ids=[999, 998]))
    result = run(scene, "spcforc", component, [uid], curve=curve, expected={(uid, -1): [0.0, 2.0, 3.0]})
    assert successful(result)["symbol"] == token
    assert result["data"]["entity_metadata"]["entity_id_source"] == axis
    assert result["data"]["ids"] == [uid]
    assert "p.idtype=BINOUT_SPCFORC_ID" in scene.runs[0]
    assert "BINOUT_SPCFORC_" + axis.upper() in scene.runs[0]
    default = run(scene, "spcforc", component, curve=curve, native=False)
    assert default["status"] == "succeeded" and default["data"]["ids"] == curve["entity_metadata"][axis]
    assert "native_comparison" not in default["data"] and len(scene.runs) == 1


def test_constant_elout_beam_ids_are_read_once_only_after_all_states_agree(scene):
    scene.version = "4.14.0.1"  # The reference SCLBinout path for this exact layout.
    curve = dict(ids=[1000000] * 3, values=[0.0, -2.0, 4.0], entity_metadata={})
    result = run(
        scene, "elout", "axial", branch="beam", curve=curve, expected={(1000000, -1): [0.0, -2.0, 4.0]}
    )
    assert successful(result)["symbol"] == "BINOUT_ELOUT_AXIAL"
    assert "p.idtype=BINOUT_ELOUT_ID_BEAM;" in scene.runs[0]
    assert result["data"]["ids"] == [1000000]
    assert result["data"]["entity_metadata"]["entity_id_source"] == "ids (identical at every stored state)"
    curve.update(ids=[1000000, 1000001, 1000000])
    failed(run(scene, "elout", "axial", branch="beam", curve=curve), "vary by state")
    assert len(scene.runs) == 1


@pytest.mark.parametrize(
    "name,field,token",
    [
        ("matsum", "x_momentum", "BINOUT_MATSUM_MOMENTUM_X"),
        ("matsum", "z_rbvelocity", "BINOUT_MATSUM_RBVELOCITY_Z"),
        ("nodout", "x_displacement", "BINOUT_NODOUT_DISPLACEMENT_X"),
        ("nodout", "rz_velocity", "BINOUT_NODOUT_VELOCITY_RZ"),
        ("sleout", "friction_energy", "BINOUT_SLEOUT_FRICTION_ENERGY"),
    ],
)
def test_requested_order_and_named_channels(scene, name, field, token):
    result = run(
        scene,
        name,
        field,
        [8, 2],
        curve=dict(ids=[2, 8], entity_metadata={}),
        expected={(2, -1): [0.0, 2.0, 3.0], (8, -1): [0.0, -2.0, -3.0]},
    )
    assert successful(result)["symbol"] == token and token in scene.runs[0]
    assert result["data"]["ids"] == [8, 2] and result["data"]["stored_columns"] == [1, 0]


def test_glstat_reuses_the_exact_stored_component_and_does_not_emit_a_user_id(scene):
    result = run(
        scene,
        "glstat",
        "sliding_interface_energy",
        curve=dict(ids=None, values=[0.0, 1.0, 2.0], entity_metadata={}),
        expected={(0, -1): [0.0, 1.0, 2.0]},
    )
    assert successful(result)["symbol"] == "BINOUT_GLSTAT_SLIDING_INTERFACE_ENERGY"
    assert result["data"]["ids"] is None
    assert result["data"]["column_name"] == "sliding_interface_energy"
    failed(run(scene, "glstat", "sliding_energy"), "no supported native comparison")


@pytest.mark.parametrize(
    "curve,why",
    [
        (dict(ids=[2], entity_metadata=dict(force_ids=[2, 3])), "conflicting"),
        (dict(ids=None, entity_metadata=dict(force_ids=[2, 2])), "unique"),
        (dict(ids=None, entity_metadata=dict(force_ids=[2])), "aligned"),
        (dict(ids=None, entity_metadata=dict(force_ids=[2, -1])), "positive"),
        (dict(ids=None, entity_metadata=dict(force_ids=[True, 4])), "positive"),
        (dict(ids=None, entity_metadata=dict(moment_ids=[1, 2])), "no stored IDs"),
    ],
)
def test_spcforc_never_borrows_another_registry(scene, curve, why):
    failed(run(scene, "spcforc", "x_force", curve=curve), why)
    assert not scene.runs


@pytest.mark.parametrize(
    "mutation,reason",
    [
        (lambda d, r: r[0].reverse(), "header"),
        (lambda d, r: r.insert(1, ["ERROR", "idtype_not_reset"]), "failed to reset idtype"),
        (lambda d, r: r.append(["ERROR", "unwritten_or_unstable_array"]), "unwritten or unstable"),
        (lambda d, r: r[1].__setitem__(0, 123), "ID or side"),
        (lambda d, r: r[-1].__setitem__(1, -1), "ID or side"),
        (lambda d, r: r[1].__setitem__(2, 2), "duplicated"),
        (lambda d, r: r[2].__setitem__(3, 1.0003e-8), "time axis"),
        (lambda d, r: r[3].__setitem__(4, 4), "value differs"),
        (lambda d, r: r[3].__setitem__(4, "NaN"), "finite"),
        (lambda d, r: r.pop(), "missing native"),
        (lambda d, r: r.extend(r[1:]), "duplicated"),
        (lambda d, r: (d / "database.scl").write_text("modified"), "commands changed"),
        (lambda d, r: (d / "input_data").write_text("modified"), "staged binout"),
    ],
)
def test_native_requests_do_not_publish_artifacts_after_malformed_readback(scene, mutation, reason):
    scene.mutate = mutation
    failed(run(scene), reason)
    assert len(scene.runs) == 1


def test_real_values_equal_to_either_initial_value_are_admitted(scene):
    result = run(
        scene,
        "glstat",
        "internal_energy",
        curve=dict(ids=None, values=[-987.125, 654.25, 0.0], entity_metadata={}),
        expected={(0, -1): [-987.125, 654.25, 0.0]},
    )
    assert successful(result)["samples"] == 3
    assert "idtype_not_reset" not in scene.runs[0]


def test_unselected_shard_changes_still_invalidate_the_result(scene):
    scene.mutate = lambda *_: scene.source.write_text("changed")
    failed(run(scene), "changed during native")
    scene.mutate = lambda *_: scene.source.with_name("binout0029").write_bytes(b"new")
    failed(run(scene), "changed during native")


def test_unsupported_branch_ambiguous_ids_and_continuations_fail_before_launch(scene):
    failed(run(scene, "elout", "axial", branch="shell"), "no supported")
    failed(run(scene, split=True), "uniquely owned")
    failed(run(scene, shard=scene.source.name), "owning shard")
    failed(run(scene, curve=dict(entity_metadata={})), "contact ID")
    failed(run(scene, curve=dict(entity_metadata=dict(side=[2, 1]))), "side flags")
    failed(run(scene, curve=dict(time=[0.0, 0.0, 0.0])), "strictly increasing")
    scene.owner.with_name("binout0004%001").write_bytes(b"continued")
    failed(run(scene), "continuations")
    assert not scene.runs


def test_original_binout_and_ascii_rejection_contracts_do_not_require_an_executable(scene):
    assert run(scene, native=False)["status"] == "succeeded" and not scene.runs
    failed(run(scene, native=1), "must be true or false")
    source = scene.owner.with_name("matsum")
    source.write_text("unread")
    failed(
        scene.service.extract_database(str(source), "matsum", "internal_energy", "J", native_check=True),
        "explicit ASCII",
    )
    assert not scene.runs


@pytest.mark.parametrize("database", ["spcforc", "rcforc", "elout"])
@pytest.mark.parametrize(
    "position, column, token, reason",
    [
        (1, 3, "1e-999", "Underflow"),
        (1, 4, "-1e-999", "Underflow"),
        (2, 3, "1e-0_8", "Invalid"),
        (2, 4, "２.０", "Invalid"),
        (3, 3, " 1.0", "Invalid"),
        (3, 4, "3_0e-1", "Invalid"),
    ],
)
def test_reject_illegal_native_numbers_even_when_float_would_match(scene, database, position, column, token, reason):
    def change(_, rows):
        assert float(rows[position][column]) == float(token)
        rows[position][column] = token

    curve = dict(ids=[33], values=[0.0, 2.0, 3.0], entity_metadata={})
    field, branch, side = "x_force", None, -1
    if database == "elout":
        scene.version = "4.14.0.1"
        field, branch = "axial", "beam"
        curve.update(ids=[33] * 3)
    elif database == "rcforc":
        side = 0
        curve.update(entity_metadata={"side": [0]})
    else:
        curve.update(ids=None, entity_metadata={"force_ids": [33]})
    scene.mutate = change
    result = run(scene, database, field, branch=branch, curve=curve, expected={(33, side): curve["values"]})
    failed(result, reason)
    assert len(scene.runs) == 1
    assert f"state {position}" in result["error"]["message"]
    parent = scene.service.jobs.get(result["job_id"])
    child = scene.service.jobs.get(parent["native_job"])
    assert parent["status"] == child["status"] == "failed"
    assert not (parent["artifacts"] or child["artifacts"] or result["checks"])
    assert "native_comparison" not in result["data"]
    # Retain the unverified tables for diagnosis, without publishing either.
    raw = scene.service.jobs.root / child["job_id"] / "database-native.csv"
    with raw.open(encoding="utf8", newline="") as stream:
        assert list(csv.reader(stream))[position][column] == token


@pytest.mark.parametrize("index, token", [(0, "1e-999"), (0, "０"), (-1, "0_0"), (-1, "-1E-999")])
def test_reject_bad_reader_tokens_even_when_the_native_value_is_zero(tmp_path, index, token):
    table = tmp_path / "database.csv"
    row = ["0", "33", "1", "0"]
    row[index] = token
    table.write_text("time,entity_id,side,x_force\n" + ",".join(row) + "\n", encoding="utf8")
    data = dict(row_count=1, state_count=1, component="x_force", column_key=["entity_id", "side"])
    with pytest.raises(ValueError, match=r"reader .*state 1"):
        binary._reference(table, data, [(33, 1)])


def test_true_zero_and_representable_subnormal_tokens_match_exactly(tmp_path):
    raw = tmp_path / "database-native.csv"
    reader = tmp_path / "database.csv"
    reader.write_text("time,entity_id,x_force\n-0.0E-999,2,0.0E-999\n5e-324,2,-5e-324\n", encoding="utf8")
    raw.write_text("entity_id,side,state,time,value\n2,-1,1,0E-999,-0E-999\n2,-1,2,5e-324,-5e-324\n", encoding="utf8")
    data = dict(row_count=2, state_count=2, component="x_force", column_key=["entity_id"])
    times, values = binary._reference(reader, data, [(2, -1)])
    assert times.tolist() == [0.0, 5e-324] and values.tolist() == [[0.0, -5e-324]]
    result = binary.compare(raw, [(2, -1)], times, values)
    assert result["samples"] == 2
    assert result["max_abs_error"] == result["max_time_error"] == 0
