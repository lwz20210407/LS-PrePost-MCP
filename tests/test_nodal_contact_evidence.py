"""Historical Q06 registrations, side-specific job identity and complete time comparisons."""

import json
import re
from pathlib import Path


def test_both_registered_contact_sides_have_reader_and_independent_native_evidence():
    path = Path(__file__).parents[1] / "docs/decisions/evidence/q06-contact-nodes/observations.json"
    proof = json.loads(path.read_bytes())
    origin = proof["origin"]
    assert origin["src"].endswith("/" + origin["commit"] + "/LS-DYNA-sample/binout")
    assert origin["size"] == 81205008
    assert origin["sha256"] == "bc0ab3a6e7eb088b150e111333611be13a5fca3cf7b433401de5c4fd508ad9d5"
    jobs, observed, registry, values, clocks = set(), set(), set(), {}, set()
    for case in proof["runs"]:
        component = case["component"]
        assert case["source_tree"] == "13213cf9d79c264e5c8cc51e02b189b3e8c662db"
        assert case["sources"] == {"binout": origin["sha256"]} and case["staged_sha256"] == origin["sha256"]
        assert case["database"] == "ncforc" and case["contact"] == 1 and case["states"] == 138
        assert case["units"] == case["time_units"] == "as_stored"
        assert case["column_name"] == component
        clocks.add(case["clock_sha256"])
        assert set(case["sides"]) == {"master", "slave"}
        for side, uid, n, column, count in (("master", 4172, 60, 30, 53), ("slave", 240, 280, 239, 51)):
            reader = case["sides"][side]
            assert reader["branch"] == side + "_1" and reader["ids"] == [uid] and reader["registered"] == n
            assert reader["stored_columns"] == [column] and reader["samples"] == 138 and reader["nonzero"] == count
            assert reader["backend"].startswith("lasso-python ")
            assert reader["job_id"] not in jobs
            jobs.add(reader["job_id"])
            registry.add((side, reader["registry_sha256"]))
            pair = (reader["values_sha256"], reader["csv_sha256"])
            assert values.setdefault((side, component), pair) == pair
        if component == "y_force":
            assert case["sides"]["master"]["maximum"] == 33794516.
            assert case["sides"]["slave"]["minimum"] == -33614620.
        else:
            assert all(s["minimum"] == 0. and s["maximum"] > 0. for s in case["sides"].values())
        native = case["native"]
        assert case["native_run"] is True and native["returncode"] == 0 and native["graphics"] is False
        assert native["series"] == 2 and native["samples"] == 276 and native["pid"] > 0
        assert native["max_abs_error"] == native["max_time_error"] == 0.
        assert native["job_id"] not in jobs
        jobs.add(native["job_id"])
        registry.add(("native", native["sha256"]["registry.csv"]))
        samples = native["sha256"]["samples.csv"]
        assert values.setdefault(("native", component), samples) == samples
        assert all(re.fullmatch("[0-9a-f]{64}", v) for v in (*case["modules_sha256_lf"].values(),
                                                             *native["sha256"].values(), case["clock_sha256"],
                                                             case["config_sha256"], native["executable_sha256"]))
        observed.add((case["profile"], component, native["version"]))
    assert len(jobs) == 9 and len(registry) == 3 and len(clocks) == 1
    assert len(set(values.values())) == 6
    assert observed == {("compact", "y_force", "4.13.0.1"), ("compact", "y_force", "4.14.0.1"),
                        ("full", "pressure", "4.14.0.1")}
