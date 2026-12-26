"""P02/P11 sample for two public plates sharing five files. Run serially in its own Python process."""

import argparse
import csv
import hashlib
import io
import os
import re
import uuid
from collections import Counter
from pathlib import Path

from examples.workflows import include_impact as impact
from examples.workflows.include_impact import _require as require
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.domain.model import KeywordDeck, geometry
from ls_prepost_mcp.domain.model.access import confined, root_guard
from ls_prepost_mcp.engine.batch import BatchEngine
from ls_prepost_mcp.engine.environment import isolate_preferences
from ls_prepost_mcp.engine.jobs import BatchJob
from ls_prepost_mcp.native import commands
from ls_prepost_mcp.native.versions import require_capability
from ls_prepost_mcp.service import Service

ROOTS = {"043": "plate_2_20_20.k", "072": "plate_1_30_30.k"}
ORIGINAL = {"043": (2.0, 2.0, 2), "072": (3.0, 3.0, 1)}
DEFAULTS = {"043": (1.5, 2.5, 1), "072": (3.25, 2.75, 2)}
SOURCE = {
    ROOTS["043"]: "c1496cb26d029ab88ecf5aaa9621868e0f2e53bb10be8e95ce47458618b0fad8",
    ROOTS["072"]: "33db264907eeee0ff02e39ff991e4cb6a2812f070dd399246d38283bf371e964",
}
TARGET = "includes/plate_properties.k"
INCLUDES = {
    "includes/plate_bcs.k": "dc0172a13de9faf5ac582cef482fa29c8bcc4ef82a7e8dea17ca5410f5e20d0a",
    "includes/plate_config.k": "d25c80ed81ca7d1109a8e6526b092f8db12be204760538374c06ecd2ea48f6b3",
    "includes/plate_lcs.k": "4ae95dfb8950a99b2d04ccbc4d182a0d65b4c5042eb5eedea73e48e3dd6edd63",
    "includes/plate_mesh.k": "6c73dadb65b4a1572d7128f9c127ffbb0512d654a8c358924b935d8e1e51be05",
    TARGET: "aae78f15726e6d102fb4852d5138fb0a3c06f44bd54ad882fcf4800b909e8a55",
}
EXPECT = {"expected_counts": {"nodes": 2546, "elements": 2431}, "expected_part_ids": [1, 2]}
REGISTRY = [{"path": name, **EXPECT} for name in ROOTS.values()]
PARAMS = ("THK1", "THK2", "MAT")

# Return every element's thickness alongside user IDs. No reference values are passed to LS-PrePost.
SCL = r"""/*LS-SCRIPT*/
define:
void main(void){
  Int i,n,m,pid,uid;
  Float *x=NULL;
  FILE *fp;
  n=SCLGetDataCenterInt("num_elements");
  if(n!=2431 || SCLGetDataCenterInt("num_nodes")!=2546 || SCLGetDataCenterInt("num_parts")!=2)return;
  x=malloc(n*sizeof(Float));
  for(i=0;i<n;i=i+1)x[i]=-222;
  m=SCLGetDataCenterFloatArray("thickness",SHELL,0,&x);
  if(m==n){
    fp=fopen("thickness.csv","w");
    if(fp!=NULL){
      fprintf(fp,"eid,pid,thickness\n");
      for(i=0;i<n;i=i+1){
        uid=SCLGetUserId(i,SHELL);
        pid=SCLGetUserPartIDFromUserElementID(uid,SHELL);
        fprintf(fp,"%d,%d,%.17g\n",uid,pid,x[i]);
      }
      fclose(fp);
    }
  }
  free(x);
}
main();
"""


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read(path):
    require(
        path.resolve(strict=True) == path
        and path.is_file()
        and path.stat().st_nlink == 1
        and 0 < path.stat().st_size < 2_000_000,
        "Missing, redirected, linked or oversized input",
    )
    return path.read_bytes()


def check_files(base, hashes):
    files = {k: read(base / k) for k in hashes}
    require({k: digest(v) for k, v in files.items()} == hashes, "Unexpected or changed plate tree")
    return files


