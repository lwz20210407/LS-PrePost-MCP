"""Grade the four I09 host automations from disk, never from an agent's prose.

These operations still write legacy manifests. In particular parameterization
emits create_workflow, and a macro child must be prepared, never executed.
No workflow or calculation is re-run during scoring.
"""
from __future__ import annotations

import csv
import hashlib
import json
from datetime import datetime
from uuid import UUID

from .post_checks import _csv, _match, _require, _safe
from .scenario import sha256


def _json(path):
    def unique(pairs):
        value = dict(pairs)
        _require(len(value) == len(pairs), f"{path.name}: duplicate JSON key")
        return value

    result = json.loads(path.read_text(encoding="utf8"), object_pairs_hook=unique)
    json.dumps(result, allow_nan=False)
    return result


def _same(actual, expected, label):
    _require(actual == expected, f"{label} differs")
    _match(actual, expected, label)  # Also reject booleans substituted for 0 or 1.


def _fingerprint(record, path):
    _match(record, dict(path=str(path), size=path.stat().st_size, sha256=sha256(path)), path.name)


def _stamp(job, field):
    stamp = datetime.fromisoformat(job[field])
    _require(stamp.tzinfo is not None, f"{field} lacks timezone")
    return stamp


class _Jobs:
    """Validate names before traversal and bind each child to one current parent."""

    def __init__(self, workspace, allowed):
        self.root = workspace.root
        for name, digest in workspace.input_hashes.items():
            _require(sha256(_safe(self.root / name, self.root)) == digest, f"changed fixture {name}")
        self.jobs = {}
        self.seen = set()
        self.started = None
        for folder in _safe(self.root / "jobs", self.root).iterdir():
            _safe(folder, self.root)
            uid = folder.name
            _require(UUID(uid).hex == uid and UUID(uid).version == 4, "noncanonical job UUID")
            for path in folder.iterdir():
                _safe(path, self.root)
                _require(path.is_file() and path.stat().st_size <= 1024**2, "unexpected automation job file")
            job = _json(folder / "job.json")
            _require(job["job_id"] == uid and job["action"] in allowed, "unexpected operation or job UUID")
            self.jobs[uid] = job

    def latest(self, action):
        candidates = [job for job in self.jobs.values() if job["action"] == action]
        _require(bool(candidates), f"missing {action} job")
        # Choose before checking parameters/status. Do not fall back to a past successful attempt.
        newest = max(_stamp(j, "created_at") for j in candidates)
        job, = [j for j in candidates if _stamp(j, "created_at") == newest]
        self.started = newest
        return job

    def verify(self, job, action, artifacts, parent=None, extra=()):
        uid = job["job_id"]
        _require(uid not in self.seen, "reused workflow or child UUID")
        self.seen.add(uid)
        _same(job, self.jobs[uid], f"{action} embedded and on-disk jobs")
        folder = self.root / "jobs" / uid
        status = "prepared" if action == "prepare_native_program" else "succeeded"
        _match(job, dict(action=action, status=status, job_directory=str(folder)), action)
        _require(job.get("error") is None and "result" not in job and "checks" not in job, f"{action}: error or mixed contract")
        start, end = _stamp(job, "created_at"), _stamp(job, "finished_at")
        _require(start <= end, "invalid job interval")
        if action in ("run_workflow", "run_workflow_sweep"):
            _require(start <= _stamp(job, "started_at") <= end, "invalid workflow start")
        if parent:
            _require(_stamp(parent, "started_at") <= start <= end <= _stamp(parent, "finished_at"),
                     "child outside parent interval")
        _require({p.name for p in folder.iterdir()} == {"job.json", *artifacts, *extra},
                 f"{action}: unexpected or missing files")
        records = job["artifacts"]
        _require(len(records) == len(artifacts), f"{action}: wrong artifact count")
        for name, kind in artifacts.items():
            path = folder / name
            record, = [r for r in records if r["path"] == str(path)]
            _fingerprint(record, path)
            _match(record, dict(kind=kind, validated=True), name)
            if kind == "csv":
                _match(record, dict(row_count=3, nullable_columns=[]), name)
        return folder


