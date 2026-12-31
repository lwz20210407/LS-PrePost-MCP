"""Keyword deck: include tree, parameters, named/positional edits and byte-preserving save."""
from __future__ import annotations

import logging
import math
import os
import re
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from numbers import Complex, Number, Real
from pathlib import Path

from . import lists, persist, references, scope, tree
from ._identity import exact_integer
from .blocks import Block, SourceFile, make_blocks
from .fields import FieldError, FieldSlot, format_value, is_free_format, parse_number, read_text, write_text
from .includes import identity
from .layouts import RowMap
from .matching import scalar_equal
from .parameters import field_expression, reference, resolve_field
from .schema import FieldInfo, Layout, Unsupported, block_format
from .schema import layout as block_layout
from .scope import ParameterRecord
from .text import ending
from .tree import IncludeRef

logger = logging.getLogger(__name__)
_STRUCTURAL = ("*INCLUDE", "*PARAMETER", "*KEYWORD")


@dataclass
class FieldValue:
    name: str
    raw: str
    value: object
    parameter: str | None
    card: str
    line: int  # 1-based line number in the file
    error: str | None = None


@dataclass
class Change:
    path: Path
    keyword: str
    line: int
    description: str
    before: str
    after: str
    exact: bool = True


class KeywordDeck:
    """An LS-DYNA keyword deck loaded with all include files, editable without reformatting."""

    def __init__(self, main: SourceFile, search_dirs: list[Path], max_files: int = 5000,
                 record_unreadable: bool = False, network: bool = True, max_references: int | None = None) -> None:
        self.main = main
        self.main_dir = main.path.parent
        self.files: dict[str, SourceFile] = {identity(main.path): main}
        self.max_files = max_files
        self.max_references = tree.reference_budget(max_references)
        self.record_unreadable = record_unreadable
        self.network = network
        self.base_search_dirs = list(search_dirs)
        self.changes: list[Change] = []
        self._pending_part_links: set[tuple[Block, int | None, str]] = set()
        self._layouts: dict[int, tuple[Block, Layout]] = {}
        self._rebuild()

    @classmethod
    def load(cls, path: str | os.PathLike[str], include_paths: tuple[str, ...] = (), max_files: int = 5000,
             record_unreadable: bool = False, *, max_references: int | None = None) -> KeywordDeck:
        """Load ``path`` and every include file it references (read-only on disk).

        An include that cannot be read as keyword text, or one beyond ``max_files``, raises
        unless ``record_unreadable`` is set; then it is skipped and recorded on its reference.
        Constructed directly with ``network=False``, UNC include names are recorded and never
        accessed (used by :func:`preflight.preflight_includes` for untrusted decks).
        ``max_references`` (None: no limit) bounds ``reference_count``, counted as described in
        :func:`tree.walk`; past it loading raises :class:`tree.ReferenceLimit`, or with
        ``record_unreadable`` records a ``reference_limit`` reference and stops reading. An invalid
        ``max_references`` (negative, bool, not an integer) raises ValueError before ``path`` is
        handed to the access guard or read.
        """
        budget = tree.reference_budget(max_references)
        return cls(SourceFile.read(Path(path)), [Path(p) for p in include_paths], max_files, record_unreadable,
                   max_references=budget)

    # ------------------------------------------------------------------ structure
    def _rebuild(self) -> None:
        self._layouts.clear()
        self.includes: list[IncludeRef] = []
        self.search_dirs = list(self.base_search_dirs)
        self.warnings: list[str] = []
        self.format = "standard"
        self._parents: dict[str, str] = {}
        self.reference_count = 0  # include references in LS-DYNA reading order, see tree.walk
        self.reference_stop: IncludeRef | None = None  # the reference over max_references, if recorded
        self._expanded: dict[str, int] = {}  # references read for one inclusion of a walked file
        self._walk(self.main, [identity(self.main.path)])
        for source in {id(f): f for f in [self.main, *self.files.values()]}.values():
            if source.wide:
                self.warnings.append(f"{source.path} is {source.wide.upper()} text; LS-DYNA reads 8-bit text, "
                                     "so convert it to ASCII/UTF-8 before running")
        self._evaluate_parameters()

    def _where(self, block: Block) -> str:
        return f"{block.file.path}:{block.line_number}" if block.file else "?"

    def _walk(self, source: SourceFile, stack: list[str]) -> None:
        tree.walk(self, source, stack)

    def iter_blocks(self, source: SourceFile | None = None, _stack: list[str] | None = None) -> Iterator[Block]:
        """Keyword blocks in LS-DYNA reading order, include files expanded in place."""
        source = source or self.main
        return tree.iter_blocks(self, source, _stack or [identity(source.path)])

    def blocks(self, pattern: str | None = None) -> list[Block]:
        """Blocks matching ``pattern``.

        ``*SECTION_SHELL`` also matches its ``_TITLE`` / ``_ID`` / ``_MPP`` variants;
        a trailing ``*`` (``*MAT_*``) is a prefix match.
        """
        result = []
        for block in self.iter_blocks():
            if pattern is None or _matches(block.name, pattern.upper()):
                result.append(block)
        return result

    def include_tree(self) -> dict:
        """Nested include structure with resolution rule and problems for each reference."""
        return tree.include_tree(self)

    def summary(self) -> dict:
        names = Counter(block.name for block in self.iter_blocks())
        return {"main": str(self.main.path), "files": len(self.files), "format": self.format,
                "keyword_blocks": sum(names.values()), "keywords": dict(sorted(names.items())),
                "parameters": len(self.parameters), "warnings": list(self.warnings)}

    # ------------------------------------------------------------------ parameters
    def _evaluate_parameters(self) -> None:
        self._scopes = scope.evaluate(self)
        self.parameters: list[ParameterRecord] = self._scopes.records

    def lookup(self, block: Block) -> dict[str, object]:
        """Parameter values visible to ``block`` (lower-case names)."""
        return {k: v for k, v in self._scopes.visible(identity(block.file.path)).items() if v is not None}

    def resolve_parameter_text(self, block: Block, text: str) -> object:
        """Resolve a parameter reference/expression in ``block`` preserving cycle/failure causes."""
        if not block.file:
            return resolve_field(text, {})
        key = identity(block.file.path)
        return resolve_field(text, self.lookup(block), self._scopes.visible_errors(key))

    def set_parameter(self, name: str, value: object, file: str | None = None) -> Change:
        """Change a ``*PARAMETER`` value or ``*PARAMETER_EXPRESSION`` text; dependents re-evaluate."""
        return scope.set_parameter(self, name, value, file)

    # ------------------------------------------------------------------ fields
    def layout(self, block: Block) -> Layout:
        """Named-field layout of ``block`` (cached until the next change to the deck)."""
        cached = self._layouts.get(id(block))
        if cached is not None and cached[0] is block:
            return cached[1]
        errors = self._scopes.visible_errors(identity(block.file.path)) if block.file else None
        result = block_layout(block, self.lookup(block), self.format, errors=errors)
        self._layouts[id(block)] = (block, result)
        return result

    def _value(self, block: Block, info: FieldInfo) -> FieldValue:
        raw = read_text(block.lines[info.slot.line], info.slot)
        stripped, parameter, value, error = raw.strip(), None, None, None
        if stripped and info.kind != "str" and field_expression(stripped) is not None:
            ref = reference(stripped)
            parameter = ref[1] if ref else stripped
            try:
                value = self.resolve_parameter_text(block, stripped)
            except FieldError as exc:
                value = None
                error = str(exc)
        elif not stripped:
            value = info.default
        elif info.kind == "str":
            value = block.file.from_text(stripped) if block.file else stripped
        else:
            value = parse_number(stripped)
        return FieldValue(info.name, raw, value, parameter, info.card, block.line_number + info.slot.line, error)

    def get(self, block: Block, name: str, card: str | None = None, row: int | None = None) -> FieldValue:
        """Read one named field. Table keywords (``*NODE``, ``*PART``) need ``row``."""
        return self._value(block, self.layout(block).lookup(name, card, row))

    def fields(self, block: Block, row: int | None = None) -> list[FieldValue]:
        lay = self.layout(block)
        pool = lay.rows[row] if lay.key and row is not None else lay.fields
        if lay.key and row is None:
            pool = [info for infos in lay.rows.values() for info in infos]
        return [self._value(block, info) for info in pool]

    def find(self, pattern: str, **criteria: object) -> list[tuple[Block, int | None]]:
        """Blocks (and rows for table keywords) whose named fields equal ``criteria``."""
        found: list[tuple[Block, int | None]] = []
        for block in self.blocks(pattern):
            if not criteria:
                found.append((block, None))
                continue
            try:
                lay = self.layout(block)
            except Unsupported as error:
                logger.debug("find skipped %s: %s", self._where(block), error)
                continue
            groups = ([(None, lay.fields)] if lay.fields else []) + (list(lay.rows.items()) if lay.key else [])
            for row, infos in groups:
                by_name = {info.name: info for info in infos}
                if all(k.lower() in by_name and scalar_equal(self._value(block, by_name[k.lower()]).value, v,
                                                             by_name[k.lower()].kind, mode="find", abs_tol=1e-30)
                       for k, v in criteria.items()):
                    found.append((block, row))
        return found

    def set(self, block: Block, name: str, value: object, card: str | None = None, row: int | None = None,
            *, allow_pending_part_link: bool = True) -> Change:
        """Write a field. Direct AST edits may temporarily clear MID/SECID until the next save."""
        lay = self.layout(block)
        info = lay.lookup(name, card, row)
        width = info.slot.width
        ref = (isinstance(value, str) and info.kind != "str" and field_expression(value) is not None)
        numeric = self.resolve_parameter_text(block, value) if ref else value
        if info.kind in ("int", "float"):
            blank = isinstance(numeric, str) and not numeric.strip()
            if blank:
                numeric = None  # A deliberate blank still requests the keyword's default.
            elif info.kind == "int":
                if isinstance(numeric, str) and re.fullmatch(r"[+-]?[0-9]+", numeric.strip()) is None:
                    raise FieldError(f"Integer field {info.name!r} requires integer text or an exact numeric scalar")
                numeric = exact_integer(numeric, f"Integer field {info.name!r}")
            else:
                if isinstance(numeric, str):
                    numeric = parse_number(numeric)
                if isinstance(numeric, bool):
                    raise FieldError("Boolean values are not LS-DYNA field values")
                if not isinstance(numeric, Number) or (isinstance(numeric, Complex) and not isinstance(numeric, Real)):
                    raise FieldError(f"Float field {info.name!r} requires a real numeric scalar")
                try:
                    finite = math.isfinite(float(numeric))
                except (TypeError, ValueError, OverflowError) as error:
                    raise FieldError(f"Float field {info.name!r} requires a finite real scalar") from error
                if not finite:
                    raise FieldError("Non-finite values cannot be written")
        part_link = block.name in ("*PART", "*PART_CONTACT") and info.name in ("mid", "secid")
        if part_link:
            temporary_blank = allow_pending_part_link and numeric is None and not ref
            if not temporary_blank and (numeric is None or numeric <= 0):
                raise FieldError(f"{block.name}.{info.name} requires a positive ID")
        # Validate the new row key before touching memory. A blank or invalid
        # identifier must not leave a partially edited AST if int() would fail.
        check_row = exact_integer(numeric, "Row identity") if lay.key and name.lower() == lay.key and not ref else row
        if ref:
            text, exact = format_value(value.strip(), width, info.kind)
        else:
            if info.kind == "str":
                try:
                    value = block.file.to_text(str(value)) if block.file else str(value)
                except ValueError as error:
                    raise FieldError(str(error)) from error
            text, exact = format_value(value, width, info.kind)
        index = info.slot.line
        before = block.lines[index]
        block.lines[index] = write_text(before, info.slot, text, "left" if info.kind == "str" else "right")
        # A value inside a table row cannot change the table structure: re-read the cell.
        # Anything else (card activity, row keys) is verified with a fresh layout.
        quick = isinstance(lay.rows, RowMap) and row is not None and name.lower() != lay.key
        try:
            if quick:
                written = read_text(block.lines[index], info.slot).strip()
            else:
                self._layouts.clear()
                written = self.get(block, name, card, check_row).raw.strip()
        except (Unsupported, KeyError, FieldError) as error:
            block.lines[index] = before
            self._layouts.clear()
            raise FieldError(f"Edit of {name!r} failed verification: {error}") from error
        if written != text.strip():
            block.lines[index] = before
            self._layouts.clear()
            raise FieldError(f"Edit of {name!r} failed verification: read back {written!r}")
        if part_link:
            key = (block, row, info.name)
            if numeric is None:
                self._pending_part_links.add(key)
            else:
                self._pending_part_links.discard(key)
        elif self._pending_part_links and block.name == "*PART" and info.name == "pid":
            self._pending_part_links = {
                (part, numeric if part is block and pid == row else pid, field)
                for part, pid, field in self._pending_part_links
            }
        return self._record(block, index, f"{name}={text}", before, exact)

    def _check_pending_part_links(self) -> None:
        """Do not publish a partially edited Part or reject untouched legacy rows."""
        for block, row, name in self._pending_part_links:
            if block not in block.file.blocks:
                continue
            if row is not None and row not in self.layout(block).rows:
                continue
            value = self.get(block, name, row=row).value
            if value is None or value <= 0:
                raise FieldError(f"{block.name}.{name} requires a positive ID before saving")

    def set_position(self, block: Block, data_index: int, text: str, *, field_index: int | None = None,
                     offset: int | None = None, width: int = 10, align: str = "right") -> Change:
        """Positional edit for any keyword: ``data_index``-th non-comment line, field by index or columns."""
        data = block.data()
        if not 0 <= data_index < len(data):
            raise IndexError(f"{block.name} has {len(data)} data lines")
        index, line = data[data_index]
        if is_free_format(line):
            if field_index is None:
                raise FieldError("Comma-separated line: give field_index")
            slot = FieldSlot(index, 0, width, field_index)
        else:
            start = offset if offset is not None else (field_index or 0) * width
            slot = FieldSlot(index, start, width)
        before = line
        block.lines[index] = write_text(line, slot, text, align)
        return self._record(block, index, f"data line {data_index} -> {text!r}", before, True)

    # ------------------------------------------------------------------ lists and curves
    def members(self, block: Block) -> list[int]:
        """Member IDs of a ``*SET_*_LIST`` style block (header fields via :meth:`get`)."""
        if not lists.is_list_set(block.name):
            raise Unsupported(f"{block.name} is not a list set")
        return lists.members(block, self._long(block))

    def set_members(self, block: Block, ids: list[int]) -> Change:
        """Replace all members; header, title and comments are kept."""
        if not lists.is_list_set(block.name):
            raise Unsupported(f"{block.name} is not a list set")
        saved = list(block.lines)
        long = self._long(block)
        removed, added = lists.write_members(block, list(ids), long=long)
        if lists.members(block, long) != list(ids):
            block.lines[:] = saved
            raise FieldError("Member list failed verification after writing")
        return self._record_lines(block, f"members -> {len(ids)} IDs", removed, added)

    def _long(self, block: Block) -> bool:
        return block_format(block, self.format) == "long"

    def points(self, block: Block) -> list[tuple[float, float]]:
        """``(a, o)`` points of a ``*DEFINE_CURVE`` block."""
        if not lists.is_curve(block.name):
            raise Unsupported(f"{block.name} is not *DEFINE_CURVE")
        return lists.points(block, self.lookup(block))

    def set_points(self, block: Block, pairs: list[tuple[float, float]]) -> Change:
        """Replace all curve points (20-character fields); header and title are kept."""
        if not lists.is_curve(block.name):
            raise Unsupported(f"{block.name} is not *DEFINE_CURVE")
        saved = list(block.lines)
        removed, added = lists.write_points(block, [(float(a), float(o)) for a, o in pairs])
        read = lists.points(block, self.lookup(block))
        if len(read) != len(pairs) or any(not (math.isclose(a, x, rel_tol=1e-6, abs_tol=1e-30) and
                                               math.isclose(o, y, rel_tol=1e-6, abs_tol=1e-30))
                                          for (a, o), (x, y) in zip(read, pairs)):
            block.lines[:] = saved
            raise FieldError("Curve points failed verification after writing")
        return self._record_lines(block, f"points -> {len(pairs)}", removed, added)

    def apply_lines(self, block: Block, edits: dict[int, str], description: str) -> Change:
        """Replace whole lines of ``block`` (index -> text with its line ending) as one change.

        For bulk table edits; the change record keeps the first five old and new lines.
        """
        if not edits:
            raise FieldError("No lines to change")
        order = sorted(edits)
        before = [block.lines[i] for i in order[:5]]
        for index in order:
            block.lines[index] = edits[index]
        return self._record_lines(block, f"{description} ({len(edits)} lines)", before,
                                  [block.lines[i] for i in order[:5]])

    def remove_lines(self, block: Block, indices: list[int], description: str) -> Change:
        """Remove data lines of ``block`` (table rows); the keyword line always stays."""
        drop = sorted(set(indices))
        if not drop or drop[0] < 1:
            raise FieldError("No removable lines given")
        removed = [block.lines[i] for i in drop[:5]]
        gone = set(drop)
        block.lines[:] = [line for i, line in enumerate(block.lines) if i not in gone]
        return self._record_lines(block, f"{description} ({len(drop)} lines removed)", removed, [])

    def _record_lines(self, block: Block, description: str, removed: list[str], added: list[str]) -> Change:
        self._layouts.clear()
        block.file.invalidate_line_numbers(block)
        block.file.modified = True
        change = Change(block.file.path, block.name, block.line_number, description, "".join(removed), "".join(added))
        self.changes.append(change)
        return change

    # ------------------------------------------------------------------ blocks
    def insert(self, text: str, *, file: SourceFile | None = None, before: Block | None = None,
               after: Block | None = None) -> list[Block]:
        """Insert keyword blocks; default position is just before ``*END`` of the target file."""
        if before is not None and after is not None:
            raise FieldError("Choose either before or after for insertion")
        anchor = before or after
        if anchor is not None and file is not None and anchor.file is not file:
            raise FieldError("Insertion anchor and target file must refer to the same file")
        target = anchor.file if anchor else (file or self.main)
        newline = target.newline()
        new = make_blocks(text, newline)
        if before is not None:
            position = target.blocks.index(before)
        elif after is not None:
            position = target.blocks.index(after) + 1
        else:
            ends = [i for i, b in enumerate(target.blocks) if b.name == "*END"]
            position = ends[0] if ends else len(target.blocks)
        if position > 0:
            previous = target.blocks[position - 1]
            if previous.lines and not ending(previous.lines[-1]):
                previous.lines[-1] += newline
        for block in new:
            block.file = target
        target.blocks[position:position] = new
        target.invalidate_line_numbers()
        for block in new:
            self._record(block, 0, f"inserted {block.name}", "", True)
        if any(b.name.startswith(_STRUCTURAL) for b in new):
            self._rebuild()
        return new

    def references(self, include_mesh: bool = True) -> references.ReferenceReport:
        """Defined IDs, references, dangling/duplicate/unused IDs across the whole deck."""
        return references.collect(self, include_mesh)

    def insert_card(self, keyword: str, fields: dict[str, object], *, options: list[str] | None = None,
                    file: SourceFile | None = None, before: Block | None = None,
                    after: Block | None = None) -> list[Block]:
        """Insert a new card built from field values (PyDYNA text, verified by reading back)."""
        from .cards import insert_card
        return insert_card(self, keyword, fields, options=options, file=file, before=before, after=after)

    def delete(self, block: Block, force: bool = False, *, row: int | None = None) -> Change:
        """Delete the selected table row or a whole keyword, checking its references first."""
        if row is not None:
            rows = self.layout(block).rows
            if not isinstance(rows, RowMap) or row not in rows:
                raise FieldError(f"Cannot safely delete a single row of {block.name}")
            if len(rows) > 1:
                if not force:
                    references.check_delete(self, block, row=row)
                return self.remove_lines(block, list(rows.line_indices(row)), f"deleted {block.name} row {row}")
        if not force:
            references.check_delete(self, block)
        source = block.file
        line = block.line_number
        source.blocks.remove(block)
        source.invalidate_line_numbers()
        self._layouts.clear()
        source.modified = True
        change = Change(source.path, block.name, line, f"deleted {block.name}", block.text(), "")
        self.changes.append(change)
        if block.name.startswith(_STRUCTURAL):
            self._rebuild()
        return change

    def replace(self, block: Block, text: str) -> list[Block]:
        new = self.insert(text, before=block)
        self.delete(block)
        return new

    def _record(self, block: Block, index: int, description: str, before: str, exact: bool) -> Change:
        self._layouts.clear()
        block.file.invalidate_line_numbers(block)
        block.file.modified = True
        change = Change(block.file.path, block.name, block.line_number + index, description,
                        before, block.lines[index], exact)
        self.changes.append(change)
        if block.name.startswith(_STRUCTURAL) and description != f"inserted {block.name}":
            self._rebuild()
        return change

    # ------------------------------------------------------------------ output
    def modified_files(self) -> list[SourceFile]:
        return persist.modified_files(self)

    def diff(self) -> str:
        return persist.diff(self)

    def save_as(self, out_dir: str | os.PathLike[str], overwrite: bool = False) -> dict:
        """Write to a new directory keeping relative layout; untouched files are copied verbatim."""
        self._check_pending_part_links()
        return persist.save_as(self, out_dir, overwrite)

    def save_in_place(self, backup_suffix: str = ".orig") -> dict:
        """Overwrite only edited files after writing ``<name><backup_suffix>`` backups."""
        self._check_pending_part_links()
        return persist.save_in_place(self, backup_suffix)


_OPTION_SUFFIXES = {"TITLE", "ID", "MPP", "ID_MPP", "MPP_ID"}


def _matches(name: str, pattern: str) -> bool:
    if pattern.endswith("*") and len(pattern) > 1:
        return name.startswith(pattern[:-1])
    if name == pattern:
        return True
    return name.startswith(pattern + "_") and name[len(pattern) + 1:] in _OPTION_SUFFIXES
