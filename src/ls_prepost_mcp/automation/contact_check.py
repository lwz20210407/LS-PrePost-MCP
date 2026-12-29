"""P06. Read native Contact Check results for one identified, unmodified solid contact."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple

from ..core.contracts import CheckResult, JobResult
from ..core.native_log import decode_with_info
from ..jobs import fingerprint
from ..native import commands as nc

REPORT = "nodal-penetrations.txt"
DUMP = "inipene dump  " + nc.quoted_path(REPORT)
COMPLETE = nc.run_script("complete.scl", "scl")
SETUP = ["inipene contactoff", "selectentity getalllabel", "edge", "inipene savestate", "inipene display 14;",
         "inipene contactoff", "displayentity Contact General on 1"]


class Form(NamedTuple):
    keyword: str
    slave: str
    master: str
    slave_type: int
    master_type: int
    check_type: int


SURFACE = "*CONTACT_AUTOMATIC_SURFACE_TO_SURFACE"
ERODING = "*CONTACT_ERODING_SURFACE_TO_SURFACE"
FAMILIES = {
    "contact_check_nodes": Form("*CONTACT_AUTOMATIC_NODES_TO_SURFACE", "node_set", "master_part", 4, 3, 17),
    "contact_check_parts": Form(SURFACE, "slave_part", "master_part", 3, 3, 19),
    "contact_check_eroding": Form(ERODING, "slave_part", "master_part", 3, 3, 19),
    "contact_check_part_sets": Form(SURFACE, "slave_part_set", "master_part_set", 2, 2, 19),
    "contact_check_segment_sets": Form(SURFACE, "slave_segment_set", "master_segment_set", 0, 0, 19),
}
INLINE = 100
MAX_MODEL = 64 * 1024**2
MAX_RESULT = 16 * 1024**2
NUMBER = re.compile(r"([+-]?[0-9]{1,309}\.[0-9]{6})(?:[eE]([+-]?[0-9]{1,3}))?")
MAXIMUM = re.compile(r"[0-9]{1,309}(?:\.[0-9]{1,16})?(?:[eE][+-]?[0-9]{1,3})?")


def recipe_for(keyword: str, type_a: int, type_b: int) -> tuple[str, str, str]:
    """Identify a recorded native form without inferring contact type from the side IDs."""
    from ..domain.model.contact import contact_family

    if type(type_a) is int and type(type_b) is int:
        keyword = contact_family(keyword)
        for name, form in FAMILIES.items():
            if (keyword, type_a, type_b) == (form.keyword, form.slave_type, form.master_type):
                return name, form.slave, form.master
    raise ValueError("No recorded Contact Check recipe for this keyword and pair of surface types")


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _read(path, limit):
    _require(path.resolve(strict=True) == path and path.is_file() and path.stat().st_nlink == 1
             and 0 < path.stat().st_size <= limit, "Linked, empty or oversized Contact Check file")
    return path.read_bytes()


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


@dataclass
class Input:
    path: Path
    identity: dict
    counts: dict
    keyword: str
    slave: set[int]
    master: set[int]
    host: dict
    commands: list[str]
    reverse_host: dict | None = None
    contact_id: int | None = None
    erosop: int | None = None


def _plain_set(deck, prefix, name, sid):
    matches = [b for b in deck.blocks(prefix + "*") if deck.get(b, "sid").value == sid]
    _require(len(matches) == 1 and matches[0].name == name, f"Expected one explicit {name} side")
    block = matches[0]
    _require(not deck.get(block, "sid").parameter, "Contact set ID must be explicit")
    return block


def _oriented(face):
    corners = tuple(face[:3] if face[2] == face[3] else face)
    _require(len(set(corners)) == len(corners) and min(corners) > 0, "Degenerate contact segment")
    start = corners.index(min(corners))
    return corners[start:] + corners[:start]


def _segments(deck, sid, exterior):
    block = _plain_set(deck, "*SET_SEGMENT", "*SET_SEGMENT", sid)
    defaults = [deck.get(block, f"da{i}") for i in range(1, 5)]
    _require(all(not x.parameter and x.value in (None, 0) for x in defaults), "Non-default segment header")
    included = set()
    nodes = set()
    for row in deck.layout(block).rows:
        values = [deck.get(block, f"n{i}", row=row) for i in range(1, 5)]
        options = [deck.get(block, f"a{i}", row=row) for i in range(1, 5)]
        _require(all(not x.parameter and x.value in (None, 0) for x in options), "Non-default segment options")
        _require(all(not x.parameter and type(x.value) is int and x.value >= 0 for x in values)
                 and min(x.value for x in values[:3]) > 0, "Each segment needs explicit node IDs")
        # A triangular segment may repeat n3 or use zero in the fourth slot.
        n1, n2, n3, n4 = (x.value for x in values)
        face = _oriented([n1, n2, n3, n4 or n3])
        _require(face in exterior and face not in included, "Expected unique outward exterior solid segments")
        included.add(face)
        nodes.update(face)
    return nodes


def _surface_nodes(deck, code, sid, exterior):
    from ..domain.model import geometry

    if code == 0:
        return _segments(deck, sid, exterior)
    if code == 2:
        block = _plain_set(deck, "*SET_PART", "*SET_PART_LIST", sid)
        parts = deck.members(block)
        solid_parts = set(geometry.elements(deck, "*ELEMENT_SOLID", 8)[1].tolist())
        _require(parts and len(parts) == len(set(parts)) and set(parts) <= solid_parts,
                 "Contact Part list must name unique solid Parts")
    else:
        _require(code == 3, "Unsupported surface type")
        parts = [sid]
    return set(geometry.exterior_segments(deck, parts=parts).ravel().tolist())


def _reverse(deck, form, values):
    """A second, bounded host estimate for two-sided checks. Never infer zero outside its search."""
    import numpy as np

    from ..domain.model import contact
    from ..domain.model.fields import FieldError
    from ..domain.model.layouts import Unsupported

    if form.slave_type == 4:
        return None

    def side(code, ident):
        return {0: {"segment_set": ident}, 2: {"part_set": ident}, 3: {"parts": [ident]}}[code]

    estimate = dict(method="keyword_triangle_gap", direction="B_to_A", native_verified=False,
                    complete=False, candidates=[])
    try:
        with np.errstate(over="raise", invalid="raise", divide="raise"):
            report = contact.check_penetration(
                deck, side(form.master_type, values[form.master]), side(form.slave_type, values[form.slave]),
                max_report=contact.HARD_LIMITS["max_report"], budget=contact.GeometryBudget(contact.HARD_LIMITS),
            )
    except (FieldError, Unsupported, KeyError, OverflowError, FloatingPointError) as error:
        return dict(estimate, not_checked=str(error))
    coverage = report["coverage"]
    candidates = [dict(node=x["node"], depth=x["depth"]) for x in report["nodes"]]
    return dict(estimate, coverage=coverage, candidates=candidates, candidates_found=report["penetrating"],
                complete=coverage["unsearched_slave_nodes"] == 0 and len(candidates) == report["penetrating"])


def _contact(deck, recipe, values, rendered):
    """Bind the recorded contact form and both IDs before admitting any native command."""
    form = FAMILIES[recipe]
    a, b = values[form.slave], values[form.master]
    nc.integer(a, form.slave)
    nc.integer(b, form.master)
    command = (f"inipene check contact {a} {b} {form.slave_type} {form.master_type} 0 0 1 1 2 0 1 "
               f"{form.check_type} 0 1.025 0 -1 0 0 0 0 1")
    _require(rendered.splitlines() == [*SETUP, command], "Unexpected Contact Check program")
    name, slave, master, cid, erosop = _model_contact(deck, form, a, b)
    return name, slave, master, [*SETUP, command], cid, erosop


def _model_contact(deck, form, a, b, *, allow_trailing_defaults=False):
    """Check the physical cards and the two surfaces independently of the native program."""
    from ..domain.model import geometry

    keyword = form.keyword
    blocks = deck.blocks("*CONTACT_*")
    _require(len(blocks) == 1 and blocks[0].name in (keyword, keyword + "_ID", keyword + "_TITLE"),
             f"Expected one plain or identified {keyword}")
    block = blocks[0]
    fields = list(deck.fields(block))
    cid = erosop = None
    rows = [s for _, s in block.data()]
    if block.name != keyword:
        # CID is user metadata. Display and report indices refer to the one contact in this deck.
        _require([f.name for f in fields[:2]] == ["cid", "heading"] and not any(f.parameter for f in fields[:2]),
                 "Expected explicit contact ID and heading")
        cid = fields[0].value
        _require(type(cid) is int and cid > 0, "Expected a positive contact ID")
        fields = fields[2:]
        rows = rows[1:]
    # Blank physical cards are valid defaults. Preserve their positions, so a
    # missing surface row cannot be replaced by a following options card.
    while len(rows) > 3 and not rows[-1].strip():
        rows.pop()
    if allow_trailing_defaults and 1 <= len(rows) < 3:
        # A host-only solid check can use omitted trailing defaults. Never
        # supply missing interior cards or change the native recipe contract.
        rows.extend([""] * (3 - len(rows)))
    if keyword == ERODING and len(rows) == 4:
        options = fields[-3:]
        _require([f.name for f in options] == ["isym", "erosop", "iadj"]
                 and all(not f.parameter and type(f.value) is int for f in options)
                 and [f.value for f in options] in ([0, 0, 0], [0, 1, 0]),
                 "Expected ISYM=0, EROSOP=0 or 1 and IADJ=0 on the fourth eroding card")
        # Preserve the input value, without claiming solver activation.
        erosop = options[1].value
        fields = fields[:-3]
    _require(len(rows) == (4 if erosop is not None else 3) and rows[0].strip(),
             "Unexpected contact options or trailing records")
    # Recorded default geometry/options only. Friction is not edited or applied to initial geometry.
    expected = dict(surfa=a, surfb=b, surfatyp=form.slave_type, surfbtyp=form.master_type,
                    saboxid=None, sbboxid=None, sapr=0, sbpr=0,
                    dc=0, vc=0, vdc=0, penchk=None, bt=0, dt=1e20, sfsa=1, sfsb=1, sast=None, sbst=None,
                    sfsat=1, sfsbt=1, fsf=1, vsf=1)
    actual = {f.name: f.value for f in fields}
    _require(len(actual) == len(fields), "Duplicate contact fields")
    # PyDYNA omits trailing blank rows. Only restore a complete row when
    # it physically exists and is blank. Do not fill holes in a partial row.
    for row, names in ((rows[1], ("fs", "fd", "dc", "vc", "vdc", "penchk", "bt", "dt")),
                       (rows[2], ("sfsa", "sfsb", "sast", "sbst", "sfsat", "sfsbt", "fsf", "vsf"))):
        if not row.strip() and actual.keys().isdisjoint(names):
            actual.update({key: expected.get(key) for key in names})
    # Native Save Keyword writes zero into these otherwise blank slots.
    # Thickness overrides for shells and beams are out of this solid-only path.
    for key in ("saboxid", "sbboxid", "penchk", "sast", "sbst"):
        if actual.get(key) == 0:
            actual[key] = None
    friction = [actual.pop(name) for name in ("fs", "fd") if name in actual]
    _require(len(friction) == 2
             and all(not f.parameter for f in fields)
             and all(type(f.value) is int for f in fields if f.name in ("surfa", "surfb", "surfatyp", "surfbtyp"))
             and all(v is None or math.isfinite(v) and v >= 0 for v in friction)
             and actual == expected,
             "Contact IDs, side types or options differ from the supported form")
    exterior = set()
    if 0 in (form.slave_type, form.master_type):
        exterior = {_oriented(face) for face in geometry.exterior_segments(deck).tolist()}
    master = _surface_nodes(deck, form.master_type, b, exterior)
    if form.slave_type == 4:
        matches = [s for s in deck.blocks("*SET_NODE_LIST") if deck.get(s, "sid").value == a]
        _require(len(matches) == 1 and matches[0].name == "*SET_NODE_LIST", "Expected one explicit node list")
        members = deck.members(matches[0])
        slave = set(members)
        _require(len(slave) == len(members) and slave <= set(geometry.nodes(deck)[0].tolist()),
                 "Undefined or duplicate slave node")
    else:
        slave = _surface_nodes(deck, form.slave_type, a, exterior)
    _require(slave and master and not slave & master and min(slave | master) > 0, "Empty or shared contact nodes")
    return block.name, slave, master, cid, erosop


def prepare(service, recipe, model, values, rendered):
    """No edits, INCLUDE expansion, user-supplied CFile text or silent geometry fallback."""
    from ..domain.model import KeywordDeck, SourceFile

    path = service._input(model)
    identity = fingerprint(path)
    _require(identity["sha256"] and identity["size"] <= MAX_MODEL, "Expected a single model of at most 64 MiB")
    service.settings.check_keyword_includes(path, max_references=0)
    with service._guard():
        deck = KeywordDeck(SourceFile.read(path), [], max_files=1, network=False, max_references=0)
        _require(not deck.warnings and not deck.includes and _sha(deck.main.original) == identity["sha256"]
                 and {b.name for b in deck.blocks("*ELEMENT_*")} == {"*ELEMENT_SOLID"},
                 "Expected a flat solid-only model with no reader warnings")
        keyword, slave, master, commands, cid, erosop = _contact(deck, recipe, values, rendered)
        reverse = _reverse(deck, FAMILIES[recipe], values)
    result = JobResult.model_validate(service.check_model(str(path), contact_geometry={}))
    data = result.data
    _require(result.execution_accepted and data["read_only"] and not data["errors"] and not data["unchecked"]
             and not data["references"]["unverified_kinds"], "Unverified model or contact references")
    defined = data["references"]["defined"]
    counts = dict(nodes=defined["node"], elements=defined["solid"], states=1)
    geometry = data["contact_geometry"]
    coverage = geometry["coverage"]
    _require(coverage["total_contacts"] == 1 and geometry["native_verified"] is False and geometry["read_only"]
             and fingerprint(path) == identity, "Contact coverage or model changed during preflight")
    complete = coverage["complete"] and coverage["candidate_nodes_found"] == coverage["candidate_nodes_reported"]
    host = dict(method=geometry["method"], direction="A_to_B", complete=complete,
                not_checked=geometry["not_checked"], coverage=coverage,
                candidates=[dict(node=v["node"], depth=v["depth"]) for v in geometry["candidates"]])
    return Input(path, identity, counts, keyword, slave, master, host, commands, reverse, cid, erosop)


def parse_log(text, commands, *, dump, contact_id=None):
    """Require one explicit, ordered count before interpreting a gap as zero."""
    count, peak, _ = _log_record(text, commands, dump=dump, contact_id=contact_id)
    return count, peak


def _log_record(text, commands, *, dump, contact_id):
    lines = [s.strip() for s in text.splitlines() if s.strip()]
    # LS-PrePost repeats getalllabel once in both log and command echo.
    steps = [commands[0], commands[1], *commands[1:]]
    _require(lines.count(steps[-1]) == lines.count(COMPLETE) == lines.count("exit") == 1
             and lines.index(steps[-1]) < lines.index(COMPLETE) < lines.index("exit")
             and not any(re.match(r"(?:\*+\s*)?(?:warning|error)\b", s, re.I) for s in lines),
             "Missing Contact Check echo, completion or clean import")
    selected = [s for s in lines if s.startswith(("inipene ", "Largest penetration", "displayentity Contact "))
                or "penetrations for contact" in s or "penetrating nodes written" in s]
    start, end = lines.index(steps[-1]) - len(steps) + 1, lines.index(COMPLETE)
    body = lines[start:end]
    _require(body[:len(steps)] == steps and len(body) > len(steps), "Incomplete Contact Check sequence")
    count_line = body[len(steps)]
    # The sole contact has index 1. LS-PrePost appends the deck CID to that
    # index for identified cards. Neither part can be supplied by the log.
    _require(contact_id is None or type(contact_id) is int and contact_id > 0, "Invalid expected contact ID")
    label = "1" if contact_id is None else f"1({contact_id})"
    match = re.fullmatch(r"(0|[1-9][0-9]*) nodes to surface penetrations for contact " + re.escape(label), count_line)
    _require(match, "Missing or ambiguous native penetration count")
    count = int(match[1])
    tails = [count_line]
    peak = 0.
    token = None
    if count:
        peak_line = body[len(steps) + 1] if len(body) > len(steps) + 1 else ""
        prefix = "Largest penetration. dist.: "
        token = peak_line[len(prefix):]
        _require(peak_line.startswith(prefix) and MAXIMUM.fullmatch(token), "Unresolved native maximum")
        peak = float(token)
        _require(math.isfinite(peak) and peak > 0, "Unresolved native maximum")
        tails.append(peak_line)
    if dump:
        _require(count > 0, "Cannot confirm a positive count on the report run")
        tails.extend([DUMP, f"{count} penetrating nodes written to file: {REPORT}"])
    _require(body == [*steps, *tails] and selected == [steps[0], *steps[4:], *tails],
             "Duplicate, missing or unexpected Contact Check diagnostics")
    return count, peak, token


def _peak_interval(peak, token):
    """Rounding interval for a six-significant-digit or fixed-decimal maximum."""
    _require(type(peak) in (float, int) and math.isfinite(peak) and peak > 0, "Invalid native maximum")
    if token is not None:
        _require(MAXIMUM.fullmatch(token) and float(token) == peak, "Mismatched native maximum token")
        if re.fullmatch(r"[0-9]+\.[0-9]{6}", token):
            return peak - .5e-6, peak + .5e-6
    # Do not widen a higher-precision observation. At a power of ten the
    # six-digit interval immediately below is one tenth the width above.
    if float(format(peak, ".6g")) != peak:
        return peak, peak
    exponent = int(format(peak, ".5e").split("e")[1])
    half = .5 * 10. ** (exponent - 5)
    lower = half / 10 if peak == 10. ** exponent else half
    return peak - lower, peak + half


def _component(token):
    match = NUMBER.fullmatch(token)
    _require(match, "Invalid penetration vector")
    number = float(token)
    exponent = int(match[2] or 0)
    if match[2] is not None:
        # Reject non-normalized mantissas, overflow and underflow to zero.
        mantissa = abs(float(match[1]))
        _require((1 <= mantissa < 10 and number != 0) or (mantissa == 0 and exponent == 0),
                 "Invalid scientific penetration vector")
    _require(math.isfinite(number), "Non-finite penetration vector")
    return number, .5 * 10. ** (exponent - 6)


def parse_vectors(text, plan, count, peak, *, peak_token=None):
    """Separate A-to-B and reverse nodes. Lengths use model coordinates and the dump's precision."""
    from ..domain.model.contact import contact_family

    two_sided = contact_family(plan.keyword) in (SURFACE, ERODING)
    rows, seen = [], set()
    peak_low, peak_high = _peak_interval(peak, peak_token)
    low = high = 0.
    for line in text.splitlines():
        fields = line.split()
        _require(len(fields) == 4 and re.fullmatch("[1-9][0-9]*", fields[0]), "Invalid penetration vector")
        node = int(fields[0])
        reverse = node in plan.master and two_sided
        _require(node not in seen and (node in plan.slave or reverse), "Duplicate or off-contact node")
        seen.add(node)
        components = [_component(v) for v in fields[1:]]
        vector = [v for v, _ in components]
        depth = math.hypot(*vector)
        _require(math.isfinite(depth) and depth > 0., "Unresolved or non-finite penetration depth")
        low = max(low, math.hypot(*(max(0., abs(v) - r) for v, r in components)))
        high = max(high, math.hypot(*(abs(v) + r for v, r in components)))
        rows.append(dict(node=node, side="B" if reverse else "A", vector=vector, depth=depth))
    # Bound the longest vector over all rows, including rows beyond the inline limit.
    _require(len(rows) == count and count > 0
             and low <= math.nextafter(peak_high, math.inf) and high >= math.nextafter(peak_low, -math.inf),
             "Native count or maximum differs from the nodal report")
    return rows


