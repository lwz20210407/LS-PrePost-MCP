"""Exact model title cells for the LS-PrePost 4.14.0.1 Windows RGB layout.

The caller checks the profile and title margins. Decode independently of the
file header, then compare both input title fields with the observed text.
"""
import numpy as np

from .fringe_validation import require

# Additional whole 23 x 11 RGB cell digests from the public Bolted Connection
# Type b capture. The original 18 calibrated glyphs stay with the image profile.
_EXTRA = {
    "eedf801125facae7": "B",
    "3f873605a80c98d4": "C",
    "3d29c2ca3c6a73c9": "T",
    "10edc03d35eb258a": "b",
    "855e8b67a21d8f01": "y",
}
_ALPHABET = frozenset(" 05Pacdegijlnoprtu").union(_EXTRA.values())


def decode_cells(block, key, model):
    """Read all 72 cells. Neither an unrecognized cell nor trailing ink is padding."""
    require(isinstance(block, np.ndarray) and block.shape == (23, 792, 3)
            and block.dtype == np.uint8, "Unsupported window title cells")
    table = model | _EXTRA
    letters = []
    for i in range(72):
        token = table.get(key(block[:, 11 * i:11 * (i + 1)]))
        require(token is not None, f"Unrecognized window title glyph at column {i + 1}")
        letters.append(token)
    return "".join(letters).rstrip(" ") or None


def match_title(header, observed):
    """Only right-hand ASCII space padding is ignorable. Never accept a prefix."""
    primary, secondary = header.title, header.title2
    require(isinstance(primary, str) and isinstance(secondary, str)
            and primary.rstrip(" ") == secondary.rstrip(" "), "Inconsistent or truncated model titles")
    title = primary.rstrip(" ")
    require(len(title) <= 72 and set(title) <= _ALPHABET, "Unsupported source title")
    require((title and observed == title) or (not title and observed is None),
            "Image and D3plot model titles differ")
    return dict(status="named" if title else "empty_source_placeholder", source=title, observed=observed)
