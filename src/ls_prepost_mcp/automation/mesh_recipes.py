"""P08. Discover and run one explicit keyword mesh edit as a versioned host recipe."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from ..core.contracts import JobResult
from ..core.validation import unit_label
from ..domain.model.generate import MAX_COPIES
from ..jobs import atomic_json
from ..knowledge_index import terms

ID = Annotated[int, Field(gt=0, le=99_999_999)]


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    units: str
    ids: list[ID] = Field(min_length=1, max_length=100_000)


class Offset(Selection):
    distance: float
    copy_layer: bool = Field(alias="copy")
    part_id: ID | None = None


class Array(Selection):
    keyword: Literal["*ELEMENT_SHELL", "*ELEMENT_SOLID"]
    count: int = Field(ge=1, le=MAX_COPIES)
    translate: list[float] = Field(min_length=3, max_length=3)
    part_id: ID | None = None


class Smooth(Selection):
    iterations: int = Field(ge=1, le=100)
    relaxation: float = Field(gt=0, le=1)
    fixed_nodes: list[ID] = Field(default_factory=list, max_length=100_000)


RECIPES = {
    "detach_shells": (Selection, "Detach shells along shared nodes", "分离壳网格，保留原节点上的外部引用"),
    "smooth_shells": (Smooth, "Smooth shell interiors", "平滑壳网格，固定边界、部件接缝和指定节点"),
    "offset_shells": (Offset, "Offset a shell layer along its normals", "按节点法向偏置壳层，可复制或移动"),
    "array_elements": (Array, "Linear array of shell or solid elements", "按指定平移步长生成壳或实体单元阵列"),
}


def _row(op):
    schema, name, scope = RECIPES[op]
    params = schema.model_json_schema()
    ident = "mesh:" + op
    contract = json.dumps([ident, params, scope], ensure_ascii=False, sort_keys=True).encode()
    # A reference binds the parameter contract and the implementations it selects.
    package = Path(__file__).resolve().parents[1]
    modules = ["automation/mesh_recipes.py", "domain/model/operations.py", "domain/model/mesh.py",
               "domain/model/generate.py", "domain/model/shell_patch.py"]
    hashes = {name: hashlib.sha256((package / name).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
              for name in modules}
    pin = hashlib.sha256(contract + json.dumps(hashes, sort_keys=True).encode()).hexdigest()
    return dict(id=ident, reference=ident + "@" + pin, name=name, scope=scope, parameters=params,
                tier="candidate", task_id="P08", channel="keyword", backend="keyword", input_kind="keyword",
                requires_model=True, native_executed=False, verification_level="L1", versions_verified=[],
                source_sha256_lf=hashes, requirements=dict(optional_extra="pydyna"))


def candidates(wanted, task_id, channel, exact=None):
    if task_id not in (None, "P08") or channel not in (None, "keyword"):
        return
    for op, (_, name, scope) in RECIPES.items():
        if exact is not None and exact.split("@", 1)[0] != "mesh:" + op:
            continue
        score = len(wanted & set(terms(" ".join((op, name, scope)))))
        if wanted and not score and exact is None:
            continue
        row = _row(op)
        if exact is None or exact in (row["id"], row["reference"]):
            yield score, row


def run(service, reference, parameters, model, file_type, session_id, launch_mode):
    if not isinstance(model, str) or not model.strip() or file_type != "keyword" or session_id is not None or launch_mode != "c":
        raise ValueError("Mesh recipes require an explicit keyword model without a session or launch override")
    op = reference.removeprefix("mesh:").split("@", 1)[0]
    if op not in RECIPES:
        raise ValueError("Unknown mesh recipe")
    row = _row(op)
    if reference != row["reference"]:
        raise ValueError("Use the current pinned mesh reference from find_recipe")
    if not isinstance(parameters, dict):
        raise ValueError("Mesh recipes require explicit parameters")
    try:
        if len(json.dumps(parameters, allow_nan=False).encode()) > 1024 * 1024:
            raise ValueError("Mesh parameters exceed 1 MiB")
    except (ValueError, OverflowError, RecursionError, TypeError) as exc:
        raise ValueError("Expected finite JSON parameters within 1 MiB") from exc
    schema = RECIPES[op][0]
    values = schema.model_validate(parameters, strict=True).model_dump(exclude_none=True, by_alias=True)
    units = unit_label(values.pop("units"))
    for key in ("ids", "fixed_nodes"):
        if key in values and len(set(values[key])) != len(values[key]):
            raise ValueError("Mesh recipe IDs must be distinct")
    if op == "offset_shells" and (not values["distance"] or not values["copy"] and "part_id" in values):
        raise ValueError("Specify a nonzero distance and reserve part_id for copied layers")
    if op == "array_elements" and not any(values["translate"]):
        raise ValueError("A linear array requires a nonzero step")
    result = JobResult.model_validate(service.mesh_ops(model, [dict(op=op, **values)]))
    metadata = dict(row, requested_reference=reference, parameters=dict(values, units=units))
    outcome = JobResult(**{**result.model_dump(exclude={"comparison_data"}), "operation": "run_recipe",
                           "data": dict(result.data, recipe=metadata)})
    payload = outcome.model_dump(mode="json")
    if outcome.job_id:
        atomic_json(service.jobs.root / outcome.job_id / "recipe-result.json", payload)
    return payload