def _verify(service, plan, result, code, outputs):
    """Bind each pass to this exact program, its source model, process, completion and outputs."""
    _require(result.operation == "run_script" and result.backend == "lsprepost"
             and result.job_id and re.fullmatch("[0-9a-f]{32}", result.job_id), "Unexpected Contact Check job")
    job = service.jobs.get(result.job_id)
    folder = service.jobs.root / result.job_id
    process = job["process"]
    _require(job["job_id"] == result.job_id and job["job_directory"] == str(folder)
             and job["action"] == "execute_native_program" and job["backend"] == result.backend
             and job["native_channel"] == "cfile" and job["status"] == "succeeded" and not job["warnings"]
             and process["pid"] > 0 and process["timed_out"] is process["graphics"] is False
             and process["configuration"]["source_modified"] is False and not process["diagnostics"]
             and process["returncode"] == 0 and process["engine_error"] is None
             and process["launch_mode"] == "c" and "-nographics" in process["argv"]
             and job["executable"] == fingerprint(service.settings.native_executable()), "Unverified Contact Check execution")
    _require(job["inputs"] == [plan.identity] and fingerprint(plan.path) == plan.identity
             and _sha(_read(folder / "input_data", MAX_MODEL)) == plan.identity["sha256"],
             "Changed, missing or mismatched Contact Check input")
    token = _sha(code.encode("ascii"))
    contract = dict(language="cfile", program="program.cfile", source_sha256=token, dependencies=[],
                    script_references={"program.cfile": []}, outputs=outputs, expected_counts=plan.counts, sha256=token)
    _require(_read(folder / "program.cfile", 4096) == code.encode("ascii")
             and job["parameters"]["sha256"] == job["data"]["bundle_sha256"] == token == result.data["bundle_sha256"]
             and job["data"]["declared_contract_verified"] is True
             and json.loads(_read(folder / "contract.json", 65536)) == contract
             and result.data["counts"] == job["data"]["counts"] == plan.counts
             and _read(folder / "complete.txt", 2048).split() == [str(plan.counts[k]).encode()
                                                                 for k in ("nodes", "elements", "states")],
             "Unbound Contact Check program or counts")
    echo = _read(folder / "lspost.cfile", 65536).decode("ascii").splitlines()
    _require([s for s in echo if not s.startswith("$#")] == [
        "new", nc.open_model("input_data"), *plan.commands[:2], *plan.commands[1:],
        *([DUMP] if outputs else []), COMPLETE, "exit",
    ], "Unexpected Contact Check command echo")
    log_path = folder / "native-echo.log"
    raw = _read(log_path, MAX_RESULT)
    receipt, = result.evidence
    text, info = decode_with_info(raw)
    _require(not info["lossy"] and result.data["native_echo"]["decoding_lossy"] is False
             and raw == _read(folder / "lspost.msg", MAX_RESULT) and receipt.verification == "verified"
             and Path(receipt.path) == log_path and receipt.sha256 == _sha(raw) and receipt.size_bytes == len(raw),
             "Unreadable or unbound native log")
    count, peak, token_text = _log_record(text, plan.commands, dump=bool(outputs), contact_id=plan.contact_id)
    report = folder / REPORT
    rows = []
    if outputs:
        raw = _read(report, MAX_RESULT)
        artifact, = result.artifacts
        _require(artifact.verification == "verified" and artifact.kind == "text" and Path(artifact.path) == report
                 and artifact.size_bytes == len(raw) and artifact.sha256 == _sha(raw)
                 and job["artifacts"] == [dict(fingerprint(report), kind="text", validated=True)],
                 "Unverified or changed nodal penetration report")
        rows = parse_vectors(raw.decode("ascii"), plan, count, peak, peak_token=token_text)
    else:
        _require(not os.path.lexists(report) and not job["artifacts"] and not result.artifacts,
                 "Unexpected file from the count-only job")
    return dict(job_id=result.job_id, program_sha256=token, log_sha256=receipt.sha256,
                file_version=process["capabilities"]["file_version"], count=count, max_depth=peak,
                peak_token=token_text), rows


