"""Real Q06 failures are not successes, even with identical native samples."""

import hashlib
import json
from pathlib import Path

from examples.workflows.discrete_section import selector
from examples.workflows.discrete_section_scl import GROUP_CODES

BASE = Path(__file__).parents[1] / "docs/decisions/evidence/q06-discrete-section"


def test_registered_mixed_deforc_and_single_section_replay():
    raw = (BASE / "observations.json").read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == "834b9a745d831ed333a1fdce029978fcc6d2201a930516d7e55f5ad2ce5462d6"
    proof = json.loads(raw)
    assert proof["source_tree"] == "b45ac1313a6de7555af90c128d6cea97217b43fd"
    assert proof["failed_source_tree"] == "9e8aba446587d3a5fa56a2c442f00f60e88d88fa"
    changed = {k for k, v in proof["modules_sha256_lf"].items() if proof["failed_modules_sha256_lf"][k] != v}
    assert changed == {"examples/workflows/discrete_section_scl.py"}
    assert len(proof["origins"]["deforc"]) == 6 and len(proof["origins"]["secforc"]) == 2
    jobs, registries, samples = set(), set(), set()
    expected = [
        ("compact", "resultant_moment", "rotation", "resultant_force", range(12, 27), 1501, 21000),
        ("full", "resultant_force", "translation", "resultant_force", range(12), 1501, 18010),
        ("compact", "z_force", "section", "z_force", range(1), 3200, 3171),
    ]
    for row, (profile, channel, kind, column, indices, states, nonzero) in zip(proof["runs"], expected, strict=True):
        reader, native, failed = row["reader"], row["native"], row["failed"]
        db = "secforc" if kind == "section" else "deforc"
        assert row["database"] == db and row["profile"] == profile and row["component"] == channel
        assert row["column_name"] == column and row["group"] == kind
        assert row["units"] == row["time_units"] == "as_stored"
        assert selector(db, channel) == (kind, column, row["symbol"].removeprefix("BINOUT_" + db.upper() + "_"))
        assert native["registry_group_codes"] == {name: GROUP_CODES[name] for name in row["groups"]}
        assert row["staged_sha256"] == proof["origins"][db][row["owner"]]["sha256"]
        assert reader["ids"] == row["groups"][kind] and reader["stored_columns"] == list(indices)
        assert reader["minimum"] < 0. < reader["maximum"] and reader["nonzero"] == nonzero
        assert native["series"] == len(indices) and row["states"] == states
        assert native["samples"] == reader["samples"] == states * len(indices)
        assert row["exact_f32_after_conversion"]
        assert native["max_time_error"] <= 1e-6 and native["max_abs_error"] <= 5e-7
        if db == "deforc":
            assert native["max_time_error"] == native["max_abs_error"] == 0.
        else:
            assert reader["ids"] == [1] and row["time_range"][0] > 0.
        assert failed["status"] == "failed" and "could not convert string" in failed["error"]["message"]
        assert native["returncode"] == failed["returncode"] == 0
        assert native["version"] == failed["version"] == "4.14.0.1"
        assert native["executable_sha256"] == failed["executable_sha256"]
        assert failed["reader_sha256"] == reader["csv_sha256"]
        assert failed["sha256"]["samples.csv"] == native["sha256"]["samples.csv"]
        assert failed["sha256"]["registry.csv"] != native["sha256"]["registry.csv"]
        jobs.update((reader["job_id"], native["job_id"], failed["reader_job_id"], failed["job_id"]))
        registries.add(native["sha256"]["registry.csv"])
        samples.add(native["sha256"]["samples.csv"])
    assert len(jobs) == 12 and len(registries) == 2 and len(samples) == 3
