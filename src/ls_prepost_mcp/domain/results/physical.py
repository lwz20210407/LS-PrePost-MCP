"""Physical result validity rules shared by full and state-filtered readers."""
import re
from pathlib import Path

import numpy as np


def reject_adaptive_family(path):
    path = Path(path)
    pattern = re.compile(re.escape(path.name) + r"[a-z]{2}(?:\d+)?", re.IGNORECASE)
    if any(p.is_file() and pattern.fullmatch(p.name) for p in path.parent.iterdir()):
        raise ValueError("Adaptive mesh families need explicit epoch/ID mapping; select and validate one mesh epoch separately")


def active_materials(codes: np.ndarray) -> np.ndarray:
    """MDLOPT2 stores a positive material code for present elements and zero for deleted ones."""
    if (codes.dtype.kind not in "biuf" or not np.isfinite(codes).all() or np.any(codes < 0)
            or (codes.dtype.kind == "f" and np.any(codes != np.floor(codes)))):
        raise ValueError("MDLOPT2 deletion table requires zero or positive integral material codes")
    return codes > 0
