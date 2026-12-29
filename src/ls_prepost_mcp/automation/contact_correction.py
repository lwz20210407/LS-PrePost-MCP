"""One explicit, reversible translation of an isolated solid contact side."""

import hashlib
import math
import shutil
import uuid
from pathlib import Path

import numpy as np

from ..core.contracts import Artifact, CheckResult, JobResult
from ..domain.model import KeywordDeck, SourceFile, geometry
from ..domain.model import contact as contact_geometry
from ..jobs import atomic_json, fingerprint, now
from . import contact_check, native_contact_audit


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _options(edit):
    _require(set(edit) in ({"op", "part_id", "translate", "tolerance"},
                           {"op", "part_id", "translate", "tolerance", "native_contact"})
             and edit["op"] == "correct_contact", "Specify part_id, translate and tolerance for correct_contact")
    part, delta, tolerance = edit["part_id"], edit["translate"], edit["tolerance"]
    native = edit.get("native_contact", False)
    _require(type(part) is int and part > 0 and type(native) is bool, "Invalid Part ID or native_contact flag")
    _require(isinstance(delta, list) and len(delta) == 3 and all(type(v) in (int, float)
             and math.isfinite(v) for v in [*delta, tolerance]) and 0 <= tolerance < max(map(abs, delta)),
             "Expected three finite translations and a smaller, nonnegative coordinate tolerance")
    return part, delta, tolerance, native


def _read(service, path, part):
    identity = fingerprint(path)
    recipe, sides = native_contact_audit._request(service, path, identity)
    _require(set(sides) == {"slave_part", "master_part"} and sides["slave_part"] == part
             and sides["master_part"] != part, "Select side A of one part-to-part solid contact")
    with service._guard():
        deck = KeywordDeck(SourceFile.read(path), [], max_files=1, network=False, max_references=0)
        _require(hashlib.sha256(deck.main.original).hexdigest() == identity["sha256"] and not deck.warnings
                 and not deck.references(True).dangling(), "Unresolved reference or input changed")
        _require(all(block.name == "*ELEMENT_SOLID" for block in deck.blocks("*ELEMENT_*")),
                 "Correction only supports plain solid elements")
        _require(not deck.blocks("*CONSTRAINED_*"), "Part isolation cannot be verified with constrained motions")
        contact_check._model_contact(deck, contact_check.FAMILIES[recipe], part, sides["master_part"],
                                     allow_trailing_defaults=True)
        ids, xyz = geometry.nodes(deck)
        eids, parts, cells = geometry.elements(deck, "*ELEMENT_SOLID", 8)
        _require(len(set(ids)) == len(ids) and len(set(eids)) == len(eids) and np.isfinite(xyz).all()
                 and np.isin(cells, ids).all() and part in parts and sides["master_part"] in parts,
                 "Expected unique IDs, valid connectivity and two solid contact sides")
        moving = np.unique(cells[parts == part])
        _require(not np.isin(moving, cells[parts != part]).any(), "Part shares nodes with another body")
        mask = np.isin(ids, moving)
    return identity, recipe, sides, (ids, eids, parts, cells, mask), xyz


def _direction(deck, slave, master):
    result = contact_geometry.check_penetration(
        deck, slave, master, budget=contact_geometry.GeometryBudget(contact_geometry.HARD_LIMITS),
        exclude_outside_bounds=True,
    )
    coverage, count = result["coverage"], result["penetrating"]
    total, searched = coverage["slave_nodes"], coverage["nearest_feature_evaluated"]
    outside = coverage.get("separated_by_bounds", 0)
    _require(type(count) is int and 0 <= count <= searched and coverage["unsearched_slave_nodes"] == 0
             and searched + outside == total and total > 0, "Incomplete directional contact search")
    return dict(count=count, searched=searched, outside=outside, total=total, max_depth=result["max_depth"])


