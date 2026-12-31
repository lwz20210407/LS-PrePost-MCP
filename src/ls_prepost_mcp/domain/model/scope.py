"""Parameter evaluation in reading order with global and ``_LOCAL`` scopes.

Assumption (documented, conservative): a ``*PARAMETER_LOCAL`` definition is visible in
the file that defines it and in the files that file includes (its descendants).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from .blocks import Block
from .fields import FieldError, format_value, write_text
from .includes import identity
from .parameters import ParameterDef, definition_references, evaluate_definition, parse_definitions

if TYPE_CHECKING:
    from .deck import Change, KeywordDeck


@dataclass
class ParameterRecord:
    definition: ParameterDef
    block: Block


@dataclass
class Scopes:
    records: list[ParameterRecord]
    global_scope: dict[str, object]
    local: dict[str, dict[str, object]]
    parents: dict[str, str]
    global_records: dict[str, ParameterRecord] = field(default_factory=dict)
    local_records: dict[str, dict[str, ParameterRecord]] = field(default_factory=dict)

    def ancestors(self, key: str) -> list[str]:
        chain = []
        while key in self.parents:
            key = self.parents[key]
            chain.append(key)
        return chain

    def visible(self, key: str) -> dict[str, object]:
        scope = dict(self.global_scope)
        for owner in reversed([key] + self.ancestors(key)):
            scope.update(self.local.get(owner, {}))
        return scope

    def visible_records(self, key: str) -> dict[str, ParameterRecord]:
        records = dict(self.global_records)
        for owner in reversed([key] + self.ancestors(key)):
            records.update(self.local_records.get(owner, {}))
        return records

    def visible_errors(self, key: str) -> dict[str, str]:
        return {
            name: record.definition.error
            for name, record in self.visible_records(key).items()
            if record.definition.error
        }


def _retryable(error: str | None) -> bool:
    return bool(error and ("Undefined parameter" in error or "has no value" in error))


def _cycle_from(start: ParameterRecord, scopes: Scopes) -> tuple[bool, list[ParameterRecord] | None]:
    """Return ``(start_in_cycle, cycle_nodes)`` if ``start`` is in or reaches a dependency cycle."""
    visited: set[int] = set()
    stack: list[ParameterRecord] = []
    positions: dict[int, int] = {}

    def dfs(node: ParameterRecord) -> list[ParameterRecord] | None:
        ident = id(node)
        if ident in positions:
            return stack[positions[ident]:] + [node]
        if ident in visited:
            return None
        visited.add(ident)
        positions[ident] = len(stack)
        stack.append(node)
        visible = scopes.visible_records(identity(node.block.file.path))
        for ref in definition_references(node.definition):
            dep = visible.get(ref)
            if dep is None or (dep is not node and dep.definition.error is None):
                continue
            found = dfs(dep)
            if found is not None:
                return found
        stack.pop()
        del positions[ident]
        return None

    cycle = dfs(start)
    if cycle is None:
        return False, None
    return cycle[0] is start, cycle


def _root_cause(record: ParameterRecord, scopes: Scopes) -> tuple[str | None, str | None]:
    """Return ``(first_failed_dep_name, root_error)`` for a non-cyclic unresolved record."""
    visible = scopes.visible_records(identity(record.block.file.path))
    first_dep: ParameterRecord | None = None
    for ref in definition_references(record.definition):
        dep = visible.get(ref)
        if dep is None:
            return None, f"Undefined parameter {ref!r} in {record.definition.raw!r}"
        if dep.definition.error:
            first_dep = dep
            break
    if first_dep is None:
        return None, record.definition.error
    seen: set[int] = {id(record)}
    current = first_dep
    while id(current) not in seen:
        seen.add(id(current))
        err = current.definition.error
        if err and "has no value" not in err:
            return first_dep.definition.name, err
        cur_visible = scopes.visible_records(identity(current.block.file.path))
        next_failed = None
        for ref in definition_references(current.definition):
            dep = cur_visible.get(ref)
            if dep is None:
                return first_dep.definition.name, f"Undefined parameter {ref!r} in {current.definition.raw!r}"
            if dep.definition.error:
                next_failed = dep
                break
        if next_failed is None:
            return first_dep.definition.name, err
        current = next_failed
    return first_dep.definition.name, current.definition.error


def evaluate(deck: KeywordDeck) -> Scopes:
    """Evaluate every parameter definition; problems are appended to ``deck.warnings``."""
    scopes = Scopes([], {}, {}, deck._parents)
    for block in deck.iter_blocks():
        if not block.name.startswith("*PARAMETER"):
            continue
        key = identity(block.file.path)
        definitions, problems = parse_definitions(block.name, block.data(), long=deck._long(block))
        deck.warnings.extend(f"{deck._where(block)} {problem}" for problem in problems)
        for definition in definitions:
            evaluate_definition(definition, scopes.visible(key))
            target = scopes.local.setdefault(key, {}) if definition.local else scopes.global_scope
            rec_target = scopes.local_records.setdefault(key, {}) if definition.local else scopes.global_records
            if definition.key in target:
                deck.warnings.append(f"Parameter {definition.name!r} redefined at {deck._where(block)}")
            record = ParameterRecord(definition, block)
            target[definition.key] = definition.value
            rec_target[definition.key] = record
            scopes.records.append(record)
    unresolved = [r for r in scopes.records if _retryable(r.definition.error)]
    while unresolved:
        progressed = False
        still: list[ParameterRecord] = []
        for record in unresolved:
            definition = record.definition
            key = identity(record.block.file.path)
            evaluate_definition(definition, scopes.visible(key))
            if definition.error is None:
                target = scopes.local.setdefault(key, {}) if definition.local else scopes.global_scope
                rec_target = scopes.local_records.get(key, {}) if definition.local else scopes.global_records
                if rec_target.get(definition.key) is record:
                    target[definition.key] = definition.value
                deck.warnings.append(f"Parameter {definition.name!r} refers to a parameter defined later")
                progressed = True
            else:
                still.append(record)
        if not progressed:
            break
        unresolved = still
    diagnosed: dict[int, str] = {}
    for record in scopes.records:
        if not _retryable(record.definition.error):
            continue
        in_cycle, cycle = _cycle_from(record, scopes)
        if cycle is not None:
            chain = " -> ".join(item.definition.name for item in cycle)
            cycle_msg = f"Cyclic parameter reference: {chain}"
            if in_cycle:
                diagnosed[id(record)] = cycle_msg
            else:
                first_dep = cycle[0].definition.name
                diagnosed[id(record)] = f"Parameter {first_dep!r} has no value ({cycle_msg})"
    for record in scopes.records:
        if id(record) in diagnosed:
            record.definition.error = diagnosed[id(record)]
    for record in scopes.records:
        if id(record) in diagnosed or not _retryable(record.definition.error):
            continue
        dep_name, root_error = _root_cause(record, scopes)
        if dep_name is not None and root_error:
            record.definition.error = f"Parameter {dep_name!r} has no value ({root_error})"
        elif root_error:
            record.definition.error = root_error
    for record in scopes.records:
        if record.definition.error:
            deck.warnings.append(f"Parameter {record.definition.name!r}: {record.definition.error}")
    return scopes


def set_parameter(deck: KeywordDeck, name: str, value: object, file: str | None = None) -> Change:
    """Change one ``*PARAMETER`` value (or ``*PARAMETER_EXPRESSION`` text) in place.

    All parameters are re-evaluated afterwards, so dependent expressions follow. The edit
    is reverted if the new definition does not evaluate.
    """
    key = name.lower()
    wanted = identity(Path(file)) if file else None
    records = [r for r in deck.parameters
               if r.definition.key == key and (wanted is None or identity(r.block.file.path) == wanted)]
    if not records:
        raise KeyError(f"No parameter {name!r}")
    if len(records) > 1:
        places = [deck._where(r.block) for r in records]
        raise FieldError(f"Parameter {name!r} is defined {len(records)} times ({places}); give file=")
    definition, block = records[0].definition, records[0].block
    slot = definition.value_slot
    if slot is None:
        raise FieldError(f"Parameter {name!r} has no editable value field")
    exact = True
    if definition.expression or definition.type == "character":
        text, align = str(value).strip(), "left"
        if slot.token is None and len(text) > slot.width:
            raise FieldError(f"{text!r} does not fit in {slot.width} characters")
    else:
        width = slot.width if slot.token is None else 40
        text, exact = format_value(value, width, "int" if definition.type == "integer" else "float")
        align = "right"
    before = block.lines[slot.line]
    was_modified = block.file.modified
    checkpoint = len(deck.changes)
    block.lines[slot.line] = write_text(before, slot, text, align)
    try:
        change = deck._record(block, slot.line, f"parameter {definition.name}={text}", before, exact)
        updated = [r.definition for r in deck.parameters if r.definition.key == key and r.block is block]
        if not updated or updated[0].error:
            problem = updated[0].error if updated else "definition disappeared"
            raise FieldError(f"New value for {name!r} does not evaluate: {problem}")
        return change
    except Exception:
        block.lines[slot.line] = before
        block.file.modified = was_modified
        del deck.changes[checkpoint:]
        deck._rebuild()
        raise
