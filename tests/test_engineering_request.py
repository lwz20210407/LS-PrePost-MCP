"""Bilingual discovery regression corpus, including ambiguous and unsupported requests."""

import asyncio
import hashlib
import json

import pytest

from examples.workflows import engineering_request as client
from ls_prepost_mcp.automation.workflow_plans import PLANS, workflow_plan
from ls_prepost_mcp.knowledge import search_workflows
from ls_prepost_mcp.operation_registry import resolve_operation
from tests.test_force_resultant import CONTACT, SECTION

EXAMPLES = {
    "contact_force_history": [
        "从RCFORC中找峰值和冲量", "提取接触力时程并计算峰值和冲量", "接触 2 的合力", "RCFORC峰值",
        "contact-force history peak N·s", "RCFORC contact 2 impulse (N*s)", "export interface forces",
    ],
    "section_force_history": [
        "提取截面合力峰值", "SECFORC截面1的冲量", "导出剖面力时程", "extract section force curve peak and impulse",
        "section 1 Z force", "Cross-section force history",
    ],
    "macro_pick": ["用宏拾取一个节点", "宏选择参考节点", "macro node pick", "pick a single node"],
    "solid_peak_history": [
        "查末态存活实体的三轴度峰值", "应力三轴度最大的实体单元并追踪等效应力",
        "peak triaxiality of active solids", "highest triaxiality in d3plot",
    ],
    "box_mesh": ["用 Block Mesher 生成盒体网格", "给长方体划网格", "mesh a box", "box mesh"],
}
UNSUPPORTED = [
    "设置接触力输出频率", "输出接触力的时间间隔怎么设置", "*DATABASE_RCFORC", "DATABASE_SECFORC",
    "接触力学基础", "接触力矩", "截面力矩", "冲量载荷", "RCFORCE峰值", "x_rcforc", "接触力-位移",
    "impulse response", "maximum stress history", "section force stress history", "section modulus",
    "contact force output frequency", "接触力和截面力", "RCFORC SECFORC", "pick node and mesh a box",
    "求壳单元三轴度峰值", "最小三轴度", "Part 7 maximum triaxiality", "initial peak triaxiality",
    "不要导出接触力", "宏拾取单元", "keyword contact forces", "extract_database",
]


@pytest.mark.parametrize("name,query", [(k, q) for k, rows in EXAMPLES.items() for q in rows])
def test_bilingual_guide_first_and_fresh(name, query):
    row, = search_workflows(query, limit=1)
    assert row == workflow_plan(name) and row["kind"] == "workflow_plan"
    assert not row["executed"] and row["evidence_level"] == "source_example"
    for operation in row["operations"]:
        assert resolve_operation(operation).name == operation
    row["operations"].clear()
    assert workflow_plan(query)["operations"]


@pytest.mark.parametrize("query", UNSUPPORTED)
def test_ambiguous_reference_or_different_physics_never_selects_a_plan(query):
    assert all(r["status"] == "documented_not_automated" for r in search_workflows(query))


def test_legacy_tutorial_and_limits():
    row, = search_workflows("ball_plate-1", limit=1)
    assert row["id"] == "ball_plate-1" and row["url"].startswith("https://")
    for query, limit in [(" ", 1), ("contact force", 0), ("box_mesh", 51)]:
        with pytest.raises(ValueError):
            search_workflows(query, limit=limit)