def values(key, args):
    if args is None:
        return DEFAULTS[key]
    require(
        len(args) == 3
        and all(re.fullmatch(r"[0-9]{1,2}(?:\.[0-9]{1,3})?", s) for s in args[:2])
        and args[2] in {"1", "2"},
        "Expected two positive mm values below 100 and material 1 or 2",
    )
    result = float(args[0]), float(args[1]), int(args[2])
    require(
        min(result[:2]) > 0
        and result[0] != result[1]
        and all(a != b for a, b in zip(result, ORIGINAL[key], strict=True)),
        "This comparison needs two distinct, changed thicknesses and a switched material",
    )
    return result


def verify_changes(before, after, requested):
    lines = before.splitlines(keepends=True)
    changed = after.splitlines(keepends=True)
    require(
        len(lines) == len(changed)
        and len(lines) > 5
        and len(lines[5]) == len(changed[5])
        and lines[:5] + lines[6:] == changed[:5] + changed[6:],
        "Expected edits to parameter row 6 only",
    )
    expected = bytearray(lines[5])
    for i, v in enumerate(requested):
        offset = i * 20 + 10
        field = changed[5][offset : offset + 10]
        require(field.strip() == str(v).encode("ascii"), "Inexact parameter representation")
        expected[offset : offset + 10] = field
    require(expected == changed[5], "Unexpected bytes outside parameter values")


def fields(model, requested, *, exported=False):
    """Read through the project's keyword engine. Native exports must already contain literal fields."""
    with confined(root_guard((model.parent,))):
        deck = KeywordDeck.load(model, max_references=0 if exported else 5)
        require(
            not deck.warnings
            and len(deck.files) == (1 if exported else 6)
            and len(deck.includes) == (0 if exported else 5),
            "Unexpected deck layout",
        )
        if exported:
            require(not list(deck.blocks("*PARAMETER*")), "Numeric export still has parameters")
        parts, sections = {}, {}
        for b in deck.blocks("*PART*"):
            require(b.name == "*PART", "Unexpected Part type")
            for pid in deck.layout(b).rows:
                sec = deck.get(b, "secid", row=pid)
                mat = deck.get(b, "mid", row=pid)
                require(
                    pid in (1, 2)
                    and pid not in parts
                    and sec.parameter is None
                    and sec.value == pid
                    and mat.value == requested[2]
                    and (mat.parameter is None if exported else mat.parameter == "mat"),
                    "Unexpected PID, SECID, MID or unresolved material",
                )
                parts[pid] = (sec.value, mat.value)
        for b in deck.blocks("*SECTION*"):
            require(b.name == "*SECTION_SHELL_TITLE", "Unsupported section")
            sec = deck.get(b, "secid")
            form = deck.get(b, "elform")
            sid = sec.value
            require(
                sid in (1, 2)
                and sid not in sections
                and sec.parameter is None
                and form.parameter is None
                and form.value == 12,
                "Unexpected section ID or ELFORM",
            )
            slots = [deck.get(b, k) for k in ("t1", "t2", "t3", "t4")]
            require(
                all(
                    f.value == requested[sid - 1]
                    and (f.parameter is None if exported else f.parameter == f"thk{sid}")
                    for f in slots
                ),
                "Unexpected shell thickness or symbolic numeric export",
            )
            sections[sid] = [f.value for f in slots]
        require(set(parts) == set(sections) == {1, 2}, "Missing Part or section")
        require([b.name for b in deck.blocks("*ELEMENT*")] == ["*ELEMENT_SHELL"], "Expected one shell block")
        ids, pids, conn = geometry.elements(deck, "*ELEMENT_SHELL", 8)
        mesh = {
            int(e): (int(p), tuple(int(n) for n in nodes))
            for e, p, nodes in zip(ids, pids, conn, strict=True)
        }
        require(
            len(mesh) == len(ids) == 2431 and Counter(pids) == {1: 1216, 2: 1215},
            "Incomplete shell membership",
        )
        return [
            dict(pid=p, secid=s, mid=m, elform=12, t=sections[s]) for p, (s, m) in sorted(parts.items())
        ], mesh


