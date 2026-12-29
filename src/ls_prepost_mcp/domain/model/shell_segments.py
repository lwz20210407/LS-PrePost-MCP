"""Build one Segment per selected Tri3 or Quad4, independent of coincident solids."""
from __future__ import annotations

import numpy as np

from . import geometry, selectors, sets, shell_propagation
from .fields import FieldError


def create(deck, chosen, edit, target):
    """Keep the Selector's EID order and the shell's first corner when reversing a face."""
    shell_propagation.validate_linear_shells(deck, "Shell segment creation")
    selected = selectors.resolve(deck, chosen)
    if not selected.size:
        raise FieldError("The selection is empty; no set created")
    eids, parts, conn = geometry.elements(deck, "*ELEMENT_SHELL", 4)
    shell_propagation._registry(eids, "shell")
    order = np.argsort(eids)
    indexes = order[np.searchsorted(eids, selected, sorter=order)]
    selectors._checked_parts(deck, np.unique(parts[indexes]))
    ids, xyz = geometry.nodes(deck)
    shell_propagation._registry(ids, "node")
    if not np.isfinite(xyz).all():
        raise FieldError("Nonfinite shell coordinate")
    faces, normals = shell_propagation.checked_faces(ids, xyz, conn[indexes])
    orientation = "shell winding"
    if "direction" in edit:
        angle = edit.get("angle", 30.0)
        unit = geometry._segment_unit(edit["direction"], angle)
        signed = normals @ unit
        minimum = np.cos(np.radians(angle))
        if np.any(np.abs(signed) <= 1.e-14) or np.any(np.abs(signed) + 1.e-14 < minimum):
            raise FieldError("Cannot orient all selected shells within the requested direction angle")
        geometry._flip_faces(faces, signed < 0)
        _, verified = shell_propagation.checked_faces(ids, xyz, faces)
        final = verified @ unit
        if np.any(final <= 0) or np.any(final + 1.e-14 < minimum):
            raise FieldError("Shell segment direction verification failed")
        orientation = "requested direction"
    sid, blocks = sets.create_set(deck, "segment", faces.tolist(), sid=edit.get("sid"),
                                  title=edit.get("title"), file=target)
    change = deck.changes[-1]
    change.description = f"created {blocks[0].name} sid={sid} with {len(faces)} shell faces in EID order: {orientation}"
    return change
