"""Explicit read-only P09 snapshot for simple, unambiguous keyword assemblies."""

import hashlib
import uuid
from pathlib import Path

from ..core.contracts import JobResult
from ..jobs import atomic_json, fingerprint
from . import native_keyword_audit

MAX_BYTES = 64 * 1024**2


def _tree(settings, source):
    tree = settings.native_keyword_report(source)
    if not tree["references"] or tree["problems"]:
        raise ValueError("Expected one complete, unambiguous INCLUDE tree without repeated or empty references")
    if any(ref["keyword"] != "*INCLUDE" or ref["kind"] != "file" for ref in tree["references"]):
        raise ValueError("Assembly audit accepts plain INCLUDE only, without paths or transforms")
    if sum(item["size"] for item in tree["files"]) > MAX_BYTES:
        raise ValueError("Assembly audit exceeds the 64 MiB input limit")
    return tree


def _expand(settings, source, tree):
    """Expand a single filename per plain INCLUDE, consuming every preflight record once."""
    files = {Path(row["path"]): row for row in tree["files"]}
    refs = {(Path(row["file"]), row["line"]): row for row in tree["references"]}
    if len(refs) != len(tree["references"]) or len(files) != len(tree["files"]):
        raise ValueError("Ambiguous or repeated assembly file or INCLUDE card")
    out = bytearray()

    def emit(line):
        out.extend(line)
        out.extend(b"\n")
        if len(out) > MAX_BYTES:
            raise ValueError("Expanded model exceeds the 64 MiB native limit")

    def visit(path):
        row = files.pop(path, None)
        if row is None or settings.input_path(str(path)) != path:
            raise ValueError("Repeated or unexpected assembly member")
        raw = path.read_bytes()
        if len(raw) != row["size"] or hashlib.sha256(raw).hexdigest() != row["sha256"]:
            raise ValueError("Assembly member changed during snapshot preparation")
        raw = raw.replace(b"\r\n", b"\n")
        if not raw.isascii() or any(c < 32 and c not in (9, 10) for c in raw):
            raise ValueError("Assembly audit requires plain ASCII keyword files with LF or CRLF lines")
        lines = raw.splitlines()
        first, ended, pending, need_card = True, False, None, False
        for number, line in enumerate(lines, 1):
            stripped = line.strip()
            if not stripped or stripped.startswith(b"$"):
                emit(line)
                continue
            if ended:
                raise ValueError("Unexpected data after END in an assembly member")
            card = stripped.upper()
            if first and path == source and card != b"*KEYWORD":
                raise ValueError("Main assembly file requires a standard KEYWORD header")
            if pending is not None:
                if (pending["name_line"] != number or pending["name"] != stripped.decode("ascii")
                        or stripped.startswith(b"*")):
                    raise ValueError("Expected one literal preflighted INCLUDE filename")
                visit(Path(pending["path"]))
                pending = None
                need_card = True
            elif card.startswith(b"*KEYWORD"):
                if not first or card != b"*KEYWORD":
                    raise ValueError("Nonstandard or misplaced KEYWORD header in assembly")
                if path == source:
                    emit(line)
                need_card = True
            elif (first or need_card) and not card.startswith(b"*"):
                raise ValueError("Assembly member must start and end on keyword boundaries")
            elif card.startswith(b"*END"):
                if card != b"*END":
                    raise ValueError("Unsupported END variant in assembly")
                if path == source:
                    emit(line)
                ended = True
            elif card.startswith(b"*INCLUDE"):
                pending = refs.pop((path, number), None)
                if card != b"*INCLUDE" or pending is None:
                    raise ValueError("Unsupported or mismatched INCLUDE card")
            elif card.startswith((b"*PARAMETER", b"*DEFINE_TRANSFORMATION", b"*NODE_TRANSFORM")):
                raise ValueError("Assembly audit does not expand parameters or transforms")
            else:
                need_card = False
                emit(line)
            first = False
        if pending is not None or first or (path == source and not ended):
            raise ValueError("Missing assembly content, INCLUDE filename or main END")

    visit(source)
    if files or refs:
        raise ValueError("Unconsumed assembly files or INCLUDE cards")
    return bytes(out)


def run(tools, source, enabled, thresholds, tolerance, include_mesh, contact_geometry):
    """Keep the original assembly and the disposable native input separately identifiable."""
    outcome = None
    try:
        if enabled is not True or include_mesh is not True:
            raise ValueError("Native assembly audit requires native_keyword_check=true and include_mesh=true")
        settings = tools.settings
        tree = _tree(settings, source)
        payload = _expand(settings, source, tree)
        folder = settings.workspace / "audit_snapshots" / uuid.uuid4().hex
        if folder.resolve() != folder:
            raise ValueError("Assembly snapshot must be inside the owned workspace")
        folder.mkdir(parents=True)
        snapshot = folder / "assembly.k"
        with snapshot.open("xb") as stream:
            stream.write(payload)
        sha = hashlib.sha256(payload).hexdigest()
        provenance = dict(mode="plain_include_expansion", original=str(source), files=tree["files"],
                          references=tree["references"], tree_sha256=tree["tree_sha256"],
                          tree_sha256_version=tree["tree_sha256_version"], snapshot=str(snapshot),
                          snapshot_sha256=sha, normalized_line_endings="LF", read_only=True)

        def verify():
            if (_tree(settings, source) != tree or settings.input_path(str(snapshot)) != snapshot
                    or snapshot.stat().st_nlink != 1 or fingerprint(snapshot)["sha256"] != sha):
                raise ValueError("Assembly identity changed during audit")

        verify()
        atomic_json(folder / "source.json", provenance)
        outcome = JobResult.model_validate(native_keyword_audit.run(
            tools, snapshot, True, thresholds, tolerance, include_mesh, contact_geometry))
        verify()
        if outcome.status == "succeeded" and any(
                outcome.data[key]["model_sha256"] != sha for key in ("model_audit", "keyword_check")):
            raise ValueError("Native audit does not identify the expanded assembly")
        data = dict(outcome.data, assembly=provenance)
        return outcome.model_copy(update=dict(data=data)).model_dump(mode="json")
    except (ValueError, LookupError, OSError, RecursionError, TypeError, OverflowError) as exc:
        return native_keyword_audit._failure(dict(type=type(exc).__name__, message=str(exc)), None, outcome)
