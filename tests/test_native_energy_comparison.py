"""Q12 batch admission and comparison. The process boundary is replaced in every execution."""

import csv
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from ls_prepost_mcp import native_energy as native
from ls_prepost_mcp import native_energy_scl as scl
from ls_prepost_mcp import native_results
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.domain.results import energy_readers
from ls_prepost_mcp.service import Service


@pytest.fixture
def source(tmp_path, monkeypatch):
    folder = tmp_path / "input"
    folder.mkdir()
    files = {i: folder / f"binout{i:04d}" for i in (0, 4, 7)}
    for i, path in files.items():
        path.write_text(f"shard {i}")
    executable = tmp_path / "mock-engine"
    executable.write_bytes(b"file identity only")
    service = Service(Settings(tmp_path / "work", executable, (folder,)))
    state = SimpleNamespace(
        service=service,
        executable=executable,
        files=files,
        root=folder,
        entries={"glstat": ["binout0000"], "matsum": ["binout0000"], "nodout": ["binout0004"]},
        data=dict(
            time=[0.0, 1e-8, 1.0],
            kinetic_energy=[0.0, 0.0, 0.0],
            internal_energy=[1.0, 2.0, 3.0],
            total_energy=[1.0, 2.0, 3.0],
            external_work=[0.0, 1.0, 2.0],
            sliding_energy=[0.0, 0.0, 0.1],
            damping_energy=[0.0, 3.0, 2.0],
            eroded_kinetic_energy=[0.0, 0.2, 0.4],
            eroded_internal_energy=[0.0, 0.4, 0.5],
            eroded_hourglass_energy=[0.0, 0.3, 0.2],
            spring_and_damper_energy=[0.0, 0.01, 0.02],
            drilling_energy=[1.0, 2.0, 1.0],
        ),
        parts={
            17: dict(time=[0.0, 0.5, 1.0], internal_energy=[4.0, 5.0, 6.0], kinetic_energy=[0.0, 2.0, 4.0]),
            302: dict(time=[0.0, 0.5, 1.0], internal_energy=[9.0, 8.0, 7.0], kinetic_energy=[0.0, 1.0, 1.0]),
        },
        runs=[],
        mutate=None,
        process_status="succeeded",
    )
    monkeypatch.setattr(Settings, "native_executable", lambda self: executable)
    monkeypatch.setattr(
        native,
        "require_capability",
        lambda exe, mode: dict(file_version="4.13.0.1", version_source="file_version_resource"),
    )
    monkeypatch.setattr(energy_readers, "read_binout_glstat", lambda _: state.data)
    monkeypatch.setattr(energy_readers, "read_binout_matsum", lambda _: state.parts)
    monkeypatch.setattr(
        native.mpp_shards,
        "catalog",
        lambda _: dict(shards=[p.name for p in files.values()], entries=state.entries),
    )

    def run(engine, command_file, directory, *, timeout, graphics, operation):
        assert engine == executable and graphics is False and operation == "verify_binout_energy"
        assert command_file == directory / "commands.cfile"
        script = (directory / "energy.scl").read_text(encoding="utf8")
        staged = (directory / "input_data").read_text()
        state.runs.append((staged, script))
        rows = [list(scl.HEADER)]
        for name, items in (("glstat", {0: state.data}), ("matsum", state.parts)):
            if "BINOUT_" + name.upper() + "_X" not in script:
                continue
            for uid, channels in reversed(list(items.items())):
                for component in scl.FIELDS[name]:
                    if channels.get(component) is not None:
                        alias = {
                            "sliding_energy": "sliding_interface_energy",
                            "damping_energy": "system_damping_energy",
                        }
                        token = "BINOUT_" + name.upper() + "_" + alias.get(component, component).upper()
                        assert token in script
                        for i, (t, y) in enumerate(
                            zip(channels["time"], channels[component], strict=True), 1
                        ):
                            rows.append([name, uid, component, i, t, y])
        if state.mutate is not None:
            state.mutate(directory, rows)
        with (directory / "energy-native.csv").open("w", encoding="utf8", newline="") as stream:
            csv.writer(stream).writerows(rows)
        return JobResult(
            operation=operation, status=state.process_status, job_id=directory.name, backend="mock"
        )

    monkeypatch.setattr(native_results, "run_batch", run)
    return state


