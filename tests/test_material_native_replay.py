"""Bind saved definitions, reopened model counts and the export to successive generations of host receipts."""
import json
import re
from datetime import datetime

import pytest

from tests.material_contract_history import (
    HERE,
    control_route,
    digest,
    read_route,
    reference_route,
    save_output_route,
)

CAPTURES = {
    "d68": (read_route, 1333,
            "870f7dcfae0e06921a8c77c254ca4a8076329efd9503bc9eebff18cd0d4783ca",
            "3ee65ee7f7b55f7a5a5cc75d0c41417a57cbbc0f1a1b37e73d109c0ebb3b9280"),
    "d69r": (reference_route, 1349,
             "1735152e9a9d6f9f0731a34f683dc9c61f71dc09218fd37e8e0240ae0b63ad86",
             "25bd963c6af4e56a3fce0b122a3c79448a31bc07100f2d17d9b8bc3ba45c604d"),
    "d74": (control_route, 1367,
            "9e3e427a2c43b43f1257d52197852e0e8ccc80d88f6a17355bb2d81b8d1f06c6",
            "84db2aa2ba8e068373818b815b115e169c1cc72499bd87b564654513462ada3e"),
    "d75": (save_output_route, 1381,
            "72100897e362118092e396d5ed9ba9bf9ef8208daa397e7b88b42e1becbe9901",
            "7902ce8bc84ea8915e5557b24ad67655ed07bfd90960a8042664a395bfb4ec78"),
}
REFERENCE = {
    k: HERE.parent / (k + "-five-builds") / "evidence.json" for k in ("p02", "p03")
}
BUILDS = {"413": "full", "414": "compact", "410": "full", "411": "compact", "412": "full"}
ACTIONS = {"p02": ["inspect_model"] * 4, "p03": ["inspect_model", "inspect_model", "export_keyword"]}


def capture(revision):
    path = HERE / f"native-{revision}.json"
    assert digest(path) == CAPTURES[revision][3]
    return json.loads(path.read_bytes())


def test_material_replays_use_independent_jobs():
    captures = [capture(rev) for rev in CAPTURES]
    seen = set()
    for data in captures:
        jobs = {entry["job"] for host in data["host"].values() for entry in host["edits"]}
        for reports in data["runs"].values():
            for row in reports:
                jobs.update(row["all_jobs"])
        assert len(jobs) == 141 and seen.isdisjoint(jobs)
        seen.update(jobs)
    assert len(seen) == 564
    for prior, current in zip(captures, captures[1:]):
        for task in ACTIONS:
            for old, new in zip(prior["runs"][task], current["runs"][task], strict=True):
                assert old["build"] == new["build"] and old["profile"] == new["profile"]
                for a, b in zip(old["edits"], new["edits"], strict=True):
                    assert a["status"] == b["status"] and a["output"] == b["output"]
                for a, b in zip(old["saves"], new["saves"], strict=True):
                    for key in ("tree", "counts", "parts", "main_sha256"):
                        assert a[key] == b[key]
                if task == "p03":
                    assert old["export_layout"] == new["export_layout"]
                else:
                    assert old["field_readback"] == new["field_readback"]


def as_digest(value):
    assert re.fullmatch("[0-9a-f]{64}", value)


@pytest.mark.parametrize("revision", list(CAPTURES))
def test_five_versions_replayed_after_the_same_material_edits(revision):
    data = capture(revision)
    load, count, plan, _ = CAPTURES[revision]
    route = load()
    assert data["head"] == route["head"] and data["tree"] == route["tree"]
    assert data["snapshot"] == route["snapshot"] and data["source_count"] == route["count"] == count
    assert data["schema"] == 1 and data["status"] == "partial"
    assert data["acceptance_changed"] is data["dirty"] is data["graphics"] is data["solver_executed"] is False
    assert data["native_executed"] and data["nonoverlapping"] and data["engine_status"] == "unverified"
    assert data["verification_scope"] == "definition_readback"
    assert data["plan"] == plan
    assert set(data["guard"]) == {"dispatch.py", "gates.py", "guard34.py"}
    for identifier in [*data["guard"].values(), data["reviewer"]]:
        as_digest(identifier)
    assert data["builds"] == list(BUILDS)
    assert data["tasks"] == ["p02", "p03"] and data["runs"].keys() == ACTIONS.keys()
    assert not re.search(r"(?i)[a-z]:[\\/]|\\\\|/Users/|/home/|/tmp/|appdata|pythonwoking", json.dumps(data))

    seen = set()
    for group in route["comparison"]:
        host = data["host"][group["task"] + "-" + group["profile"]]
        assert host["report"] == group["active_report"]
        for record, job in zip(host["edits"], group["jobs"], strict=True):
            assert record["job"] == record["compared"] == job["job"] and record["job"] not in seen
            assert record["output"] == job["output"] and record["status"] == job["status"]
            seen.add(record["job"])
            as_digest(record["manifest"])
        if group["task"] == "p02":
            assert host["parameter_reads_sha256"] != host["control_explicit_sha256"]
            as_digest(host["parameter_reads_sha256"])
    assert len(seen) == 26
    intervals = []
    for task, reports in data["runs"].items():
        assert [r["build"] for r in reports] == list(BUILDS)
        for report in reports:
            records = report["native"]
            jobs = report["all_jobs"]
            assert len(jobs) == len(set(jobs)) == (10 if task == "p02" else 13)
            assert all(re.fullmatch("[0-9a-f]{32}", uid) for uid in jobs)
            assert seen.isdisjoint(jobs)
            seen.update(jobs)
            assert set(jobs) == ({r["job"] for r in records} | {r["job"] for r in report["edits"]}
                                 | {r["save"] for r in report["saves"]})
            assert [r["action"] for r in records] == ACTIONS[task]
            start, end = (datetime.fromisoformat(report[k]) for k in ("started", "ended"))
            for r in records:
                a, b = (datetime.fromisoformat(r[k]) for k in ("started", "ended"))
                assert start <= a <= b <= end
                intervals.append((a, b))
                assert r["pid"] > 0 and r["engine"] == "unverified" and r["isolation"] == "windows_job"
                assert r["returncode"] == 0
                assert r["graphics"] is r["timed_out"] is r["source_modified"] is False
                assert r["configuration_sha256"] == report["private_config_sha256"]
                assert r["file_version"] == report["version"]
                assert r["evidence_counts"] == report["saves"][0]["counts"]
                assert r["part_ids"] == report["saves"][0]["parts"]
                as_digest(r["manifest"])
    assert len(seen) == data["unique_job_ids"] == 141
    intervals.sort()
    assert len(intervals) == data["native_jobs"] == 35
    assert all(a[1] <= b[0] for a, b in zip(intervals, intervals[1:]))


