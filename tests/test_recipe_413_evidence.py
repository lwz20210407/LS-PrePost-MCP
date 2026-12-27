"""Read the nine 4.13.0.1 historical batches and stop current dispatch before native execution."""

import csv
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

import pytest

from ls_prepost_mcp.automation import recipes
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.service import Service

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / "docs/decisions/evidence"
VERSION = "4.13.0.1"
RAW = (ARCHIVE / "a08-413/observations.json").read_bytes().replace(b"\r\n", b"\n")
DATA = json.loads(RAW)
CASES = DATA["recipes"]
OTHER = json.loads((ARCHIVE / "a08-414/observations.json").read_bytes())["recipes"]
BASE = {"box_mesh", "model_inventory", "node_coordinates", "snapshot", "translate_nodes"}
ONE_MODE = BASE | {"mesh_bounds", "node_distance"}
COUNTS = {
    "base": (8, 3, 1), "coordinates": (8, 3, 1), "measures": (4, 1, 1), "geometry": (7, 5, 1),
    "interfaces": (6, 2, 1), "parts": (6, 2, 1), "guards": (6, 2, 1), "shell": (17, 10, 1),
    "motion": (106, 32, 22),
}


def digest(b):
    return hashlib.sha256(b).hexdigest()


def lf(path):
    return path.read_bytes().replace(b"\r\n", b"\n")


def rows(name):
    with (ARCHIVE / name).open(encoding="utf8", newline="") as stream:
        return list(csv.DictReader(stream, strict=True))


def test_413_reports_cover_thirty_distinct_nodes_and_preserve_the_other_jobs():
    assert digest(RAW) == "fe2ac748467f6e1a86ba8cf5944a796eff472b7c67130763f82ece48dd868cc5"
    assert not re.search(rb"[a-zA-Z]:[\\/]|/Users/|/home/|\\\\", RAW)
    assert DATA["version"] == VERSION and DATA["task"] == "A08" and DATA["raw_files"] == 3972
    assert DATA["review_source"] == "28a911eff61df31a071fc56dd2dd4b21bf409e97"
    assert DATA["review_tree"] == "112f4b8a49984c8589b6c4d49172ceb75af18486"
    assert len(CASES) == len({c["case"] for c in CASES.values()}) == 30
    assert set(CASES) == set(OTHER)
    assert Counter(c["group"] for c in CASES.values()) == {
        "base": 4, "coordinates": 1, "measures": 2, "geometry": 4, "motion": 5,
        "shell": 4, "parts": 5, "interfaces": 2, "guards": 3,
    }
    assert DATA["sources"].keys() == COUNTS.keys()
    for group, report in DATA["sources"].items():
        assert report["exit_status"] == 0
        if group == "base":
            assert report["actual_git_head"] == "6101b1989e563b864760452e253db94e09db0b39"
            assert report["working_tree_dirty"] is False
        elif group in ("parts", "measures"):
            assert report["actual_git_head"] and report["working_tree_dirty"] is True
        else:
            assert report["actual_git_head"] is report["working_tree_dirty"] is None
    jobs = [job for c in CASES.values() for job in c["runs"]]
    assert Counter((j["mode"], j["status"]) for j in jobs) == {
        ("c", "succeeded"): 30, ("c", "failed"): 25, ("runc", "succeeded"): 23, ("runc", "failed"): 23,
    }
    reopened = [c["reopen"] for c in CASES.values() if "reopen" in c]
    assert len(reopened) == 2 and len(DATA["excluded"]) == 22
    assert len({j["job"] for j in jobs + reopened + DATA["excluded"]}) == 125
    assert sum(len(c["csv_rows"]) for c in CASES.values()) == 27
    assert sum(sum(c["csv_rows"].values()) for c in CASES.values()) == 90
    failures = {r["job_id"]: int(r["returncode"]) for r in rows("a08-part-guards/historical-negative.csv")
                if r["version"] == VERSION and r["outcome"] == "abnormal_exit"}
    assert len(failures) == 5
    old = json.loads((ARCHIVE / "a08-base-recheck/observations.json").read_bytes())["original"]
    snapshot, = [r for run in old["runs"] if run["file_version"] == VERSION for r in run["rows"]
                 if r["recipe"] == "snapshot" and r["mode"] == "runc"]
    assert snapshot["status"] == "failed" and snapshot["returncode"] == 3221225725
    failures[snapshot["job_id"]] = snapshot["returncode"]
    assert {j["job"]: j["returncode"] for j in DATA["excluded"] if j["returncode"]} == failures


