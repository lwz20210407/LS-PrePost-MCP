"""Q02. Reconcile disjoint, already recorded Q03 shell samples on one complete live Part.

No native launch, no rendering and no reuse on a different frame. See shell_layer_samples.md.
"""

import argparse
import json
import re
from pathlib import Path

import numpy as np

from examples.workflows import tensor_sampling as tensor
from examples.workflows.feature_angle import check_faces
from examples.workflows.layer_evidence import family_sha256
from examples.workflows.paired_identify import declaration
from examples.workflows.shell_layer_fringe import checked_job
from ls_prepost_mcp import fringe_sampling as product
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.domain.model import KeywordDeck
from ls_prepost_mcp.domain.model._identity import exact_integer
from ls_prepost_mcp.domain.model.access import confined, root_guard
from ls_prepost_mcp.domain.model.shell_propagation import validate_linear_shells
from ls_prepost_mcp.domain.results.family import plan_family, reading_family
from ls_prepost_mcp.domain.results.physical import reject_adaptive_family
from ls_prepost_mcp.fringe_validation import digest, require
from ls_prepost_mcp.paired_sets import _match_reference_mesh
from ls_prepost_mcp.result_entities import result_geometry
from ls_prepost_mcp.result_validity import PhysicalValidity, validity_scope

SURFACES = {"top": "outer", "middle": "mid", "bottom": "inner"}
FRAME = "native DataCenter component frame; no coordinate transformation"


def reconcile(chosen, samples):
    """Intersect per-sample matches, then independently require a unique full-Part product match."""
    require(len(samples) >= 2 and 4 <= chosen.stored.shape[1] <= 99, "Need independent multi-point samples")
    complete = {layer: np.empty((len(chosen.ids), 6)) for layer in tensor.LAYERS}
    common = {layer: set(range(1, chosen.stored.shape[1] + 1)) for layer in tensor.LAYERS}
    coverage = set()
    diagnostics = []
    for ids, observations in samples:
        at = tensor.lookup(chosen.ids, ids)
        require(coverage.isdisjoint(ids), "Overlapping shell samples")
        coverage.update(ids)
        require(observations.keys() == complete.keys(), "Expected exactly outer, mid and inner")
        local = {}
        for layer, values in observations.items():
            proof = tensor.candidates(chosen.stored[at], values)
            common[layer].intersection_update(proof["matches"])
            require(common[layer], f"No consistent {layer} point across samples")
            complete[layer][at] = values
            local[layer] = proof
        diagnostics.append(dict(selected_user_ids=ids, comparisons=local))
    require(coverage == set(chosen.ids), "Samples must cover every live shell of this Part")
    # Never eliminate a tied candidate just because another selector used that point.
    mapping = tensor.resolve([dict(selector=k, matches=sorted(v)) for k, v in common.items()])
    full = {layer: product.match(chosen.stored, values) for layer, values in complete.items()}
    require(all(full[k]["point"] == v for k, v in mapping.items()), "Full-Part match differs")
    return dict(mapping=mapping, samples=diagnostics, full_part=full)