def _summary(plan, passes, rows):
    last = passes[-1]
    native_a = {r["node"]: r["depth"] for r in rows if r["side"] == "A"}
    host_a = {r["node"]: r["depth"] for r in plan.host["candidates"]}
    comparison = None
    if plan.host["complete"]:
        matched = sorted(host_a.keys() & native_a.keys())
        comparison = dict(host_only=sorted(host_a.keys() - native_a.keys()),
                          native_only=sorted(native_a.keys() - host_a.keys())[:INLINE],
                          native_only_count=len(native_a.keys() - host_a.keys()),
                          matched=[dict(node=n, native_minus_host=native_a[n] - host_a[n]) for n in matched])
    details = {}
    if plan.reverse_host is not None:
        native_b = {r["node"]: r["depth"] for r in rows if r["side"] == "B"}
        host_b = {r["node"]: r["depth"] for r in plan.reverse_host["candidates"]}
        common = sorted(host_b.keys() & native_b.keys())
        comparison_b = dict(complete=plan.reverse_host["complete"], native_count=len(native_b),
                            matched=[dict(node=n, native_minus_host=native_b[n] - host_b[n]) for n in common])
        if comparison_b["complete"]:
            comparison_b.update(host_only=sorted(host_b.keys() - native_b.keys()),
                                native_only=sorted(native_b.keys() - host_b.keys())[:INLINE],
                                native_only_count=len(native_b.keys() - host_b.keys()))
        details = dict(host_b_to_a=plan.reverse_host, comparison_b_to_a=comparison_b)
    if plan.contact_id is not None:
        details["contact_id"] = plan.contact_id
    if plan.erosop is not None:
        details["erosop"] = plan.erosop
    return dict(keyword=plan.keyword, model_sha256=plan.identity["sha256"], contact_index_1based=1,
                file_version=last["file_version"], passes=passes, native_count=last["count"],
                max_depth=last["max_depth"], nodes=rows[:INLINE], nodes_truncated=len(rows) > INLINE,
                side_counts=dict(A=len(native_a), B=len(rows) - len(native_a)), units="model_coordinates",
                host=plan.host, comparison_a_to_b=comparison, read_only=True, repair_performed=False,
                solver_validated=False, **details)


