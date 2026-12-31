"""M3 pre-processing target tools on the raw-preserving keyword engine (I07), returning JobResult/v1.

model_info (P01), edit_keywords (P02/P03/P10), create_entities (P04-P06), mesh_ops (P08) and
check_model (P09) are thin wrappers over ``domain.model.operations``. Material / EOS / section /
hourglass / control cards are edit_keywords ops; run_recipe is the A08 recipe tool, not defined here.
Text edits use pure Python; save_model additionally verifies a fresh headless native reopen.
Edits are applied to the deck text, untouched bytes and the Include
structure are kept, and the result deck is written to the job directory, never over the input.
Selections may be ``core.contracts.Selector`` objects (``"selector"`` in an edit or target).
"""
from __future__ import annotations

import math
from collections.abc import Callable
from pathlib import Path
from typing import Annotated, Literal

from pydantic import AfterValidator, Field, StrictBool, StrictInt

from .core.contracts import Artifact, CheckResult, Identifier, JobResult, Selector
from .jobs import atomic_json

BACKEND = "keyword-engine"
CREATE_OPS = frozenset({"create_set", "add_boundary", "add_contact", "add_joint", "add_part", "set_part"})


def _jsonable(value: object) -> object:
    """Plain JSON values (numpy scalars and arrays, paths, non-finite floats as text)."""
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_jsonable(v) for v in value]
    if hasattr(value, "tolist"):
        return _jsonable(value.tolist())
    if isinstance(value, float) and not math.isfinite(value):
        return str(value)
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def _result(operation: str, status: str, data: dict, **fields: object) -> dict:
    return JobResult(operation=operation, status=status, backend=BACKEND, data=_jsonable(data), **fields).model_dump(
        mode="json")


def _unique_save_parts(ids: list[int]) -> list[int]:
    if len(set(ids)) != len(ids):
        raise ValueError("expected_part_ids requires unique positive integer IDs")
    return ids


# Also expose the constraints to FastMCP and the compact preview, which does not call save_model.
SaveCounts = Annotated[
    dict[Literal["nodes", "elements"], Annotated[StrictInt, Field(ge=0)]],
    Field(min_length=1),
]
SavePartIds = Annotated[
    list[Annotated[StrictInt, Field(ge=1)]],
    AfterValidator(_unique_save_parts),
    Field(json_schema_extra={"uniqueItems": True}),
]


