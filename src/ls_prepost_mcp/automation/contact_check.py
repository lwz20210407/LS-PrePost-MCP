"""P06. Read native Contact Check results for one identified, unmodified solid contact."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
from dataclasses import dataclass
from pathlib import Path

from ..core.contracts import CheckResult, JobResult
from ..core.native_log import decode_with_info
from ..jobs import fingerprint
from ..native import commands as nc

REPORT = "nodal-penetrations.txt"
DUMP = "inipene dump  " + nc.quoted_path(REPORT)
COMPLETE = nc.run_script("complete.scl", "scl")
SETUP = ["inipene contactoff", "selectentity getalllabel", "edge", "inipene savestate", "inipene display 14;",
         "inipene contactoff", "displayentity Contact General on 1"]
FAMILIES = {
    "contact_check_nodes": ("*CONTACT_AUTOMATIC_NODES_TO_SURFACE", "node_set", 4, 17),
    "contact_check_parts": ("*CONTACT_AUTOMATIC_SURFACE_TO_SURFACE", "slave_part", 3, 19),
}
INLINE = 100
MAX_MODEL = 64 * 1024**2
MAX_RESULT = 16 * 1024**2
NUMBER = re.compile(r"[+-]?[0-9]+\.[0-9]{6}")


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


def _contact(deck, recipe, values, rendered):
    """Bind the recorded contact form and both IDs before admitting any native command."""
    from ..domain.model import geometry

    keyword, key, side_type, check_type = FAMILIES[recipe]
    a, b = values[key], values["master_part"]
    nc.integer(a, key)
    nc.integer(b, "master_part")
    command = f"inipene check contact {a} {b} {side_type} 3 0 0 1 1 2 0 1 {check_type} 0 1.025 0 -1 0 0 0 0 1"
    _require(rendered.splitlines() == [*SETUP, command], "Unexpected Contact Check program")
    blocks = deck.blocks("*CONTACT_*")
    _require(len(blocks) == 1 and blocks[0].name == keyword, f"Expected one plain {keyword}")
    fields = deck.fields(blocks[0])
    # Recorded default geometry/options only. Friction is not edited or applied to initial geometry.
    expected = dict(surfa=a, surfb=b, surfatyp=side_type, surfbtyp=3, saboxid=None, sbboxid=None, sapr=0, sbpr=0,
                    dc=0, vc=0, vdc=0, penchk=None, bt=0, dt=1e20, sfsa=1, sfsb=1, sast=None, sbst=None,
                    sfsat=1, sfsbt=1, fsf=1, vsf=1)
    friction = [f.value for f in fields if f.name in ("fs", "fd")]
    _require(len(fields) == len(expected) + 2 and len(friction) == 2
             and all(not f.parameter for f in fields)
             and all(v is None or math.isfinite(v) and v >= 0 for v in friction)
             and {f.name: f.value for f in fields if f.name not in ("fs", "fd")} == expected,
             "Contact IDs, side types or options differ from the supported form")
    master = set(geometry.exterior_segments(deck, parts=[b]).ravel().tolist())
    if key == "node_set":
        matches = [s for s in deck.blocks("*SET_NODE_LIST") if deck.get(s, "sid").value == a]
        _require(len(matches) == 1 and matches[0].name == "*SET_NODE_LIST", "Expected one explicit node list")
        members = deck.members(matches[0])
        slave = set(members)
        _require(len(slave) == len(members) and slave <= set(geometry.nodes(deck)[0].tolist()),
                 "Undefined or duplicate slave node")
    else:
        slave = set(geometry.exterior_segments(deck, parts=[a]).ravel().tolist())
    _require(slave and master and not slave & master and min(slave | master) > 0, "Empty or shared contact nodes")
    return keyword, slave, master, [*SETUP, command]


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
        keyword, slave, master, commands = _contact(deck, recipe, values, rendered)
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
    return Input(path, identity, counts, keyword, slave, master, host, commands)


def parse_log(text, commands, *, dump):
    """Require one explicit, ordered count before interpreting a gap as zero."""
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
    match = re.fullmatch(r"(0|[1-9][0-9]*) nodes to surface penetrations for contact 1", count_line)
    _require(match, "Missing or ambiguous native penetration count")
    count = int(match[1])
    tails = [count_line]
    peak = 0.
    if count:
        peak_line = body[len(steps) + 1] if len(body) > len(steps) + 1 else ""
        match = re.fullmatch(r"Largest penetration\. dist\.: ([0-9]+\.[0-9]{6})", peak_line)
        _require(match and math.isfinite(float(match[1])) and float(match[1]) > 0, "Unresolved native maximum")
        peak = float(match[1])
        tails.append(peak_line)
    if dump:
        _require(count > 0, "Cannot confirm a positive count on the report run")
        tails.extend([DUMP, f"{count} penetrating nodes written to file: {REPORT}"])
    _require(body == [*steps, *tails] and selected == [steps[0], *steps[4:], *tails],
             "Duplicate, missing or unexpected Contact Check diagnostics")
    return count, peak


def parse_vectors(text, plan, count, peak):
    """Separate A-to-B and reverse nodes. Lengths use model coordinates and the dump's precision."""
    rows, seen = [], set()
    for line in text.splitlines():
        fields = line.split()
        _require(len(fields) == 4 and re.fullmatch("[1-9][0-9]*", fields[0])
                 and all(NUMBER.fullmatch(v) for v in fields[1:]), "Invalid penetration vector")
        node = int(fields[0])
        reverse = node in plan.master and plan.keyword == FAMILIES["contact_check_parts"][0]
        _require(node not in seen and (node in plan.slave or reverse), "Duplicate or off-contact node")
        seen.add(node)
        vector = [float(v) for v in fields[1:]]
        depth = math.hypot(*vector)
        _require(math.isfinite(depth) and depth > 0., "Unresolved or non-finite penetration depth")
        rows.append(dict(node=node, side="B" if reverse else "A", vector=vector, depth=depth))
    # Three rounded components and one rounded logged maximum, each with half a last place.
    _require(len(rows) == count and count > 0
             and abs(max(r["depth"] for r in rows) - peak) <= (math.sqrt(3) + 1) * .5e-6,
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
    count, peak = parse_log(text, plan.commands, dump=bool(outputs))
    report = folder / REPORT
    rows = []
    if outputs:
        raw = _read(report, MAX_RESULT)
        artifact, = result.artifacts
        _require(artifact.verification == "verified" and artifact.kind == "text" and Path(artifact.path) == report
                 and artifact.size_bytes == len(raw) and artifact.sha256 == _sha(raw)
                 and job["artifacts"] == [dict(fingerprint(report), kind="text", validated=True)],
                 "Unverified or changed nodal penetration report")
        rows = parse_vectors(raw.decode("ascii"), plan, count, peak)
    else:
        _require(not os.path.lexists(report) and not job["artifacts"] and not result.artifacts,
                 "Unexpected file from the count-only job")
    return dict(job_id=result.job_id, program_sha256=token, log_sha256=receipt.sha256,
                file_version=process["capabilities"]["file_version"], count=count, max_depth=peak), rows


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
    return dict(keyword=plan.keyword, model_sha256=plan.identity["sha256"], contact_index_1based=1,
                file_version=last["file_version"], passes=passes, native_count=last["count"],
                max_depth=last["max_depth"], nodes=rows[:INLINE], nodes_truncated=len(rows) > INLINE,
                side_counts=dict(A=len(native_a), B=len(rows) - len(native_a)), units="model_coordinates",
                host=plan.host, comparison_a_to_b=comparison, read_only=True, repair_performed=False,
                solver_validated=False)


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
                        "scope": "One native initial solid contact. Host candidates cover A to B only. No repair.",
                        "data": dict(result.data, contact_check=report)}).model_dump(mode="json")
