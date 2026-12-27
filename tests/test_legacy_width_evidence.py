"""Reconstruct the first width-only JSON format and compare native 4.13 receipts, offline."""

import hashlib
import itertools
import json
import re
from datetime import datetime
from pathlib import Path

import pytest

from ls_prepost_mcp.automation.recipes import load_recipe, validate_parameters
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.script_parameters import render_cfile
from ls_prepost_mcp.service import Service
from tools.migrate_legacy_recipe import migrate

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/decisions/evidence"
RAW = (EVIDENCE / "a08-legacy-width/observations.json").read_bytes().replace(b"\r\n", b"\n")
DATA = json.loads(RAW)
HISTORY = json.loads((EVIDENCE / "a08-legacy-generators/observations.json").read_bytes())


def digest(b):
    return hashlib.sha256(b).hexdigest()


def original():
    template = (ROOT / "examples/native/box.cfile").read_text(encoding="ascii")
    assert digest(template.encode("ascii")) == DATA["rows"][0]["program_sha256"]
    definition = dict(
        schema_version=1, kind="native_macro", name="box width", language="cfile",
        code=template.replace("2 3 4", "{{width}} 3 4"), defaults={"width": 2},
        outputs=[{"name": "mesh.k", "kind": "keyword"}], expected_counts={"nodes": 8, "elements": 1},
    )
    # The original Windows writer used indentation and text-mode CRLF with no trailing newline.
    return json.dumps(definition, indent=2, allow_nan=False).replace("\n", "\r\n").encode("ascii")


def test_two_entry_points_match_both_original_programs_and_native_meshes():
    assert digest(RAW) == "859946906f8c252784c22a4f6ac023faeac02b35a47a3016c96ef649f89aa430"
    assert not re.search(rb"[a-zA-Z]:[\\/]|/Users/|/home/|\\\\", RAW)
    assert DATA["file_version"] == "4.13.0.1"
    assert DATA["source"] == "28a911eff61df31a071fc56dd2dd4b21bf409e97"
    assert DATA["tree"] == "112f4b8a49984c8589b6c4d49172ceb75af18486"
    assert DATA["old"] == "538a0761870f678ca7866c43b780921e8d1875c5"
    assert DATA["blobs"] == {
        **HISTORY["fixtures"][DATA["old"]],
        "src/ls_prepost_mcp/jobs.py": "e8c9673474d240eea545d3af6734eadfbc08f2f9",
    }
    assert DATA["migration"]["source_sha256"] == digest(original())
    rows = DATA["rows"]
    assert len(rows) == 4
    for key in ("job", "echo_sha256", "receipt_sha256", "mesh_sha256", "engine_sha256"):
        assert len({row[key] for row in rows}) == 4
    times = [datetime.fromisoformat(row[key]) for row in rows for key in ("start", "finish")]
    assert len(set(times)) == 8 and times == sorted(times)
    for index, (profile, width) in enumerate((("full", 2), ("compact", 5))):
        old, migrated = rows[2 * index:2 * index + 2]
        assert [old["operation"], migrated["operation"]] == ["run_native_macro", "run_recipe"]
        prior = HISTORY["profiles"][profile]
        assert all(prior["metadata"][op]["compatibility_alias"]
                   for op in ("create_native_macro", "run_native_macro"))
        pair = prior["cases"][0]["pairs"][index]
        assert pair["parameters"] == {"width": width}
        rendered = json.loads(original())["code"].replace("{{width}}", str(width))
        for row in (old, migrated):
            assert row["width"] == width and row["profile"] == profile
            assert row["program_sha256"] == digest(rendered.encode("ascii")) == pair["source_sha256"]
            assert row["counts"] == dict(nodes=8, elements=1, states=1)
            assert row["observed"] == dict(
                node_ids=list(range(1, 9)),
                xyz=[[x, y, z] for z, y, x in itertools.product((0, 4), (0, 3), (0, width))],
                solid=1, part=1, connectivity=[1, 2, 4, 3, 5, 6, 8, 7],
            )


def test_538a076_json_without_dependencies_migrates_to_the_tested_yaml(tmp_path, monkeypatch):
    monkeypatch.delenv("LSPP_ALLOWED_ROOTS", raising=False)
    legacy = tmp_path / "jobs" / ("b" * 32) / "macro.json"
    legacy.parent.mkdir(parents=True)
    legacy.write_bytes(original())
    assert "dependencies" not in json.loads(original())
    dest = tmp_path / "jobs/converted"
    report = migrate(legacy, dest)
    assert report == DATA["migration"] and not report["executed"]
    assert not report["legacy_source_modified"] and report["native_status"] == "unverified"
    spec, code, path, _ = load_recipe(dest / "recipe.yaml")
    assert spec.id == report["recipe_id"] and spec.task_id == "A08" and spec.channel == "cfile"
    assert not spec.dependencies and not spec.versions_verified and spec.l2_case is None
    assert spec.expected_counts == {"nodes": 8, "elements": 1}
    assert [o.model_dump() for o in spec.outputs] == [{"name": "mesh.k", "kind": "keyword"}]
    service = Service(Settings(tmp_path))
    query = dict(query=spec.id, task_id="A08", channel="cfile")
    assert not any(i["reference"] == str(path) for i in service.find_recipe(**query))
    hit, = [i for i in service.find_recipe(**query, include_candidates=True) if i["reference"] == str(path)]
    assert hit["tier"] == "candidate" and hit["versions_verified"] == [] and hit["l2_case"] is None
    for step, params in enumerate(({}, {"width": 5})):
        values = validate_parameters(spec.parameters, params)
        rendered = render_cfile(code, values)
        assert digest(rendered.encode("ascii")) == DATA["rows"][step * 2 + 1]["program_sha256"]
    with pytest.raises(ValueError):
        validate_parameters(spec.parameters, {"height": 6})
    assert legacy.read_bytes() == original() and not list(tmp_path.rglob("engine-result.json"))
