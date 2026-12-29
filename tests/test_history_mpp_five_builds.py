"""Independent, retained D34 comparison of the original twenty-four history requests."""

import hashlib
import json
import re
import subprocess
from datetime import datetime
from pathlib import Path

from tests.history_columns_evidence import PRIOR, check_history_source
from tests.history_host_evidence import READER, check_host
from tests.nonfield_reader_evidence import BINOUT, assert_binout_source
from tests.results_help_evidence import check_entry_source
from tests.server_policy_evidence import assert_server_extension
from tests.version_policy_evidence import assert_version_extension

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "docs/decisions/evidence/q05-native-mpp"


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def test_five_build_histories_match_each_prior_curve_with_new_processes():
    path = BASE / "observations-d34.json"
    assert digest(path) == "f5b6de02dbb6b3a40db502f50a6f74bdb67c3470545dd48b0ca131b44652cad9"
    record = json.loads(path.read_bytes())
    assert record["head"] == "c7e5663c553718f81328e42108cf388ac7cf07bf"
    assert record["tree"] == "6b55cee8228233ee0e76b9e879975bb0a9be640d"
    prior = BASE / "observations.json"
    assert digest(prior) == record["prior"]["sha256_lf"]
    old = json.loads(prior.read_bytes())
    assert record["sources"] == old["sources"]
    active = json.loads((BASE / "observations-d35b.json").read_bytes())
    pins = active["source_identity"]
    # The archived run used the exact pre-G01 policy. Validate both the old bytes and the current addition.
    policy = "src/ls_prepost_mcp/native/versions.py"
    assert_version_extension(ROOT / policy, pins[policy])
    for name, signature in pins.items():
        if name != policy:
            archived = subprocess.check_output(["git", "show", active["head"] + ":" + name], cwd=ROOT)
            assert hashlib.sha256(archived.replace(b"\r\n", b"\n")).hexdigest() == signature
            if name not in {
                "src/ls_prepost_mcp/history_tools.py", "src/ls_prepost_mcp/domain/results/lasso_backend.py",
                "src/ls_prepost_mcp/server.py",
            }:
                if name in PRIOR:
                    check_history_source(name, signature)
                elif name == BINOUT:
                    assert_binout_source(ROOT / name, signature)
                else:
                    check_entry_source(ROOT / name, signature)
    assert len(record["runs"]) == 5
    keys = {"history_job", "database_job", "native_jobs"}
    extra = {"configuration_sha256", "engine_sha256", "process_isolation"}
    unique_ids = set()
    engines = set()
    requests = []
    for run, previous in zip(record["runs"], old["runs"], strict=True):
        assert run.keys() == previous.keys()
        assert all(run[k] == previous[k] for k in previous.keys() - {"requests"})
        for item, was in zip(run["requests"], previous["requests"], strict=True):
            assert item.keys() == was.keys() | extra
            assert all(item[k] == was[k] for k in was.keys() - keys)
            assert item["process_isolation"] == "windows_job"
            assert len(item["configuration_sha256"]) == 64
            assert len(item["engine_sha256"]) == len(item["native_jobs"])
            assert item["max_abs_error"] == item["max_time_error"] == 0
            engines.update(item["engine_sha256"])
            for row in [item, was]:
                unique_ids.add(row["history_job"])
                unique_ids.update(row["native_jobs"])
                if row["database_job"] is not None:
                    unique_ids.add(row["database_job"])
            requests.append(item)
    assert len(unique_ids) == 140 and len(engines) == 26
    assert len(requests) == 24 and sum(row["samples"] for row in requests) == 40_828
    assert sum(len(row["history_csv_sha256"]) for row in requests) == 46


