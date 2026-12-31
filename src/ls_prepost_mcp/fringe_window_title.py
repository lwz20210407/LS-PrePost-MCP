"""Exact model title cells for the LS-PrePost 4.14.0.1 Windows RGB layout.

The caller checks the profile and title margins. Decode independently of the
file header, then compare both input title fields with the observed text.
"""
from itertools import product

import numpy as np

from .fringe_validation import require

# The 4.14 profile already defines 18 characters. Complete the printable
# ASCII set with SHA-256 prefixes of isolated, native 23 x 11 RGB cells.
_EXTRA = dict(zip((
    "32e28ee1e797f712 242289b469e8b13e cdead857582462da da05f9d421ae563c 45265dcee3ff0bd1 "
    "7649a67e941bcca6 c10ca7add4110312 dc93d229be8ba83b de39bddda1968584 ca82db7c0ed48348 "
    "6ce2020e642c2409 f296be793f983d7d 1555c5c6b91403e8 a17c12955875ebcd 8ec408ac56ecf0d9 "
    "c3d6368a68eb77e8 b2b4dd56cc713cc2 13274a392d914443 35a6fd6dd17a1f2a 94b08771fd5601c4 "
    "93c286664d1668c9 92700d3b0c11a1ed b12b715377267952 7121c01d36d1d06e eb566c6d0565036f "
    "06c3ddd2114ad069 b6a1337875e584b5 74e0dd61ddf98124 02405181838154d3 5835a897b85f9468 "
    "75f52f6d6dfbdfdd eedf801125facae7 3f873605a80c98d4 cc999449acd0635d 61ccf520eb14db63 "
    "f24993db317871f9 5751009767283421 0d5428f451752cae 6f906220e7b1ea3d 88bb36595b2ad74f "
    "6699171b9f03e8d5 bb15a9eb3efb398f bbd78d9a92cbfbe7 209d171d826a255d 9caa4840d3c02a44 "
    "09ffd8ff11e87672 d5138183a532daac 7e4add0d670e2cc0 3d29c2ca3c6a73c9 5096e9533f8a1f62 "
    "673fc51af17344b3 ade43267445b2526 17d8d39f33558b47 cebf7dd0543cf5d9 3d7be73dd4a75568 "
    "3582bd79aa746cc4 06cb309ef22cb5e6 4290e1d5a485d9df b7e160e609f064de 94e4a9b7c263f669 "
    "4ec1b908fd576dd6 10edc03d35eb258a 5488c024f8ca5c01 8f04e8dc7b1d94d8 132ad2992b438421 "
    "c019bb048721c6e2 6c0fe0fc6e0da33f daf1fd6e10703805 9bdb57d5e569d8c3 8eca6e475c1a43a8 "
    "3acf06db9ea36ce3 855e8b67a21d8f01 649988b6b7a06dbe 1b5530c789873d73 390fcb8952f33b9e "
    "ec8dc69072afbeb0 9bf775e0e8e3c612"
).split(), '!"#$%&\'()*+,-./12346789:;<=>?@ABCDEFGHIJKLMNOQRSTUVWXYZ[\\]^_`bfhkmqsvwxyz{|}~', strict=True))
_ALPHABET = frozenset(map(chr, range(32, 127)))

# In this layout nine glyphs also paint one or two pixels in column zero
# of the next cell. These rows and observed grayscale levels come from
# isolated characters followed by spaces, then adjacent character pairs.
_OVERHANG = {
    "&": ((17, 219),),
    "@": ((10, 219), (11, 219)),
    "A": ((18, 219),),
    "M": ((6, 219), (18, 219)),
    "N": ((6, 219),),
    "R": ((18, 219),),
    "W": ((6, 144),),
    "m": ((18, 144),),
    "w": ((10, 144),),
}
_LEVELS = (0, 58, 102, 144, 182, 219, 255)
_BLENDED = {
    144: (0, 0, 0, 0, 58, 102, 144),
    219: (0, 0, 58, 102, 144, 182, 219),
}


def _letter(cell, previous, key, table):
    edges = _OVERHANG.get(previous)
    if not edges:
        return table.get(key(cell))

    # A saturated pixel can have more than one precursor. Require a unique
    # complete cell match. No pixels outside the measured overlap may change.
    candidates = []
    for row, gray in edges:
        r, g, b = cell[row, 0]
        if not r == g == b:
            return None
        candidates.append([x for x, y in zip(_LEVELS, _BLENDED[gray], strict=True) if y == r])
    isolated = cell.copy()
    letters = set()
    for values in product(*candidates):
        for (row, _), value in zip(edges, values, strict=True):
            isolated[row, 0] = value
        if (char := table.get(key(isolated))) is not None:
            letters.add(char)
    return letters.pop() if len(letters) == 1 else None


def decode_cells(block, key, model):
    """Read all 72 cells. Neither an unrecognized cell nor trailing ink is padding."""
    require(isinstance(block, np.ndarray) and block.shape == (23, 792, 3)
            and block.dtype == np.uint8, "Unsupported window title cells")
    table = model | _EXTRA
    letters = []
    for i in range(72):
        token = _letter(block[:, 11 * i:11 * (i + 1)], letters[-1] if letters else None, key, table)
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