def check(source, **opts):
    params = {"native_check": True, "input_format": "binout", "units": "mJ", "time_units": "ms"}
    params.update(opts)
    payload = source.service.check_energy(str(source.files[4]), **params)
    if payload["job_id"]:
        assert source.service.jobs.get(payload["job_id"])["result"] == payload
    return payload


def failure(payload, reason):
    assert payload["status"] == "failed" and payload["artifacts"] == [] and payload["data"] == {}
    assert reason.lower() in payload["error"]["message"].lower(), payload["error"]


def test_native_is_opt_in_and_profiles_are_strict(source):
    regular = check(source, native_check=False)
    assert regular["status"] == "succeeded" and not source.runs
    assert "native_comparison" not in regular["data"]
    for bad in ("true", 1, None, 1.0):
        failure(check(source, native_check=bad), "must be Boolean")
    text = source.root / "glstat"
    text.write_text("not binary")
    failure(source.service.check_energy(str(text), "J", native_check=True), "requires a standard binout")
    assert not source.runs


def test_catalog_selects_the_branch_owner_and_preserves_the_whole_family(source):
    payload = check(source)
    assert payload["status"] == "succeeded", payload["error"]
    summary = payload["data"]
    proof = summary["native_comparison"]
    assert proof["status"] == "verified_subset" and summary["passed"] is None
    assert proof["file_version"] == "4.13.0.1" and proof["sample_count"] == 42 and proof["series_count"] == 14
    assert proof["shard_owners"] == {"glstat": "binout0000", "matsum": "binout0000"}
    assert proof["branches"]["glstat"]["stored_components_not_compared"] == ["drilling_energy"]
    assert proof["branches"]["matsum"]["entity_ids"] == [17, 302]
    assert proof["jobs"][0]["max_abs_error"] == proof["jobs"][0]["max_time_error"] == 0
    assert proof["jobs"][0]["input_sha256"] == native.digest(source.files[0])
    assert len(source.runs) == 1 and source.runs[0][0] == "shard 0"
    assert "BINOUT_MATSUM_IDS" in source.runs[0][1] and "p.id=uids[j]" in source.runs[0][1]
    script = source.runs[0][1]
    assert "GLSTAT_SLIDING_INTERFACE_ENERGY" in script and "GLSTAT_SYSTEM_DAMPING_ENERGY" in script
    assert "GLSTAT_ERODED_HOURGLASS_ENERGY" in script and "MATSUM_ERODED_HOURGLASS_ENERGY" not in script
    assert "GLSTAT_HOURGLASS_ENERGY" not in script and "GLSTAT_DRILLING_ENERGY" not in script
    assert all(
        "GLSTAT_" + suffix in script
        for suffix in ("ERODED_INTERNAL_ENERGY", "ERODED_KINETIC_ENERGY", "SPRING_AND_DAMPER_ENERGY")
    )
    assert len(summary["input_identities"]) == 3
    assert summary["input_identity_policy"] == "full SHA256"
    assert all(i["sha256"] == native.digest(Path(i["path"])) for i in summary["input_identities"])
    assert any(
        r["name"] == "native_binout_energy_subset" and r["status"] == "passed" and r["required"]
        for r in payload["checks"]
    )
    assert len(payload["artifacts"]) == 3


def test_each_native_energy_array_is_observed_twice_with_different_initial_values(source):
    payload = check(source)
    assert payload["status"] == "succeeded", payload["error"]
    script = source.runs[0][1]
    branches = payload["data"]["native_comparison"]["branches"]
    count = sum(len(item["components"]) + 1 for item in branches.values())
    assert script.count("unwritten_or_unstable_array") == count
    assert script.count("=-987.125;probe[i]=654.25;") == count
    for db, branch in branches.items():
        for key in ("X", *branch["components"]):
            token = scl.GLSTAT_NAMES.get(key, key.upper())
            enum = f"BINOUT_{db.upper()}_{token}"
            target = "t" if key == "X" else "v"
            assert script.count(f"ReadFloatArray(h,{enum},&{target},&p)") == 1
            assert script.count(f"ReadFloatArray(h,{enum},&probe,&p)") == 1
    assert "uids[i]=-1;" in script
    assert "if(p.id!=uids[j])" in script and "if(p.id!=0)" in script