def test_new_capture_preserves_prior_values_and_uses_new_jobs():
    path = BASE / "observations-d33.json"
    assert digest(path) == "497a00771a0192928b8b91e115de576c77e868a51f732c9d1de25cea81b91e69"
    old = json.loads(path.read_bytes())
    new = json.loads((BASE / "observations-d34.json").read_bytes())
    assert old["head"] == "8efc07c5290709cfabffbe11b0b29e7fccf75ac0"
    assert new["source_count"] == 1180
    assert new["source_snapshot_sha256"] == "82ac3fe02007a027ca8170915a4d91764c22061d2d87b148f4a9a1cc0cb42067"
    assert old["source_identity"].keys() == new["source_identity"].keys()
    changed = {name for name, value in new["source_identity"].items() if value != old["source_identity"][name]}
    assert changed == {
        "src/ls_prepost_mcp/core/contracts.py",
        "src/ls_prepost_mcp/domain/results/lasso_backend.py",
        "src/ls_prepost_mcp/domain/results/mpp_shards.py",
        "src/ls_prepost_mcp/server.py",
    }
    jobs, engines = [], []

    assert old["sources"] == new["sources"] and old["prior"] == new["prior"]
    for a, b in zip(old["runs"], new["runs"], strict=True):
        for left, right in zip(a["requests"], b["requests"], strict=True):
            for row in (left, right):
                jobs.extend(row.pop("native_jobs"))
                jobs.append(row.pop("history_job"))
                database = row.pop("database_job")
                if database:
                    jobs.append(database)
                engines.extend(row.pop("engine_sha256"))
            assert left == right
        assert a == b
    assert len(jobs) == len(set(jobs)) == 140 and len(engines) == len(set(engines)) == 52


def test_shard_and_route_recheck_retains_inputs_and_every_value():
    path = BASE / "observations-d34.json"
    assert digest(path) == "f5b6de02dbb6b3a40db502f50a6f74bdb67c3470545dd48b0ca131b44652cad9"
    old = json.loads(path.read_bytes())
    path = BASE / "observations-d35b.json"
    assert digest(path) == "510e05d3ae940fe150e65cd4f74c8635706f14bc6bedeb5b804421ab8ad232d0"
    new = json.loads(path.read_bytes())
    assert new["head"] == "65c6664aa31bd18ea0d82a476e1b49158b7da6cd"
    assert new["tree"] == "6361b011f11d0a5d4bbb301c132638fed6a5238c"
    assert old["head"] == "c7e5663c553718f81328e42108cf388ac7cf07bf"
    assert new["source_count"] == 1188
    assert new["source_snapshot_sha256"] == "4fe13d201ff17c7627394d750de59fbe4b58796e8fdab86a9abd84b515731937"
    assert old["source_identity"].keys() == new["source_identity"].keys()
    changed = {name for name, value in new["source_identity"].items() if value != old["source_identity"][name]}
    assert changed == {
        "src/ls_prepost_mcp/domain/results/mpp_shards.py",
        "src/ls_prepost_mcp/history_tools.py",
    }
    jobs, engines = [], []

    assert old["sources"] == new["sources"] and old["prior"] == new["prior"]
    for a, b in zip(old["runs"], new["runs"], strict=True):
        for left, right in zip(a["requests"], b["requests"], strict=True):
            for row in (left, right):
                jobs.extend(row.pop("native_jobs"))
                jobs.append(row.pop("history_job"))
                database = row.pop("database_job")
                if database:
                    jobs.append(database)
                engines.extend(row.pop("engine_sha256"))
            assert left == right
        assert a == b
    assert len(jobs) == len(set(jobs)) == 140 and len(engines) == len(set(engines)) == 52