class Prepared(Exception):
    """The script, execution mode and rendered program were checked before reaching the process engine."""


def test_413_report_rows_resolve_to_the_checked_programs_and_outputs():
    report = (ARCHIVE / "a08-413/report.md").read_text(encoding="utf8")
    lines = [line.split("|")[1:-1] for line in report.splitlines() if line.startswith("| `")]
    assert len(lines) == len(CASES)
    seen = set()
    for cells in lines:
        name, version, link, counts, outputs, check, test = (cell.strip() for cell in cells)
        case = CASES[name.strip("`")]
        assert name not in seen and version == VERSION and check
        seen.add(name)
        positive = case["runs"][0]
        assert link.startswith("[" + positive["job"][:8] + "](")
        assert counts == " / ".join(str(case["counts"][k]) for k in ("nodes", "elements", "states"))
        assert outputs == "、".join(
            f"`{f}`（{case['csv_rows'][f]}）" if f in case["csv_rows"] else f"`{f}`"
            for f in positive["artifacts"]
        )
        driver, node = case["case"].split("::")
        assert test == f"[{node.split('[')[0]}](../../../../{driver})"


@pytest.mark.parametrize("name", sorted(CASES))
def test_413_template_node_and_dispatch_are_still_reproducible(name, tmp_path, monkeypatch):
    case = CASES[name]
    path = recipes.ROOT / name / "recipe.yaml"
    spec, _, _, _ = recipes.load_recipe(path)
    assert spec.task_id == "A08" and spec.id == name and VERSION in spec.versions_verified
    assert digest(lf(path)) == case["definition_lf"]
    assert spec.l2_case == case["case"] == OTHER[name]["l2_case"]
    assert spec.l2_case.endswith(f"[{name}]")
    driver, node = spec.l2_case.split("::")
    assert digest(lf(ROOT / driver)) == case["driver_lf"]
    assert ("def " + node.split("[")[0] + "(").encode() in lf(ROOT / driver)
    template = lf(path.parent / spec.template)
    assert digest(template) == case["template_lf"] == OTHER[name]["template_lf"]
    original = template.replace(b"\n", b"\r\n") if case["group"] == "base" else template
    assert digest(original) == case["template_original"]
    expected = (8, 1, 1) if name == "box_mesh" else COUNTS[case["group"]]
    assert case["counts"] == dict(zip(("nodes", "elements", "states"), expected, strict=True))
    assert case["csv_rows"].keys() == {o.name for o in spec.outputs if o.kind == "csv"}

    monkeypatch.setattr(recipes, "profile", lambda _: {"version_source": "file_version_resource",
                                                     "file_version": VERSION})
    service = Service(Settings(tmp_path))
    hit, = service.find_recipe(name, task_id="A08", channel=spec.channel, limit=1)
    assert hit["reference"] == name and hit["tier"] == "T2" and hit["l2_case"] == case["case"]
    assert hit["installed_launch_modes"] == {
        "file_version": VERSION, "c": "verified",
        "runc": "failed" if name == "snapshot" else "unverified" if case["group"] == "measures" else "verified",
    }
    model = "input.k" if spec.requires_model else None
    if spec.input_kind == "d3plot":
        model = "d3plot"
    args = dict(model=model, file_type=spec.input_kind)
    modes = {"c"} if name in ONE_MODE else {"c", "runc"}
    assert {j["mode"] for j in case["runs"]} == modes
    reference = OTHER[name]["positive"]
    if name not in ("box_mesh", "translate_nodes", "snapshot"):
        assert case["runs"][0]["artifacts"] == reference["artifacts"]
    for mode in modes:
        group = [j for j in case["runs"] if j["mode"] == mode]
        positive, = [j for j in group if j["status"] == "succeeded"]
        assert positive["parameters"] == reference["parameters"]
        assert positive["artifacts"].keys() == {a.name for a in spec.outputs}
        assert positive["artifacts"] == case["runs"][0]["artifacts"]
        failed = [j for j in group if j["status"] == "failed"]
        assert len(failed) == (2 if name == "node_distance" else int(name not in ONE_MODE))
        assert {tuple(sorted(j["parameters"].items())) for j in failed} == {
            tuple(sorted(j["parameters"].items())) for j in OTHER[name]["negative"]
        }
        for bad in failed:
            assert bad["reason"] in {"Missing or empty artifact: " + o.name for o in spec.outputs}
            assert "artifacts" not in bad
    if name in ("box_mesh", "translate_nodes"):
        opened = case["reopen"]
        assert opened["mode"] == "c" and opened["returncode"] == 0 and opened["counts"] == case["counts"]
        assert [opened["input_sha256"]] == list(case["runs"][0]["artifacts"].values())

    def stop(channel, code, **kwargs):
        assert channel == spec.channel and kwargs["outputs"] == [a.model_dump() for a in spec.outputs]
        raw = code.replace("\r\n", "\n").encode()
        if case["group"] == "base":
            raw = raw.replace(b"\n", b"\r\n")
        if channel == "python":
            raw = raw.replace(b"\n", b"\r\n")
        raise Prepared(kwargs["launch_mode"], digest(raw))

    monkeypatch.setattr(service, "run_script", stop)
    with pytest.raises(ValueError):
        service.run_recipe(name, parameters=dict(reference["parameters"], unused_argument=1), **args)
    for run in case["runs"]:
        assert run["returncode"] == 0
        with pytest.raises(Prepared) as caught:
            service.run_recipe(name, parameters=run["parameters"], launch_mode=run["mode"], **args)
        assert caught.value.args == (run["mode"], run["source"])