def _workflow(jobs, job, path, parameters, observations=(), parent=None):
    folder = jobs.verify(job, "run_workflow", {n + ".json": "json" for n in ("steps", "outcomes", "gates")},
                         parent, extra=("definition.json", "preflight.json"))
    _same(job["parameters"], dict(path=str(path), parameters=parameters, session_id=None), "workflow arguments")
    definition = _json(path)
    _same(_json(folder / "definition.json"), definition, "frozen definition")
    data = job["data"]
    steps = definition["steps"]
    _match(data, dict(completed_steps=len(steps), attempted_steps=len(steps), skipped_steps=[],
                      failed_step=None, failure_phase=None, automatic_replay=False, automatic_rollback=False))
    for key in ("preflight", "steps", "outcomes", "gates"):
        _same(_json(folder / (key + ".json")), data[key], key)
        if key != "preflight":
            _require(set(data[key]) == {step["id"] for step in steps}, f"{key}: unexpected step IDs")
    plan = data["preflight"]
    _match(plan, dict(ready=True, status="ready", executed=False, errors=[], validation_scope="static_composition_only"))
    for i, (step, preview) in enumerate(zip(steps, plan["steps"], strict=True)):
        name, action = step["id"], step["action"]
        prepared = action == "prepare_native_program"
        _match(data["outcomes"][name], dict(action=action, execution_accepted=True, check_status="not_reported",
                                            stage="preparation" if prepared else "execution",
                                            execution_status="prepared" if prepared else "succeeded"))
        checks, predicates = [], []
        for check in step.get("checks", []):
            limit = parameters[check["value"]["$param"]]
            checks.append({**check, "value": limit})
            predicates.append(dict(path=check["path"], operator=check["operator"], expected=limit,
                                   observed=observations[i], passed=True))
        _match(preview, dict(id=name, action=action, method=action, route="service", quality_policy="auto",
                             dependencies=["impulse"] if name == "verify" else [], resolved_checks=checks,
                             automatic_quality_verdict=False))
        deferred = [dict(argument_path=["path"], source_step="impulse", binding={"$artifact": "impulse", "index": 0})]
        _same(preview["deferred_bindings"], deferred if name == "verify" else [], f"{name} bindings")
        _same(data["gates"][name], dict(passed=True, quality_policy="auto", quality_required=False,
                                        quality_verdict="not_reported", checks=predicates, reasons=[],
                                        report_only=False), f"{name} gate")
    return data


def _macro(jobs, parameters):
    job = jobs.latest("run_workflow")
    data = _workflow(jobs, job, jobs.root / "auto_prepare.json", parameters)
    child = data["steps"]["preview"]
    folder = jobs.verify(child, "prepare_native_program", {"program.cfile": "text", "source.mac": "text",
                         "bound.mac": "text"}, job, extra=("contract.json",))
    source = jobs.root / "auto_pick.mac"
    _fingerprint(child["source"], source)
    original = source.read_text(encoding="utf8")
    a, b = parameters["first"], parameters["second"]
    ids = {"N1": a, "N10": b}
    _same(child["parameters"], dict(language="cfile", parameters=ids), "macro parameters")
    header = f"parameter N1 {a}\nparameter N10 {b}\ngenselect clear\ngenselect target node\n"
    lines = "genselect node add node &N1(n)\ngenselect node add node &N10(n)\n"
    bound = "*macro begin select_pair\n" + header + lines + "*macro end\n"
    rendered = header + f"genselect node add node {a}\ngenselect node add node {b}\n"
    for name, text in (("source.mac", original), ("bound.mac", bound), ("program.cfile", rendered)):
        _require((folder / name).read_text(encoding="utf8") == text, f"{name}: macro content differs")
    contract = _json(folder / "contract.json")
    digest = hashlib.sha256(rendered.encode("ascii")).hexdigest()
    _require(sha256(folder / "program.cfile") == digest, "program bytes differ")
    _same(child["data"], {**contract, "rendered_source": rendered}, "macro contract")
    macro = contract["native_macro"]
    _same(contract, dict(program="program.cfile", language="cfile", source_sha256=digest, sha256=digest,
                         outputs=[], dependencies=[], script_references={"program.cfile": []}, expected_counts={},
                         native_macro=macro), "prepared bundle")
    _same(macro["parameters"], ids, "macro parameter bindings")
    _same(macro["pick_domains"], dict(N1="node", N10="node"), "pick domains")
    _match(macro, dict(name="select_pair", available_macros=["inspect_one", "select_pair"],
                       first_line=6, last_line=13, source_text_sha256=hashlib.sha256(original.encode()).hexdigest()))


def _recording(jobs, parameters):
    job = jobs.latest("create_workflow")
    folder = jobs.verify(job, "create_workflow", {"workflow.json": "json"})
    expected = _json(jobs.root / "auto_recording.json")
    expected["defaults"].update(parameters)
    step, = expected["steps"]
    step["arguments"]["thresholds"]["warpage"] = {"$param": "warp_deg"}
    step["checks"][1]["value"] = {"$param": "max_failed"}
    _same(job["parameters"], {"name": expected["name"]}, "workflow name")
    _match(job["data"], {"step_count": 1})
    _same(_json(folder / "workflow.json"), expected, "recording, defaults, review blockers or bindings")


def _impulse(jobs, parameters, observations, curve):
    job = jobs.latest("run_workflow")
    data = _workflow(jobs, job, jobs.root / "auto_impulse.json", parameters, observations)
    source = jobs.root / "post_force.csv"
    for i, (step, operation, units) in enumerate((("impulse", "integrate", "N"), ("verify", "summary", "N*s"))):
        child = data["steps"][step]
        folder = jobs.verify(child, "process_curve", {"curve.csv": "csv"}, job)
        record, = child["inputs"]
        _fingerprint(record, source)
        _same(child["parameters"], dict(operation=operation, units=units, time_column=1, value_column=2,
                                         delimiter="comma", skip_rows=1), f"{step} parameters")
        _match(child["data"], dict(operation=operation, input_units=units, output_units="N * time" if not i else units,
                                   summary=dict(maximum=observations[i], time_at_maximum=2, minimum=0,
                                                duration=2, integral=[3.5, 2.75][i])))
        source = folder / "curve.csv"
        _csv(source, ["time", "value"], curve)