def test_single_volume_and_sharded_histories_reconcile_each_owner_and_all_raw_samples():
    current = BASE / "observations-d56.json"
    assert digest(current) == "4051317c7bfecdb9d2941702e077afb01faf6cb9a01d5cc6a3e62d0b080a2ae0"
    data = json.loads(current.read_bytes())
    prior = BASE / "observations-d35b.json"
    assert data["prior"] == {"path": "docs/decisions/evidence/q05-native-mpp/observations-d35b.json",
                             "sha256_lf": digest(prior)}
    old = json.loads(prior.read_bytes())
    assert data["task"] == "Q05" and data["source_count"] == 1276
    assert data["head"] == "9d77ff8f0070e80a7162c399969cc46dbb07ad93"
    assert data["tree"] == "b039eef489d9815e59a6841618defa14799c9f98"
    assert data["source_snapshot_sha256"] == "f1c33484e536f3b282cd8ce597a5df192b0c26d804e8509b6f742794a20d9509"
    assert data["plan_sha256"] == "f5569b96920b7eed119a5e1b6590ed2d2110f4ca5746d61273380e50bffbb1ad"
    assert data["sources"] == old["sources"]
    measured = data["source_identity"]
    assert len(measured) == 18
    assert measured.keys() - old["source_identity"].keys() == {
        "src/ls_prepost_mcp/domain/results/physical.py", "src/ls_prepost_mcp/result_validity.py",
    }
    changed = {name for name, value in old["source_identity"].items() if measured[name] != value}
    assert changed == {
        "src/ls_prepost_mcp/history_tools.py", "src/ls_prepost_mcp/domain/results/lasso_backend.py",
        "src/ls_prepost_mcp/native/versions.py", "src/ls_prepost_mcp/server.py",
    }
    current_reader = check_host(BASE, "3602fa40c757a29bab913164531573cac94984da1fc5b21b921a069d5df24fc9")
    for name, expected in measured.items():
        if name == "src/ls_prepost_mcp/server.py":
            # Canonical extract_history avoids the legacy parser.
            assert_server_extension(ROOT / name, expected)
        elif name == READER:
            assert digest(ROOT / name) == current_reader
        elif name in PRIOR:
            check_history_source(name, expected)
        elif name == BINOUT:
            assert_binout_source(ROOT / name, expected)
        else:
            check_entry_source(ROOT / name, expected)
    previous_ids = set()
    for filename in ("observations.json", "observations-d33.json", "observations-d34.json", "observations-d35b.json"):
        record = json.loads((BASE / filename).read_bytes())
        for group in record["runs"]:
            for item in group["requests"]:
                previous_ids.update([item["history_job"], *item["native_jobs"]])
                if item["database_job"]:
                    previous_ids.add(item["database_job"])
    assert len(previous_ids) == 280
    requests, intervals, engines, jobs = [], [], set(), []
    assert set(data["independent_host"]) == {"m413", "m414"}
    for group, before in zip(data["runs"], old["runs"], strict=True):
        for key in ("version", "file_version", "exe_sha256", "profile"):
            assert group[key] == before[key]
        current_rows = group["requests"]
        tag = "m" + group["version"].replace(".", "")
        assert len(current_rows) == (8 if tag in ("m413", "m414") else 4)
        for i, row in enumerate(current_rows):
            assert row["process_isolation"] == "windows_job" and row["native_sampling"] is None
            assert len(row["native_jobs"]) == len(row["engine_sha256"]) == len(row["native_csv_sha256"]) == 1
            engine, = row["engine_sha256"]
            engines.add(engine)
            jobs.extend([row["database_job"], row["history_job"], *row["native_jobs"]])
            intervals.append((datetime.fromisoformat(row["created_at"]), datetime.fromisoformat(row["finished_at"])))
            for signature in (engine, row["configuration_sha256"], row["database_csv_sha256"],
                              *row["history_csv_sha256"], *row["native_csv_sha256"]):
                assert re.fullmatch("[0-9a-f]{64}", signature)
            assert row["owner"] == ("binout0000" if row["source"] == "bolt" else "binout")
            assert row["samples"] == row["states"] * len(row["entity_ids"] or [None])
            assert row["max_abs_error"] == row["max_time_error"] == 0
            if i < len(before["requests"]):
                previous = before["requests"][i]
                for name in ("source", "owner", "requested", "domain", "quantity", "entity_ids", "states", "samples",
                             "history_csv_sha256", "nonzero_by_curve", "max_abs_error", "max_time_error", "configuration_sha256"):
                    assert row[name] == previous[name], name
                if row["source"] == "bolt":
                    assert row["native_csv_sha256"] == previous["native_csv_sha256"]
                else:
                    assert previous["database_job"] is None and row["database_job"]
            requests.append(row)
        if tag in ("m413", "m414"):
            extra_momentum, extra_energy = current_rows[6:]
            assert extra_momentum["domain"] == "part" and extra_momentum["quantity"] == "x_momentum"
            assert extra_momentum["entity_ids"] == [4, 3] and extra_momentum["nonzero_by_curve"] == [0, 129]
            assert extra_energy["domain"] == "global" and extra_energy["quantity"] == "sliding_interface_energy"
            assert extra_energy["entity_ids"] is None and extra_energy["nonzero_by_curve"] == [131]
            assert extra_energy["states"] == extra_momentum["states"] == 138
            for row, control in zip(current_rows, data["independent_host"][tag]["rows"], strict=True):
                jobs.append(control["uid"])
                assert control["samples"] == row["samples"] and control["curves"] == row["history_csv_sha256"]
    assert len(jobs) == len(set(jobs)) == 100 and previous_ids.isdisjoint(jobs)
    assert all(re.fullmatch("[0-9a-f]{32}", uid) for uid in jobs)
    assert len(engines) == len(requests) == len(intervals) == 28
    assert all(a < b <= c < d for (a, b), (c, d) in zip(sorted(intervals), sorted(intervals)[1:]))
    assert sum(len(r["history_csv_sha256"]) for r in requests) == 52
    assert sum(r["samples"] for r in requests) == 41_656
