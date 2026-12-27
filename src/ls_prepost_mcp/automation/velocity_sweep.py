"""A09. Signed part VZ variants in deck units, with a byte-exact independent readback."""

import hashlib
import math
import re
from collections import Counter
from dataclasses import replace
from pathlib import Path, PureWindowsPath

from ..core.contracts import JobResult
from ..domain.model import KeywordDeck, Unsupported
from ..domain.model.access import confined, root_guard
from ..domain.model.fields import format_value
from .sweep_receipts import _digest, _hash, _owned, _read, _require

RECIPE = "part_velocity_z"
KEY = "*INITIAL_VELOCITY_GENERATION"
LIMIT = 16 * 1024**2


def _load(source):
    """Read only a self-contained ordinary INCLUDE tree below the main deck."""
    check = root_guard((source.parent,))
    seen = set()
    total = 0

    def guard(path):
        nonlocal total
        check(path)
        _require(not PureWindowsPath(path).is_reserved() and path.resolve() == path,
                 "Unexpected velocity input path or link")
        if path not in seen and path.is_file():
            total += path.stat().st_size
            _require(total <= LIMIT, "Velocity input tree exceeds 16 MiB")
            seen.add(path)

    with confined(guard):
        deck = KeywordDeck.load(source, max_references=20_000)
        _require(not deck.warnings and all(b.name == "*INCLUDE" for b in deck.blocks("*INCLUDE*"))
                 and all(ref.kind == "file" and ref.child and not ref.repeated and not ref.cycle
                         and not PureWindowsPath(ref.name).anchor and not re.search(r"[&%]", ref.name)
                         for ref in deck.includes), "Expected unambiguous, relative plain INCLUDE files")
        files = {file.path.relative_to(source.parent).as_posix(): file.original for file in deck.files.values()}
        _require(sum(map(len, files.values())) <= LIMIT, "Velocity input tree exceeds 16 MiB")
        return deck, files


def _targets(deck, wanted):
    parts = Counter(pid for b in deck.blocks("*PART") for pid in deck.layout(b).rows)
    targets = {}
    blocks = deck.blocks("*INITIAL_VELOCITY*")
    _require(blocks and all(b.name == KEY for b in blocks), f"Expected only plain {KEY} velocity cards")
    for block in blocks:
        try:
            fields = {f.name: f for f in deck.fields(block)}
        except Unsupported as exc:
            if isinstance(exc.__cause__, ImportError):
                raise ValueError("part_velocity_z requires the pydyna extra (ansys-dyna-core) "
                                 "to read *INITIAL_VELOCITY_GENERATION fields") from exc
            raise
        _require({"id", "styp", "vz"} <= fields.keys() and fields["styp"].value == 2
                 and not any(f.parameter for f in fields.values()), "Expected direct part velocity fields (STYP=2)")
        pid = fields["id"].value
        if pid not in wanted:
            continue
        _require(parts[pid] == 1 and str(pid) not in targets, "Expected a unique part and one velocity per part")
        _require(all(fields[k].value in (None, 0) for k in ("omega", "vx", "vy", "ivatn", "icid", "phase", "irigid")
                     if k in fields), "Only global axial Z translation is supported")
        field = fields["vz"]
        slot = deck.layout(block).lookup("vz", "card1", None).slot
        _require(slot.token is None and len(field.raw) == slot.width and field.raw.isascii()
                 and type(field.value) in (int, float) and math.isfinite(field.value),
                 "Expected a direct, finite fixed-width VZ field")
        path = block.file.path.relative_to(deck.main.path.parent).as_posix()
        line = block.file.original.splitlines(keepends=True)[field.line - 1]
        _require(line[slot.offset:slot.offset + slot.width] == field.raw.encode("ascii"),
                 "VZ offset disagrees with original bytes")
        targets[str(pid)] = dict(file=path, line=field.line, offset=slot.offset, width=slot.width,
                                 value=field.value, raw=field.raw)
    return targets


def prepare(service, model, cases, backend, launch_mode):
    _require(backend == "keyword" and launch_mode == "c",
             "part_velocity_z requires backend=keyword and no native launch options")
    wanted = set()
    for case in cases:
        params = case["parameters"]
        _require(isinstance(params, dict) and set(params) == {"part_id", "vz"},
                 "Expected exactly part_id and signed vz in model units")
        pid, vz = params["part_id"], params["vz"]
        _require(type(pid) is int and 1 <= pid <= 2_000_000_000, "Expected a positive part_id")
        _require(type(vz) in (int, float) and (type(vz) is float or vz.bit_length() <= 1023)
                 and math.isfinite(vz) and float(vz) == vz, "Expected finite numeric vz without precision loss")
        wanted.add(pid)
    source = service.settings.input_path(model)
    _require(source.suffix.lower() in (".k", ".key", ".dyn"), "Expected a keyword model")
    deck, files = _load(source)
    targets = _targets(deck, wanted)
    hashes = {name: hashlib.sha256(data).hexdigest() for name, data in files.items()}
    plan = dict(schema=2, recipe=RECIPE, backend=backend, cases=cases, model=str(source),
                model_sha256=hashes[source.name], engine=None, launch_mode=launch_mode,
                files=hashes, targets=targets)
    return plan, files