def test_413_cross_checks_existing_receipts_by_job_and_does_not_mix_public_runs():
    def archive(name):
        return json.loads((ARCHIVE / name).read_bytes())

    base = archive("a08-base-recheck/observations.json")
    for group, key in (("base", "original"), ("coordinates", "coordinates")):
        capture, = [x for x in base[key]["runs"] if x["file_version"] == VERSION]
        for field in ("report_sha256", "context_sha256", "source_snapshot_sha256"):
            assert capture[field] == DATA["sources"][group][field]
        for name, case in CASES.items():
            if case["group"] != group:
                continue
            run, = case["runs"]
            record, = [item for item in capture["rows"] if item["job_id"] == run["job"]]
            assert record["recipe"] == name and record["pytest_status"] == "passed"
            assert record["case"] == case["case"].split("::")[1]
            assert record["source_sha256"] == run["source"] and record["counts"] == case["counts"]
            assert record["artifact"]["sha256"] == run["artifacts"][record["artifact"]["name"]]
            for field in ("engine_sha256", "job_sha256", "commands_sha256"):
                assert record[field] == run[field]
                if "reopen" in case:
                    assert record["reopen"][field] == case["reopen"][field]

    groups = {
        "interfaces": archive("a08-interfaces/native.json")["jobs"],
        "guards": archive("a08-part-guards/native.json")["jobs"],
        "geometry": [row for row in rows("a08-geometry/observations.csv") if row["case"] == "points"],
        "motion": [row for row in rows("a08-motion/jobs.csv") if row["scope"] == "fixture"],
        "shell": archive("a08-shell-quality/observations.json")["recipe_jobs"],
    }
    prior = archive("a08-part-sets/native.json")["jobs"][VERSION]
    measured = archive("a08-measurements/observations.json")
    plate = digest(lf(ROOT / "examples/native/macro_pick/plate.k"))
    public_ids = {row["job_id"] for batch in measured["c_nographics"]
                  for row in batch["observations"] + batch["rejected"]}
    for name, case in CASES.items():
        group = case["group"]
        if group == "measures":
            assert case["input_sha256"] == plate
            assert case["template_lf"] == measured["templates_lf"][name]
            assert public_ids.isdisjoint({job["job"] for job in case["runs"]})
        elif group == "parts":
            assert prior[name] == {job["mode"] + "_" + job["status"]: job["job"] for job in case["runs"]}
        elif group in groups:
            references = {item["job_id"]: item for item in groups[group]
                          if item["recipe"] == name and item["version"] == VERSION}
            assert references.keys() == {job["job"] for job in case["runs"]}
            for job in case["runs"]:
                row = references[job["job"]]
                assert row["mode"] == job["mode"]
                if group == "interfaces":
                    assert row["parameters"] == job["parameters"] and row["status"] == job["status"]
                    continue
                if group in ("geometry", "motion"):
                    assert json.loads(row["params"]) == job["parameters"]
                else:
                    assert {"part_id": row["part_id"]} == job["parameters"]
                if job["status"] == "succeeded":
                    assert row["status"] == "passed"
                    assert list(job["artifacts"].values()) == [row.get("csv_sha256") or row["sha256"]]
                else:
                    assert row["status"] == ("clean_refusal" if group == "guards" else "rejected")