def _verify_vectors(service, job, deck, a, b):
    """Read every bound vector from the dump, even when the inline preview is shorter."""
    report = job.data["contact_check"]
    count = report["native_count"]
    _require(type(count) is int and count >= 0 and report["nodes_truncated"] is (count > contact_check.INLINE)
             and len(report["nodes"]) == min(count, contact_check.INLINE), "Invalid contact preview")
    if not count:
        _require(not job.artifacts and report["side_counts"] == {"A": 0, "B": 0}, "Unexpected nodal dump")
        return
    _require(len(job.artifacts) == 1 and len(report["passes"]) == 2, "Missing penetration dump")
    artifact = job.artifacts[0]
    receipt = report["passes"][-1]
    path = service.jobs.root / job.job_id / contact_check.REPORT
    _require(receipt["job_id"] == job.job_id and receipt["count"] == count
             and receipt["max_depth"] == report["max_depth"] and artifact.verification == "verified"
             and artifact.kind == "text" and Path(artifact.path) == path and path.resolve(strict=True) == path
             and path.stat().st_nlink == 1, "Unbound penetration dump")
    raw = contact_check._read(path, contact_check.MAX_RESULT)
    _require(hashlib.sha256(raw).hexdigest() == artifact.sha256 and len(raw) == artifact.size_bytes,
             "Penetration dump changed")
    from ..domain.model.basic_elements import named_elements_available, read_standard_elements

    # Verifying the dump only requires connectivity. Do not recover from a
    # failed named layout by interpreting the same bytes a second way.
    reader = geometry.elements if named_elements_available() else read_standard_elements
    _, parts, cells = reader(deck, "*ELEMENT_SOLID", 8)
    side_a, side_b = (set(cells[parts == side["parts"][0]].ravel().tolist()) for side in (a, b))
    block, = deck.blocks("*CONTACT_*")
    plan = contact_check.Input(path, {}, {}, block.name, side_a, side_b, {}, [])
    # The second pass must use the same printed precision as the native log parser.
    rows = contact_check.parse_vectors(raw.decode("ascii"), plan, count, report["max_depth"],
                                       peak_token=receipt.get("peak_token"))
    n_a = sum(row["side"] == "A" for row in rows)
    _require(report["nodes"] == rows[:contact_check.INLINE]
             and report["side_counts"] == {"A": n_a, "B": count - n_a}, "Mismatched contact dump")


def _inspect(service, path, ident, recipe, sides, native, output):
    job = JobResult.model_validate(service.check_model(str(path), contact_geometry={"tolerance": 0.},
                                                       native_contact=native))
    atomic_json(output, job.model_dump(mode="json"))
    _require(job.execution_accepted and job.operation == "check_model" and job.data["read_only"]
             and fingerprint(path) == ident, "Contact inspection failed or input changed")
    # Contact findings themselves are expected before translation. Check the
    # structural audit separately, even when a near-field search was partial.
    refs, quality = job.data["references"], job.data["quality"]
    _require(job.data["mesh_checked"] is True and job.data["errors"] == [] and job.data["unchecked"] == []
             and refs["unverified"] == [] and refs["unverified_kinds"] == []
             and not refs["unchecked_blocks"] and not quality["unchecked_mesh_blocks"]
             and quality["quality_coverage"]["complete"] is True and quality["ok"] is True,
             "Model contains errors or incomplete mesh or reference checks")
    geo = job.data["contact_geometry"]
    _require(geo["coverage"]["total_contacts"] == 1, "Expected one contact geometry result")
    evaluated, unchecked = geo["evaluated"], geo["not_checked"]
    _require(len(evaluated) == 1 and not unchecked and geo["coverage"]["complete"]
             or not evaluated and len(unchecked) == 1 and not geo["coverage"]["complete"]
             and unchecked[0].get("reason") == "near-field search coverage is incomplete",
             "Contact geometry was not evaluated")
    a, b = ({"parts": [sides[key]]} for key in ("slave_part", "master_part"))
    with service._guard(), np.errstate(over="raise", invalid="raise", divide="raise"):
        deck = KeywordDeck(SourceFile.read(path), [], max_files=1, network=False, max_references=0)
        _require(hashlib.sha256(deck.main.original).hexdigest() == ident["sha256"], "Changed contact input")
        forward = _direction(deck, a, b)
        reverse = _direction(deck, b, a)
        if native:
            _verify_vectors(service, job, deck, a, b)
    if evaluated:
        row = evaluated[0]
        _require(row["slave"] == a and row["master"] == b and row["penetrating"] == forward["count"],
                 "Unverified contact sides or mismatched forward count")
    else:
        _require(unchecked[0]["partial_penetrating"] == forward["count"]
                 and unchecked[0]["coverage"]["unsearched_slave_nodes"] == forward["outside"],
                 "Could not account for unsearched contact nodes")
    _require(fingerprint(path) == ident, "Changed contact input")
    report = dict(model_sha256=ident["sha256"], host_a_to_b=forward["count"], host_b_to_a=reverse["count"],
                  directions=dict(a_to_b=forward, b_to_a=reverse), report=str(output),
                  report_sha256=hashlib.sha256(output.read_bytes()).hexdigest())
    if native:
        contact = job.data["contact_check"]
        n = contact["native_count"]
        _require(type(n) is int and n >= 0 and contact["model_sha256"] == ident["sha256"]
                 and contact["read_only"] and not contact["repair_performed"] and not contact["solver_validated"]
                 and sum(contact["side_counts"].values()) == n and len(contact["passes"]) == 1 + int(n > 0)
                 and job.data["recipe"]["id"] == recipe and job.data["recipe"]["parameters"] == sides,
                 "Unverified native Contact Check")
        report.update(native_count=n, native_jobs=[p["job_id"] for p in contact["passes"]],
                      max_depth=contact["max_depth"], file_version=contact["file_version"])
    return report


