"""Explicit contact creation recipes for the host keyword editor."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic.json_schema import SkipJsonSchema

from ..core.contracts import JobResult
from ..core.validation import unit_label
from ..domain.model.contacts import RECIPES
from ..domain.model.fields import format_value
from ..jobs import atomic_json
from ..knowledge_index import terms

ID = Annotated[int, Field(gt=0, le=99_999_999)]
Members = Annotated[list[ID], Field(min_length=1, max_length=100_000)]
Omitted = SkipJsonSchema[None]


def _omitted():
    return None


class StrictFields(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", allow_inf_nan=False)

    @model_validator(mode="before")
    @classmethod
    def _explicit_fields(cls, fields):
        if isinstance(fields, dict) and None in fields.values():
            raise ValueError("Omit optional fields to use defaults, or supply non-null values")
        return fields


class Part(StrictFields):
    part: ID


class PartSet(StrictFields):
    part_set: ID


class Parts(StrictFields):
    parts: Members


class Segments(StrictFields):
    segment_set: ID


class Shells(StrictFields):
    shell_set: ID


class Nodes(StrictFields):
    nodes: Members


class NodeSet(StrictFields):
    node_set: ID


PartSide = Part | PartSet | Parts
Surface = PartSide | Segments | Shells


class Friction(StrictFields):
    """FS, FD and DC must fit their ten-column fields exactly. Omit optional fields for defaults."""

    fs: float
    fd: float | Omitted = Field(default_factory=_omitted)
    dc: float | Omitted = Field(default_factory=_omitted)


class Contact(StrictFields):
    units: str
    cid: ID | Omitted = Field(default_factory=_omitted)
    title: str | Omitted = Field(default_factory=_omitted, min_length=1, max_length=70,
                                 description="Printable title. Requires an explicit CID.")


class Sliding(Contact):
    a: Surface = Field(description="Side A (slave), written as supplied.")
    b: Surface = Field(description="Side B (master), written as supplied.")
    params: Friction


Switch = Annotated[int, Field(ge=0, le=1)]


class ErosionOptions(Friction):
    isym: Switch | Omitted = Field(default_factory=_omitted)
    erosop: Switch | Omitted = Field(default_factory=_omitted)
    iadj: Switch | Omitted = Field(default_factory=_omitted)


class Eroding(Sliding):
    params: ErosionOptions


class Single(Contact):
    a: PartSide | Shells | Literal["all"] = Field(description="Single surface. Omit side B.")
    params: Friction


class Tied(Contact):
    a: Surface = Field(description="Side A (slave) to tie to side B.")
    b: Surface = Field(description="Side B (master) target surface.")


class NodeToSurface(Contact):
    a: NodeSet | Nodes | PartSide = Field(description="Side A (slave) nodes or source parts.")
    b: Surface = Field(description="Side B (master) target surface.")
    params: Friction


TYPES = {
    "automatic_surface_to_surface": (Sliding, "自动面面接触"),
    "automatic_single_surface": (Single, "自动单面接触"),
    "eroding_surface_to_surface": (Eroding, "侵蚀面面接触"),
    "tied_surface_to_surface_offset": (Tied, "偏置绑定面面接触"),
    "automatic_nodes_to_surface": (NodeToSurface, "自动点面接触"),
}


def _row(key):
    model, name = TYPES[key]
    ident = "contact:" + key
    params = model.model_json_schema()
    root = Path(__file__).resolve().parents[1]
    files = ("automation/contact_recipes.py", "domain/model/contacts.py", "domain/model/operations.py",
             "domain/model/cards.py", "domain/model/references.py", "domain/model/schema.py",
             "domain/model/fields.py", "domain/model/lists.py", "domain/model/sets.py", "domain/model/node_sets.py")
    sources = {n: hashlib.sha256((root / n).read_bytes().replace(b"\r\n", b"\n")).hexdigest() for n in files}
    pin = hashlib.sha256(json.dumps([ident, params, RECIPES[key], sources], sort_keys=True).encode()).hexdigest()
    return dict(id=ident, name=name, task_id="P06", keyword=RECIPES[key], tier="candidate", channel="keyword",
                reference=ident + "@" + pin, parameters=params, input_kind="keyword", requires_model=True,
                backend="keyword", native_executed=False, versions_verified=[], verification_level="L1",
                source_sha256_lf=sources, requirements=dict(optional_extra="pydyna"),
                scope="Create one contact on a copy. No penetration check or solver execution.")


def candidates(wanted, task_id, channel, exact=None):
    if task_id not in (None, "P06") or channel not in (None, "keyword"):
        return
    for key, (_, name) in TYPES.items():
        if exact is not None and exact.split("@", 1)[0] != "contact:" + key:
            continue
        score = len(wanted & set(terms(f"{name} {key} {RECIPES[key]} contact create {key.replace('_', ' ')}")))
        if wanted and not score:
            continue
        row = _row(key)
        if exact is None or exact in (row["id"], row["reference"]):
            yield score, row


def run(service, reference, parameters, model, file_type, session_id, launch_mode):
    if not isinstance(model, str) or not model.strip() or file_type != "keyword" or session_id is not None or launch_mode != "c":
        raise ValueError("Contact creation requires a keyword model without a session or launch override")
    key = reference.removeprefix("contact:").split("@", 1)[0]
    if key not in TYPES:
        raise ValueError("Unknown contact creation recipe")
    row = _row(key)
    if reference != row["reference"]:
        raise ValueError("Use the current pinned contact reference from find_recipe")
    if not isinstance(parameters, dict):
        raise ValueError("Contact recipes require an explicit parameter object")
    try:
        if len(json.dumps(parameters, allow_nan=False).encode()) > 1024 * 1024:
            raise ValueError("Oversized request")
    except (TypeError, ValueError, OverflowError, RecursionError) as exc:
        raise ValueError("Expected finite contact parameters within 1 MiB") from exc
    values = TYPES[key][0].model_validate(parameters).model_dump(exclude_none=True)
    for field, number in values.get("params", {}).items():
        if field in ("isym", "erosop", "iadj"):
            continue  # Strict integer switches, not floating-point friction coefficients.
        # Check the original JSON number too. Binary64 conversion can silently
        # change a large integer before the fixed-width formatter ever sees it.
        if number != parameters["params"][field] or not format_value(number, 10, "float")[1]:
            raise ValueError(f"Contact {field} does not fit exactly in ten columns")
    units = unit_label(values.pop("units"))
    if "title" in values and ("cid" not in values or not values["title"].strip() or not values["title"].isprintable()):
        raise ValueError("A printable contact title requires an explicit contact ID")
    for name in ("a", "b"):
        side = values.get(name)
        if isinstance(side, dict):
            members, = side.values()
            if isinstance(members, list) and len(members) != len(set(members)):
                raise ValueError("Contact set members must be distinct IDs")
    request = dict(op="add_contact", recipe=key, **values)
    result = JobResult.model_validate(service.create_entities(model, [request]))
    metadata = dict(row, parameters=dict(values, units=units))
    outcome = JobResult(**{**result.model_dump(exclude={"comparison_data"}), "operation": "run_recipe",
                           "data": dict(result.data, recipe=metadata)})
    payload = outcome.model_dump(mode="json")
    if outcome.job_id:
        atomic_json(service.jobs.root / outcome.job_id / "recipe-result.json", payload)
    return payload