def thickness(raw, mesh, requested):
    rows = csv.reader(io.StringIO(raw.decode("ascii")), strict=True)
    require(next(rows, None) == ["eid", "pid", "thickness"], "Missing SCL columns")
    seen = set()
    counts = Counter()
    for eid, pid, t in rows:
        require(eid.isdecimal() and pid in {"1", "2"}, "Bad SCL IDs")
        e, p = int(eid), int(pid)
        require(e not in seen and e in mesh and mesh[e][0] == p, "Duplicate, unknown or misplaced shell")
        require(abs(float(t) - requested[p - 1]) <= 1e-6 * requested[p - 1], "Shell thickness mismatch")
        seen.add(e)
        counts[p] += 1
    require(seen == mesh.keys(), "SCL skipped shell IDs")
    return [dict(pid=p, shells=n) for p, n in sorted(counts.items())]


def numeric_pref(source):
    data, n = re.subn(rb"(?m)^(outdyna_parameter[ \t]*=[ \t]*)[01](?=[ \t]*\r?$)", rb"\g<1>0", source)
    require(n == 1, "A unique initialized outdyna_parameter preference is required")
    return data


def launch(job):
    """Set numeric export only in a private copy. This example requires a dedicated serial CLI."""
    prefs = job.directory / "prefs"
    prefs.mkdir()
    _, info = isolate_preferences(job.executable, prefs, batch=True)
    config = Path(info["directory"]) / "lsppconf"
    require(config == prefs / "native-config" / "lsppconf", "Unexpected custom configuration path")
    payload = numeric_pref(read(config))
    config.write_bytes(payload)
    old = os.environ.get("LSPP_CONFIG_SOURCE")
    os.environ["LSPP_CONFIG_SOURCE"] = str(config)
    try:
        result = BatchEngine().run(job)
    finally:
        if old is None:
            del os.environ["LSPP_CONFIG_SOURCE"]
        else:
            os.environ["LSPP_CONFIG_SOURCE"] = old
    impact._write(job.directory / "process.json", result.model_dump(mode="json"))
    proc = result.data
    require(
        result.status == "unverified"
        and not result.error
        and proc["returncode"] == 0
        and proc["timed_out"] is proc["graphics"] is False
        and not proc["diagnostics"]
        and proc["argv"] == [str(job.executable), "c=" + str(job.cfile), "-nographics"]
        and Path(proc["configuration"]["source"]) == config
        and proc["configuration"]["source_sha256"] == digest(payload)
        and read(config) == payload,
        f"Native readback failed. Inspect {job.directory.name}/process.json",
    )
    return proc["capabilities"]["file_version"]


def observe(exe, output, main, hashes, requested, host):
    job = output / uuid.uuid4().hex
    job.mkdir()
    # 4.10 resolves relative includes against the process cwd. Open the reviewed tree there.
    stage = job
    (stage / "includes").mkdir(parents=True)
    for key, data in check_files(main.parent, hashes).items():
        (stage / key).write_bytes(data)
    scl = job / "read.scl"
    scl.write_bytes(SCL.encode("ascii"))
    cfile = job / "run.cfile"
    # LS-PrePost prefixes a temporary filename on this path. Use a simple job-relative output.
    code = [
        commands.open_model(main.name),
        commands.run_script(scl, "scl"),
        commands.save_keyword("numeric.k"),
        "exit",
    ]
    cfile.write_bytes(("\n".join(code) + "\n").encode("utf8"))
    check_files(stage, hashes)
    version = launch(BatchJob(exe, cfile, job, timeout=180, graphics=False))
    check_files(stage, hashes)
    check_files(main.parent, hashes)
    csv_data = read(job / "thickness.csv")
    counts = thickness(csv_data, host[1], requested)
    numeric = job / "numeric.k"
    export = read(numeric)
    inspected = fields(numeric, requested, exported=True)
    require(
        inspected == host and read(numeric) == export, "Native section cards or shell connectivity changed"
    )
    return dict(
        job_id=job.name,
        file_version=version,
        tree_files=hashes,
        numeric_sha256=digest(export),
        scl_sha256=digest(csv_data),
        shells=counts,
        parts=inspected[0],
    )


