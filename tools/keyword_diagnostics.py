"""I04 source locations for keyword warnings. No edits or solver interpretation."""

import os
import re
from collections import defaultdict
from pathlib import Path

from ls_prepost_mcp.domain.model import access, lists
from ls_prepost_mcp.domain.model.blocks import SourceFile
from ls_prepost_mcp.domain.model.deck import KeywordDeck
from ls_prepost_mcp.domain.model.fields import FieldError, FieldSlot, is_free_format, read_text
from ls_prepost_mcp.domain.model.includes import identity
from ls_prepost_mcp.domain.model.parameters import field_expression, reference, resolve_field
from tools.fetch_corpus import plain_path

_MESH = "*ALE_STRUCTURED_MESH"
_SETS = {"*SET_NODE_GENERAL", "*SET_SOLID_GENERAL"}
_PARTS = {"*PART", "*ICFD_PART"}


def _parameter_error(error):
    """Classify only messages emitted by the shared expression evaluator."""
    missing = re.match(r"Undefined parameter '([^']+)'(?: in |$)", error)
    if missing:
        return "undefined_parameter", missing[1]
    upstream = re.match(r"Parameter '([^']+)' has no value \(", error)
    if upstream:
        return "unresolved_dependency", upstream[1]
    return "parameter_evaluation_failed", None


def _literal(field):
    if field.parameter is not None or not field.raw.strip() or type(field.value) is not int:
        raise ValueError("Expected a literal integer ID")
    return field.value


def _curve_issues(deck, block, site):
    """Locate every affected point, including later rows after the first evaluation failure."""
    _, _, rows = lists.split(block)
    # lookup() removes definitions that failed evaluation. Keep those names so
    # users can distinguish a broken dependency from an absent declaration.
    lookup = deck._scopes.visible(identity(block.file.path))
    for index in rows:
        line = block.lines[index]
        if "&" not in line and "<" not in line:
            continue
        for col, name in enumerate(("abscissa", "ordinate")):
            slot = FieldSlot(index, col * 20, 20, col if is_free_format(line) else None)
            text = read_text(line, slot).strip()
            if field_expression(text) is None:
                continue
            try:
                value = resolve_field(text, lookup)
            except FieldError as error:
                kind, target = _parameter_error(str(error))
            else:
                if isinstance(value, (int, float)):
                    continue
                ref = reference(text)
                kind, target = "non_numeric_curve_field", ref[1] if ref else None
            yield dict(**site(block, block.line_number + index), kind=kind,
                       owner=deck.get(block, "lcid").value, field=name, target=target)


def _named_fields(deck, block, site, meshes, references, parts):
    """Use the engine's checked named layouts, including multiple PIDs in one block."""
    if block.name in _PARTS:
        for row in deck.layout(block).rows:
            field = deck.get(block, "pid", row=row)
            parts[block.name][_literal(field)].append(site(block, field.line))
    elif block.name.removesuffix("_TITLE") == _MESH:
        meshes.add(_literal(deck.get(block, "mshid")))
    else:
        sid = _literal(deck.get(block, "sid"))
        for row in deck.layout(block).rows:
            option = deck.get(block, "option", row=row)
            if option.raw.strip().upper() == "SALEFAC":
                field = deck.get(block, "e1", row=row)
                references.append((site(block, field.line), sid, _literal(field)))


def source_diagnostics(source, identities, roots):
    """Inspect a complete preflight tree, binding every parsed file to its earlier digest."""
    expected = {identity(plain_path(path)): sha for path, sha in identities.items()}
    with access.confined(access.root_guard(tuple(map(plain_path, roots)))):
        deck = KeywordDeck(SourceFile.read(plain_path(source)), [], network=False, max_references=20_000)
    if {key: file.original_sha256 for key, file in deck.files.items()} != expected:
        raise ValueError("Keyword sources differ from the preflight inventory")

    common = Path(os.path.commonpath([os.path.abspath(plain_path(p).parent) for p in identities]))

    def relative(file):
        return Path(os.path.abspath(file.path)).relative_to(common).as_posix()

    def site(block, line):
        return dict(file=relative(block.file), keyword=block.name, keyword_line=block.line_number, line=line)

    edges = [dict(**site(ref.block, ref.name_line), child=relative(ref.child))
             for ref in deck.includes if ref.child is not None]
    issues, limitations = [], []
    for record in deck.parameters:
        param, block = record.definition, record.block
        if param.error:
            kind, target = _parameter_error(param.error)
            issues.append(dict(**site(block, block.line_number + param.data_line),
                               kind=kind, owner=param.name, target=target))

    # Identified parameter failures and repeated includes already have locations.
    # Other parser warnings can contain absolute paths or private source text.
    remaining = len(deck.warnings) - len(issues) - sum(r.repeated for r in deck.includes)
    if remaining > 0:
        limitations.append(dict(kind="additional_parser_warnings", count=remaining))
    parts = {name: defaultdict(list) for name in _PARTS}
    meshes, references = set(), []
    mesh_complete = True
    for file in deck.files.values():
        for block in file.keyword_blocks():
            name = lists.base_name(block.name)[0]
            try:
                if lists.is_curve(block.name):
                    issues.extend(_curve_issues(deck, block, site))
                elif name in _SETS or name == _MESH or block.name in _PARTS:
                    _named_fields(deck, block, site, meshes, references, parts)
            except (ValueError, KeyError, ImportError):
                limitations.append(dict(**site(block, block.line_number), kind="unverified_named_fields"))
                if name == _MESH:
                    mesh_complete = False

    # IDs here are as written, before any INCLUDE_TRANSFORM or automatic offset.
    if mesh_complete:
        for location, sid, mesh in references:
            if mesh not in meshes:
                issues.append(dict(**location, kind="missing_source_mesh_id", owner=sid,
                                   option="SALEFAC", target=mesh, target_keyword=_MESH))
    for pid in sorted(parts["*PART"].keys() & parts["*ICFD_PART"].keys()):
        issues.append(dict(kind="shared_structural_icfd_pid", owner=pid, target=pid,
                           structural=parts["*PART"][pid], icfd=parts["*ICFD_PART"][pid]))

    return dict(scope="Parameter definitions, curve references, SALEFAC mesh IDs and shared PART/ICFD_PART IDs before transforms",
                status="review" if issues else "incomplete" if limitations else "no_findings",
                issues=issues, limitations=limitations, include_edges=edges, mesh_ids=sorted(meshes))