@pytest.mark.parametrize("profile", ["full", "compact"])
def test_real_stdio_guide_and_force_output(tmp_path, profile, monkeypatch):
    async def scenario():
        async with client.connect(tmp_path / "discovery", profile) as session:
            for name, queries in EXAMPLES.items():
                guide = await client.discover(session, profile, queries[0])
                assert guide["plan"]["id"] == name
                assert list(guide["operation_required_arguments"]) == list(PLANS[name].operations)
                if name == "box_mesh":
                    assert guide["recipe"]["reference"] == name
            assert (await client.discover(session, profile, "RCFORC SECFORC"))["plan"] is None
            assert (await client.discover(session, profile, "ball_plate-1"))["plan"] is None
            query = "接触力时程" if profile == "compact" else "section force curve"
            guide = await client.discover(session, profile, query)
        assert not list((tmp_path / "discovery").rglob("job.json"))
        key = guide["plan"]["id"]
        source = tmp_path / "input" / client.DATABASES[key]
        source.parent.mkdir()
        source.write_text(CONTACT if profile == "compact" else SECTION, encoding="ascii")
        output = tmp_path / "run"
        args = client.parse([query, "--profile", profile, "--execute", key, "--source", str(source),
                             "--entity-id", "2" if profile == "compact" else "1", "--output", str(output)])
        receipt = await client.dispatch(args, guide)
        assert receipt == json.loads((output / "request.json").read_bytes())
        assert receipt["executed"] and not receipt["native_requested"]
        raw = (output / receipt["summary"]).read_bytes()
        assert hashlib.sha256(raw).hexdigest() == receipt["summary_sha256"]
        series = json.loads(raw)["series"]
        assert [r["peak"]["value"] for r in series] == ([7, 13] if profile == "compact" else [5])
        with pytest.raises(ValueError, match="new output"):
            await client.dispatch(args, guide)

    monkeypatch.setenv("LSPP_EXECUTABLE", "never-launch-an-ambient-executable")
    asyncio.run(scenario())


@pytest.mark.parametrize("query,options,error", [
    ("RCFORC", [], "entity-id"),
    ("RCFORC", ["--entity-id", "0"], "positive"),
    ("RCFORC", ["--entity-id", "1", "--selector-file", "x"], "selector"),
    ("RCFORC", ["--entity-id", "1", "--time-unit", " "], "Empty unit"),
    ("接触 2 的合力", ["--entity-id", "1"], "numeric"),
    ("section force", ["--entity-id", "1"], "matching guide"),
    ("RCFORC SECFORC", [], "matching guide"),
])
def test_ambiguous_or_unbound_inputs_cannot_start_jobs(tmp_path, query, options, error):
    out = tmp_path / "output"
    args = client.parse([query, "--execute", "contact_force_history", "--source", "rcforc",
                         "--output", str(out), *options])
    with pytest.raises(ValueError, match=error):
        asyncio.run(client.dispatch(args, dict(profile=args.profile, plan=workflow_plan(query))))
    assert not out.exists()


def test_box_requires_native_opt_in_and_verification_dependencies(tmp_path, monkeypatch):
    args = client.parse(["box_mesh", "--execute", "box_mesh", "--output", str(tmp_path), "--dimensions", "2", "3", "4"])
    with pytest.raises(ValueError, match="native-executable"):
        client.validate_request(args, dict(profile=args.profile, plan=workflow_plan(args.query)))
    monkeypatch.setattr(client, "find_spec", lambda _: None)
    schema = {"type": "object", "additionalProperties": False, "properties": dict.fromkeys(
        ("width", "height", "depth"), {"type": "number"})}
    with pytest.raises(ValueError, match="pydyna"):
        asyncio.run(client.mesh(args, {"recipe": {"parameters": schema}}))


def test_box_requires_distinct_corners(tmp_path):
    pytest.importorskip("ansys.dyna.core")
    source = tmp_path / "box.k"
    model = ("*KEYWORD\n*NODE\n1,0,0,0\n2,2,0,0\n3,2,3,0\n4,0,3,0\n5,0,0,4\n6,2,0,4\n"
             "7,2,3,4\n8,0,3,4\n*ELEMENT_SOLID\n1,1,1,2,3,4,5,6,7,8\n*END\n")
    source.write_text(model, encoding="ascii")
    client.check_box(source, (2, 3, 4))
    source.write_text(model.replace("8,0,3,4", "8,2,3,4"), encoding="ascii")
    with pytest.raises(ValueError, match="corner"):
        client.check_box(source, (2, 3, 4))