def correct(service, model, edit):
    """Keep original bytes, write a candidate, verify displacement, then repeat the requested check."""
    info = {}
    directory = None
    job_id = uuid.uuid4().hex
    created_at = now()
    try:
        part, vector, tolerance, native = _options(edit)
        source = service._input(model)
        original, recipe, sides, topology, xyz = _read(service, source, part)
        raw = source.read_bytes()
        _require(hashlib.sha256(raw).hexdigest() == original["sha256"], "Contact source changed")
        target_dir = service.jobs.root / job_id
        _require(target_dir == target_dir.resolve(), "Expected an owned job directory")
        target_dir.mkdir(parents=True)
        directory = target_dir
        backup = directory / "before.k"
        with backup.open("xb") as stream:
            stream.write(raw)
        saved = fingerprint(backup)
        info = dict(original=str(source), backup=str(backup), source_sha256=original["sha256"],
                    part_id=part, translate=vector, tolerance=tolerance, native_contact=native,
                    solver_validated=False)

        def verify_originals():
            _require(fingerprint(source) == original and fingerprint(backup) == saved
                     and saved["sha256"] == original["sha256"] and backup.stat().st_nlink == 1
                     and backup.resolve(strict=True) == backup, "Source or pre-correction backup changed")

        verify_originals()
        before = _inspect(service, backup, saved, recipe, sides, native, directory / "before.json")
        info["before"] = before
        verify_originals()
        _require(before.get("native_count", before["host_a_to_b"] + before["host_b_to_a"]) > 0, "No initial penetration to correct")
        mask = topology[-1]
        expected = xyz[mask] + vector
        _require(np.isfinite(expected).all() and np.any(expected != xyz[mask], axis=1).all(),
                 "Translation is below coordinate precision or outside the numeric range")
        move = dict(op="transform_nodes", translate=vector, selector=dict(
            entity_type="node", predicate=dict(kind="parts", ids=[part])))
        changed = JobResult.model_validate(service.mesh_ops(str(backup), [move]))
        verify_originals()
        _require(changed.operation == "mesh_ops" and changed.execution_accepted and changed.check_status == "passed",
                 "Candidate translation was not verified")
        artifact, = changed.artifacts
        translated = service._input(changed.data["main"])
        _require(artifact.verification == "verified" and artifact.kind == "keyword" and Path(artifact.path) == translated
                 and translated.is_relative_to(service.jobs.root / changed.job_id / "deck")
                 and translated.stat().st_nlink == 1, "Unexpected translated deck")
        child = fingerprint(translated)
        _require(child["sha256"] == artifact.sha256 and child["size"] == artifact.size_bytes,
                 "Translated deck no longer matches the edit job")
        # mesh_ops preserves the input basename. Leave that child job and its
        # manifest intact, and inspect the actual after.k returned to the caller.
        candidate = directory / "after.k"
        with translated.open("rb") as stream, candidate.open("xb") as out:
            shutil.copyfileobj(stream, out)
        _require(candidate.resolve(strict=True) == candidate and candidate.stat().st_nlink == 1,
                 "Expected an independent post-correction deck")
        updated, target, contact, after_topology, coords = _read(service, candidate, part)
        _require(target == recipe and sides == contact and updated["sha256"] == artifact.sha256
                 and updated["size"] == artifact.size_bytes
                 and all(np.array_equal(a, b) for a, b in zip(topology, after_topology, strict=True)),
                 "Contact identity or connectivity changed")
        _require(np.any(coords[mask] != xyz[mask], axis=1).all(),
                 "Translation is below the saved coordinate precision")
        error = float(np.abs((coords[mask] - xyz[mask]) - vector).max())
        _require(math.isfinite(error) and error <= tolerance and np.array_equal(coords[~mask], xyz[~mask]),
                 "Candidate coordinates differ from the requested rigid translation")
        after = _inspect(service, candidate, updated, recipe, sides, native, directory / "after.json")
        verify_originals()
        _require(fingerprint(translated) == child and translated.resolve(strict=True) == translated
                 and translated.stat().st_nlink == 1 and fingerprint(candidate) == updated
                 and candidate.resolve(strict=True) == candidate and candidate.stat().st_nlink == 1,
                 "Translated deck or post-correction output changed")
        if native:
            jobs = before["native_jobs"] + after["native_jobs"]
            _require(len(set(jobs)) == len(jobs) and before["file_version"] == after["file_version"],
                     "Reused native job or changed build")
        clear = after["host_a_to_b"] == after["host_b_to_a"] == after.get("native_count", 0) == 0
        info.update(after=after, main=str(candidate), edit_job=changed.job_id, moved_nodes=int(mask.sum()),
                    max_coordinate_error=error, remaining_penetration=not clear)
        backup_file = Artifact(path=str(backup), kind="keyword", sha256=saved["sha256"],
                               size_bytes=saved["size"], verification="verified", metadata=dict(role="before"))
        after_file = Artifact(path=str(candidate), kind="keyword", sha256=updated["sha256"],
                              size_bytes=updated["size"], verification="verified",
                              metadata={**artifact.metadata, "role": "after"})
        result = JobResult(operation="mesh_ops", status="succeeded", job_id=job_id, data=info,
                           backend="keyword-engine+lsprepost" if native else "keyword-engine",
                           artifacts=(backup_file, after_file), checks=(
                               CheckResult(name="source_and_backup", status="passed"),
                               CheckResult(name="rigid_translation", status="passed"),
                               CheckResult(name="initial_penetrations", status="passed" if clear else "failed",
                                           required=False)),
                           scope="One isolated solid part. Host checks cover both directions. No solver verdict.")
    except (ValueError, OSError, LookupError, TypeError, ArithmeticError, RecursionError) as exc:
        result = JobResult(operation="mesh_ops", status="failed", job_id=job_id if directory else None,
                           data=info, error=dict(type=type(exc).__name__, message=str(exc) or type(exc).__name__))
    payload = result.model_dump(mode="json")
    if directory is not None and directory.resolve() == directory and directory.is_dir():
        atomic_json(directory / "job.json", dict(job_id=job_id, action="correct_contact", created_at=created_at,
                                                 status=result.status, result=payload))
    return payload
