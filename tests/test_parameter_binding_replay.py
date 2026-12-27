"""Check the Bolt A parameter sources and the nine material references on five builds."""

import hashlib
import json
import re
from datetime import datetime
from pathlib import Path

from examples.workflows import material_bindings
from ls_prepost_mcp import model_recipes

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "docs/decisions/evidence"
PLAN = "c9d9643ac024cd002f30b12a759fd19c8a3f45306e5a655cd660914123e6eb65"
PROOFS = {
    "p02": ("p02-parameter-replay", "e811e180f72a22c7bffeb13e43ad8fa2f8717b4bb659bb7afd41ea2328fd7905"),
    "p03": ("p03-binding-replay", "96088226a41d8f85a4b2e9e092ba1c2dde4cbe8d7f1325b2c6bc94549f26ffd4"),
}


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def proof(task):
    name, token = PROOFS[task]
    path = EV / name / "evidence.json"
    previous = EV / f"{task}-five-builds/evidence.json"
    assert digest(path) == token
    raw = path.read_text(encoding="utf8")
    assert not re.search(r"(?<!\w)[a-zA-Z]:[\\/]|/Users/|/home/|\\\\", raw)
    data = json.loads(raw)
    old = json.loads(previous.read_bytes())
    assert data["schema"] == 1 and data["task"] == task.upper() and data["previous_sha256_lf"] == digest(previous)
    source = data["source"]
    assert source["head"] == "b946e7b515ffe656b47f4b25f36d8f148b241640"
    assert source["tree"] == "f3fdeb79e4812d94d75025cc13fa8c25a0e22401"
    assert source["snapshot"] == "56e84cec7e53f2d1d6753b0d173b2165d2ae8b1bf536475063dc1daefbe1212b"
    assert source["plan"] == PLAN and source["count"] == 1181 and source["dirty"] is False
    assert source["diff"] == hashlib.sha256(b"").hexdigest()
    assert data["originals_unchanged"] and not data["solver_executed"]
    for file, expected in source["sources_lf"].items():
        assert digest(ROOT / file) == expected
    assert [r["profile"] for r in data["host"]] == ["full", "compact"]
    assert [r["version"] for r in data["runs"]] == ["4.13.0.1", "4.14.0.1", "4.10.0.1", "4.11.0.1", "4.12.0.1"]
    earlier = {r["version"]: r for r in old["runs"]}
    actions = ["inspect_model", "inspect_model"] * 2 if task == "p02" else ["inspect_model"] * 2 + ["export_keyword"]
    intervals = []
    jobs = set()
    for row in data["host"] + data["runs"]:
        assert all(re.fullmatch("[0-9a-f]{64}", row[k]) for k in ("checks_sha256", "raw_report_sha256"))
        assert len(set(row["jobs"])) == len(row["jobs"])
        for uid in row["jobs"]:
            assert uid not in jobs and re.fullmatch("[0-9a-f]{32}", uid)
            jobs.add(uid)
        if "version" not in row:
            assert "native" not in row
            continue
        prior = earlier[row["version"]]
        assert row["profile"] == prior["profile"]
        assert row["exe_sha256"] == prior["exe_sha256"] and row["cfg_sha256"] == prior["config_sha256"]
        assert [s["action"] for s in row["native"]] == actions
        for entry in row["native"]:
            assert entry["job"] in row["jobs"] and entry["pid"] > 0 and entry["engine"] == "unverified"
            assert re.fullmatch("[0-9a-f]{64}", entry["manifest"])
            begin, end = (datetime.fromisoformat(entry[k]) for k in ("started", "ended"))
            assert datetime.fromisoformat(row["started"]) <= begin < end <= datetime.fromisoformat(row["ended"])
            intervals.append((begin, end))
    assert len(jobs) == data["job_count"] == (58 if task == "p02" else 83)
    assert len(intervals) == data["native_count"] == (20 if task == "p02" else 15)
    assert all(a[1] <= b[0] for a, b in zip(intervals, intervals[1:]))
    assert jobs.isdisjoint(re.findall(r"\b[0-9a-f]{32}\b", previous.read_text(encoding="utf8")))
    return old, data


def test_parameter_and_expression_use_the_definition_and_field_lines_from_bolt_a():
    old, data = proof("p02")
    for row in data["host"] + data["runs"]:
        assert row["units"] == "kg-mm-ms" and re.fullmatch("[0-9a-f]{64}", row["parameter_reads_sha256"])
        assert len(row["edits"]) == 3
        assert row["target_sha256"] == [old["field"], old["insert"], old["field"]]
        for field, param, line in zip(row["definitions"], old["params"], (23, 36), strict=True):
            assert field == dict(
                card=param["keyword"], field=param["field"], line=param["line"], raw=param["token"],
                value=param["value"], definition=dict(
                    name=param["token"][1:], raw=param["source"], expression=param["expression"],
                    local=False, file="mainboltaexpl.k", line=line,
                ),
            )
        rejected = row["rejected"]
        assert rejected["status"] == "failed" and rejected["dangling"] == old["runs"][0]["rejected"]["dangling"]
        jobs = [*row["edits"], rejected["job_id"]]
        if "version" in row:
            assert [r["tree_sha256"] for r in row["saves"]] == old["save_trees"]
            assert [s["job"] for s in row["native"]] == [uid for r in row["saves"] for uid in r["native_jobs"]]
        else:
            assert row["saves"] == []
        for saved in row["saves"]:
            assert saved["counts"] == dict(nodes=1946, elements=1341, states=1) and saved["part_ids"] == [10, 20, 100]
            assert saved["raw_reopen"] and saved["root"] == "mainboltaexpl.k"
            jobs.extend([saved["save_job"], *saved["native_jobs"]])
        assert sorted(jobs) == row["jobs"]


def test_all_nine_current_references_reproduce_the_same_materials_and_part_links():
    old, data = proof("p03")
    registry, types, provider, identity = model_recipes.load_registry()
    refs = [
        model_recipes.pinned_reference(registry[name], model_recipes.parameter_schema(registry[name], types),
                                       provider, identity)
        for name, _ in material_bindings.parameters("mm-t-s")
    ]
    assert len(set(refs)) == 9
    for ref, prior in zip(refs, old["recipes"], strict=True):
        assert ref != prior["reference"] and ref.split("@")[0] == prior["reference"].split("@")[0]
    for row in data["host"] + data["runs"]:
        assert row["records"] == old["checked_records"] and row["mesh"] == old["mesh"]
        assert row["units"] == old["units"] == "mm-t-s"
        assert [r["reference"] for r in row["recipes"]] == refs
        assert [r["sha256"] for r in row["recipes"]] == [r["sha256"] for r in old["recipes"]]
        jobs = [r["job_id"] for r in row["recipes"]]
        if "version" in row:
            before, = [r for r in old["runs"] if r["version"] == row["version"]]
            assert row["export"] == {k: before[k] for k in ("parts", "sections", "after_preamble", "section_headers",
                                                           "node_first")}
            saved = row["saved"]
            assert saved["counts"] == dict(nodes=77, elements=24, states=1) and saved["part_ids"] == [1, 2]
            assert saved["raw_reopen"] and saved["root"] == "impact.k" and saved["tree_sha256"] == before["tree"]
            assert saved["file_version"] == row["version"]
            assert [e["job"] for e in row["native"]] == [*saved["native_jobs"], saved["export_job"]]
            jobs.extend([saved["save_job"], *saved["native_jobs"], saved["export_job"]])
        assert sorted(jobs) == row["jobs"]