class ModelTargetTools:
    """Mixed into Service: needs ``self.settings`` (input paths) and ``self.jobs`` (job directories)."""

    def query_entities(self, path: str, selector: Selector, source_kind: Literal["keyword", "d3plot"] = "keyword",
                       state: StrictInt | None = None, quantity: str | None = None, units: str | None = None,
                       stored_point: Identifier | None = None, keyword_model: str | None = None) -> dict:
        """G04: identify nodes, elements and Parts. Report coordinates, connectivity and available links.

        Keyword input uses the shared Include and parameter engine and reference coordinates.
        For d3plot, use IDs, confirmed Part filters and Boolean predicates. Spatial filters apply
        to node positions and solid, shell, thick-shell or beam centers, excluding Part entities.
        Beam endpoints are N1/N2. A deformed selector needs a 1-based state.
        For d3plot sets supply keyword_model explicitly. The complete reference mesh, ordered
        connectivity and stored Part IDs must match. Only set membership comes from the keyword.
        For scalar results give quantity, state and units. A 1-based stored_point on solid, shell or
        thick-shell quantities selects a stored slot, without inferring its physical integration
        point or shell surface. Unconfirmed Part and material IDs stay null with partial status.
        At most 1000 identified entities; coordinates/quantities stay as stored, no unit/frame transform.
        """
        from .entity_query import query_entities

        return query_entities(self, path, selector, source_kind, state, quantity, units, stored_point, keyword_model)

    def save_model(self, model: str, expected_counts: SaveCounts | None = None,
                   expected_part_ids: SavePartIds | None = None) -> dict:
        """P11: copy a keyword/Include tree into an owned job without reformatting, then reopen
        it in a fresh headless LS-PrePost and compare node/element counts and Part IDs. Expected
        values default to a native observation of the input; explicit counts/Part IDs must also
        match that input. Relative layout and untouched bytes remain unchanged. Absolute external
        Includes remain explicit read-only references, listed in external_unchanged. No input
        overwrite; failures expose observations/differences and no verified output artifacts."""
        from .model_save import save_model

        return save_model(self, model, expected_counts, expected_part_ids)

    def model_info(
        self,
        model: str,
        keyword: str | None = None,
        match: dict | None = None,
        fields: list[str] | None = None,
    ) -> dict:
        """P01/P02: inventory of a keyword deck with its Include tree (parts, materials, sections, sets,
        element counts, keyword counts, unread blocks), or read named fields of matching keyword cards
        (reporting both raw text and evaluated *PARAMETER values when keyword is given). Read-only; no LS-PrePost."""
        from .domain.model.operations import inspect_deck, read_fields

        source = self._input(model)
        if keyword is None:
            if match is not None or fields is not None:
                return _result(
                    "model_info",
                    "failed",
                    {"model": str(source), "read_only": True},
                    error={"type": "ValueError", "message": "match and fields require keyword"},
                )
            try:
                with self._guard():
                    data = inspect_deck(str(source))
            except (ValueError, KeyError, TypeError, OSError, RecursionError) as error:
                return _result("model_info", "failed", {"model": str(source)}, error=_error(error))
            return _result("model_info", "succeeded", data, scope="keyword deck and its includes")
        try:
            with self._guard():
                data = read_fields(str(source), keyword, match=match, fields=fields)
        except (ValueError, KeyError, TypeError, OSError, RecursionError) as error:
            return _result("model_info", "failed", {"model": str(source), "read_only": True}, error=_error(error))
        if data.get("errors"):
            first = data["errors"][0]
            return _result(
                "model_info",
                "failed",
                data,
                error={
                    "type": "FieldError",
                    "kind": first.get("kind", "parameter_error"),
                    "message": first.get("message", "Parameter resolution failed"),
                },
                scope="keyword deck and its includes",
            )
        return _result("model_info", "succeeded", data, scope="keyword deck and its includes")

    def check_model(self, model: str, thresholds: dict | None = None, coincident_tolerance: float | None = None,
                    include_mesh: bool = True, contact_geometry: dict | None = None,
                    native_contact: StrictBool = False, native_keyword_check: StrictBool = False,
                    native_include_snapshot: StrictBool = False) -> dict:
        """Check mesh quality and references (P09) or add native_contact=true for a read-only
        LS-PrePost Contact Check (P06). No automatic repair.

        Check includes, parameters, dangling/duplicate references, exact coincident nodes (or
        within positive coincident_tolerance), element quality against the given thresholds,
        coordinate round-off, free-format field widths and short prescribed-motion curves.
        Execution succeeds when the check ran; findings are reported as checks, not as a failure,
        and data.not_executed lists checks that were not executed (including native Keyword Check
        unless native_keyword_check=true is explicitly requested).
        Opt-in contact_geometry={} adds bounded keyword geometry candidates in model coordinates;
        options may lower hard limits or set tolerance. It requires include_mesh=True and does
        not verify native Contact Check or add objective defects. Incomplete requested geometry
        makes data.complete false, with its own optional coverage check; all_blocks_read retains
        keyword coverage semantics. Zero contacts is not_applicable/complete. None skips this estimate.

        P06: native_contact=true explicitly runs headless LS-PrePost Contact Check for one supported
        solid contact in a flat keyword file. Requires include_mesh. The contact card selects the
        bundled recipe and both sides. Read data.contact_check for the count, node IDs and depths in
        model units. A positive count fails the initial_penetrations check. Never repairs the model.

        P09 native: native_keyword_check=true explicitly runs headless LS-PrePost Keyword Check on a
        flat keyword file via the bundled keyword_check recipe and merges host/native audit summaries.
        Requires include_mesh and is mutually exclusive with native_contact. Read-only; fails closed.
        Also set native_include_snapshot=true to audit a plain ASCII INCLUDE assembly using one
        verified, expanded copy. One literal filename per card, no parameters, transforms, search paths,
        repeated files or alternate formats. data.assembly identifies all originals and the copy.
        Findings refer to the expanded model. This does not test native path lookup."""
        from .domain.model.operations import check_deck

        source = self._input(model)
        if native_include_snapshot is not False:
            from .automation.include_audit import run as audit_assembly

            if native_include_snapshot is not True or native_contact is not False:
                return _result("check_model", "failed", dict(read_only=True, complete=False, ok=False),
                               error=dict(type="ValueError", message="Expected native_include_snapshot=true without native_contact"))
            return audit_assembly(self, source, native_keyword_check, thresholds, coincident_tolerance,
                                  include_mesh, contact_geometry)
        if native_contact is not False and native_keyword_check is not False:
            return _result(
                "check_model",
                "failed",
                {"model": str(source), "read_only": True},
                error={"type": "ValueError", "message": "Choose native_contact or native_keyword_check, not both"},
            )
        if native_contact is not False:
            from .automation.native_contact_audit import run
            from .domain.model.quality import validate_thresholds

            try:
                limits = validate_thresholds(thresholds)
            except ValueError as error:
                return _result("check_model", "failed", {"model": str(source)}, error=_error(error))
            return run(self, source, native_contact, limits or None, coincident_tolerance, include_mesh, contact_geometry)
        if native_keyword_check is not False:
            from .automation.native_keyword_audit import run

            return run(self, source, native_keyword_check, thresholds, coincident_tolerance, include_mesh, contact_geometry)
        # Older callers send zero when skipping mesh analysis. Never pass zero into the proximity kernel.
        if include_mesh is False and type(coincident_tolerance) in (int, float) and coincident_tolerance == 0:
            coincident_tolerance = None
        try:
            with self._guard():
                report = check_deck(str(source), thresholds=thresholds, coincident_tol=coincident_tolerance,
                                    include_mesh=include_mesh, contact_geometry=contact_geometry)
        except (ValueError, KeyError, TypeError, OSError, RecursionError) as error:
            return _result("check_model", "failed",
                           {"model": str(source), "read_only": True, "complete": False, "ok": False},
                           error=_error(error))
        kinds = sorted({e["kind"] for e in report["errors"]})
        if not include_mesh:
            coincident_check = CheckResult(name="coincident_nodes", status="not_applicable", required=False)
        else:
            cn = report.get("quality", {}).get("coincident_nodes") or {}
            if cn.get("count") is None:
                cn_status = "missing"
            elif cn.get("count", 0) > 0:
                cn_status = "failed"
            else:
                cn_status = "passed"
            coincident_check = CheckResult(
                name="coincident_nodes",
                status=cn_status,
                required=False,
                source_path=("data", "quality", "coincident_nodes"),
            )
        limits_status = "not_applicable"
        if thresholds:
            incomplete = report["quality"]["quality_coverage"].get("thresholds_incomplete")
            limits_status = ("failed" if report["threshold_violations"] else
                             "missing" if report["thresholds_not_applied"] or incomplete else "passed")
        quality_status = "not_applicable"
        if include_mesh:
            quality_status = "passed" if report["quality"]["quality_coverage"]["complete"] else "missing"
        unused = report["references"]["unused"]
        unused_status = ("failed" if any(unused.values()) else
                         "missing" if unused.keys() & set(report["references"]["unverified_kinds"]) else "passed")
        objective = "failed" if report["errors"] else "passed"
        unresolved = any("ambiguous_only_count" in issue for issue in report["errors"])
        if unresolved and not any(issue.get("confirmed_count", 1) for issue in report["errors"]):
            objective = "missing"
        checks = [CheckResult(name="objective_defects", status=objective, required=False),
                  CheckResult(name="all_blocks_read", status="missing" if report["unchecked"] else "passed", required=False),
                  CheckResult(name="quality_coverage", status=quality_status, required=False),
                  CheckResult(name="caller_quality_limits", status=limits_status, required=False),
                  CheckResult(name="unused_definitions", status=unused_status, required=False,
                              source_path=("data", "references", "unused")),
                  coincident_check]
        checks += [CheckResult(name=f"defect:{kind}", status="failed", required=False) for kind in kinds]
        if unresolved:
            checks.append(CheckResult(name="part_cnrb_pid_binding", status="missing", required=False,
                                      source_path=("data", "references", "pid_conflicts")))
        if "contact_geometry" in report:
            checks.append(CheckResult(name="contact_geometry_coverage", required=False,
                                      status=report["contact_geometry"]["coverage"]["status"],
                                      source_path=("data", "contact_geometry", "coverage")))
        return _result("check_model", "succeeded", report, checks=checks, warnings=tuple(report["warnings"][:50]),
                       scope="keyword deck and its includes")

    def edit_keywords(self, model: str, edits: list[dict], allow_new_dangling: bool = False) -> dict:
        """P02/P03/P10: apply edits atomically and write the edited deck (Include structure kept) to the
        job directory. Ops: set, set_parameter, set_members, set_points, insert (card or text; creating
        *MAT_*, *EOS_* or *SECTION_* cards also requires an explicit printable unit system in units),
        delete, create_set, every create_entities / mesh_ops op, and card recipes: add_material,
        add_eos, add_section, add_hourglass (units required, no defaults filled in) and set_control
        (termination, timestep, d3plot, ascii, ...). Nothing is written when any edit fails or
        creates dangling references (unless allowed)."""
        return self._edit("edit_keywords", model, edits, None, allow_new_dangling)

    def create_entities(self, model: str, entities: list[dict]) -> dict:
        """Create sets, loads, contacts (add_contact), parts and joints on a keyword copy (P04-P06, P12).

        Use ids, select or selector for sets, add_boundary with a declared unit system for
        boundary conditions and loads, and add_part or set_part for parts.

        For example, create one contact with
        {"op":"add_contact","recipe":"automatic_surface_to_surface","a":{"part":2},
        "b":{"part_set":7},"params":{"fs":0.15}}.
        Side A (slave) and side B (master) are written in the supplied order. Use one of
        {"part":2}, {"part_set":7}, {"segment_set":8}, {"shell_set":9} or {"parts":[2,3]}
        per surface. Supply params.fs explicitly (0 is valid) except for tied contacts.
        automatic_surface_to_surface and eroding_surface_to_surface use two surfaces.
        For automatic_single_surface omit side B, omit segment_set and allow "all" as a.
        For automatic_nodes_to_surface use node_set, nodes, part, part_set or parts for a,
        and a surface for b. tied_surface_to_surface_offset uses two surfaces without friction.
        Pass the bare family in recipe. For a pinned contact: recipe with units and a full
        parameter schema, call find_recipe with the family and include_candidates=true.

        Node create_set also supports representation=generate with [begin,end] ranges,
        generate_increment with {begin,end,increment} rows, or add with child set_ids.
        These are mutually exclusive with materialized ids/select/selector; other set kinds stay lists.
        A segment set can use a reference node selector. Only assembly-exterior solid faces with
        every corner selected are retained.

        Joint: {"op": "add_joint", "kind": "revolute", "a": {"part": 1}, "b": {"part": 2},
        "origin": [0, 0, 0], "axis": [0, 1, 0]}. kind: spherical, revolute, cylindrical, planar,
        universal (second_axis), translational, locking, rotational_motor / translational_motor
        (motor = {"curve": {"points": [[t, v], ...]} or {"lcid": n}, "type": "velocity"}). A side is a
        rigid part {"part": pid}, an existing {"nodal_rigid_body": pid} or nodes of a deformable part
        ({"nodes": [...]}, {"select": {...}}, {"selector": {...}}), held by a new nodal rigid body.
        Optional: length, reference / third_point, jid, title, rps, damp, failure, local."""
        return self._edit("create_entities", model, entities, CREATE_OPS, False)

    def mesh_ops(self, model: str, operations: list[dict]) -> dict:
        """Edit mesh coordinates and connectivity (P08) or explicitly move one contact side using
        correct_contact (P06). Supply native_contact=true inside correct_contact for native checks.

        P08: transform / copy / array / offset / renumber / merge duplicate nodes / delete /
        reverse / unify normals / clean or quantize coordinates, on the deck text.

        P06: an isolated side A solid part can be moved with a single explicit operation
        {"op": "correct_contact", "part_id": 2, "translate": [0, 0, 0.6], "tolerance": 1e-8}.
        Supply the vector and coordinate tolerance in model units. Add native_contact=true inside
        the operation to run native Contact Check before and after. Preserves before.k and returns
        a separate candidate. Review initial_penetrations even if execution succeeded."""
        from .domain.model.operations import MESH_OPS

        if isinstance(operations, list) and any(
                isinstance(op, dict) and op.get("op") == "correct_contact" for op in operations):
            from .automation.contact_correction import correct

            if len(operations) != 1:
                raise ValueError("correct_contact must be the only operation")
            return correct(self, model, operations[0])
        return self._edit("mesh_ops", model, operations, MESH_OPS, False)

    def _input(self, model: str) -> Path:
        """The main deck: a UNC or device name is refused before anything resolves it."""
        from .domain.model.includes import is_network

        if is_network(_local(str(model))):
            raise ValueError(f"Network path {model!r} is not followed")
        return self.settings.input_path(model)

    def _guard(self) -> object:
        """Engine-level confinement for one tool call (see ``domain.model.access``)."""
        from .domain.model import access

        return access.confined(_include_check((self.settings.workspace, *self.settings.allowed_roots)))

    def _edit(self, operation: str, model: str, edits: list[dict], allowed: frozenset | None,
              allow_new_dangling: bool) -> dict:
        from .domain.model import preflight_includes
        from .domain.model.operations import edit_deck
        from .model_recipes import invalid_property_edit

        if not isinstance(edits, list) or not edits or not all(
                isinstance(e, dict) and isinstance(e.get("op"), str) and e["op"].strip() for e in edits):
            raise ValueError("Give a non-empty list of edits, each with a non-empty string 'op'")
        if allowed is not None:
            other = sorted({e["op"] for e in edits} - allowed)
            if other:
                raise ValueError(f"{operation} does not run {other}; allowed: {sorted(allowed)}")
        source = self._input(model)
        directory, manifest = self.jobs.create(operation, {"model": str(source), "edits": _jsonable(edits)})
        try:
            with self._guard():
                outcome = invalid_property_edit(edits)
                if outcome is None:
                    outcome = edit_deck(str(source), edits, output_dir=str(directory / "deck"),
                                        allow_new_dangling=allow_new_dangling,
                                        require_property_units=(operation == "edit_keywords"))
                if outcome["status"] == "succeeded" and outcome.get("written"):
                    outcome["reload_report"] = preflight_includes(outcome["save"]["main"])
        except (ValueError, KeyError, TypeError, OSError, RecursionError) as error:
            outcome = {"status": "failed", "error": f"{type(error).__name__}: {error}", "written": False}
        data = {k: outcome.get(k) for k in ("changes", "summaries", "diff", "diff_truncated", "new_dangling",
                                            "modified_files", "failed_edit", "applied_before_failure")
                if k in outcome}
        if outcome["status"] != "succeeded" or not outcome.get("written"):
            result = _result(operation, "failed", data, job_id=manifest["job_id"],
                             error={"message": str(outcome.get("error") or "nothing written"),
                                    "failed_edit": outcome.get("failed_edit")})
        else:
            save = outcome["save"]
            artifacts = []
            for item in save["files"]:
                path = Path(item["dest"])
                artifacts.append(Artifact(path=str(path), kind="keyword", sha256=item["sha256"],
                                          size_bytes=path.stat().st_size, verification="verified",
                                          metadata={"source": item["source"], "modified": item["modified"]}))
            checks = [CheckResult(name="edits_applied", status="passed"),
                      CheckResult(name="no_new_dangling_references",
                                  status="failed" if outcome["new_dangling"] else "passed",
                                  required=not allow_new_dangling),
                      CheckResult(name="saved_deck_reloads",
                                  status="passed" if outcome["reload_report"]["ok"] else "failed")]
            data["main"] = save["main"]
            if any(c.required and c.status in {"failed", "invalid", "missing"} for c in checks):
                artifacts = [a.model_copy(update={"verification": "unverified"}) for a in artifacts]
            result = _result(operation, "succeeded", data, job_id=manifest["job_id"], artifacts=tuple(artifacts),
                             checks=checks, warnings=tuple(dict.fromkeys(
                                 str(w) for w in [*outcome.get("warnings", []), *save["reload_warnings"]]))[:50],
                             scope="input deck unchanged; edited copy in the job directory")
        atomic_json(directory / "job.json", {**manifest, "status": result["status"], "result": result})
        return result




def _local(text: str) -> str:
    """Compatibility alias for the shared path spelling normalizer."""
    from .domain.model.access import local_path_text

    return local_path_text(text)


def _include_check(roots: tuple[Path, ...]) -> Callable[[Path], None]:
    """Compatibility alias; new callers use domain.model.access.root_guard."""
    from .domain.model.access import root_guard

    return root_guard(roots)


def _error(error: Exception) -> dict:
    return {"type": type(error).__name__, "message": str(error) or type(error).__name__}


__all__ = ["CREATE_OPS", "ModelTargetTools"]
