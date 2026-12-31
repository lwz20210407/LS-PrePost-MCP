"""Bilingual discovery for the reviewed examples. Never interpret text as arguments."""

import re
import unicodedata
from dataclasses import dataclass


@dataclass(frozen=True)
class Plan:
    title: str
    operations: tuple[str, ...]
    inputs: tuple[str, ...]
    scope: str
    acceptance: str
    native: str


def _force(database, title, entity):
    return Plan(
        title, ("extract_database",), ("source", "entity_id", "output"),
        f"{database} ASCII or binout family, one positive {entity} ID. "
        "Use stored axes, declare force/time units or keep as_stored. No conversion.",
        "Check XYZ, side and time alignment, peak norm and signed trapezoidal XYZ impulses. "
        "ASCII also checks the derived norm. Never sum contact sides.",
        "Optional ASCII XYZ comparison only",
    )


PLANS = {
    "contact_force_history": _force("rcforc", "接触力时程 / Contact force history", "interface"),
    "section_force_history": _force("secforc", "截面力时程 / Section force history", "section"),
    "macro_pick": Plan(
        "宏拾取单节点 / Macro node pick",
        ("query_entities", "prepare_native_program", "execute_native_program"),
        ("source", "selector_file", "output"),
        "Flat keyword model and reference node Selector JSON. Prepare the fixed pick_node macro.",
        "Match exactly one node user ID to the model digest and prepared bundle. "
        "For native runs verify selection.txt and the whole-model export.",
        "Optional execution after preparation",
    ),
    "solid_peak_history": Plan(
        "存活实体三轴度峰值 / Peak triaxiality of active solids",
        ("result_info", "extract_field", "extract_history"), ("source", "output"),
        "d3plot with stored deletion data. Last stored state, all active solids, no Part filter.",
        "Check the maximum triaxiality against the field CSV, then trace von Mises "
        "stress for that user element ID across all states.",
        "Optional time and stress history checks only",
    ),
    "box_mesh": Plan(
        "盒体网格 / Block Mesher", ("find_recipe", "run_recipe"), ("dimensions", "output", "native_executable"),
        "Bundled box_mesh, one solid at the origin. Supply width, height and depth in model units.",
        "Verify recipe identity, keyword digest, eight corners and one element.",
        "Required for meshing, discovery is offline",
    ),
}

# ASCII identifiers next to Chinese characters still need to match. A Unicode
# word boundary would miss e.g. 从RCFORC中提取. Keep underscores inside identifiers.
def _term(pattern, text):
    return re.search(r"(?<![a-z0-9_])(?:" + pattern + r")(?![a-z0-9_])", text) is not None


def _match(text):
    if text in PLANS:
        return text
    if re.search(r"\*\s*(?:database|contact|define|set|keyword)|关键字|关键词|输出频率|输出间隔|设置输出|定义|力学|刚度|压力|力矩|弯矩|"
                 r"冲量载荷|不要|排除|不需要|换算|单位转换|壳单元|删除单元|已删除|如何设置|怎么设置|如何定义", text) or _term(
        r"database_\w+|keyword|define|cards?|setup|configure|frequency|interval|stiffness|pressure|"
        r"moments?|torque|convert|shells?|deleted|ignore|without|not|do not", text
    ):
        return None

    contact = _term(r"rcforc|(?:contact|interface)[ -](?:resultant )?forces?", text) or re.search(
        r"接触(?:面|界面|对)?\s*\d*\s*的?(?:合|反作?用)?力", text)
    section = _term(r"secforc|(?:cross[ -]?)?section[ -](?:\d+ )?(?:[xyz] |resultant )?forces?", text) or re.search(
        r"(?:截面|剖面|断面)\s*\d*\s*的?合?力", text)
    solid = _term(r"triaxiality", text) or "三轴度" in text
    maximum = _term(r"peak|max(?:imum)?|highest|largest", text) or re.search("最大|峰值|最高", text)
    pick = _term(r"pick_node|node pick|pick (?:a |one |a single )?node", text) or (
        ("宏" in text or _term("macro", text)) and
        ("节点" in text or _term("node", text)) and
        (re.search("拾取|选取|选中|选择", text) or _term("pick|select|selection", text))
    )
    mesh = _term(r"block mesher|(?:box|block) mesh(?:ing)?|mesh (?:a )?(?:box|block)", text) or re.search(
        r"(?:盒体|长方体|方块|立方体).{0,8}(?:网格|划分)", text)
    if (contact or section) and (re.search("应力|位移|加速度|转矩|求导|变换|频谱|频率|设置|时间间隔", text)
                                 or _term("stress|displacement|acceleration|transform|spectrum", text)):
        return None
    matches = [name for name, found in (
        ("contact_force_history", contact), ("section_force_history", section),
        ("macro_pick", pick), ("solid_peak_history", solid), ("box_mesh", mesh),
    ) if found]
    if len(matches) != 1 or (solid and (not maximum or _term("part|shell|initial|minimum|first", text)
                                         or re.search("部件|零件|壳|首态|最小|初始|每个状态|逐帧|第.*步", text))):
        return None
    return matches[0]


def workflow_plan(query: str) -> dict | None:
    """Suggest at most one guide. No file access, argument binding or job creation."""
    key = _match(" ".join(unicodedata.normalize("NFKC", query).casefold().split()))
    if key is None:
        return None
    plan = PLANS[key]
    return dict(
        id=key, title=plan.title, kind="workflow_plan", status="requires_explicit_inputs",
        source="repo://examples/workflows/engineering_request.py", version=1,
        source_id=key, locator="repo://examples/workflows/engineering_request.py",
        evidence_level="source_example", operations=list(plan.operations), required_inputs=list(plan.inputs),
        parameters_and_selection=plan.scope, acceptance=plan.acceptance, native=plan.native,
        url="repo://examples/workflows/engineering_request.py",
        executed=False,
    )