def _scope(deck, db, state, part_id):
    header = db.header
    require(
        header.has_numbering_section
        and header.has_element_deletion_data
        and not header.n_adapted_element_pairs
        and not header.has_shell_four_inplane_gauss_points,
        "Requires explicit numbering, deletion flags and ordinary single-mesh shell points",
    )
    arrays, nodes, xyz, parts, _, tables = result_geometry(db, "reference")
    validate_linear_shells(deck, "Shell sampling")
    mesh = _match_reference_mesh(deck, arrays, nodes, parts, tables)
    times = arrays["timesteps"]
    require(type(state) is int and 1 <= state <= len(times), "Expected a saved 1-based state")
    time = float(times[state - 1])
    other = np.delete(times.astype(float), state - 1)
    require(np.all(np.abs(other - time) > 1e-6 * (np.abs(other) + abs(time))), "Ambiguous state times")
    chosen = product.selection(arrays, state, time, part_id)
    cards = declaration(deck, "shell", part_id)
    ((section, _),) = deck.find("*SECTION_SHELL", secid=cards["section"]["id"])
    count = chosen.stored.shape[1]
    nip = exact_integer(deck.get(section, "nip").value, "NIP")
    require(4 <= count == header.n_shell_tshell_layers == nip, "NIP/header/stored point count mismatch")
    extents = deck.blocks("*DATABASE_EXTENT_BINARY")
    require(len(extents) == 1, "Expected one *DATABASE_EXTENT_BINARY with explicit MAXINT")
    (extent,) = extents
    require(
        exact_integer(deck.get(extent, "maxint").value, "MAXINT") == count,
        "Expected explicit MAXINT equal to the stored point count",
    )
    eids, owners, conn = tables["shell"]
    faces = dict(zip(eids[owners == part_id].tolist(), conn[owners == part_id].tolist(), strict=True))
    edges = check_faces(faces, dict(zip(nodes.tolist(), xyz, strict=True)))
    require(
        all(len(pair) == 1 or pair[0][1] != pair[1][1] for pair in edges.values()),
        "Inconsistent shell winding within this Part",
    )
    validity = PhysicalValidity(
        "shell",
        eids,
        arrays["element_shell_is_alive"][state - 1 : state],
        {state: 0},
        times[state - 1 : state],
    )
    scope = dict(
        family="shell",
        quantity="stress",
        components=list(tensor.STRESS),
        units=tensor.UNITS,
        coordinate_system="as stored",
        part_id=part_id,
        state=state,
        time=time,
        stored_points=count,
        active=len(chosen.ids),
        entities=len(chosen.population),
        excluded=len(chosen.population) - len(chosen.ids),
    )
    return chosen, validity, scope, dict(mesh=mesh, declarations=cards, nip=nip, maxint=count)


def _sample(root, chosen, validity, scope, snapshot, binary, version, jobs):
    path = root / "comparison.json"
    require(path.resolve(strict=True) == path, "Redirected comparison")
    checksum = digest(path)
    report = json.loads(path.read_bytes())
    require(
        all(type(report[k]) is type(v) and report[k] == v for k, v in scope.items()),
        "Wrong result family, frame, Part, units, coordinate system or mask",
    )
    ids = report["selected_user_ids"]
    at = tensor.lookup(chosen.ids, ids)
    state = scope["state"]
    sample = product.Selection(ids, chosen.population, chosen.stored[at], validity.describe(ids, [state]))
    items = report["native"]
    selectors = [item["selector"] for item in items]
    require(
        selectors == report["requested_selectors"] and sorted(selectors) == sorted(tensor.LAYERS),
        "Need all three distinct native selectors",
    )
    observed, receipts = {}, {}
    for item in items:
        layer, ident = item["selector"], item["job_id"]
        folder, job = checked_job(root / "work", ident)
        require(
            ident not in jobs and job["action"] == "extract_native_fields" and item["version"] == version,
            "Reused job, wrong action or mixed build",
        )
        jobs.add(ident)
        require(
            all(type(uid) is int for uid in job["parameters"]["entity_ids"])
            and all(type(s) is int for s in job["parameters"]["states"]),
            "Non-integer job IDs or states",
        )
        reject_adaptive_family(folder / "d3plot")
        engine = JobResult.model_validate(job["engine_result"])
        require(
            engine.operation == job["action"]
            and engine.job_id == ident
            and engine.stage == "execution"
            and engine.status == "unverified"
            and engine.error is None
            and engine.check_status not in ("failed", "invalid", "missing")
            and job["process"] == dict(engine.data, engine_status=engine.status, engine_error=None),
            "Wrong engine receipt or process projection",
        )
        data = job["data"]
        spec = data["field_spec"]
        require(
            data["backend"] == spec["backend"] == "lsprepost"
            and data["native_channel"] == "scl"
            and data["frame"] == spec["frame"] == FRAME
            and spec["transformations"] == []
            and spec["validity"] == validity_scope("alive")
            and spec["units"]["conversion"] == "none"
            and spec["averaging"] == "native field/layer definition; no additional averaging",
            "Unexpected native frame, unit conversion or averaging",
        )
        values, hashes = product._verified_export(
            folder, job, sample, snapshot, binary, version, state, scope["time"], layer, tensor.UNITS
        )
        require(
            item["sha256"]
            == {k: hashes[k] for k in ("native.csv", "results.csv", "commands.cfile", "extract.scl")},
            "Changed sample artifacts",
        )
        observed[layer] = values
        receipts[layer] = dict(job_id=ident, sha256=hashes)
    require(digest(path) == checksum, "Sample changed")
    receipt = dict(comparison_sha256=checksum, jobs=receipts, original_status=report["status"])
    return (ids, observed), receipt, report