def run(service, recipe, model, values, rendered, launch_mode):
    """Start a fresh dump job only after the count job confirms positive penetrations."""
    _require(launch_mode == "c", "Contact Check requires the headless c launch mode")
    plan = prepare(service, recipe, model, values, rendered)
    passes, evidence = [], []
    result = None
    try:
        for dump in (False, True):
            _require(fingerprint(plan.path) == plan.identity, "Contact Check input changed before launch")
            code = "\n".join([*plan.commands, *([DUMP] if dump else [])]) + "\n"
            outputs = [dict(name=REPORT, kind="text")] if dump else []
            result = JobResult.model_validate(service.run_script("cfile", code, model=str(plan.path),
                                                                 outputs=outputs, expected_counts=plan.counts))
            evidence.extend(result.evidence)
            _require(result.execution_accepted, str((result.error or {}).get("message", "Contact Check failed")))
            observation, rows = _verify(service, plan, result, code, outputs)
            passes.append(observation)
            if not observation["count"]:
                break
        if len(passes) == 2:
            first, last = passes
            _require(first["job_id"] != last["job_id"]
                     and all(first[k] == last[k] for k in ("file_version", "count", "max_depth")),
                     "Native count and dump jobs do not agree")
        report = _summary(plan, passes, rows)
    except (ValueError, LookupError, OSError, TypeError, OverflowError) as exc:
        return JobResult(operation="run_recipe", backend="lsprepost", status="failed",
                         job_id=result.job_id if result else None, data=dict(contact_attempts=passes),
                         error=dict(type=type(exc).__name__, message=str(exc) or "Unverified Contact Check"),
                         evidence=tuple(evidence), artifacts=tuple(a.model_copy(update={"verification": "unverified"})
                                                                  for a in result.artifacts) if result else ()).model_dump(mode="json")
    checks = [CheckResult(name="native_contact_report", status="passed"),
              CheckResult(name="initial_penetrations", status="failed" if report["native_count"] else "passed",
                          required=False, source_path=("data", "contact_check", "native_count")),
              CheckResult(name="host_geometry_coverage", status="passed" if plan.host["complete"] else "missing",
                          required=False, source_path=("data", "contact_check", "host", "complete"))]
    return JobResult(**{**result.model_dump(), "evidence": evidence, "checks": [*result.checks, *checks],
                        "scope": "One native initial solid contact. Host coverage is reported by direction. No repair.",
                        "data": dict(result.data, contact_check=report)}).model_dump(mode="json")