@pytest.mark.parametrize("task", list(ACTIONS))
@pytest.mark.parametrize("build", list(BUILDS))
@pytest.mark.parametrize("revision", list(CAPTURES))
def test_reopened_definitions_match_the_saved_host_inputs(task, build, revision):
    data = capture(revision)
    row, = [r for r in data["runs"][task] if r["build"] == build]
    archive = json.loads(REFERENCE[task].read_bytes())
    baseline, = [r for r in archive["runs"] if r["build"] == build]
    assert row["reference_record"] == digest(REFERENCE[task])
    assert row["version"] == baseline["version"] == f"4.{build[-2:]}.0.1"
    assert row["profile"] == BUILDS[build] == baseline["profile"]
    assert row["exe_sha256"] == baseline["exe_sha256"]
    assert row["private_config_sha256"] == baseline["config_sha256"]
    assert row["preferences_unchanged"] and row["source_unchanged"]
    for k in ("verified", "report", "log", "command"):
        as_digest(row[k])
    host = data["host"][task + "-" + row["profile"]]
    for a, b in zip(row["edits"], host["edits"], strict=True):
        assert a["job"] != a["compared"] == b["job"]
        assert a["manifest"] != b["manifest"] and a["status"] == b["status"] and a["output"] == b["output"]
    runs = row["saves"]
    assert [uid for op in runs for uid in op["readback_jobs"]] == [
        r["job"] for r in row["native"] if r["action"] == "inspect_model"
    ]
    if task == "p02":
        assert [x["tree"] for x in runs] == archive["save_trees"] and len(runs) == 2
        assert len(row["edits"]) == 4 and row["edits"][-1]["status"] == "failed"
        assert not row["edits"][-1]["output"]
        for save in runs:
            assert save["counts"] == dict(nodes=1946, elements=1341, states=1)
            assert save["parts"] == [10, 20, 100] and save["main_sha256"] == archive["source"]["mainboltaexpl.k"]
        assert row["control_explicit_sha256"] == host["control_explicit_sha256"] == archive["source"]["control_explicit.k"]
        as_digest(row["parameter_reads_sha256"])
        assert row["parameter_reads_sha256"] not in (row["control_explicit_sha256"], host["parameter_reads_sha256"])
        fields = row["field_readback"]
        assert fields["before"]["sigy"] == 0.18 and fields["after"]["sigy"] == 0.19
        assert fields["before"]["parameters"] == fields["after"]["parameters"] == [
            dict(token=p["token"], field=p["field"], line=p["line"], numeric=p["value"], expression=p["expression"])
            for p in archive["params"]
        ]
    else:
        saved, = runs
        assert len(row["edits"]) == 9 and all(r["status"] == "succeeded" for r in row["edits"])
        assert saved["counts"] == dict(nodes=77, elements=24, states=1) and saved["parts"] == [1, 2]
        assert saved["main_sha256"] == row["edits"][-1]["output"]["impact.k"]
        assert saved["tree"] == "c6aeac744d16c296c98df8a3df84597a300f9273fccdaa796e51d18c212e04d5" != baseline["tree"]
        assert row["export_job"] == row["native"][-1]["job"]
        as_digest(row["export_sha256"])
        assert row["mesh"] == archive["mesh"] and row["readback"] == archive["checked_records"]
        layout = row["export_layout"]
        for k in ("parts", "sections", "section_headers", "node_first"):
            assert layout[k] == baseline[k]
        assert layout["prior_after_preamble"] == baseline["after_preamble"]
        assert layout["saved_mat098"] == ["350.0", "275.0", "0.36", "0.022", "1e+17", "", "", ""]
        assert layout["exported_values"][:5] == [350.0, 275.0, 0.36, 0.022, 1e17]
        assert layout["prior_exported_mat098"][:5] == layout["exported_mat098"][:5]
        assert layout["exported_values"][5:] == [1e28, 1e28, 1.0]
        assert layout["prior_exported_mat098"] == layout["exported_mat098"]
        assert layout["changed_lines_after_header"] == []
        assert layout["after_preamble"] == baseline["after_preamble"]