def test_unwritten_or_unstable_energy_channel_refuses_the_whole_export(source):
    source.mutate = lambda _, rows: rows.insert(1, ["ERROR", "unwritten_or_unstable_array"])
    failure(check(source), "unwritten or unstable energy array")


def test_different_branch_owners_are_both_verified_without_joining_the_clocks(source):
    source.entries["matsum"] = ["binout0007"]
    payload = check(source)
    assert payload["status"] == "succeeded", payload["error"]
    assert [r[0] for r in source.runs] == ["shard 0", "shard 7"]
    assert "BINOUT_MATSUM" not in source.runs[0][1] and "BINOUT_GLSTAT" not in source.runs[1][1]
    proof = payload["data"]["native_comparison"]
    assert len(proof["jobs"]) == 2 and proof["shard_owners"]["matsum"] == "binout0007"


def test_unrequested_parts_are_neither_claimed_nor_used(source):
    source.entries.pop("matsum")
    source.parts = {}
    payload = check(source, include_parts=False)
    assert payload["status"] == "succeeded", payload["error"]
    proof = payload["data"]["native_comparison"]
    assert proof["series_count"] == 10 and proof["sample_count"] == 30
    assert set(proof["branches"]) == {"glstat"} and "BINOUT_MATSUM" not in source.runs[0][1]
    assert payload["data"]["part_status"] == "not_requested"


@pytest.mark.parametrize("entries", [[], ["binout0000", "binout0004"], ["binout1234"]])
def test_missing_unknown_and_split_target_owners_do_not_launch(source, entries):
    source.entries["glstat"] = entries
    failure(check(source), "one confirmed owner")
    assert not source.runs


def test_reject_target_continuations_and_missing_parts_before_launch(source, monkeypatch):
    cont = source.root / "binout0000%001"
    cont.write_bytes(b"continuation")
    failure(check(source), "continuations")
    assert not source.runs

    def broken(_):
        raise ValueError("missing table")

    monkeypatch.setattr(energy_readers, "read_binout_matsum", broken)
    failure(check(source), "Cannot verify the requested MATSUM")
    assert not source.runs


def test_reject_unknown_installation_and_sample_limit(source, monkeypatch):
    monkeypatch.setattr(
        native, "require_capability", lambda *_: dict(version_source="path_hint", file_version="4.13")
    )
    failure(check(source), "file version")
    monkeypatch.setattr(native.energy, "MAX_ROWS", 23)
    failure(check(source), "million scalar")
    assert not source.runs


@pytest.mark.parametrize(
    "mutate,reason",
    [
        (lambda d, r: r[0].reverse(), "header"),
        (lambda d, r: r.pop(), "Incomplete SCL"),
        (lambda d, r: r.append(r[1]), "surplus"),
        (lambda d, r: r[1].append("extra"), "malformed"),
        (lambda d, r: r[1].__setitem__(0, "different"), "Unexpected SCL"),
        (lambda d, r: r[1].__setitem__(1, 17), "Unexpected SCL"),
        (lambda d, r: r[-1].__setitem__(1, 302), "duplicate"),
        (lambda d, r: r[2].__setitem__(2, "internal_energy"), "out-of-order"),
        (lambda d, r: r[1].__setitem__(3, 2), "out-of-order"),
        (lambda d, r: r[2].__setitem__(4, 1.001e-8), "time axis differs"),
        (lambda d, r: r[2].__setitem__(5, 1e-32), "native value differs"),
        (lambda d, r: r[-1].__setitem__(5, 1e9), "native value differs"),
        (lambda d, r: r[1].__setitem__(4, "inf"), "Nonfinite"),
        (lambda d, r: r[-1].__setitem__(5, "nan"), "Nonfinite"),
        (lambda d, r: (d / "input_data").write_bytes(b"changed"), "identified shard"),
        (lambda d, r: (d / "energy.scl").write_text("different"), "commands changed"),
        (lambda d, r: (d / "commands.cfile").write_text("different"), "commands changed"),
    ],
)
def test_malformed_or_untrusted_native_data_is_never_an_export(source, mutate, reason):
    source.mutate = mutate
    failure(check(source), reason)
    assert len(source.runs) == 1


