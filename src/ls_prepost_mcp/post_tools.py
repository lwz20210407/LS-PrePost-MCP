"""Result tools shared by MCP and CLI; each export has a recorded, isolated job."""
import math
import re
from typing import Literal

from pydantic import StrictBool, StrictInt

from .core.contracts import Selector
from .curve_target_tools import CurveTargetTools
from .field_contracts import FieldSpec, ResultSelection, SamplingSpec
from .jobs import atomic_json, fingerprint, now
from .post_backend import (
    ascii_table,
    binout_tokens,
    field_domain,
    ids,
    result_ids,
    selected_database,
    write_csv,
)
from .result_validity import (
    ScalarStatistics,
    mask_from_database,
    mask_name,
    reject_adaptive_family,
    validity_scope,
)
from .stress import CONVENTIONS, NULLABLE, stress_metrics


class PostTools(CurveTargetTools):
    def inspect_result_validity(self, path: str, element_type: str, states: list[StrictInt],
                                element_ids: list[StrictInt] | None = None) -> dict:
        """Inspect recorded MDLOPT2 element presence/deletion using LASSO2.0.4. Positive material codes mean present; zero means deleted. Return per-state counts plus an ID/state-aligned Boolean NPZ artifact, not GUI Blank. Missing masks/adaptivity/unsupported domains reject. This does not classify material failure, rigidity or missing field records."""
        import numpy as np

        from .result_validity import load_physical_validity

        mask_name(element_type)
        ids(states, "states", 1000)
        if element_ids is not None:
            ids(element_ids, "element_ids")
        sources = self._result_family(path)
        def work(directory):
            mask = load_physical_validity(sources[0], states, element_type)
            requested = element_ids if element_ids is not None else mask.user_ids.tolist()
            if len(requested)*len(states) > 1000000:
                raise ValueError("Validity export exceeds one million state/entity pairs; narrow the request")
            indexes = mask.indices(requested)
            state_rows = [mask.state_rows[s] for s in states]
            data = dict(entity_ids=np.asarray(requested, dtype=np.int64), states=np.asarray(states, dtype=np.int64),
                        times=mask.times[state_rows], alive=mask.mask[np.ix_(state_rows, indexes)])
            output = directory / "physical-validity.npz"
            np.savez_compressed(output, **data)
            with np.load(output, allow_pickle=False) as saved:
                if any(not np.array_equal(saved[k], v) for k, v in data.items()):
                    raise ValueError("Saved physical-validity arrays changed")
            artifact = dict(**fingerprint(output), kind="npz", validated=True,
                            format="physical_element_validity_v1", shape=list(data["alive"].shape),
                            id_kind="user", states_base=1, normalized_alive_value=True)
            return mask.describe(requested, states), [artifact]
        return self._post_job("inspect_result_validity", dict(element_type=element_type, states=states,
                              element_ids=element_ids, units="dimensionless"), sources, work)

    def extract_native_binout_curve(self, path: str, branch: str, quantity: str, units: str,
                                    entity_id: int | None = None, session_id: str | None = None) -> dict:
        """Read nodout components, glstat energies or matsum energy/eroded-energy/mass/momentum/rigid-body-velocity through native SCLBinout and a staged single file. NODOUT/MATSUM require a stored branch entity_id. Explicit session_id uses the current owned visible GUI, with no reopen/extra process; otherwise retain batch route. Units are declarations; no implicit association with displayed model or physical sum/energy-balance inference."""
        from .native_results import native_binout
        executor = None
        if session_id is not None:
            from .gui_binout import binout_executor

            executor = binout_executor(self, session_id)
        result = native_binout(self.settings, self.jobs, self._binout_source(path), branch, quantity, entity_id, units, executor)
        if session_id is not None:
            self._session_manager().journal(session_id, dict(action='extract_native_binout_curve',
                parameters=dict(path=path,branch=branch,quantity=quantity,entity_id=entity_id,units=units),result=result))
        return result

    def native_postprocess_case(self, path: str, units: str) -> dict:
        """Native 4.13 acceptance workflow: all saved states, three sample entities/type, stress invariants, ASCII curves and PNG. Stages then removes source copies; preserves evidence."""
        from .native_batch import run_case
        if not isinstance(units, str) or not units.strip():
            raise ValueError("Explicit units required")
        return run_case(self.settings, self.jobs, self.settings.input_path(path), units, renderer=self.render_snapshot)

    def extract_native_fields(self, path: str, entity_type: str, entity_ids: list[StrictInt],
                               states: list[StrictInt], fields: list[str], integration_point: str, units: str,
                               validity_policy: str = "raw") -> dict:
        """Export native SCL fields. raw preserves stored rows; alive explicitly adds a LASSO physical-deletion mask, rejects missing/ambiguous masks and excludes deleted rows before statistics. Values remain LS-PrePost-derived, not reader-derived. Staged copies, explicit states/user IDs; no GUI Blank substitution."""
        from .native_results import native_fields
        return native_fields(self.settings, self.jobs, self.settings.input_path(path), entity_type,
                             entity_ids, states, fields, integration_point, units, validity_policy=validity_policy)

    def extract_native_stress(self, path: str, element_type: str, element_ids: list[StrictInt],
                               states: list[StrictInt], integration_point: str, units: str,
                               validity_policy: str = "raw") -> dict:
        """Native SCL tensors/Mises then derived invariants. validity_policy=alive uses an explicitly reported LASSO physical mask to exclude deleted entities before tensor math/statistics; raw retains legacy stored population. Missing mask is not treated as all alive. Not GUI visibility filtering."""
        from .native_results import STRESS_KEYS, native_fields
        if element_type == "node":
            raise ValueError("Stress requires element results")
        return native_fields(self.settings, self.jobs, self.settings.input_path(path), element_type,
                             element_ids, states, STRESS_KEYS + ["von_mises"], integration_point, units, derived=True,
                             validity_policy=validity_policy)

    def extract_native_ascii_curve(self, path: str, database: str, component: int, units: str,
                                   entity_id: int | None = None, side: StrictInt | None = None) -> dict:
        """Use native LS-PrePost ASCII/XYPlot to export GLSTAT or an explicit entity history.
        Component codes come from the native ASCII dialog; source is staged. RCFORC requires
        explicit side 0 (slave/SURFA) or 1 (master/SURFB); SECFORC uses a native Sec-ID label."""
        from .native_results import native_ascii
        return native_ascii(self.settings, self.jobs, self.settings.input_path(path), database, component, entity_id, units, side)

    def _post_job(self, action, parameters, sources, callback):
        from .domain.results.family import reading_family

        units = parameters.get("units", "")
        if not isinstance(units, str) or not units.strip() or len(units) > 100 or not units.isprintable():
            raise ValueError("Explicit unit-system label required")
        directory, manifest = self.jobs.create(action, parameters)
        result_family = action in {"inspect_result_validity", "extract_d3plot_field", "extract_d3plot_stress"}
        if not result_family:
            manifest["inputs"] = [fingerprint(p) for p in sources]
        try:
            if result_family:
                plan = self._result_plan(str(sources[0]))
                with self._guard(), reading_family(sources[0], guard=plan.guard) as reader:
                    manifest["inputs"] = list(reader.snapshot.records)
                    data, artifacts = callback(directory)
            else:
                data, artifacts = callback(directory)
                if [fingerprint(p) for p in sources] != manifest["inputs"]:
                    raise RuntimeError("Source changed during extraction")
            manifest.update(status="succeeded", data=data, artifacts=artifacts)
        except Exception as exc:
            manifest.update(status="failed", error={"type": type(exc).__name__, "message": str(exc)})
        manifest.update(finished_at=now(), job_directory=str(directory))
        atomic_json(directory / "job.json", manifest)
        return manifest

    def _result_source(self, path):
        from pathlib import Path

        from .domain.model import access

        candidate = Path(access.local_path_text(str(path))).expanduser()
        if not candidate.is_absolute():
            candidate = self.settings.workspace / candidate
        guard = access.root_guard((self.settings.workspace, *self.settings.allowed_roots))
        try:
            guard(candidate)
        except access.OutsideRoots as error:
            raise ValueError(str(error).replace("outside the allowed roots", "outside the configured allowed roots")) from error
        return self.settings.input_path(str(candidate))

    def _result_plan(self, path):
        from .domain.model import access
        from .domain.results.family import plan_family

        source = self._result_source(path)
        guard = access.root_guard((self.settings.workspace, *self.settings.allowed_roots))
        with self._guard():
            family = plan_family(source, guard)
            for candidate in family.paths:
                self.settings.input_path(str(candidate))
        return family

    def _result_family(self, path):
        family = self._result_plan(path)
        return list(family.paths)

    def compute_stress_invariants(self, stresses: list[list[float]], units: str,
                                  relative_tolerance: float = 1e-12) -> dict:
        """Six components xx,yy,zz,xy,yz,xz -> principals, Mises, triaxiality and two explicit Lode conventions. Hydrostatic ratios are null."""
        if not stresses or len(stresses) > 10000:
            raise ValueError("Provide 1..10000 stress tensors")
        if not isinstance(units, str) or not units.strip():
            raise ValueError("Explicit stress unit required")
        return {"units": units, "conventions": CONVENTIONS, "relative_tolerance": relative_tolerance,
                "results": [stress_metrics(s, relative_tolerance) for s in stresses]}

    def result_info(self, path: str, native_check: bool = False,
                    native_scope: Literal["time", "inventory"] = "time") -> dict:
        """Q01 JobResult/v1 overview of a d3plot: state count, every state time (1-based states, model time unit), LASSO variables, header and readable history-variable counts, parts, element families with deletions at the last state (null without deletion data), and the binout shards/databases and ASCII files beside it. Above 10000 times the full vectors move to a verified state-times.json artifact, with times=null and times_storage=artifact in the response. native_check=true explicitly opens the family in LS-PrePost and compares the full vectors before bounding the response.

        Add native_scope="inventory" with native_check=true for one direct native Python batch.
        Compare user ID sets, verified Part titles, final active elements, readable solid/shell history
        channels, stress and plastic strain at the named native selectors. Requires a single mesh with
        stored deletion flags, up to 200000 elements, 10000 Parts, 100000 states, 64 readable history
        channels per family and 500000 native scalar values. Unconfirmed Part identities stay partial.
        The LASSO variable list is separate from the subset compared in data.inventory.elements.
        """
        if native_scope == "inventory":
            if native_check is not True:
                raise ValueError("native_scope=inventory requires native_check=true")
            from .inventory_tools import full_inventory

            return full_inventory(self, path)
        if native_scope != "time":
            raise ValueError("native_scope must be time or inventory")
        from .result_overview import result_info
        return result_info(self, path, native_check)

    def extract_history(self, path: str, domain: Literal["node", "solid", "shell", "tshell", "beam", "part", "global"],
                        quantity: str, entity_ids: list[StrictInt] | None = None, *, units: str, time_units: str,
                        source_kind: Literal["d3plot", "binout"] = "d3plot", native_check: StrictBool = False,
                        stored_point: StrictInt | None = None, native_sampling: str = "mid",
                        selector: Selector | None = None) -> dict:
        """Q05: multiple node/solid/shell/tshell/beam/part or global histories, one verified CSV per entity.

        Explicit units/time_units label stored values; no unit conversion, filling or extra resampling.
        d3plot beam axial_force is a stored scalar, as stored; stored_point is not applicable.
        Its known units must have force/time dimensions; custom labels remain caller-declared/unverified.
        Beam axial_force native_check requires a verified 4.13 resource and explicit native_sampling='default';
        its binding-default ipt semantics remain unconfirmed (as stored), with at most 1000 states/1000 files/2GiB.
        Other beam versions/quantities and regex-metacharacter basenames fail before heavy reader IO.
        d3plot time order stays unchanged; the shared binout merger's time policy is reported.
        d3plot uses the shared LASSO history reader; binout explicitly supports Part (MATSUM) and
        global (GLSTAT), through the shared MPP merger. Global curves have entity_id=null.
        native_check independently compares SCL output (d3plot node/one-point element quantities,
        or a single-file binout Part/global database); unsupported comparisons fail explicitly.
        At most 100 entity curves and one million total samples; full samples stay in CSV artifacts.
        For d3plot entities you can replace entity_ids with a Selector matching domain. Membership
        is fixed at the chosen reference geometry or deformed state for the entire history.
        Physical membership filtering needs a deformed state and stored element deletion flags.
        Multiple shell/tshell points require explicit 1-based stored_point. Native sampling is an
        independent mid/inner/outer/numbered selector; no geometric equivalence is inferred.
        """
        from .history_tools import extract_history

        return extract_history(self, path, domain, quantity, entity_ids, units, time_units, source_kind, native_check,
                               stored_point, native_sampling, selector=selector)

    def inspect_result_fields(self, path: str, state: int = 1) -> dict:
        """Inventory LASSO fields at one 1-based state, stored axis sizes and bounded user-ID samples. Missing fields cannot be reconstructed."""
        from lasso.dyna import ArrayType

        from .domain.results.family import reading_family

        plan = self._result_plan(path)
        source = plan.source
        with self._guard(), reading_family(source, guard=plan.guard):
            db, _ = selected_database(source, [state], ArrayType.get_state_array_names())
            fields = []
            for key, value in db.arrays.items():
                try:
                    domain = field_domain(key)
                except ValueError:
                    continue
                entry = {"field": key, "domain": domain, "shape": list(value.shape),
                         "component_frame": "as_stored; no coordinate transformation"}
                try:
                    if domain != "global":
                        uids = result_ids(db.arrays, domain, value.shape[1])
                        entry.update(id_sample=[int(i) for i in uids[:50]], trailing_axis_sizes=list(value.shape[2:]))
                    else:
                        entry["trailing_axis_sizes"] = list(value.shape[1:])
                    entry["extractable"] = True
                except (ValueError, KeyError, IndexError) as exc:
                    entry.update(extractable=False, reason=str(exc))
                fields.append(entry)
            return {"backend": "lasso", "state": state, "time": float(db.arrays["timesteps"][0]), "fields": fields,
                    "selection": "slot indices are 1-based stored indices; no shell top/bottom or material-history meaning inferred"}

    def extract_d3plot_field(self, path: str, field: str, states: list[StrictInt], units: str,
                             entity_ids: list[StrictInt] | None = None,
                             component_indices: list[StrictInt] | None = None, validity_policy: str = "raw") -> dict:
        """Export a stored scalar slice. raw retains stored population; alive requires element MDLOPT2 deletion data and removes zero-coded entities before CSV/extrema. Positive material codes mean present, not only1. Explicit stored component/layer indices; no averaging or GUI visibility interpretation."""
        import numpy as np
        domain = field_domain(field)
        ids(states, "states", 10000)
        if domain != "global":
            ids(entity_ids, "entity_ids")
        elif entity_ids:
            raise ValueError("Global fields have no entity IDs")
        indices = component_indices or []
        if any(type(i) is not int or i < 1 for i in indices):
            raise ValueError("Component indices are 1-based")
        if len(states)*max(1, len(entity_ids or [])) > 1000000:
            raise ValueError("Requested export exceeds one million rows")
        spec = FieldSpec('lasso', (field,), units,
                         ResultSelection(domain, entity_ids if entity_ids is not None else [], states),
                         SamplingSpec.stored(indices), 'as_stored', 'none',
                         validity_scope(validity_policy),
                         ('state_coordinates_minus_reference_nodes',) if field == 'node_displacement' else ())
        states = list(spec.selection.states)
        entity_ids = list(spec.selection.entity_ids) if domain != 'global' else None
        indices = list(spec.sampling.value)
        sources = self._result_family(path)
        def work(directory):
            requested_fields = [field] + ([mask_name(domain)] if validity_policy == "alive" else [])
            if validity_policy == "alive":
                reject_adaptive_family(sources[0])
            db, mapping = selected_database(sources[0], states, requested_fields)
            mask = mask_from_database(db, mapping, domain) if validity_policy == "alive" else None
            values = np.asarray(db.arrays[field])
            if field == "node_displacement":
                from .results import lasso_vectors
                values = lasso_vectors(db.arrays, "displacement")
            offset = 1 if domain == "global" else 2
            trailing = values.shape[offset:]
            if len(indices) != len(trailing) or any(i > n for i, n in zip(indices, trailing)):
                raise ValueError(f"Provide one 1-based index per trailing axis {trailing}")
            lookup = {} if domain == "global" else {int(v): i for i, v in enumerate(result_ids(db.arrays, domain, values.shape[1]))}
            requested = entity_ids or [0]
            if domain != "global" and any(v not in lookup for v in requested):
                raise ValueError("User entity ID absent from this result field (possibly rigid/no result)")
            validity = mask.describe(requested, states) if mask else None
            stats = ScalarStatistics(["value"])
            def rows():
                for state in states:
                    for uid in requested:
                        if mask is not None and not mask.alive(state, uid):
                            continue
                        prefix = (mapping[state],) if domain == "global" else (mapping[state], lookup[uid])
                        value = float(values[prefix + tuple(i-1 for i in indices)])
                        stats.add(dict(state=state, entity_id=uid, value=value))
                        yield [state, float(db.arrays["timesteps"][mapping[state]]), uid, value]
            artifact = write_csv(directory / "field.csv", ["state", "time", "entity_id", "value"], rows(), allow_empty=mask is not None)
            if validity:
                if artifact["row_count"] != sum(r["alive_count"] for r in validity["states"]):
                    raise ValueError("Retained result rows do not match physical-mask counts")
                atomic_json(directory / "physical-validity.json", validity)
            return {"backend": "lasso", "field": field, "domain": domain, "state_index_base": 1,
                    "component_indices": indices, "stored_axis_sizes": list(trailing), "averaging": "none",
                    "frame": "as_stored", "history_meaning": "consult material manual; raw stored slot only",
                    "row_count": artifact["row_count"], "field_spec": spec.describe(),
                    "validity_policy": validity_policy, "validity": validity, "statistics": stats.output,
                    "physical_deletion_filter_applied": mask is not None,
                    "empty_reason": "all_requested_entities_deleted" if mask is not None and not artifact["row_count"] else None}, [artifact]
        return self._post_job("extract_d3plot_field", {"field": field, "states": states, "units": units,
                              "entity_ids": entity_ids, "component_indices": indices, "field_spec": spec.describe(),
                              "validity_policy": validity_policy}, sources, work)

    def extract_d3plot_stress(self, path: str, element_type: str, element_ids: list[StrictInt],
                              states: list[StrictInt], integration_point: StrictInt, units: str,
                              relative_tolerance: float = 1e-12, validity_policy: str = "raw") -> dict:
        """Export stored tensors/invariants at an explicit integration point. alive excludes physically deleted records before tensor math/statistics using ID-aligned MDLOPT2 material codes; missing masks fail. raw retains legacy population. No averaging/rotation or GUI visibility mask."""
        import numpy as np
        if element_type not in ("shell", "solid", "tshell"):
            raise ValueError("Stress tensor extraction supports shell, solid and tshell")
        ids(element_ids, "element_ids")
        ids(states, "states", 10000)
        ids([integration_point], "integration_point")
        if len(element_ids)*len(states) > 100000:
            raise ValueError("Stress export exceeds 100000 tensors")
        sources = self._result_family(path)
        field = "element_" + element_type + "_stress"
        spec = FieldSpec('lasso', (field,), units,
                         ResultSelection(element_type, element_ids, states),
                         SamplingSpec.stored([integration_point], stress=True),
                         'as_stored; no coordinate transformation', 'none',
                         validity_scope(validity_policy))
        element_ids, states = list(spec.selection.entity_ids), list(spec.selection.states)
        def work(directory):
            requested_fields = [field] + ([mask_name(element_type)] if validity_policy == "alive" else [])
            if validity_policy == "alive":
                reject_adaptive_family(sources[0])
            db, mapping = selected_database(sources[0], states, requested_fields)
            mask = mask_from_database(db, mapping, element_type) if validity_policy == "alive" else None
            values = np.asarray(db.arrays[field])
            if values.ndim != 4 or values.shape[-1] != 6 or integration_point > values.shape[2]:
                raise ValueError("Invalid stress tensor layout or integration point")
            lookup = {int(v): i for i, v in enumerate(result_ids(db.arrays, element_type, values.shape[1]))}
            if any(v not in lookup for v in element_ids):
                raise ValueError("Element has no stress record (absent or rigid)")
            names = list(stress_metrics([0]*6))
            undefined = 0
            validity = mask.describe(element_ids, states) if mask else None
            stats = ScalarStatistics(names)
            def rows():
                nonlocal undefined
                for state in states:
                    for uid in element_ids:
                        if mask is not None and not mask.alive(state, uid):
                            continue
                        metrics = stress_metrics(values[mapping[state], lookup[uid], integration_point-1], relative_tolerance)
                        undefined += not metrics["deviatoric_defined"]
                        stats.add(dict(state=state, entity_id=uid, **metrics))
                        yield [state, float(db.arrays["timesteps"][mapping[state]]), uid, integration_point,
                               *[metrics[n] for n in names]]
            artifact = write_csv(directory / "stress.csv", ["state", "time", "element_id", "integration_point", *names], rows(), NULLABLE,
                                 allow_empty=mask is not None)
            if validity:
                if artifact["row_count"] != sum(r["alive_count"] for r in validity["states"]):
                    raise ValueError("Retained stress rows do not match physical-mask counts")
                atomic_json(directory / "physical-validity.json", validity)
            return {"backend": "lasso", "conventions": CONVENTIONS, "frame": "as_stored; invariants require consistent orthonormal tensor frame",
                    "integration_point": integration_point, "stored_integration_points": int(values.shape[2]),
                    "averaging": "none", "undefined_ratio_rows": undefined, "relative_tolerance": relative_tolerance,
                    "deletion_policy": validity_scope(validity_policy), "validity_policy": validity_policy,
                    "validity": validity, "statistics": stats.output,
                    "physical_deletion_filter_applied": mask is not None,
                    "empty_reason": "all_requested_entities_deleted" if mask is not None and not artifact["row_count"] else None,
                    "row_count": artifact["row_count"], "field_spec": spec.describe()}, [artifact]
        return self._post_job("extract_d3plot_stress", {"element_type": element_type, "element_ids": element_ids,
                              "states": states, "integration_point": integration_point, "units": units, "field_spec": spec.describe(),
                              "validity_policy": validity_policy}, sources, work)

    def inspect_binout_variable(self, path: str, branch: str, variable: str) -> dict:
        """Inspect a nested binout variable's shape, time alignment and ID sample before extraction; single-file input."""
        import numpy as np

        from .results import open_binout
        parts = binout_tokens(branch)
        binout_tokens(variable)
        if "/" in variable or not variable:
            raise ValueError("Use a single variable name")
        source = self._binout_source(path)
        with open_binout(str(source)) as db:
            data = np.asarray(db.read(*parts, variable))
            info = {"backend": "lasso", "branch": branch, "variable": variable, "shape": list(data.shape)}
            for name in ("ids", "time"):
                try:
                    arr = np.asarray(db.read(*parts, name))
                    info[name + "_shape"] = list(arr.shape)
                    info[name + "_sample"] = arr.reshape(-1)[:50].tolist()
                except (KeyError, ValueError):
                    info[name + "_sample"] = None
            return info

    def extract_binout_table(self, path: str, branch: str, variables: list[str], units: str,
                             entity_ids: list[int] | None = None) -> dict:
        """Export multiple scalar or ID-aligned binout variables from one nested branch. No flattened-axis guessing; single-file input."""
        import numpy as np

        from .results import open_binout
        parts = binout_tokens(branch)
        if not variables or len(variables) > 100 or len(set(variables)) != len(variables):
            raise ValueError("Provide 1..100 unique variables")
        if any(not re.fullmatch(r"[A-Za-z0-9_]+", v) or v in ("time", "entity_id") for v in variables):
            raise ValueError("Invalid/reserved variable name")
        if entity_ids is not None:
            ids(entity_ids, "entity_ids")
        source = self._binout_source(path)
        def work(directory):
            with open_binout(str(source)) as db:
                times = np.asarray(db.read(*parts, "time"))
                if times.ndim != 1:
                    raise ValueError("Invalid binout time axis")
                arrays = [np.asarray(db.read(*parts, v)) for v in variables]
                expected = (len(times),)
                lookup = {}
                if entity_ids:
                    user_ids = np.asarray(db.read(*parts, "ids"))
                    if user_ids.ndim != 1 or len(set(map(int, user_ids))) != len(user_ids):
                        raise ValueError("Ambiguous binout IDs; use a more specific branch")
                    lookup = {int(v): i for i, v in enumerate(user_ids)}
                    if any(v not in lookup for v in entity_ids):
                        raise ValueError("Requested binout ID not found")
                    expected = (len(times), len(user_ids))
                if any(v.shape != expected for v in arrays):
                    raise ValueError("Variables must share explicit time/entity axes; inspect_binout_variable first")
                requested = entity_ids or [0]
                if len(times)*len(requested) > 1000000:
                    raise ValueError("Binout table exceeds one million rows")
                def rows():
                    for i, t in enumerate(times):
                        for uid in requested:
                            index = (i, lookup[uid]) if entity_ids else (i,)
                            yield [t, uid, *[v[index] for v in arrays]]
                artifact = write_csv(directory / "binout.csv", ["time", "entity_id", *variables], rows())
            return {"backend": "lasso", "row_count": artifact["row_count"], "variables": variables}, [artifact]
        return self._post_job("extract_binout_table", {"branch": branch, "variables": variables,
                              "entity_ids": entity_ids, "units": units}, [source], work)

    def extract_ascii_curve(self, path: str, time_column: int, value_column: int, units: str,
                             delimiter: str = "whitespace", skip_rows: int = 0) -> dict:
        """Read an explicit numeric ASCII/CSV curve, including Fortran D exponents. Not a parser for solver glstat/nodout/elout block files."""
        source = self.settings.input_path(path)
        def work(directory):
            rows = ascii_table(source, delimiter, skip_rows, [time_column, value_column])
            artifact = write_csv(directory / "curve.csv", ["time", "value"], rows)
            return {"backend": "numeric_ascii", "row_count": len(rows)}, [artifact]
        return self._post_job("extract_ascii_curve", {"time_column": time_column, "value_column": value_column,
                              "delimiter": delimiter, "skip_rows": skip_rows, "units": units}, [source], work)

    def process_curve(self, path: str, operation: str, units: str, time_column: int = 1,
                       value_column: int = 2, delimiter: str = "comma", skip_rows: int = 1) -> dict:
        """Differentiate (nonuniform spacing), trapezoid-integrate from zero, or summarize a numeric history curve. Requires strictly increasing finite time."""
        import numpy as np
        if operation not in ("differentiate", "integrate", "summary"):
            raise ValueError("Unsupported curve operation")
        source = self.settings.input_path(path)
        def work(directory):
            table = np.asarray(ascii_table(source, delimiter, skip_rows, [time_column, value_column]))
            t, v = table.T
            if len(t) < 2 or np.any(np.diff(t) <= 0):
                raise ValueError("Curve requires at least two strictly increasing times; split ID histories before processing")
            integral = np.concatenate(([0.0], np.cumsum(np.diff(t)*(v[:-1]+v[1:])/2)))
            summary = {"minimum": float(v.min()), "maximum": float(v.max()),
                       "time_at_minimum": float(t[v.argmin()]), "time_at_maximum": float(t[v.argmax()]),
                       "time_average": float(integral[-1]/(t[-1]-t[0])),
                       "integral": float(integral[-1]), "duration": float(t[-1]-t[0]),
                       "rms_time_weighted": math.sqrt(float(np.trapezoid(v*v, t)/(t[-1]-t[0])))}
            if not all(math.isfinite(v) for v in summary.values()):
                raise ValueError("Curve calculation overflow")
            output = np.gradient(v, t, edge_order=2 if len(t) > 2 else 1) if operation == "differentiate" else integral if operation == "integrate" else v
            artifact = write_csv(directory / "curve.csv", ["time", "value"], zip(t, output))
            return {"operation": operation, "summary": summary, "input_units": units,
                    "output_units": units + (" / time" if operation == "differentiate" else " * time" if operation == "integrate" else ""),
                    "method": "finite differences / trapezoidal quadrature; no filtering"}, [artifact]
        return self._post_job("process_curve", {"operation": operation, "units": units, "time_column": time_column,
                              "value_column": value_column, "delimiter": delimiter, "skip_rows": skip_rows}, [source], work)
