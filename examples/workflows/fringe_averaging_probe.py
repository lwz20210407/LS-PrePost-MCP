"""Opt-in UQPy display probe. Export raw shell values, then issue one native display request.

This does not certify the requested averaging mode. Use fringe_averaging on probe.json.
"""
import argparse
import hashlib
import json
from pathlib import Path

from examples.workflows.fringe_averaging import averaging_program
from examples.workflows.solid_fringe import OUTPUTS, artifact_paths, digest, require
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.domain.model.access import root_guard
from ls_prepost_mcp.domain.results.family import plan_family, reading_family
from ls_prepost_mcp.gui_fringe import parse_field
from ls_prepost_mcp.native import commands as nc
from ls_prepost_mcp.service import Service

FAMILY = "10b4e81797195c6893af986775677718362f083d8fd14429a24a475840c243f8"


def prepare(source, averaging, avg_opt=0, legacy_spelling=False):
    plan = plan_family(source, guard=root_guard((source.absolute().parent,)))
    snapshot = plan.capture()
    records = sorted((Path(r["path"]).name, r["sha256"]) for r in snapshot.records)
    fingerprint = hashlib.sha256("".join(f"{k}\t{v}\n" for k, v in records).encode()).hexdigest()
    require(fingerprint == FAMILY, "Expected the published UQPy result family")
    with reading_family(source, snapshot=snapshot) as reader:
        db = reader.open(state_array_filter=["timesteps", "element_shell_stress", "element_shell_is_alive"])
        a = {str(getattr(k, "value", k)): v for k, v in db.arrays.items()}
        require(a["element_shell_stress"].shape == (40, 75, 3, 6) and (a["element_shell_is_alive"][39] > 0).all(),
                "Expected 75 live shells with three stored points")
        time = float(a["timesteps"][39])
        raw = {int(k): float(v) for k, v in zip(a["element_shell_ids"],
                                                  a["element_shell_stress"][39, :, 0, 1], strict=True)}
    bounds = [min(raw.values()), max(raw.values())]
    scl, commands = averaging_program(40, time, bounds, "stress_y", "mid", 1, averaging,
                                      avg_opt=avg_opt, legacy_spelling=legacy_spelling)
    return snapshot, raw, time, scl, commands


def run(source, averaging, output, native_executable, avg_opt=0, legacy_spelling=False):
    snapshot, raw, time, scl, commands = prepare(source, averaging, avg_opt, legacy_spelling)
    source, output, exe = source.resolve(strict=True), output.resolve(), native_executable.resolve(strict=True)
    require(not output.is_relative_to(source.parent), "Use a fresh external output directory")
    output.mkdir(parents=True, exist_ok=False)
    script = output / "field.scl"
    nc.write_scl(script, scl)
    work = output / "work"
    service = Service(Settings(work, exe, allowed_roots=(source.parent, output)))
    job = JobResult.model_validate(service.run_script(
        "cfile", commands, model=str(source), file_type="d3plot",
        dependencies=[dict(name=script.name, path=str(script))],
        outputs=[dict(name=name, kind=kind) for name, kind in OUTPUTS.items()]))
    files = artifact_paths(job, work, OUTPUTS)
    folder = files["fringe.png"].parent
    record = json.loads((folder / "job.json").read_bytes())
    proc = record["process"]
    require(record["status"] == "succeeded" and record["job_id"] == job.job_id
            and Path(proc["argv"][0]).resolve(strict=True) == exe and proc["graphics"] is False
            and proc["returncode"] == 0 and not proc["diagnostics"] and not proc["timed_out"]
            and proc["argv"][1:] == [f"c={folder / 'commands.cfile'}", "-nographics"]
            and job.data["rendered_source"] == commands and (folder / "field.scl").read_text(encoding="utf8") == scl,
            "Unexpected headless run")
    require((folder / "commands.cfile").read_text(encoding="utf8").splitlines()
            == ["new", 'openc d3plot "d3plot"', *commands.splitlines(), 'runscript "complete.scl"', "exit"],
            "Wrong C-file")
    rows, total = parse_field(files["native.csv"], files["field-ready.txt"], "shell", "stress_y",
                              40, time, range(1, 2_000_000_001))
    require(total == 75 and {r[2]: r[4] for r in rows} == raw, "Raw shell array differs")
    snapshot.verify()
    artifact_paths(job, work, OUTPUTS)
    report = dict(status="raw_verified", avg_opt=avg_opt, averaging=averaging, legacy_spelling=legacy_spelling,
                  source_sha256=FAMILY,
                  job_id=job.job_id, file_version=proc["capabilities"]["file_version"], quantity="stress_y",
                  state=40, time=time, range=[min(raw.values()), max(raw.values())], layer="mid", stored_point=1,
                  hashes={k: digest(p) for k, p in files.items()})
    (output / "probe.json").write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--averaging", choices=("none", "nodal", "minmax", "default"), required=True)
    parser.add_argument("--avg-opt", type=int, choices=(0, 1), default=0)
    parser.add_argument("--legacy-spelling", action="store_true",
                        help="Negative control only. Replay the ineffective avgfrng nodal command.")
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--native-executable", type=Path, required=True)
    print(json.dumps(run(**vars(parser.parse_args())), indent=2, allow_nan=False))
