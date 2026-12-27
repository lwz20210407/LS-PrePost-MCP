"""Bind older Windows batch routing failures and fresh registered-binout jobs to raw reference exports."""

import hashlib
import json
import re
from itertools import product
from pathlib import Path

EVIDENCE = Path(__file__).resolve().parents[1] / "docs/decisions/evidence"
RECEIPT = EVIDENCE / "q06-profile-binout/observations.json"
COMMIT = "96193f8e751803798e18cda395880a4608af084b"
TREE = "58ea13abfe8f2a3662adea94f87533da366a322d"
BUILDS = {f"4.{v}.0.1" for v in range(10, 15)}
CHANNELS = {
    "ncforc": ("y_force", "y_force", 138, 2),
    "deforc": ("resultant_moment", "resultant_force", 1501, 15),
    "secforc": ("z_force", "z_force", 3200, 1),
}


def read(path, expected):
    body = path.read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(body).hexdigest() == expected
    return json.loads(body)


PROOF = read(RECEIPT, "9a8ecccb0e9b9d81a73e476666722c933eb8af783b96542e0ea7ad60c92be71b")


def test_two_additional_builds_preserve_all_three_earlier_builds_and_counterexamples():
    previous = [r for r in PROOF["clean_replays"] if r["version"] not in {"4.13.0.1", "4.14.0.1"}]
    assert len(previous) == 9
    prior = dict(PROOF, clean_replays=previous)
    blob = (json.dumps(prior, indent=2, allow_nan=False) + "\n").encode()
    assert hashlib.sha256(blob).hexdigest() == "5408637f963c97ea8d71be4014a7a0247f43ed1d0da1efcef49ca33524e4a450"


def test_source_and_replayed_channels_are_bound_to_the_historical_input_families():
    assert PROOF["actual_git_revision"] == COMMIT and PROOF["source_tree"] == TREE
    assert PROOF["source_snapshot_sha256"] == "ed08ff321a57eb7c93a89650eaaa1a4977bca536499a5934aacf1e2fb02b2327"
    sources = PROOF["executed_module_sha256_lf"]
    before = PROOF["initial_module_sha256_lf"]
    assert sources.keys() == before.keys() and len(sources) == 8
    assert {name for name in sources if sources[name] != before[name]} == {
        "examples/workflows/registered_readback.py",
        "examples/workflows/nodal_contact_scl.py",
        "examples/workflows/discrete_section_scl.py",
        "src/ls_prepost_mcp/programs.py",
        "src/ls_prepost_mcp/engine/environment.py",
    }
    assert PROOF["reference_cases"].keys() == CHANNELS.keys()
    for database, spec in PROOF["reference_cases"].items():
        role = spec["evidence"]
        archive = read(EVIDENCE / role / "observations.json", PROOF["prior_sha256_lf"][role])
        old = archive["runs"][spec["prior_row"]]
        assert old["database"] == database and old["native"]["version"] == "4.14.0.1"
        component, column, states, width = CHANNELS[database]
        assert (spec["component"], spec["column_name"]) == (component, column)
        assert spec["states"] == states and spec["series"] == width and spec["samples"] == width * states
        assert spec["exact_float32_time_and_values"] is True
        assert spec["units"] == spec["time_units"] == "as_stored"
        for key in ("owner", "staged_sha256", "clock_sha256", "component", "column_name", "states", "time_range"):
            assert old[key] == spec[key]
        readers = old["sides"] if database == "ncforc" else {old["group"]: old["reader"]}
        for row in PROOF["clean_replays"]:
            if row["database"] != database:
                continue
            assert row["staged_sha256"] == spec["staged_sha256"]
            assert row["job_id"] != old["native"]["job_id"]
            assert set(row["reader_jobs"].values()).isdisjoint(item["job_id"] for item in readers.values())
            assert row["reader_csv"] == {name: item["csv_sha256"] for name, item in readers.items()}
            for category in ("registry", "samples"):
                assert row[category + "_sha256"] == old["native"]["sha256"][category + ".csv"]
            for key in ("series", "samples", "max_abs_error", "max_time_error"):
                assert row[key] == old["native"][key]