def edit(service, main, requested):
    ops = [dict(op="set_parameter", name=k, value=v) for k, v in zip(PARAMS, requested, strict=True)]
    result = JobResult.model_validate(service.edit_keywords(str(main), ops))
    d = result.data
    require(
        result.status == "succeeded"
        and not result.error
        and not d["new_dangling"]
        and d["modified_files"] == [str(main)]
        and len(d["changes"]) == 3
        and all(
            c["keyword"] == "*PARAMETER"
            and c["file"] == str(main)
            and c["line"] == 6
            and c["edit"] == i
            and c["exact"] is True
            for i, c in enumerate(d["changes"])
        ),
        "P02 edit failed",
    )
    target = service.settings.workspace / "jobs" / result.job_id / "deck" / main.name
    require(Path(d["main"]) == target, "Wrong P02 output")
    original = read(main)
    changed = read(target)
    verify_changes(original, changed, requested)
    hashes = {main.name: digest(changed), **INCLUDES}
    check_files(target.parent, hashes)
    require(
        len(result.artifacts) == 6
        and {Path(a.path): a.sha256 for a in result.artifacts}
        == {target.parent / k: v for k, v in hashes.items()},
        "Edited tree mismatch",
    )
    return target, result.job_id, hashes


def run(base, output, requests, exe=None):
    base, output = impact._local(base), impact._local(output)
    require(not output.is_relative_to(base), "Use a fresh output outside the input directory")
    check_files(base, {**SOURCE, **INCLUDES})
    plan = impact.impact(base, REGISTRY, TARGET)
    require(len(plan["affected"]) == plan["occurrences"] == 2, "Both roots must share the same properties")
    if exe:
        exe = impact._local(exe)
        caps = require_capability(exe, "batch")
        require(
            caps["version_source"] == "file_version_resource"
            and caps["version"] in ("4.10", "4.11", "4.12", "4.13"),
            "Unsupported executable",
        )
    output.mkdir(parents=True)
    impact._write(output / "impact.json", plan)
    service = Service(Settings(output / "work", exe, (base,), timeout=180))
    cases = {}
    for key, name in ROOTS.items():
        src = base / name
        old = ORIGINAL[key]
        new = requests[key]
        baseline = fields(src, old)
        case = dict(source=old, requested=new, host_before=baseline[0])
        cases[key] = case
        if exe:
            case["original"] = observe(exe, output, src, {name: SOURCE[name], **INCLUDES}, old, baseline)
        target, case["edit_job"], hashes = edit(service, src, new)
        edited = fields(target, new)
        require(edited[1] == baseline[1], "P02 changed shell connectivity")
        case["host_after"] = edited[0]
        (row,) = impact.impact(target.parent, [{"path": name, **EXPECT}], TARGET)["affected"]
        case["tree_sha256"] = row["tree_sha256"]
        if exe:
            case["before_save"] = observe(exe, output, target, hashes, new, edited)
            result = JobResult.model_validate(service.save_model(str(target), **EXPECT))
            impact._write(output / f"save-{key}.json", result.model_dump(mode="json"))
            case["save"] = impact._verify(service, target, result, row)
            saved = Path(result.data["main"])
            case["after_reopen"] = observe(exe, output, saved, hashes, new, edited)
            require(
                all(
                    case[k]["file_version"] == caps["file_version"]
                    for k in ("original", "before_save", "after_reopen")
                ),
                "Native version mismatch",
            )
            check_files(target.parent, hashes)
        check_files(base, {**SOURCE, **INCLUDES})
        impact._same_plan(plan, impact.impact(base, REGISTRY, TARGET))
        print(key, case["edit_job"], case.get("save", {}).get("save_job", "host"), flush=True)
    report = dict(status="verified" if exe else "host_only", units="mm", cases=cases)
    impact._write(output / ("verified.json" if exe else "host.json"), report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, required=True, help="Public rfsmodels plate folder")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--native-executable", type=Path)
    for key in ROOTS:
        parser.add_argument("--plate-" + key, nargs=3, metavar=("THK1", "THK2", "MAT"))
    args = parser.parse_args()
    requests = {k: values(k, getattr(args, "plate_" + k)) for k in ROOTS}
    print(run(args.base, args.output, requests, args.native_executable)["status"])


if __name__ == "__main__":
    main()
