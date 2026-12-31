"""Trace structural element ownership in public 026 by reconstructing and checking a pinned assembly."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import struct
from pathlib import Path

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.domain.model.includes import is_network
from ls_prepost_mcp.service import Service

BASE = Path(__file__).resolve().parents[2] / "docs/decisions/evidence/p11-cp936/native.json"
BASE_SHA = "8b5cec4cd354a7b96c21e564c770a95b46694d0b034bcaef968fc0ab0d862e53"
SDK = '''import DataCenter as dc
import json
with open("types.json","x") as out:
    json.dump({"shell":int(dc.Type.SHELL),"solid":int(dc.Type.SOLID)},out)
'''

# Source-specific instance hypotheses. Each row is a mesh.k edge plus node, element, Part and X offsets.
INSTANCES = (
    ("mesh_sale.k", 2, 0, 0, 0, 0.0),
    ("mesh_lag.k", 11, 0, 0, 0, 0.0),
    ("mesh_lag.k", 16, 1000, 1000, 1, 0.2),
    ("mesh_dummy.k", 23, 2000, 0, 1000, 0.0),
)


def _require(valid, reason):
    if not valid:
        raise ValueError(reason)


def _read(path):
    return json.loads(path.read_bytes())


def _write(path, data):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(data, stream, ensure_ascii=False, allow_nan=False, indent=2)


def _sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _reference():
    raw = BASE.read_bytes().replace(b"\r\n", b"\n")
    _require(hashlib.sha256(raw).hexdigest() == BASE_SHA, "P11 reference changed")
    doc = json.loads(raw)
    return doc["cases"]["bag"]["reference"], [r for r in doc["runs"] if r["case"] == "bag"]


def _source(main, reference):
    manifest = Settings(main.parent).native_keyword_report(main)
    _require(main.name == "main.k" and manifest["tree_sha256"] == reference["tree_sha256"]
             and len(manifest["files"]) == 5, "Requires the exact reviewed public 026 input")
    actual = [(ref["relative"], ref["line"], ref["keyword"], ref["name"]) for ref in manifest["references"]]
    expected = [("main.k", 3, "*INCLUDE", "mesh.k")] + [
        ("mesh.k", edge, "*INCLUDE" if edge == 11 else "*INCLUDE_TRANSFORM", name)
        for name, edge, *_ in INSTANCES]
    _require(actual == expected, "Unexpected ordered INCLUDE path")
    return {r["relative"]: r["sha256"] for r in manifest["files"]}


def _expand(folder, files):
    nodes, elements = {}, {}
    for name, edge, dn, de, dp, dx in INSTANCES:
        raw = (folder / name).read_bytes()
        _require(hashlib.sha256(raw).hexdigest() == files[name], "Source card bytes changed")
        keyword = None
        for line_no, line in enumerate(raw.decode("ascii").splitlines(), 1):
            line = line.split("$", 1)[0].strip()
            if line == "*END":
                break
            if line.startswith("*"):
                keyword = line
                continue
            if not line or keyword not in {"*NODE", "*ELEMENT_SHELL", "*ELEMENT_SOLID"}:
                continue
            values = line.replace(",", " ").split()
            local = int(values[0])
            origin = {"file": name, "line": line_no, "mesh_include_line": edge, "local_id": local}
            if keyword == "*NODE":
                _require(local + dn not in nodes, "Duplicate node candidate")
                x, y, z = map(float, values[1:4])
                nodes[local + dn] = dict(origin, candidate_xyz=[x + dx, y, z])
            else:
                family = keyword.removeprefix("*ELEMENT_").lower()
                key = (family, local + de)
                _require(key not in elements, "Duplicate typed element candidate")
                connectivity = [int(v) + dn for v in values[2:] if int(v) > 0]
                _require(len(connectivity) == (4 if family == "shell" else 8), "Unsupported element layout")
                elements[key] = dict(origin, family=family, user_id=local + de, local_part=int(values[1]),
                                     part_id=int(values[1]) + dp, node_ids=connectivity)
    _require(len(nodes) == 797 and len(elements) == 690, "Wrong assembly size")
    return nodes, elements


def _q(*values):
    return struct.pack("!" + "q" * len(values), *values)


def _digests(nodes, elements, rows, types, part_order):
    _require(set(types) == {"shell", "solid"} and all(type(n) is int and n >= 0 for n in types.values())
             and len(set(types.values())) == 2, "Invalid SDK element type map")
    _require(len(rows) == len(nodes) > 0 and all(
        len(row) == 4 and type(row[0]) is int and all(type(x) in (int, float) and math.isfinite(x)
                                                    for x in row[1:]) for row in rows)
        and {row[0] for row in rows} == set(nodes), "Invalid reference node rows")
    residual = max(abs(value - actual) for row in rows
                   for value, actual in zip(nodes[row[0]]["candidate_xyz"], row[1:], strict=True))
    _require(residual <= 1e-6, "Reference coordinate mismatch")
    coordinates = hashlib.sha256()
    for axis in (1, 2, 3):
        for row in rows:
            coordinates.update(struct.pack("!d", row[axis]))
    connectivity, membership = hashlib.sha256(), hashlib.sha256()
    groups = {}
    for family in ("shell", "solid", "beam"):
        ids = sorted(uid for label, uid in elements if label == family)
        connectivity.update(family.encode("ascii") + _q(len(ids)))
        for uid in ids:
            item = elements[family, uid]
            conn = item["node_ids"]
            _require((item["family"], item["user_id"]) == (family, uid) and set(conn) <= nodes.keys(),
                     "Typed identity or node reference mismatch")
            connectivity.update(_q(uid, len(conn), *conn))
            kind, group = groups.setdefault(item["part_id"], (family, []))
            _require(kind == family and family in types, "Mixed or unknown structural Part type")
            group.append(uid)
    _require(sum(len(ids) for _, ids in groups.values()) == len(elements)
             and len(part_order) == len(groups) and set(part_order) == set(groups), "Wrong Part inventory")
    for pid in part_order:
        kind, ids = groups[pid]
        membership.update(_q(types[kind], pid, len(ids), *ids))
    return {"node_ids": hashlib.sha256(_q(*(r[0] for r in rows))).hexdigest(),
            "coordinates": coordinates.hexdigest(), "connectivity": connectivity.hexdigest(),
            "part_membership": membership.hexdigest()}, residual


def _job(root, uid, action):
    _require(isinstance(uid, str) and re.fullmatch("[0-9a-f]{32}", uid), "Invalid job ID")
    directory = root / "work/jobs" / uid
    _require(directory.resolve() == directory, "Unexpected job location")
    job = _read(directory / "job.json")
    process = job["process"]
    _require(job["job_id"] == uid and job["action"] == action and job["status"] == "succeeded"
             and job["engine_result"] == _read(directory / "engine-result.json")
             and job["engine_result"]["job_id"] == uid and job["engine_result"]["operation"] == action
             and job["engine_result"].get("error") is None
             and process["engine_status"] == job["engine_result"]["status"] in {"unverified", "succeeded"}
             and all(process.get(k) == v for k, v in job["engine_result"]["data"].items())
             and process["timed_out"] is process["graphics"] is False and process["returncode"] == 0
             and process["process_isolation"] == "windows_job" and "-nographics" in process["argv"]
             and process["configuration"]["source_modified"] is False and not process.get("diagnostics"),
             "Expected a clean headless process and successful outer operation")
    return directory, job


def _match_version(first, second, receipts):
    def identity(process):
        return process["capabilities"]["file_version"], process["configuration"]["source_sha256"]

    _require(identity(first) == identity(second) and first["argv"][0] == second["argv"][0], "Mixed installations")
    matches = [r for r in receipts if (r["file_version"], r["source_config_sha256"]) == identity(first)]
    _require(len(matches) == 1 and matches[0]["status"] == "succeeded" and matches[0]["check_status"] == "passed"
             and matches[0]["response_ok"] is True, "No matching P11 direct readback")
    return matches[0]


def _capture(folder, main, reference, receipts):
    probe, query = _read(folder / "probe.json"), _read(folder / "nodes.json")
    blank, script = _job(folder, probe["job_id"], "execute_native_program")
    opened, job = _job(folder, query["job_id"], "list_nodes")
    receipt = _match_version(script["process"], job["process"], receipts)
    binary = Path(job["process"]["argv"][0])
    _require(not is_network(str(binary)) and binary.is_absolute() and binary.name == receipt["exe"]
             and _sha(binary) == receipt["exe_sha256_at_audit"], "Different executable")
    _require(probe["status"] == "succeeded" and probe["data"]["requested_source"] == SDK
             and (blank / "program.py").read_text(encoding="utf-8") == SDK
             and probe["data"]["declared_contract_verified"] is True and _read(blank / "python-result.json")["ok"] is True
             and script["data"]["counts"] == probe["data"]["counts"] == {"nodes": 0, "elements": 0, "states": 0},
             "No verified blank-model type measurement")
    artifact, = probe["artifacts"]
    _require(artifact["verification"] == "verified" and artifact["kind"] == "json"
             and Path(artifact["path"]) == blank / "types.json" and artifact["sha256"] == _sha(blank / "types.json"),
             "SDK output mismatch")
    data = job["data"]
    response = _read(opened / "response.json")
    _require(query == job and response["job_id"] == job["job_id"] and response.get("ok") is True
             and not response.get("error") and Path(job["input"]["path"]) == main and job["input"]["sha256"] == _sha(main)
             and job["input_tree"]["tree_sha256"] == reference["tree_sha256"]
             and job["input_tree"]["mode"] == "normalized_readonly_snapshot"
             and job["parameters"] == {"offset": 0, "limit": 1000}
             and data == response["data"] and data["coordinate_configuration"] == "reference"
             and data["columns"] == ["node_id", "x", "y", "z"] and data["total"] == len(data["rows"]) == 797,
             "Wrong node query, input or coordinate frame")
    return receipt, _read(blank / "types.json"), data["rows"], [script["job_id"], job["job_id"]]


def _lookup(elements, uid, family):
    matches = [e for (kind, eid), e in elements.items() if uid == eid and family in (None, kind)]
    _require(len(matches) == 1, "Unknown or ambiguous element ID. Specify shell or solid")
    return matches[0]


def run(main, output, *, capture=None, executable=None, uid=None, family=None):
    _require((capture is None) != (executable is None), "Provide a capture or an executable")
    _require(not any(is_network(str(p)) for p in (main, output, capture, executable) if p), "Local paths required")
    main, output = Path(main).resolve(), Path(output).resolve()
    _require(not output.is_relative_to(main.parent), "Use a new output directory outside the source")
    reference, receipts = _reference()
    files = _source(main, reference)
    nodes, elements = _expand(main.parent, files)
    chosen = _lookup(elements, uid, family) if uid is not None else None
    output.mkdir(parents=True)
    if executable is not None:
        capture = output
        service = Service(Settings(output / "work", executable, (main.parent,), timeout=180))
        probe = service.run_script("python", SDK, outputs=[{"name": "types.json", "kind": "json"}])
        _write(output / "probe.json", probe)
        _require(probe["status"] == "succeeded", "Blank-model SDK probe failed")
        _write(output / "nodes.json", service.list_nodes(str(main), limit=1000))
    receipt, types, rows, jobs = _capture(Path(capture).resolve(), main, reference, receipts)
    actual, residual = _digests(nodes, elements, rows, types, reference["part_ids"])
    _require(actual == reference["mesh_digest"] and files == _source(main, reference),
             "Inconsistent native fingerprints or input changed")
    result = {"scope": "Reconstructed structural ownership checked against full native registry digests",
              "direct_per_element_readback": False, "native_job_ids": jobs, "reference_job_id": receipt["job_id"],
              "file_version": receipt["file_version"], "reference_tree": reference["tree_sha256"], "types": types,
              "mesh_digest": actual, "max_abs_coordinate_error": residual, "element_count": len(elements),
              "node_count": len(nodes), "query": chosen}
    _write(output / "elements.json", list(elements.values()))
    _write(output / "verified.json", result)
    return result


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("model", type=Path)
    cli.add_argument("--output", type=Path, required=True)
    source = cli.add_mutually_exclusive_group(required=True)
    source.add_argument("--capture", type=Path, help="Previously captured local work tree and receipts")
    source.add_argument("--native-executable", type=Path, help="Run two headless jobs on the recorded installation")
    cli.add_argument("--element-id", type=int)
    cli.add_argument("--family", choices=("shell", "solid"))
    args = cli.parse_args()
    if args.family and args.element_id is None:
        cli.error("--family requires --element-id")
    print(json.dumps(run(args.model, args.output, capture=args.capture, executable=args.native_executable,
                         uid=args.element_id, family=args.family)))


if __name__ == "__main__":
    main()