def _check_report(report, comparisons):
    items = report["native"]
    for item in items:
        proof = comparisons[item["selector"]]
        require(
            all(item[k] == v for k, v in proof.items()), "Recorded candidates differ from original tensors"
        )
    try:
        mapping = tensor.resolve(items)
    except ValueError:
        require(report["status"] == "rejected" and "mapping" not in report, "Unexpected single-sample claim")
    else:
        require(report["status"] == "matched" and report["mapping"] == mapping, "Changed single-sample match")


def run(source, *, model, state, part_id, samples, binary, version):
    require(
        type(part_id) is int
        and 1 <= part_id <= 2_000_000_000
        and re.fullmatch(r"[0-9]+(?:\.[0-9]+){3}", version),
        "Expected an explicit Part ID and file version",
    )
    model, binary = model.absolute(), binary.resolve(strict=True)
    software = digest(binary)
    with confined(root_guard((model.parent,))):
        deck = KeywordDeck.load(model, max_references=1000)
    sources = {f.path: f.original_sha256 for f in deck.files.values()}
    plan = plan_family(source, guard=root_guard((source.absolute().parent,)))
    reject_adaptive_family(plan.source)
    snapshot = plan.capture()
    with reading_family(plan.source, snapshot=snapshot) as reader:
        db = reader.open(state_array_filter=["timesteps", "element_shell_is_alive", "element_shell_stress"])
        chosen, validity, scope, model_info = _scope(deck, db, state, part_id)
        del db
        scope["sources"] = {Path(row["path"]).name: row["sha256"] for row in snapshot.records}
        require(2 <= len(samples) <= len(chosen.ids), "Need 2..active independent sample directories")
        jobs = set()
        records = [
            _sample(root.absolute(), chosen, validity, scope, snapshot, binary, version, jobs)
            for root in samples
        ]
        result = reconcile(chosen, [sample for sample, _, _ in records])
        for (_, _, report), sample in zip(records, result["samples"], strict=True):
            _check_report(report, sample["comparisons"])
    require(
        all(digest(p) == h for p, h in sources.items()) and digest(binary) == software,
        "Deck or binary changed",
    )
    return dict(
        status="matched",
        **scope,
        **result,
        model=model_info,
        receipts=[r for _, r, _ in records],
        deck_sha256={p.relative_to(model.parent).as_posix(): h for p, h in sources.items()},
        family_sha256=family_sha256(snapshot.records),
        file_version=version,
        binary_sha256=software,
        state_index_base=1,
        point_index_base=1,
        time_units=tensor.UNITS,
        native_frame=FRAME,
        native_components=tensor.STRESS_KEYS,
        surfaces=SURFACES,
        live_user_ids=chosen.ids,
        excluded_user_ids=sorted(chosen.population.difference(chosen.ids)),
        native_executed=False,
        scope="One live Part and saved state only. No physical layer order, CMPFLG transform or PNG validation.",
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--state", type=int, required=True)
    parser.add_argument("--part-id", type=int, required=True)
    parser.add_argument("--binary", type=Path, required=True, help="Original LS-PrePost file, read only")
    parser.add_argument("--version", required=True)
    parser.add_argument("--sample", dest="samples", action="append", type=Path, required=True)
    try:
        report = run(**vars(parser.parse_args()))
    except (ValueError, KeyError, TypeError, OSError, IndexError) as exc:
        parser.error(str(exc))
    print(json.dumps(report, allow_nan=False, indent=2))


if __name__ == "__main__":
    main()