def test_clean_replays_require_job_local_tables_and_completion():
    fresh = PROOF["clean_replays"]
    assert len(fresh) == len(BUILDS) * len(CHANNELS)
    assert {(row["version"], row["database"]) for row in fresh} == set(product(BUILDS, CHANNELS))
    builds = {}
    markers = set()
    for row in fresh:
        assert row["source_tree"] == TREE and row["commit"] == COMMIT
        assert row["status"] == "succeeded" and row["diagnostics"] == []
        assert row["csv_directory"] == row["marker"] == "job"
        assert row["marker_sha256"] == hashlib.sha256(b"0 0 0\r\n").hexdigest()
        assert row["max_abs_error"] <= 5e-7 and row["max_time_error"] <= 1e-6
        if row["database"] != "secforc":
            assert row["max_abs_error"] == row["max_time_error"] == 0.0
        pair = (row["executable_sha256"], row["config_sha256"])
        assert builds.setdefault(row["version"], pair) == pair
        markers.add(row["script_sha256"]["complete.scl"])
    assert len(markers) == len(fresh)
    assert len({value[0] for value in builds.values()}) == len(BUILDS)


def test_partial_files_and_development_replay_are_kept_separate():
    fresh = {(row["version"], row["database"]): row for row in PROOF["clean_replays"]}
    dev, = PROOF["development_check"]
    assert dev["commit"] is None and dev["source_tree"] == TREE
    assert dev["version"] == "4.10.0.1" and dev["database"] == "ncforc"
    assert dev["status"] == "succeeded" and dev["marker"] == dev["csv_directory"] == "job"
    failures = PROOF["failed_attempts"]
    assert len(failures) == 8
    parse = [row for row in failures if row["error"] == "NativeDiagnostics"]
    assert len(parse) == 7
    assert {(r["version"], r["database"]) for r in parse} == (
        set(product({"4.10.0.1", "4.11.0.1"}, CHANNELS)) | {("4.12.0.1", "ncforc")}
    )
    for row in failures:
        assert row["status"] == "failed" and "marker_sha256" not in row
        assert row["script_sha256"]["complete.scl"] == (
            "74f6c6550531f8c544db8f07a4c571befb1c9e990fb6f4f3ab788f9c55060207"
        )
        if row["error"] == "NativeDiagnostics":
            assert row["source_tree"] == "b45ac1313a6de7555af90c128d6cea97217b43fd"
            assert row["diagnostics"] == ["error occurred in parsing script : -2"]
            assert row["csv_directory"] == "staging" and row["marker"] == "missing"
        else:
            assert row["error"] == "FileNotFoundError" and not row["diagnostics"]
            assert row["version"] == "4.10.0.1" and row["database"] == "ncforc"
            assert row["csv_directory"] == "job" and row["marker"] == "staging"
    seen = set()
    for row in failures + [dev] + PROOF["clean_replays"]:
        assert row["profile"] == "compact" and row["pid"] > 0
        assert row["returncode"] == 0 and row["graphics"] is False
        assert row["reader_csv"].keys() == row["reader_jobs"].keys()
        expected = fresh[row["version"], row["database"]]
        for key in ("reader_csv", "samples_sha256", "registry_sha256", "executable_sha256",
                    "config_sha256", "staged_sha256"):
            assert row[key] == expected[key]
        for job in (row["job_id"], *row["reader_jobs"].values()):
            assert re.fullmatch("[0-9a-f]{32}", job) and job not in seen
            seen.add(job)
        assert re.fullmatch("[0-9a-f]{64}", row["manifest_sha256"])
        assert all(re.fullmatch("[0-9a-f]{64}", value) for value in row["script_sha256"].values())
