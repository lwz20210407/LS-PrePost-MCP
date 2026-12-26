"""Observed fixed-layout capabilities keyed by the executable version resource."""

from collections import namedtuple

FringeLayout = namedtuple("FringeLayout", "glyph_table boundary_only")

# The glyph hashes and edge styles are independent. Identical fonts do not
# imply the same mesh edge rendering. Unknown resource versions cannot inherit.
LAYOUTS = {
    "4.10.0.1": FringeLayout(glyph_table=0, boundary_only=True),
    "4.11.0.1": FringeLayout(glyph_table=1, boundary_only=False),
    "4.12.0.1": FringeLayout(glyph_table=2, boundary_only=True),
    "4.13.0.1": FringeLayout(glyph_table=2, boundary_only=False),
}


def fringe_layout(file_version):
    if not isinstance(file_version, str) or file_version not in LAYOUTS:
        raise ValueError("Unsupported LS-PrePost file version for fixed-layout fringe capture profile")
    return LAYOUTS[file_version]
