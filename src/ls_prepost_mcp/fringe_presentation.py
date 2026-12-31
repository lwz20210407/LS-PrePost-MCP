"""Native result captions and explicit rendering averages; no generated title suffixes."""
from .native import commands as nc

AVERAGES = {"none": "none", "nodal": "nodal", "minmax": "minmax"}

NODE_CHANNELS = {
    **{"disp_" + axis: "displacement" for axis in ("x", "y", "z", "magnitude")},
    **{"velo_" + axis: "velocity" for axis in "xyz"},
}

# LS-PrePost User's Guide 2027 R1, 10.4.4, fringe <id>. The actual
# Fcomp caption can differ from the DataCenter variable and list labels.
# Only the combinations observed with an unambiguous sampling rule belong here.
WINDOW_FIELDS = {
    ("solid", "stress_x"): (1, "X-stress"),
    ("solid", "stress_y"): (2, "Y-stress"),
    ("solid", "stress_z"): (3, "Z-stress"),
    ("solid", "stress_xy"): (4, "XY-stress"),
    ("solid", "stress_yz"): (5, "YZ-stress"),
    ("solid", "stress_zx"): (6, "ZX-stress"),
    ("solid", "effective_plastic_strain"): (7, "Effective Plastic Strain"),
    ("solid", "pressure"): (8, "Pressure"),
    ("node", "disp_x"): (17, "X-displacement"),
    ("node", "disp_y"): (18, "Y-displacement"),
    ("node", "disp_z"): (19, "Z-displacement"),
    ("node", "disp_magnitude"): (20, "Resultant Displacement"),
    ("node", "velo_x"): (21, "X-velocity"),
    ("node", "velo_y"): (22, "Y-velocity"),
    ("node", "velo_z"): (23, "Z-velocity"),
    ("shell", "thickness"): (67, "Shell Thickness"),
}


def window_field_id(family, quantity):
    return WINDOW_FIELDS.get((family, quantity), (None, None))[0]

# Observed in 4.13 Fcomp Stress/Ndv/Strain/Misc lists. Derived mean stress,
# geometric area/volume have plain quantity names, never invented native labels.
NAMES = {
    "von_mises": "Von Mises stress", "effective_plastic_strain": "effective plastic strain",
    "pressure": "pressure", "mean_stress": "mean stress",
    "disp_magnitude": "result displacement", "internal_energy_density": "internal energy density",
    "thickness": "shell thickness", "area": "area", "volume": "volume",
    "stress_1stprincipal": "1st-principal stress", "stress_2ndprincipal": "2nd-principal stress",
    "stress_3rdprincipal": "3rd-principal stress",
}
for component in ("x", "y", "z", "xy", "yz", "zx"):
    NAMES["stress_"+component] = component+"-stress"
    NAMES["strain_"+component] = component+"-strain"
for component in "xyz":
    NAMES["disp_"+component] = component+"-displacement"
    NAMES["velo_"+component] = component+"-velocity"
    NAMES["accel_"+component] = component+"-acceleration"
    NAMES["state_node_"+component] = component+"-coordinate"


def averaging_command(averaging):
    if not isinstance(averaging, str) or averaging not in AVERAGES:
        raise ValueError("averaging must be minmax, nodal or none")
    return nc.averaging(AVERAGES[averaging])


def result_name(field):
    try:
        return NAMES[field]
    except KeyError as exc:
        raise ValueError("No verified result name for field") from exc


def averaged_shell_zoom(part_id, zoom):
    """Camera presets checked by the independent shell projection."""
    if zoom is None:
        return 1.2 if part_id is not None else 1.0
    if type(zoom) not in (int, float) or (zoom != 1.0 and not (part_id is not None and zoom == 1.2)):
        raise ValueError("Use zoom 1, or zoom 1.2 for one shell part")
    return zoom
