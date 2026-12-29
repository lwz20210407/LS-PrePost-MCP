"""Q12 public GLSTAT receipts plus component, precedence and missing-data controls."""

import csv
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

import pytest

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.service import Service
from tests.energy_reader_evidence import NUMERIC_MODULES, TIME_SHA, verify_d75, verify_d77

ROOT = Path(__file__).resolve().parents[1]
FILE = ROOT / "docs/decisions/evidence/q12-ascii-erosion/observations.json"
DATA = json.loads(FILE.read_bytes())
CASES = DATA["cases"]
REPLAY = FILE.with_name("replayed.json")
CURRENT = json.loads(REPLAY.read_bytes())


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def test_public_glstat_sources_and_current_replay():
    assert digest(FILE) == "f373dabe9156f3b770195a400514e1de4550b792a178a172e7440f011dbe35dd"
    assert DATA["tree"] == "cd4ab932769eafbf6674f4cc09abb89bc15f295d"
    assert digest(REPLAY) == "eb251b9346df982bba8b434ed2ae9714dd17ac06d635d6bf250ed22956284998"
    assert CURRENT["head"] == "a4f39922f9941ded1c950ecef9f7f10bb503c3af"
    assert CURRENT["tree"] == "0af9ed8c95a50739616dd7764bd89f04b687660f"
    assert CURRENT["archive_sha256_lf"] == digest(FILE)
    before, after = DATA["modules_sha256_lf"], CURRENT["modules_sha256_lf"]
    assert before.keys() == after.keys() and {k for k in before if before[k] != after[k]} == {"energy_tools.py"}
    path = FILE.parent.parent / "q12-sliding-ratio/erosion.json"
    assert digest(path) == "06da4aab1a677f417d62e2bfc80e55cc842523d44d9616dbfef495aeefbcb436"
    replay = json.loads(path.read_bytes())
    assert replay["head"] == "c7e5663c553718f81328e42108cf388ac7cf07bf"
    assert replay["archive_sha256_lf"] == digest(FILE)
    assert replay["profiles"] == ["full", "compact"] and replay["native_jobs"] == 0
    current = replay["modules_sha256_lf"]
    assert current.keys() == after.keys()
    assert {k for k in current if current[k] != after[k]} == {"energy_tools.py", "domain/results/energy.py"}
    latest = path.with_name("erosion-d35b.json")
    assert digest(latest) == "60eeb529354f600603b5e151374de0bf01345072dd5b64a387929ea70eb621d5"
    new = json.loads(latest.read_bytes())
    assert new["head"] == "65c6664aa31bd18ea0d82a476e1b49158b7da6cd"
    assert new["tree"] == "6361b011f11d0a5d4bbb301c132638fed6a5238c"
    assert new["snapshot"] == "4fe13d201ff17c7627394d750de59fbe4b58796e8fdab86a9abd84b515731937"
    assert new["modules_sha256_lf"] == current
    assert new["native_jobs"] == replay["native_jobs"] == 0
    assert new["archive_sha256_lf"] == replay["archive_sha256_lf"]
    assert new["profiles"] == replay["profiles"]
    keys = {"full_job", "compact_job"}
    for a, b in zip(replay["cases"], new["cases"], strict=True):
        assert a.keys() == b.keys() and {key for key in a if a[key] != b[key]} == keys
    assert len({r[k] for data in [CURRENT, replay, new] for r in data["cases"] for k in keys}) == 432
    recent = path.with_name("erosion-d53.json")
    assert digest(recent) == "f2edba5513c23927398897cfd9452d39eee8410bef23e6663df3742a3d43b42c"
    current_run = json.loads(recent.read_bytes())
    assert current_run["head"] == "9f9131caea704f8e2629562bbff7d27fdc0e7c52"
    assert current_run["tree"] == "006a215a59fdcde3463aea4d39f581e7c53f6797"
    assert current_run["snapshot"] == "8b9b6a7d1bfffef500f2b055c229c6996bad76544a62c20b58dd3ff93c8cfa0f"
    assert set(current_run["modules_sha256_lf"]) == set(current)
    assert {k for k, v in current.items() if current_run["modules_sha256_lf"][k] != v} == {"energy_tools.py"}
    current = current_run["modules_sha256_lf"]
    assert current_run["profiles"] == new["profiles"] and current_run["native_jobs"] == 0
    assert current_run["archive_sha256_lf"] == digest(FILE) and current_run["args"] == new["args"]
    for a, b in zip(new["cases"], current_run["cases"], strict=True):
        assert a.keys() == b.keys() and {key for key in a if a[key] != b[key]} == keys
    assert len({r[k] for data in [CURRENT, replay, new, current_run] for r in data["cases"] for k in keys}) == 576
    latest = path.with_name("erosion-d68.json")
    assert digest(latest) == "11fe563ced81c1695f91e109151c0c542b79173a71b009e5532f6644ecfd075e"
    reviewed = json.loads(latest.read_bytes())
    assert reviewed["head"] == "ee5d35c810e1eec60c47a9795940f082dfe33741"
    assert reviewed["tree"] == "887b47436ef1bd6127a2e9150dc469e8d9575bd4"
    assert reviewed["snapshot"] == "ed28089a392dc5788946f3130206c792a36ac8d4b289a4563983f5d060fa86e1"
    assert reviewed["modules_sha256_lf"].keys() == current.keys()
    assert {k for k, v in current.items() if reviewed["modules_sha256_lf"][k] != v} == {
        "energy_tools.py", "domain/results/energy.py", "domain/results/energy_readers.py",
    }
    current = reviewed["modules_sha256_lf"]
    for name in ("args", "archive_sha256_lf", "profiles", "native_jobs", "prior_auditor"):
        assert reviewed[name] == current_run[name]
    for a, b in zip(current_run["cases"], reviewed["cases"], strict=True):
        assert a.keys() == b.keys() and {key for key in a if a[key] != b[key]} == keys
        assert all(re.fullmatch("[0-9a-f]{32}", b[key]) for key in keys)
    captures = (CURRENT, replay, new, current_run, reviewed)
    assert len({r[k] for data in captures for r in data["cases"] for k in keys}) == 720
    path72 = path.with_name("erosion-d72.json")
    assert digest(path72) == "5b0dabf77d599807c7bfc2c1f19b3659da9f734cb4a7be4105157f016b26bd2b"
    recent = json.loads(path72.read_bytes())
    assert recent["head"] == "2d5d432e0bab94fb94d7b771a25aef5d08738874"
    assert recent["tree"] == "256242729c50f184b4c1bdc64b631ebfb2a61b85"
    assert recent["snapshot"] == "d80d00a2951fc179ad88442faa4878a2594b1b4d1c5c97dd47a239badc6c11d5"
    latest_modules = recent["modules_sha256_lf"]
    assert latest_modules.keys() == current.keys()
    assert {name for name in current if latest_modules[name] != current[name]} == {
        "energy_tools.py", "domain/results/energy.py", "domain/results/energy_readers.py",
    }
    changed = {"head", "tree", "snapshot", "modules_sha256_lf", "cases"}
    assert recent.keys() == reviewed.keys()
    assert {name for name in recent if recent[name] != reviewed[name]} == changed
    for a, b in zip(reviewed["cases"], recent["cases"], strict=True):
        assert a.keys() == b.keys() and {key for key in a if a[key] != b[key]} == keys
        assert all(re.fullmatch("[0-9a-f]{32}", b[key]) for key in keys)
    assert sum(r["samples"] for r in recent["cases"]) == 37341
    assert sum(r["nonzero"] for r in recent["cases"]) == 3903
    assert len({r[k] for data in (*captures, recent) for r in data["cases"] for k in keys}) == 864
    path73 = path.with_name("erosion-d73.json")
    assert digest(path73) == "c1016c383915aa509b06bb5d997934fda364dbe7cf50a9e35e81f14c35c86366"
    updated = json.loads(path73.read_bytes())
    assert updated["head"] == "ba182e30b012c56ef535c30b470acdff5d34b6f4"
    assert updated["tree"] == "8de3022db51e3a2f284f25aa7a69631fb86cc5f7"
    assert updated["snapshot"] == "ca2a1cb4751a29c6a445f87741d628ccd6113d9221e9f440872cb59fdddec40a"
    current = updated["modules_sha256_lf"]
    assert current.keys() == latest_modules.keys()
    assert {name for name, value in current.items() if latest_modules[name] != value} == {
        "domain/results/energy_readers.py",
    }
    assert updated.keys() == recent.keys()
    assert {name for name in updated if updated[name] != recent[name]} == changed
    for a, b in zip(recent["cases"], updated["cases"], strict=True):
        assert a.keys() == b.keys() and {key for key in a if a[key] != b[key]} == keys
        assert all(re.fullmatch("[0-9a-f]{32}", b[key]) for key in keys)
    assert len({r[k] for data in (*captures, recent, updated) for r in data["cases"] for k in keys}) == 1008
    assert sum(r["samples"] for r in updated["cases"]) == 37341
    assert sum(r["nonzero"] for r in updated["cases"]) == 3903
    path75 = path.with_name("erosion-d75.json")
    assert digest(path75) == "cf1f8b7420399afc8adda9775b908d76c087d22a66f3065774c201ff3030d45e"
    fixed = json.loads(path75.read_bytes())
    verify_d75(fixed)
    reader = "domain/results/energy_readers.py"
    assert fixed["modules_sha256_lf"] == current | {reader: TIME_SHA}
    assert fixed.keys() == updated.keys()
    assert {name for name in fixed if fixed[name] != updated[name]} == changed
    for a, b in zip(updated["cases"], fixed["cases"], strict=True):
        assert a.keys() == b.keys() and {key for key in a if a[key] != b[key]} == keys
        assert all(re.fullmatch("[0-9a-f]{32}", b[key]) for key in keys)
    runs = (*captures, recent, updated, fixed)
    assert len({r[k] for data in runs for r in data["cases"] for k in keys}) == 1152
    path77 = path.with_name("erosion-d77.json")
    assert digest(path77) == "1eb8dc49e6ea438bd42f4ee7c58e8848c1b4a4516cdc6af5816b4f03499f5280"
    numeric = json.loads(path77.read_bytes())
    verify_d77(numeric)
    assert numeric["modules_sha256_lf"] == fixed["modules_sha256_lf"] | NUMERIC_MODULES
    assert numeric.keys() == fixed.keys()
    assert {name for name in numeric if numeric[name] != fixed[name]} == changed
    for a, b in zip(fixed["cases"], numeric["cases"], strict=True):
        assert a.keys() == b.keys() and {key for key in a if a[key] != b[key]} == keys
        assert all(re.fullmatch("[0-9a-f]{32}", b[key]) for key in keys)
    assert len({r[k] for data in (*runs, numeric) for r in data["cases"] for k in keys}) == 1296
    for name, expected in numeric["modules_sha256_lf"].items():
        assert digest(ROOT / "src/ls_prepost_mcp" / name) == expected
    cases = replay["cases"]
    assert len(cases) == 72 and sum(row["samples"] for row in cases) == 37341
    jobs = {r[k] for r in CURRENT["cases"] + cases for k in ("full_job", "compact_job")}
    assert len(jobs) == 288
    for archived, fresh in zip(CURRENT["cases"], cases, strict=True):
        for key in ("match_sha256", "samples", "source", "nonzero"):
            assert fresh[key] == archived[key]
        metrics = fresh["series"]
        assert metrics["prior_columns_sha256"] == archived["csv"]
        assert metrics["new_sha256"] == fresh["csv"] != archived["csv"]
        assert metrics["defined"] + sum(metrics["missing"].values()) == fresh["samples"]
    assert sum(r["series"]["defined"] for r in cases) == 37197
    assert sum(r["series"]["nonzero"] for r in cases) == 16203
    assert sum(r["series"]["missing"]["floor"] for r in cases) == 144
    assert DATA["profiles"] == ["full", "compact"]
    assert DATA["input_format"] == "ascii" and not DATA["native_check"] and not DATA["include_parts"]
    assert DATA["units"] == DATA["time_units"] == "as_stored"
    assert Counter(r["source"] for r in CASES) == {"aluminium": 5, "course": 12, "bilayer": 55}
    assert set(DATA["sources"]) == {"aluminium", "course", "bilayer"}
    assert len({r["git_blob"] for r in CASES}) == len({r["source_sha256"] for r in CASES}) == 72
    assert len({r["energy_csv_sha256"] for r in CASES}) == 72
    assert len({r[f"{p}_job"] for p in DATA["profiles"] for r in CASES}) == 144
    assert sum(r["states"] for r in CASES) == 37341


