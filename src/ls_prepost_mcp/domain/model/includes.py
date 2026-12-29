"""Include keywords: classification, file names and path resolution."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path, PureWindowsPath

from . import access
from .text import body, is_blank

PATH_KEYWORDS = ("*INCLUDE_PATH", "*INCLUDE_PATH_RELATIVE")
# Keywords whose first card is a keyword file that we parse recursively.
RECURSIVE = ("*INCLUDE", "*INCLUDE_TRANSFORM", "*INCLUDE_AUTO_OFFSET")
# Include variants whose target is not a plain keyword deck (or needs special semantics).
OPAQUE_PREFIXES = ("*INCLUDE_BINARY", "*INCLUDE_NASTRAN", "*INCLUDE_STAMPED", "*INCLUDE_COMPENSATION",
                   "*INCLUDE_MULTISCALE", "*INCLUDE_UNITCELL", "*INCLUDE_COSIM")


def classify(keyword: str) -> str | None:
    """Return ``path``, ``file``, ``opaque`` or None for non-include keywords."""
    if not keyword.startswith("*INCLUDE"):
        return None
    if keyword in PATH_KEYWORDS:
        return "path"
    if keyword in RECURSIVE:
        return "file"
    return "opaque"


def _join_continued(lines: list[tuple[int, str]]) -> list[tuple[str, list[int]]]:
    """Join file names continued with a trailing `` +`` onto following lines."""
    names: list[tuple[str, list[int]]] = []
    pending, indices = "", []
    for index, line in lines:
        text = body(line).rstrip()
        indices.append(index)
        if text.endswith(" +"):
            pending += text[:-2].strip()
            continue
        names.append((pending + text.strip(), indices))
        pending, indices = "", []
    if pending:
        names.append((pending, indices))
    return names


def file_names(keyword: str, data: list[tuple[int, str]]) -> list[tuple[str, list[int]]]:
    """Return ``(name, data_line_indices)`` for each file referenced by an include block."""
    lines = [(i, line) for i, line in data if not is_blank(line)]
    kind = classify(keyword)
    if kind == "path":
        return [(body(line).strip(), [i]) for i, line in lines]
    names = _join_continued(lines)
    if keyword == "*INCLUDE":
        return names
    return names[:1]  # TRANSFORM / AUTO_OFFSET / opaque: only card 1 is a file name


@dataclass
class Resolution:
    """Outcome of resolving one include file name."""

    path: Path | None
    rule: str
    candidates: list[str] = field(default_factory=list)
    search_directory: Path | None = None
    search_directory_index: int | None = None

    @property
    def ambiguous(self) -> bool:
        return len(set(self.candidates)) > 1


def identity(path: Path) -> str:
    """Case- and separator-normalized absolute path used to detect the same file."""
    return os.path.normcase(os.path.abspath(path))


def is_network(name: str) -> bool:
    """UNC and device names (``\\\\host\\share``, ``//host/share``, ``\\\\?\\``, ``\\\\.\\``).

    Windows accepts either separator, so mixed spellings such as ``\\/host/share`` count too.
    """
    return name.replace("/", "\\").startswith("\\\\")


class AmbiguousIncludePath(ValueError):
    """A keyword path would depend on the process drive or working directory."""


def require_unambiguous(name: str | Path) -> None:
    """Reject a drive-relative or root-relative Windows name before joining it."""
    windows = PureWindowsPath(name)
    if windows.drive and not windows.root:
        reason = "Include path depends on a drive's current directory"
    elif windows.root and not windows.drive and not Path(name).is_absolute():
        reason = "Include path depends on the current drive"
    else:
        return
    if access.active():
        raise access.OutsideRoots(f"{reason} and may resolve outside the allowed roots")
    raise AmbiguousIncludePath(f"{reason}: {name!r}")


def joined(directory: Path, target: Path) -> Path:
    """``directory / target``; under an extended-length (``\\\\?\\``) directory Windows does not
    collapse ``..``, so the joined path is normalized lexically like any ordinary path."""
    candidate = directory / target
    text = str(candidate)
    return Path(os.path.normpath(text)) if text.startswith("\\\\?\\") else candidate


def resolve(name: str, including_dir: Path, main_dir: Path, search_dirs: list[Path]) -> Resolution:
    """Resolve an include name.

    Order: absolute path; relative to the including file; relative to the main deck;
    each ``*INCLUDE_PATH`` directory in reading order. Every existing candidate is
    reported so that ambiguous layouts can be flagged instead of silently guessed.
    """
    require_unambiguous(name)
    target = Path(name)
    if target.is_absolute():
        access.require(target)
        return Resolution(target if target.is_file() else None, "absolute",
                          [identity(target)] if target.is_file() else [])
    ordered = [("including_dir", including_dir, None), ("main_dir", main_dir, None)]
    ordered += [("include_path", d, i) for i, d in enumerate(search_dirs)]
    found: list[tuple[str, Path, Path, int | None]] = []
    for rule, directory, index in ordered:
        if rule == 'include_path':
            require_unambiguous(directory)
        candidate = joined(directory, target)
        access.require(candidate)  # before the stat: a refused path is not probed either
        if candidate.is_file() and identity(candidate) not in {identity(p) for _, p, _, _ in found}:
            found.append((rule, candidate, directory, index))
    if not found:
        return Resolution(None, "missing", [])
    rule, chosen, directory, index = found[0]
    return Resolution(chosen, rule, [identity(p) for _, p, _, _ in found],
                      directory if rule == "include_path" else None, index)