def verify_inputs(directory, plan, *, original=False):
    root = Path(plan["model"]).parent if original else _owned(directory, directory / "inputs")
    for name, digest in plan["files"].items():
        _require(_digest(_owned(root, root / name)) == digest, "Velocity input or frozen INCLUDE changed")


def _verify_edit(case_dir, plan, source, edit, target, token, response):
    root = case_dir.parent
    jobs = _owned(root, case_dir / "jobs")
    candidates = [_owned(root, p) for p in jobs.iterdir() if re.fullmatch("[a-f0-9]{32}", p.name)]
    _require(len(candidates) == 1, "Expected a unique edit job")
    job, = candidates
    path = job / "job.json"
    record = _read(root, path)
    _require(record["job_id"] == job.name and record["action"] == "edit_keywords"
             and _hash(record["parameters"]) == _hash(dict(model=str(source), edits=[edit]))
             and (response is None or _hash(record["result"]) == _hash(response)), "Velocity job identity mismatch")
    result = JobResult.model_validate(record["result"])
    _require(result.job_id == job.name and result.operation == "edit_keywords" and result.stage == "execution"
             and result.backend == "keyword-engine" and record["status"] == result.status == "succeeded"
             and {c.name for c in result.checks if c.status == "passed" and c.required} >= {
                 "edits_applied", "no_new_dangling_references", "saved_deck_reloads"},
             f"Unverified velocity edit: {result.error}")
    changed = str(source.parent / target["file"])
    expected = dict(edit=0, file=changed, line=target["line"], keyword=KEY, description=f"vz={token}", exact=True)
    # An edit can target the same VZ bytes. The editor marks the target as touched,
    # but modified_files lists only files whose contents differ from the source.
    modified = [changed] if token.rjust(target["width"]) != target["raw"] else []
    _require(_hash(result.data.get("changes")) == _hash([expected])
             and _hash(result.data.get("modified_files")) == _hash(modified)
             and not result.data["new_dangling"], "Unexpected velocity edit or modified files")
    dest = _owned(root, job / "deck")
    main = _owned(root, dest / source.name)
    _require(Path(result.data["main"]) == main and len(result.artifacts) == len(plan["files"]),
             "Velocity deck or INCLUDE count mismatch")
    hashes = {}
    for artifact in result.artifacts:
        file = _owned(root, Path(artifact.path))
        name = file.relative_to(dest).as_posix()
        _require(name in plan["files"] and name not in hashes and artifact.kind == "keyword"
                 and artifact.verification == "verified" and artifact.size_bytes == file.stat().st_size <= LIMIT
                 and artifact.metadata["source"] == str(source.parent / name)
                 and artifact.metadata.get("modified") is (name == target["file"])
                 and artifact.sha256 == _digest(file)
                 and (name == target["file"] or artifact.sha256 == plan["files"][name]),
                 "Velocity artifact or untouched INCLUDE changed")
        hashes[name] = artifact.sha256
    return main, job.name, _digest(path), hashes


def evaluate(service, case_dir, plan, params, *, recover):
    """A valid prior edit can be adopted after host exit. Never invoke it during recovery."""
    target = plan["targets"].get(str(params["part_id"]))
    _require(target, "No matching part velocity card")
    vz = float(params["vz"])
    token, exact = format_value(vz, target["width"], kind="float")
    _require(exact, "Requested vz would be rounded in its fixed-width field")
    directory = case_dir.parent
    source = _owned(directory, directory / "inputs" / Path(plan["model"]).name)
    edit = dict(op="set", keyword=KEY, match=dict(id=params["part_id"], styp=2), field="vz", value=vz)
    response = None
    if not recover:
        verify_inputs(directory, plan)
        child = type(service)(replace(service.settings, workspace=case_dir, allowed_roots=(source.parent,)))
        response = child.edit_keywords(str(source), [edit])
    main, job_id, job_sha, hashes = _verify_edit(case_dir, plan, source, edit, target, token, response)
    # Reconstruct the one permissible change from the original bytes, including encoding and line endings.
    name = target["file"]
    raw = _owned(directory, source.parent / name).read_bytes()
    lines = raw.splitlines(keepends=True)
    start = sum(map(len, lines[:target["line"] - 1])) + target["offset"]
    stop = start + target["width"]
    changed = raw[:start] + token.rjust(target["width"]).encode("ascii") + raw[stop:]
    _require(hashes[name] == hashlib.sha256(changed).hexdigest(), "Bytes outside the expected VZ edit changed")
    deck, files = _load(main)
    observed = _targets(deck, {params["part_id"]})[str(params["part_id"])]
    _require(files.keys() == hashes.keys() and files[name] == changed and observed["value"] == vz
             and all(observed[k] == target[k] for k in ("file", "line", "offset", "width")),
             "Velocity deck readback differs from the requested change")
    return dict(status="succeeded", job_id=job_id, job_sha256=job_sha,
                artifact=main.relative_to(directory).as_posix(), sha256=hashes[main.name],
                edited_file=(main.parent / name).relative_to(directory).as_posix(), line=target["line"],
                edited_sha256=hashes[name], files_sha256=_hash(hashes), values=dict(written_vz=observed["value"]))
