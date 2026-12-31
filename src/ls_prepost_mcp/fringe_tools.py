"""Q02 public contract for verified batch images. Discovery needs no renderer or reader SDK."""

import sys
from dataclasses import dataclass
from importlib import import_module
from importlib.metadata import version
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from pydantic import validate_call

from .core.contracts import Identifier, JobResult, Number, Text
from .core.validation import unit_label
from .fringe_presentation import NODE_CHANNELS, averaged_shell_zoom
from .native.fringe_layouts import fringe_layout
from .native.versions import dependency_supported, require_capability
from .units import Unit

if TYPE_CHECKING:
    from .domain.results.family import FamilyPlan


@dataclass(frozen=True)
class FringeRequest:
    path: Path
    family: str
    quantity: str
    units: str
    time_units: str
    state: int | None
    time: float | None
    part_id: int | None
    view: str
    averaging: str
    executable: Path
    file_version: str
    plan: "FamilyPlan"
    stored_point: int | Literal["auto"] | None = None
    layer: str | None = None
    zoom: float | None = None
    render_mode: str = "headless"


def _label(value, expected):
    if not value.isprintable():
        raise ValueError("Unit labels must be printable")
    label = unit_label(value)
    try:
        parsed = Unit.parse(label)
    except ValueError:
        return label  # Custom model labels are caller declarations only.
    if parsed.dimensions != Unit.parse(expected).dimensions:
        raise ValueError("Unit dimensions disagree with the declared field or time")
    return label


def _require_dependencies():
    try:
        if not dependency_supported("lasso-python", version("lasso-python")):
            raise ValueError("render_fringe requires lasso-python 2.0.4 (results extra)")
        import_module("lasso.dyna")
        import_module("PIL.Image")
    except ImportError as error:
        raise ValueError("render_fringe requires the results extra (lasso-python 2.0.4) and Pillow") from error


