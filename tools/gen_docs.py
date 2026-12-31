"""I06: deterministic task/tool docs; --check never writes files."""

import argparse
import json
import re
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from task_catalog import ROOT, owners, read_catalog, registered_tools  # noqa: E402
from validate_tasks import validate  # noqa: E402

from ls_prepost_mcp.operation_registry import migration_map  # noqa: E402

# Key translations by source title so catalog edits cannot silently leave stale English names.
ENGLISH_TITLES = {
    "模型检视": "Model inspection",
    "关键字卡片读改增删（Include 保真）": "Read, edit, add, and delete keyword cards while preserving includes",
    "材料 / 截面 / Part 创建与关联": "Create and link materials, sections, and parts",
    "集合创建": "Set creation",
    "边界条件与载荷": "Boundary conditions and loads",
    "接触定义与初始穿透检查": "Contact definitions and initial penetration checks",
    "规则网格生成": "Structured mesh generation",
    "网格编辑": "Mesh editing",
    "模型检查": "Model checks",
    "控制与输出卡": "Control and output cards",
    "保存并原生重开验证": "Save and verify by reopening in LS-PrePost",
    "运动副与刚体连接": "Joints and rigid body connections",
    "结果概览": "Results overview",
    "云图出图": "Contour plots",
    "场数据提取": "Field data extraction",
    "工程量与失效掩码": "Engineering quantities and failure masks",
    "时程曲线（History）": "Time history curves",
    "binout / ASCII 全库曲线": "Curves from all binout and ASCII databases",
    "曲线运算": "Curve operations",
    "XYPlot 出图": "XYPlot rendering",
    "动画导出": "Animation export",
    "截面力与剖切面": "Section forces and cutting planes",
    "测量": "Measurements",
    "能量检查": "Energy checks",
    "命令栏 Command（单条原生命令）": "Single native commands in the command bar",
    "cfile 命令流": "cfile command sequences",
    "SCL 脚本": "SCL scripts",
    "应用内 Python 脚本": "Embedded Python scripts",
    "原生宏执行": "Native macro execution",
    "宏安装与快捷键管理": "Macro installation and keyboard shortcuts",
    "命令录制转配方": "Convert recorded commands to recipes",
    "配方库": "Recipe library",
    "参数化批量": "Parameterized batch runs",
    "知识检索": "Knowledge search",
    "视图控制": "View controls",
    "显示控制": "Display controls",
    "统一选择器": "Unified selection",
    "实体识别 Identify": "Entity identification",
}


def cell(value):
    return str(value).replace("|", "\\|").replace("\n", " ")


def marked(text, name, content):
    begin, end = f"<!-- {name}:begin -->", f"<!-- {name}:end -->"
    replacement = f"{begin}\n{content.rstrip()}\n{end}"
    if begin not in text and end not in text:
        return text.rstrip() + "\n\n" + replacement + "\n"
    if text.count(begin) != 1 or text.count(end) != 1 or text.index(begin) > text.index(end):
        raise ValueError(f"invalid {name} marker pair")
    return text[: text.index(begin)] + replacement + text[text.index(end) + len(end) :]


LANGUAGES = {
    "en": "English",
    "zh-CN": "简体中文",
    "de": "Deutsch",
    "fr": "Français",
    "it": "Italiano",
    "es": "Español",
    "pt-BR": "Português (Brasil)",
    "ru": "Русский",
    "nb": "Norsk bokmål",
    "ar": "العربية",
    "ko": "한국어",
    "ja": "日本語",
}


def readme_name(language):
    return "README.md" if language == "en" else f"README.{language}.md"


def language_menu(current):
    links = [
        f"**{name}**" if code == current else f"[{name}]({readme_name(code)})"
        for code, name in LANGUAGES.items()
    ]
    return " · ".join(links)


def translated_rows(tasks, locale):
    header = locale["header"]
    if not isinstance(header, list) or len(header) != 4:
        raise ValueError("Expected four README column headings")
    groups, states, titles = locale["groups"], locale["states"], locale["titles"]
    if set(groups) != {"pre", "post", "auto", "general"} or set(states) != {"partial", "todo", "done"}:
        raise ValueError("Invalid README groups or states")
    if set(titles) != {task["title"] for task in tasks}:
        raise ValueError("Localized README titles differ from tasks.yaml")
    for label in [*header, *groups.values(), *states.values(), *titles.values()]:
        if not isinstance(label, str) or not label.strip():
            raise ValueError("Expected a non-empty README translation")

    rows = ["| " + " | ".join(map(cell, header)) + " |", "|---|---|---|---|"]
    for task in tasks:
        group = cell(groups[task["group"]])
        title = cell(titles[task["title"]])
        state = cell(states[task["status"]])
        rows.append(f"| {group} | {task['id']} {title} | {state} | {task['release']} |")
    return rows


def readmes(tasks, rows_en, rows_zh):
    translations = json.loads((ROOT / "tools/readme_locales.json").read_text(encoding="utf-8"))
    if set(translations) != set(LANGUAGES) - {"en", "zh-CN"}:
        raise ValueError("README translations differ from the language menu")
    tables = {"en": rows_en, "zh-CN": rows_zh}
    for code, locale in translations.items():
        tables[code] = translated_rows(tasks, locale)
    for code, rows in tables.items():
        path = ROOT / readme_name(code)
        text = path.read_text(encoding="utf-8")
        menu_end = text.find("<!-- languages:end -->")
        tasks_start = text.find("<!-- tasks:begin -->")
        if not 0 <= menu_end < tasks_start:
            raise ValueError(f"Missing or overlapping README sections in {path.name}")
        text = marked(text, "languages", language_menu(code))
        yield path, marked(text, "tasks", "\n".join(rows))