def test_replay_after_adding_native_comparison_has_new_jobs_and_identical_host_output():
    assert CURRENT["native_jobs"] == 0 and CURRENT["profiles"] == DATA["profiles"]
    assert CURRENT["args"] == dict(include_parts=False, native_check=False, input_format="ascii",
                                   units="as_stored", time_units="as_stored")
    jobs = set()
    for old, new in zip(CASES, CURRENT["cases"], strict=True):
        assert new["source"] == old["source_sha256"] and new["csv"] == old["energy_csv_sha256"]
        assert new["samples"] == old["states"] and new["nonzero"] == old["nonzero_total"]
        # Every old result field except the regenerated IDs was independently reproduced.
        fields = {k: v for k, v in old.items() if k not in ("full_job", "compact_job")}
        encoded = (json.dumps(fields, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
        assert new["match_sha256"] == hashlib.sha256(encoded).hexdigest()
        for row in (old, new):
            for key in ("full_job", "compact_job"):
                assert re.fullmatch("[0-9a-f]{32}", row[key]) and row[key] not in jobs
                jobs.add(row[key])
    assert len(jobs) == 288


def test_nonzero_eroded_internal_energy_and_zero_counterexamples_are_distinct():
    positives = {}
    for row in CASES:
        counts = row["nonzero_components"]
        assert counts["eroded_kinetic_energy"] == counts["eroded_hourglass_energy"] == 0
        assert counts["eroded_internal_energy"] == row["nonzero_total"]
        if row["nonzero_total"]:
            assert row["source"] == "aluminium" and row["states"] == 1001
            assert row["peak_eroded_energy"] == row["final_eroded_energy"] > 0
            positives[row["path"]] = (
                row["first_nonzero_state"],
                row["nonzero_total"],
                row["peak_eroded_energy"],
            )
        else:
            assert row["first_nonzero_state"] is row["first_nonzero_time"] is None
            assert row["peak_eroded_energy"] == row["final_eroded_energy"] == 0
    assert positives == {
        "data/D12_Position13_3mm/glstat": (26, 976, 34000),
        "data/D12_Position15_3mm/glstat": (25, 977, 32767),
        "data/D12_Position30_3mm/glstat": (25, 977, 80547.1),
        "data/D16_Position15_3mm/glstat": (29, 973, 34782.2),
    }
    assert sum(r["nonzero_total"] for r in CASES) == 3903


def synthetic(tmp_path, text):
    p = tmp_path / "glstat"
    p.write_text(text, encoding="ascii")
    svc = Service(Settings(tmp_path / "work", allowed_roots=(tmp_path,)))
    result = svc.check_energy(str(p), units="declared", time_units="declared", include_parts=False)
    assert result["status"] == "succeeded", result["error"]
    assert result["data"]["verdict"] == "metrics_only_no_thresholds"
    path = Path(result["artifacts"][0]["path"])
    with path.open(encoding="utf8", newline="") as f:
        return result["data"], list(csv.DictReader(f, strict=True))


def test_synthetic_erosion_preserves_recorded_total_and_never_readds_it_to_balance(tmp_path):
    summary, rows = synthetic(
        tmp_path,
        """\
time........ 0
total energy......... 10
external work........ 1
eroded kinetic energy....... 1
eroded internal energy...... 2
eroded hourglass energy..... 3
energy ratio w/o eroded energy... 99
time........ 1
total energy......... 12
external work........ 3
eroded energy........... 15
eroded kinetic energy....... 3
eroded internal energy...... 4
eroded hourglass energy..... 5
""",
    )
    assert [float(r["eroded_energy"]) for r in rows] == [6, 15]
    assert [float(r["balance_residual"]) for r in rows] == [0, 0]
    assert summary["energy_budget"]["peak_eroded_energy"] == 15
    assert summary["balance_residual"]["max_absolute_residual"] == 0


@pytest.mark.parametrize("missing", ["kinetic", "internal", "hourglass"])
def test_synthetic_incomplete_component_is_never_interpreted_as_zero(tmp_path, missing):
    names = ["kinetic", "internal", "hourglass"]
    source = ["time.... 0", "total energy.... 10"]
    source += [f"eroded {name} energy.... 0" for name in names]
    source += ["time.... 1", "total energy.... 10"]
    source += [f"eroded {name} energy.... 5" for name in names if name != missing]
    summary, rows = synthetic(tmp_path, "\n".join(source) + "\n")
    assert float(rows[0]["eroded_energy"]) == 0
    assert rows[1]["eroded_energy"] == rows[1][f"eroded_{missing}_energy"] == ""
    assert summary["energy_budget"]["final_eroded_energy"] is None
    assert summary["missing_samples"]["eroded_energy"] == 1