def _tensile(jobs, parameters, work_J):
    job = jobs.latest("run_workflow_sweep")
    folder = jobs.verify(job, "run_workflow_sweep", {"workflow.json": "json", "preflight.json": "json",
                         "cases.json": "json", "summary.csv": "case_summary_csv"})
    recipe = jobs.root / "auto_tensile.json"
    frozen = folder / "workflow.json"
    _same(_json(frozen), _json(recipe), "sweep workflow")
    outputs = {key: dict(step_id="coupon", path=["data", field])
               for key, field in (("peak_MPa", "peak_engineering_stress_MPa"), ("work_J", "work_J"))}
    cases = [dict(id=name, parameters=dict(area=area, gauge=gauge)) for name, (area, gauge, _) in parameters.items()]
    _same(job["parameters"], dict(path=str(recipe), cases=cases, outputs=outputs, session_id=None), "sweep parameters")
    rows = _json(folder / "cases.json")
    _same(job["data"], dict(cases=rows, completed_cases=len(cases), skipped_cases=[],
                            automatic_retry=False, automatic_rollback=False), "sweep status")
    with (folder / "summary.csv").open(encoding="utf8", newline="") as stream:
        header, *table = csv.reader(stream)
    keys = list(job["parameters"]["outputs"])
    fields = ["case_id", "status", "completed_steps", "job_id", "job_directory"]
    _require(header == fields + ["parameters"] + ["output." + k for k in keys], "summary columns differ")
    previews = _json(folder / "preflight.json")
    for spec, submitted, row, line, plan in zip(cases, job["parameters"]["cases"], rows, table, previews, strict=True):
        name = spec["id"]
        area, gauge, peak = parameters[name]
        child = jobs.jobs[row["job_id"]]
        data = _workflow(jobs, child, frozen, spec["parameters"], parent=job)
        _same(plan, data["preflight"], f"{name} preflight")
        expected = dict(peak_MPa=peak, work_J=work_J)
        _same(row, dict(case_id=name, status="succeeded", completed_steps=1, job_id=child["job_id"],
                        job_directory=child["job_directory"], parameters=spec["parameters"], outputs=expected), f"{name} case")
        _require(len(line) == len(header), f"{name} summary width")
        _require(line[:len(fields)] == [str(row[k]) for k in fields], f"{name} summary identity")
        # Preserve integer vs float spelling from the already checked request. Reject duplicate JSON keys.
        cell = json.dumps(submitted["parameters"], sort_keys=True, separators=(",", ":"), allow_nan=False)
        _require(line[len(fields)] == cell, f"{name} summary parameters")
        _match([float(x) for x in line[len(fields) + 1:]], [expected[k] for k in keys], f"{name} summary")
        leaf = data["steps"]["coupon"]
        leaf_dir = jobs.verify(leaf, "build_tensile_curves", {"tensile.csv": "csv"}, child)
        for source, fixture in zip(leaf["inputs"], ["post_force.csv", "post_displacement.csv"], strict=True):
            _fingerprint(source, jobs.root / fixture)
        _same(leaf["parameters"], dict(units="kN;mm;s", area=area, gauge_length=gauge, force_sign=1,
                                       displacement_sign=1, true_conversion=False), f"{name} coupon parameters")
        _match(leaf["data"], dict(force_unit="N", displacement_unit="mm", stress_unit="MPa", time_unit="s",
                                  relative_displacement=False, assumptions=[], row_count=3, peak_force_N=3000,
                                  peak_engineering_stress_MPa=peak, work_N_mm=3500, work_J=work_J))
        columns = ["time", "force_N", "displacement_mm", "engineering_strain", "engineering_stress_MPa", "work_N_mm"]
        _csv(leaf_dir / "tensile.csv", columns, [[0] * 6, [1, 2000, 1, 1 / gauge, 2000 / area, 1000],
                                                [2, 3000, 2, 2 / gauge, 3000 / area, 3500]])


def automation_artifacts(ctx, study, parameters, **expected):
    scorer, actions = {
        "macro": (_macro, {"run_workflow", "prepare_native_program"}),
        "recording": (_recording, {"create_workflow"}),
        "impulse": (_impulse, {"run_workflow", "process_curve"}),
        "tensile": (_tensile, {"run_workflow_sweep", "run_workflow", "build_tensile_curves"}),
    }[study]
    jobs = _Jobs(ctx.workspace, actions)
    scorer(jobs, parameters, **expected)
    for uid in jobs.jobs.keys() - jobs.seen:
        _require(_stamp(jobs.jobs[uid], "finished_at") <= jobs.started,
                 "unaccounted job during or after the latest requested workflow")
    return True, f"{study}: checked {len(jobs.seen)} linked jobs, immutable inputs and complete disk artifacts"