def generate(catalog, registry):
    task_lines = ["# 任务目录", "", "由 `tools/gen_docs.py` 从 `tasks.yaml` 生成，请修改源数据。", ""]
    labels = {"pre": "前处理", "post": "后处理", "auto": "自动化", "general": "通用"}
    for group, title in labels.items():
        task_lines += [f"## {title}", ""]
        for t in catalog["tasks"]:
            if t["group"] != group:
                continue
            task_lines += [
                f"### {t['id']} {t['title']}",
                "",
                f"状态：{t['status']}；版本：{t['release']}；里程碑：{t['milestone'] or '待排期'}；层：{t['layer']}",
                "",
                t["story"],
                "",
                "验收：",
                "",
            ]
            task_lines += [f"- {a}" for a in t["acceptance"]]
            task_lines += ["", "现有入口：" + (", ".join(f"`{n}`" for n in t["existing"]) or "无"), ""]
            if t.get("gaps"):
                task_lines += ["缺口：", ""] + [f"- {a}" for a in t["gaps"]] + [""]
    task_lines += ["## 基础设施", ""]
    for t in catalog["infrastructure"]:
        ownership = ["负责人：" + t["owner"], ""] if t.get("owner") else []
        integration = ["集成约束：" + t["integration"], ""] if t.get("integration") else []
        completion = (
            ["状态：" + t["status"] + "；验证：" + t.get("verification_level", "待记录"), ""]
            if t.get("status")
            else []
        )
        evidence = (
            ["证据：" + ", ".join(f"[{path}](../{path})" for path in t["evidence"]), ""]
            if t.get("evidence")
            else []
        )
        task_lines += (
            [f"### {t['id']} {t['title']}", "", f"里程碑：{t['milestone']}", ""]
            + ownership
            + integration
            + completion
            + evidence
            + [f"- {a}" for a in t["acceptance"]]
            + [""]
        )
    tool_lines = [
        "# 当前 MCP 工具",
        "",
        "由实际 full profile registry 生成。目标工具是迁移设计，不表示已经注册。未列入任务 existing 的工具标注基础设施迁移 I08。",
        "",
        "| 工具 | 所属任务 | 参数摘要（* 必填） |",
        "|---|---|---|",
    ]
    for name, tool in sorted(registry.items()):
        schema = tool.parameters
        params = [
            f"{key}{'*' if key in schema.get('required', []) else ''}: {v.get('type', 'union/ref')}"
            for key, v in schema.get("properties", {}).items()
        ]
        task_ids = ", ".join(t["id"] for t in owners(catalog, name)) or "I08"
        tool_lines.append(f"| `{name}` | {task_ids} | {cell('; '.join(params) or '无')} |")
    rows_zh = ["| 类别 | 任务 | 当前状态 | 目标版本 |", "|---|---|---|---|"]
    rows_en = ["| Category | Task | Status | Target release |", "|---|---|---|---|"]
    groups_en = {
        "pre": "Preprocessing",
        "post": "Postprocessing",
        "auto": "Automation",
        "general": "General",
    }
    states_zh = {"partial": "部分实现", "todo": "待实现", "done": "已验收"}
    states_en = {"partial": "Partially implemented", "todo": "To do", "done": "Accepted"}
    for t in catalog["tasks"]:
        group, title, status = t["group"], t["title"], t["status"]
        if title not in ENGLISH_TITLES:
            raise ValueError(f"Missing English README title for {t['id']}: {title}")
        rows_zh.append(
            f"| {labels[group]} | {t['id']} {cell(title)} | {states_zh[status]} | {t['release']} |"
        )
        rows_en.append(
            f"| {groups_en[group]} | {t['id']} {cell(ENGLISH_TITLES[title])} "
            f"| {states_en[status]} | {t['release']} |"
        )
    policy_rows = ["## 目标版本策略（自动生成）", "", "| 版本 | D3 验收策略 |", "|---|---|"]
    for clause in catalog["decisions"]["D3"].split("；"):
        version = re.search(r"\d+\.\d+", clause)
        if version:
            policy_rows.append(f"| {version[0]} | {clause.strip().rstrip('。')} |")
    policy = "\n".join(policy_rows) + "\n\n此表是验收目标；前文历史证据保留其原始范围。"
    return {
        ROOT / "tools/tool_migration_map.yaml": yaml.safe_dump(
            dict(schema_version=1, baseline="ce4cd51", tools=migration_map()), allow_unicode=True, sort_keys=False),
        ROOT / "docs/TASKS.md": "\n".join(task_lines).rstrip() + "\n",
        ROOT / "docs/TOOLS.md": "\n".join(tool_lines) + "\n",
        **dict(readmes(catalog["tasks"], rows_en, rows_zh)),
        ROOT / "docs/COMPATIBILITY.md": marked(
            (ROOT / "docs/COMPATIBILITY.md").read_text(encoding="utf-8"), "versions", policy
        ),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    catalog, registry = read_catalog(), registered_tools()
    errors = validate(catalog, registry)
    if errors:
        raise SystemExit("\n".join(errors))
    stale = []
    for path, content in generate(catalog, registry).items():
        if not path.exists() or path.read_text(encoding="utf-8") != content:
            stale.append(path.relative_to(ROOT).as_posix())
            if not args.check:
                path.write_text(content, encoding="utf-8", newline="\n")
    if args.check and stale:
        raise SystemExit("stale generated docs: " + ", ".join(stale))
    print("generated docs: OK" if args.check else "generated docs updated")


if __name__ == "__main__":
    main()