class FringeTools:
    @validate_call
    def render_fringe(
        self, path: Text, family: Literal["solid", "shell", "node"],
        quantity: Literal["von_mises", "stress_x", "stress_y", "stress_z", "stress_xy", "stress_yz",
                          "stress_zx", "pressure", "mean_stress", "effective_plastic_strain",
                          "disp_x", "disp_y", "disp_z", "disp_magnitude", "velo_x", "velo_y", "velo_z", "thickness"],
        units: Text, time_units: Text,
        state: Identifier | None = None, time: Number | None = None, part_id: Identifier | None = None,
        view: Literal["isometric", "right"] = "isometric", averaging: Literal["none", "minmax", "nodal"] | None = None,
        stored_point: Identifier | Literal["auto"] | None = None, layer: Literal["mid", "inner", "outer"] | None = None,
        zoom: Number | None = None,
        render_mode: Literal["headless", "private_desktop"] = "headless",
    ) -> dict:
        """Render a batch LS-PrePost field PNG and verify values, titles, extrema IDs and legend.
        Supply a local d3plot and exactly one 1-based state or in-range model time (nearest, earlier on ties).
        Optional part_id is a stored user ID. Solids require one stored point and no averaging. For shell stress
        or plastic strain give both the 1-based stored_point and native layer. For shell stress only, stored_point="auto"
        requires exactly one match to all six native stress components for the selected layer, state and live user IDs
        (2..99 stored points, 1..1000 live shells). No layer order is inferred. Shell MinMax (default) and nodal require a
        visible quadrilateral sheet in isometric view. Averaging uses the selected part only.
        Averaged shell parts default to zoom 1.2 and also support 1.0. Whole sheets require zoom 1.
        Nonaveraged isometric shell views default to zoom 1.
        For node displacement (x/y/z or magnitude) or velocity (x/y/z) specify a shell-only or solid-only part.
        For shell thickness specify a shell-only part. These channels require isometric view,
        no layer or stored_point and averaging none. These return an additional CSV and default to zoom 1.2.
        Node scope is the unique nodes of live elements. Displacements reference initial geometry.
        Thickness requires a state after the first, up to 1000 shells, and reports signed thinning from state 1.
        Legend labels must match raw alive values. A zero endpoint can use a slightly wider display range
        with the same tick labels. Units and time_units label stored values without conversion.
        The plastic strain channel depends on material. Requires the results extra, known title glyphs and
        fixed 4.10.0.1 through 4.13.0.1 headless layouts. On Windows, for 4.14.0.1 explicitly select
        render_mode="private_desktop". Uses built-in fringe codes for nodal fields, shell thickness,
        solid stress components, pressure and plastic strain. Other fields use DataCenter. A separate
        graphics process uses a temporary desktop without switching the display. Requires the verified
        1657 x 767 window layout. Solid views default to zoom 0.65 (right) or 1 (isometric).
        The whole shell at isometric zoom 1 requires a fully visible quadrilateral sheet.
        No fallback to the interactive desktop. Direct batch only. Returns JobResult/v1.
        """
        if (state is None) == (time is None):
            raise ValueError("Specify exactly one of state or time")
        if self._native_context.executor is not None:
            raise ValueError("render_fringe requires direct batch execution outside a GUI session")
        if zoom is not None and not 0.1 <= zoom <= 10:
            raise ValueError("Use a zoom factor from 0.1 to 10")
        node = quantity in NODE_CHANNELS
        if node != (family == "node") or (quantity == "thickness" and family != "shell"):
            raise ValueError("Quantity and entity family disagree")
        if node or quantity == "thickness":
            if part_id is None or view != "isometric" or averaging not in (None, "none"):
                raise ValueError("Select one part and unaveraged isometric view")
            if stored_point is not None or layer is not None:
                raise ValueError("Nodes and thickness have no layer or stored point")
            if quantity == "thickness" and state == 1:
                raise ValueError("Thickness change needs a state after the first")
            averaging = "none"
            zoom = 1.2 if zoom is None else zoom
        elif family == "solid":
            if stored_point is not None or layer is not None or averaging not in (None, "none"):
                raise ValueError("Solids require a single stored point and unaveraged values")
            averaging = "none"
            if render_mode == "private_desktop" and zoom is None:
                zoom = 0.65 if view == "right" else 1.0
        else:
            if stored_point is None or layer is None:
                raise ValueError("Shells require stored_point and layer")
            if stored_point == "auto" and quantity == "effective_plastic_strain":
                raise ValueError("Automatic stored_point is limited to shell stress fields")
            averaging = averaging or "minmax"
            if averaging != "none":
                if view != "isometric":
                    raise ValueError("Averaged shell display requires an isometric view")
                zoom = averaged_shell_zoom(part_id, zoom)
            if view == "isometric" and zoom is None:
                zoom = 1.0
        if quantity == "effective_plastic_strain" and units not in ("1", "dimensionless", "as_stored"):
            raise ValueError("Use 1, dimensionless or as_stored for the unscaled plastic strain channel")
        expected = "1" if quantity == "effective_plastic_strain" else "Pa"
        if node or quantity == "thickness":
            expected = "m/s" if NODE_CHANNELS.get(quantity) == "velocity" else "m"
        units, time_units = _label(units, expected), _label(time_units, "s")
        try:
            from .native_results import exceeds_staging_limit, input_family
            from .result_validity import reject_adaptive_family

            plan = self._result_plan(path)
            with self._guard():
                reject_adaptive_family(plan.source)
                if tuple(input_family(self.settings, plan.source, family=True)) != plan.paths:
                    raise ValueError("Reader and native d3plot family members differ")
                if exceeds_staging_limit(plan.paths):
                    raise ValueError("Native d3plot staging limit is 1000 files / 2 GiB")
            _require_dependencies()
            executable = self.settings.native_executable()
            profile = require_capability(executable, "batch")
            build = profile["file_version"]
            if profile["version_source"] != "file_version_resource":
                raise ValueError("An executable file version resource is required")
            if render_mode == "private_desktop":
                if sys.platform != "win32" or build != "4.14.0.1" or profile.get("resource_conflict"):
                    raise ValueError("Private desktop rendering requires an unambiguous Windows 4.14.0.1 installation")
            elif build == "4.14.0.1":
                raise ValueError('4.14.0.1 headless PNGs lack labels. Explicitly select render_mode="private_desktop"')
            else:
                fringe_layout(build)
        except (OSError, ValueError, ImportError) as error:
            return JobResult(operation="render_fringe", status="failed", stage="preparation",
                             error=dict(type=type(error).__name__, message=str(error).strip() or type(error).__name__),
                             ).model_dump(mode="json")

        from .fringe_render import render

        request = FringeRequest(plan.source, family, quantity, units, time_units, state, time, part_id,
                                view, averaging, executable, build, plan, stored_point, layer, zoom, render_mode)
        result = JobResult.model_validate(render(self, request))
        if result.operation != "render_fringe":
            raise ValueError("Renderer returned a result for another operation")
        return result.model_dump(mode="json")