def test_mutation_of_non_owner_and_addition_of_new_shard_invalidate_results(source):
    source.mutate = lambda *_: source.files[7].write_text("different bytes")
    failure(check(source), "input family changed")
    source.mutate = lambda *_: (source.root / "binout0042").write_text("unexpected new rank")
    failure(check(source), "membership changed")


def test_changed_engine_after_run_cannot_be_published(source):
    source.mutate = lambda *_: source.executable.write_text("new bytes")
    failure(check(source), "executable")


def test_duplicate_or_sparse_times_and_missing_columns_are_not_filled():
    for bad in ([0.0, 0.0], [1.0, 0.0], [np.inf, 2.0]):
        with pytest.raises(ValueError, match="time axis"):
            native._branch("glstat", {0: dict(time=bad, kinetic_energy=[1, 2])})
    with pytest.raises(ValueError, match="Incomplete"):
        native._branch("matsum", {10: dict(time=[0, 1], kinetic_energy=[1, 2]), 20: dict(time=[0, 1])})
    with pytest.raises(ValueError, match="No supported"):
        native._branch("glstat", {0: dict(time=[0, 1], drilling_energy=[1, 2])})
    with pytest.raises(ValueError, match="positive"):
        native._branch("matsum", {True: dict(time=[0, 1], kinetic_energy=[1, 2])})


def test_explicit_engineering_thresholds_are_independent_of_native_column_agreement(source):
    result = check(source, sliding_ratio_limit=0.01)
    assert result["data"]["verdict"] == "exceeded"
    assert result["data"]["native_comparison"]["status"] == "verified_subset"


@pytest.mark.parametrize(
    "component",
    [
        "damping_energy",
        "sliding_energy",
        "eroded_hourglass_energy",
        "eroded_internal_energy",
        "eroded_kinetic_energy",
        "spring_and_damper_energy",
    ],
)
def test_new_channels_reject_a_different_value_before_any_export(source, component):
    def corrupt(directory, rows):
        selected = next(row for row in rows if row[0] == "glstat" and row[2] == component and row[3] == 2)
        selected[5] += 0.1

    source.mutate = corrupt
    failure(check(source), f"{component} for 0 native value differs")


@pytest.mark.parametrize(
    "branch, column, channel, token",
    [
        ("glstat", 5, "kinetic_energy", "1e-999"),
        ("glstat", 4, "kinetic_energy", "-1e-999"),
        ("glstat", 5, "internal_energy", "1_0e-1"),
        ("glstat", 5, "internal_energy", "\uff11"),
        ("glstat", 5, "kinetic_energy", "0_0"),
        ("matsum", 4, "kinetic_energy", "1e-999"),
        ("matsum", 5, "kinetic_energy", "1e-999"),
    ],
)
def test_native_energy_does_not_publish_malformed_numbers(source, branch, column, channel, token):
    def corrupt(directory, rows):
        selected = next(r for r in rows if r[0] == branch and r[2] == channel and r[3] == 1)
        selected[column] = token

    source.mutate = corrupt
    result = check(source, include_parts=True)
    failure(result, "native numeric token")
    assert f"{branch} {channel}" in result["error"]["message"] and "state 1" in result["error"]["message"]


@pytest.mark.parametrize("zero", ["0.0E-999", "-0.0e+999"])
def test_native_energy_keeps_written_zero_with_large_exponent(source, zero):
    def replace_zero(directory, rows):
        selected = next(r for r in rows if r[0] == "glstat" and r[2] == "kinetic_energy" and r[3] == 1)
        selected[4] = selected[5] = zero

    source.mutate = replace_zero
    assert check(source)["status"] == "succeeded"


def test_glstat_deletion_terms_do_not_create_a_fictitious_matsum_column(source):
    for pid, part in source.parts.items():
        part["eroded_hourglass_energy"] = [pid, pid, pid]
    payload = check(source)
    proof = payload["data"]["native_comparison"]
    assert proof["branches"]["matsum"]["stored_components_not_compared"] == ["eroded_hourglass_energy"]
    assert "BINOUT_MATSUM_ERODED_HOURGLASS_ENERGY" not in source.runs[0][1]
