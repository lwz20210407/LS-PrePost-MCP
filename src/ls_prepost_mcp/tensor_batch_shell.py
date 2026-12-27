"""Resolve Q03 shell points across the full live selection, independent of batch boundaries."""

import numpy as np

from . import tensor_batches as batches
from .domain.results import lasso_backend as lb
from .fringe_sampling import RTOL, Selection, match
from .fringe_validation import require
from .gui_fringe import LIMIT
from .native_results import STRESS_KEYS
from .post_backend import selected_database
from .result_validity import mask_from_database


def _selection(source, state, time, part):
    db, mapping = selected_database(source, [state], ["element_shell_is_alive", "element_shell_stress"])
    a = db.arrays
    ids = a["element_shell_ids"]
    if len(ids) <= batches.BATCH_SIZE:
        return None
    validity = mask_from_database(db, mapping, "shell")
    require(float(validity.times[0]) == time and len(ids) <= LIMIT and np.all(ids <= 2_000_000_000),
            "Invalid shell state or user ID registry")
    owner, parts = a["element_shell_part_indexes"], a.get("part_ids")
    require(owner.shape == ids.shape and owner.dtype.kind in "iu" and np.all(owner >= 0)
            and np.all(owner < 2_000_000_000)
            and (parts is None or parts.size == 0 or (parts.ndim == 1 and parts.dtype.kind in "iu"
                                                      and np.all(owner < len(parts)))),
            "Invalid stored shell ownership")
    status = a["element_shell_is_alive"][0]
    require(status.dtype.kind in "iuf" and np.all((status == 0) | (status == owner.astype(np.int64) + 1)),
            "Unexpected shell deletion codes")
    take = np.ones(len(ids), bool) if part is None else lb._part_elements(a, "shell", [part])
    live = take & validity.mask[0]
    if np.count_nonzero(live) <= batches.BATCH_SIZE:
        return None
    require(np.count_nonzero(live) <= batches.MAX_ROWS, "Native tensor comparison exceeds 100000 returned entities")
    stress = a["element_shell_stress"]
    require(stress.ndim == 4 and stress.shape[:2] == (1, len(ids)) and 2 <= stress.shape[2] <= 99
            and stress.shape[3] == 6 and stress.dtype.kind == "f", "Expected 2..99 six-component shell points")
    stored = stress[0, live]
    require(np.isfinite(stored).all(), "Nonfinite live shell stress")
    active = ids[live].tolist()
    chosen = Selection(active, set(ids[take].tolist()), stored, validity.describe(active, [state]))
    return ShellComparison(chosen, validity, state)


def _misses(stored, native, atol):
    diff = np.abs(stored - native[:, None, :])
    return (diff > atol + RTOL * np.abs(stored)).any(axis=2).sum(axis=0)


class ShellComparison:
    """Require every batch and the complete selection to identify the same unique point."""

    def __init__(self, chosen, validity, state):
        self.chosen = chosen
        self.validity = validity
        self.state = state
        self.native = np.empty((len(chosen.ids), 6), dtype=float)
        self.misses = np.zeros(chosen.stored.shape[1], dtype=np.int64)

    def subset(self, start, ids):
        return Selection(ids, set(ids), self.chosen.stored[start:start+len(ids)],
                         self.validity.describe(ids, [self.state]))

    def compare(self, start, native):
        require(np.isfinite(native).all(), "Nonfinite native tensor")
        self.native[start:start+len(native)] = native
        stored = self.chosen.stored[start:start+len(native)].astype(float)
        proof = match(stored, native)
        self.misses += proof["mismatched_entities"]
        require(np.any(self.misses == 0), "No common six-component shell point across native batches")
        return proof

    def finish(self, groups):
        # Require uniqueness under the original full-population tolerance and the tighter local checks.
        atol = 1e-6 * np.max(np.abs(self.native), axis=0)
        misses = np.zeros_like(self.misses)
        for group in groups:
            region = slice(group["first_row"]-1, group["last_row"])
            misses += _misses(self.chosen.stored[region].astype(float), self.native[region], atol)
        matches = (np.flatnonzero(misses == 0) + 1).tolist()
        require(len(matches) == 1 and self.misses[matches[0]-1] == 0,
                f"Expected exactly one six-component shell match across all batches, found {matches}")
        error = np.abs(self.chosen.stored[:, matches[0]-1] - self.native)
        return dict(point=matches[0], compared_points=len(misses), mismatched_entities=misses.tolist(),
                    rtol=RTOL, atol=atol.tolist(), max_absolute_error=float(error.max()),
                    atol_by_batch=[group["atol"] for group in groups])


def resolve(service, snapshot, manifest, state, time, part, layer):
    with service._guard():
        shell = _selection(snapshot.plan.source, state, time, part)
    if shell is None:
        return None
    chosen = shell.chosen
    progress = batches.run(service, snapshot, manifest, "shell", chosen.ids, state, time, layer,
                           "as_stored", shell=shell)
    shell.proof = shell.finish(progress["batches"])
    shell.proof.update(method="unique_six_component_match", native_layer=layer, components=list(STRESS_KEYS),
                       file_version=progress["file_version"], state=state, time=time, part_id=part,
                       units="as_stored", selection=progress["selection"], active=len(chosen.ids),
                       excluded=len(chosen.population) - len(chosen.ids), batch_count=progress["completed"],
                       job_ids=manifest["jobs"]["tensor_batches"])
    return shell
