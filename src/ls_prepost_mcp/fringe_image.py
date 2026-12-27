"""Read fixed LS-PrePost scalar fringe PNGs. Unrecognized layouts or glyphs fail.

Only 3300 x 2550 images with a known text mask and ten equal color bands
are supported. The PNG alone does not establish the version, state, scope,
or the value of an arbitrary element. Supply these through a separate run.
"""
from __future__ import annotations

import hashlib
import re
from decimal import Decimal
from pathlib import Path

import numpy as np
from PIL import Image

from .fringe_presentation import result_name
from .fringe_validation import require
from .native.fringe_layouts import fringe_layout

# SHA-256 prefixes over dimensions and packed ink masks. No glyph assets.
# The narrow 'm' and '3' are each split by an empty column.
_HEAD = dict(zip((
    "f3ad4b06ba630f2c 70b20a99cf0287ca 982964abfc94e528 06b1cb060b96fd2f "
    "c61531dcf22db611 14c226211c1b7ea2 fec6992ed06ca68a b397e3ae77edd2cf "
    "34634ca07a905367 d8ecdb6d233f9f3e e38052584a9363f3 aa992a43692fbbd6 cb9a2161ee749884 "
    "5c4748cda607d0be cfcfabc9e0379c59 04f60e3fca101314 4b9e0fd53865d122 "
    "9434b3ea61cafa41 6224887706fcc118 d25588fe7710af26 c3aa442b9cdcdf89 "
    "dfa6d94a68ae1c9d 174ef46a07b4da9f ead1bb7846882215 330c546d2150b63d "
    "d6bf1a018548dab6 fa6141522027e05d"
).split(), "#,.0123456789=MTaeil|ntx-od", strict=True))
_SCALE = dict(zip((
    "0d4b4e13e7a3da1a 75a558c2659ddef5 9d7e976ef19f16d2 5e39c31be5476f95 "
    "0c8d7d53299e88fc 34d944884a602a92 fd407b6d7c910ae7 cfba1fe46f383eb0 "
    "4f3131461bc1a04f 6929234d56b425b5 bf3a88ca52fd59af 6bcd325bbdc63e9b "
    "e446e27cfdc843b1 9f1564802de841ed"
).split(), "-.0123456789e+", strict=True))
_SMALL = dict(zip((
    "82dfb1410c34758f 35513f39e5947c22 52edf58fd9bcce5a 61112a00bb4d46f6 "
    "35c3d5a1423e69ae 22f0718290b34e20 5c19d6f75a3861c9 6ac7675c33ae2103 "
    "df231bd105b195f8 662c920e8a4a0b8c 3261dfc82d6d1c1f e84300c8eecebc09 "
    "eac8c855b748a94b bb4df5f9fbac51ce ef8834e9038e3d64"
).split(), "-.012!456789Le+", strict=True))
_RGB = (
    (255, 0, 0), (255, 113, 0), (255, 226, 0), (170, 255, 0), (56, 255, 0),
    (0, 255, 56), (0, 255, 170), (0, 226, 255), (0, 113, 255), (0, 0, 255),
)
_NODE_TITLES = {
    "disp_magnitude": "2159cc7e89ee1a73",
    "disp_x": "75e45dfbe09dd32c",
    "disp_y": "3782d78fc371a8c7",
    "disp_z": "2a5862a1483d578d",
    "velo_x": "4921dac0be2aaee5",
    "velo_y": "c0fe5855dbeaa957",
    "velo_z": "5ddfec2081925fd8",
}
_TITLE = {
    **_NODE_TITLES,
    "thickness": "6b9a8fa5c857b6ba",
    "von_mises": "51bd5f4b3760efc3",
    "stress_x": "0e3c524dfab18c63",
    "stress_y": "3b22553b4c2f4ec3",
    "stress_z": "0d315abe611e11fa",
    "stress_xy": "f071491629e80534",
    "stress_yz": "6e32f34059deb98f",
    "stress_zx": "eb2e537583760bfe",
    "pressure": "6317d60ad62ac7d2",
    "mean_stress": "331091ddf22353d7",
    "effective_plastic_strain": "1685ee4b9621d4d4",
}
_NUMBER = r"(-?\d+(?:\.\d+)?(?:e[+-]\d+)?)"


def _read(line: np.ndarray, table: dict[str, str]) -> str:
    bounds = np.flatnonzero(np.diff(np.r_[False, line.any(axis=0), False]))
    chars = []
    for left, right in bounds.reshape(-1, 2):
        cell = line[:, left:right]
        ink = np.flatnonzero(cell.any(axis=1))
        mask = cell[ink[0]:ink[-1]+1]
        if max(mask.shape) > 64:
            raise ValueError("Unexpected text overlap")
        key = hashlib.sha256(bytes(mask.shape) + np.packbits(mask).tobytes()).hexdigest()[:16]
        if key not in table:
            raise ValueError(f"Unrecognized glyph {key} at offset {left}")
        chars.append(table[key])
    return "".join(chars).replace("M|", "m").replace("L!", "3")


def _region_pixels(region: np.ndarray) -> int:
    """Exclude flat/gradient backgrounds and gray lines. This does not identify the model."""
    count = int(np.count_nonzero((region.min(axis=2) <= 12) & (region.max(axis=2) >= 64)))
    if count * 200 < region.shape[0] * region.shape[1]:
        raise ValueError("Less than 0.5% colored pixels in the central region")
    return count


def read_fringe(path: Path, quantity: str = "von_mises") -> dict:
    if quantity not in _TITLE:
        raise ValueError("Unknown fringe quantity")
    try:
        with Image.open(path, formats=("PNG",)) as image:
            if image.size != (3300, 2550) or image.mode not in ("RGB", "RGBA") or image.is_animated:
                raise ValueError("Unsupported PNG profile")
            pixels = np.asarray(image)
    except (OSError, Image.DecompressionBombError) as exc:
        raise ValueError("Unreadable PNG") from exc
    if pixels.shape[-1] == 4 and np.any(pixels[:, :, 3] != 255):
        raise ValueError("Transparency is not supported")
    rgb = pixels[:, :, :3]
    for height, start, table, digits in ((72, 169, _SCALE, 6), (60, 145, _SMALL, 5)):
        bar = rgb[start:start+10*height, 3185:3212]
        if np.all(bar == np.repeat(_RGB, height, axis=0)[:, None, :]):
            break
    else:
        raise ValueError("Expected 10 discrete color bands")
    for foreground in (0, 255):
        ink = (rgb[:910] == foreground).all(axis=2)
        title = np.packbits(ink[84:106, 30:730])
        if hashlib.sha256(title).hexdigest()[:16] == _TITLE[quantity]:
            break
    else:
        raise ValueError("Unexpected field title")
    # Central 60% in both directions excludes the title, axes, legend and numbers.
    region_pixels = _region_pixels(rgb[510:2040, 660:2640])
    result = {"quantity": quantity, "time_digits": digits, "ticks": [], "region_pixels": region_pixels}
    entity = "node" if quantity in _NODE_TITLES else "elem"
    for y, key in ((51, "time"), (117, "min"), (150, "max")):
        text = _read(ink[y:y+29, 30:730], _HEAD)
        pattern = "Time=" + _NUMBER if key == "time" else key + "=" + _NUMBER + f",at{entity}#" + r"([1-9]\d*)"
        match = re.fullmatch(pattern, text)
        if not match:
            raise ValueError(f"Unsupported {key} label {text!r}")
        result[key] = match[1]
        if key != "time":
            result[key + "_id"] = int(match[2])
    # Reserve the leading sign. Check even if all returned labels look positive.
    left = 2873 if height == 72 else 2931
    for step in range(11):
        y = start + step * height
        label = _read(ink[y-37:y+4, left:3145], table)
        if not re.fullmatch(r"-?\d\.\d{3}e[+-]\d{2}", label):
            raise ValueError(f"Unsupported legend label {label!r}")
        result["ticks"].append(label)
    return result


def compare(readback: dict, *, time: float, values: dict[int, float], quantity: str = "von_mises") -> list[str]:
    """Values must be finite, alive, unaveraged, and from the intended state and scope."""
    if quantity not in _TITLE or readback["quantity"] != quantity or readback["time_digits"] not in (5, 6):
        raise ValueError("Unsupported field or time precision")
    if any(type(k) is not int or k <= 0 for k in values):
        raise ValueError("Expected positive integer user IDs")
    actual = {k: Decimal(str(v)) for k, v in values.items()}
    t = Decimal(str(time))
    if not t.is_finite() or not actual or not all(x.is_finite() for x in actual.values()):
        raise ValueError("Invalid reference field")
    low, high = min(actual.values()), max(actual.values())
    if (low >= high or (quantity in ("von_mises", "disp_magnitude") and low < 0)
            or (quantity == "thickness" and low <= 0)):
        raise ValueError("Unsupported reference range")

    def matches(label: str, expected: Decimal, digits: int) -> bool:
        if expected.is_zero():
            return Decimal(label).is_zero()
        step = Decimal(1).scaleb(expected.adjusted() + 1 - digits)
        return abs(Decimal(label) - expected) <= step / 2

    errors = []
    for key, value in (("time", t), ("min", low), ("max", high)):
        if not matches(readback[key], value, readback["time_digits"] if key == "time" else 6):
            errors.append(key)
        if key != "time" and actual.get(readback[key + "_id"]) != value:
            errors.append(key + "_id")
    if len(readback["ticks"]) != 11:
        raise ValueError("Missing legend ticks")
    for i, label in enumerate(readback["ticks"]):
        if not matches(label, ((10 - i) * high + i * low) / 10, 4):
            errors.append(f"tick[{i}]")
    return errors


# SHA-256 prefixes of entire 40-by-21 RGB title cells including antialiasing.
# Public captures cover only these glyphs. Do not guess or discard unknown ink.
_ALPHABET = " 05BCPTabcdegijlnoprtuy"
_CELLS = (
    dict(zip((
        "fc230ce5ec811400 910ad837589c59e3 ec671b4f398aaa99 f104bae370bc7b49 2ce15c8b3bc82b38 "
        "91892b03da56e986 b9374f8866776900 4d26ca188b2584c6 3839899561008d38 c2b389a60a69cfd8 "
        "a82c60ac849b79af b09f00f05ca2ae54 4369f4b83e9f73a1 b833fbf9425d957d 85df624f5d52b22d "
        "2d30c6a6abb22df2 5621ad6958a27f70 dfb13a0fc56e6078 d3c9b37ea5a3c9e7 e3e0c85a340f438f "
        "721894f100b7816e 0b0477039ff650e2 b507d29b37a0145a"
    ).split(), _ALPHABET, strict=True)),
    dict(zip((
        "fc230ce5ec811400 ff0015acec0acffc a46ef973c68625cc b196fd54adea3661 9c43dc16f7447917 "
        "a2d4370ee04c4f5e ae99826649d6aabd ba34ce533b3aa2e1 410c35f9b70bb295 5c9b02bed020560b "
        "e0434186be43fef5 11bd76b1d857155a aac6f76f805ac7fd bdbbe3d5b99e67c4 bf3aa04e895140b6 "
        "1bd303e78291c7d4 70813f70e38cd3d9 dc08b6015b4a698b ed8adbd743185c14 eac89394b3ee1814 "
        "42f7b9a4930d5b96 df3d28e9b0102d95 77217b70600fc15c"
    ).split(), _ALPHABET, strict=True)),
    dict(zip((
        "ed9de4ae9b694c56 3b827e17a11d8f03 ae440f2d9164393c 81f28b3416a4d67c 9c22444a93864248 "
        "79feb8636b075029 7439ece51c29b96e d56543f6ec348d58 b2fcb274e611e897 586a0603014901e9 "
        "c57da43794df6f80 058c0cbc4d191009 d03db49b69296b9c 2fa5eb491de80144 6b6f8f50a3f4ef69 "
        "5a25a1a85cfa9077 0937d5f575657ba0 f4993e31cf08dcb2 1025034771615210 992cee198b9d5f7e "
        "2026134e28ea66c3 84128295b8574f57 cb95f359b59b5c54"
    ).split(), _ALPHABET, strict=True)),
)


def decode_title(rgb, file_version):
    profile = fringe_layout(file_version).glyph_table
    require(rgb.shape == (2550, 3300, 3) and rgb.dtype == np.uint8, "Unsupported RGB profile")
    margin = rgb[6:46, 19:40]
    require(_CELLS[profile].get(hashlib.sha256(margin.tobytes()).hexdigest()[:16]) == " "
            and np.array_equal(margin, rgb[6:46, 1552:1573]), "Unknown title background or overlap")
    box = rgb[6:46, 40:1552]
    if np.all(box == (252 if profile == 0 else 0)):
        return None
    text = []
    for cell in box.reshape(40, 72, 21, 3).transpose(1, 0, 2, 3):
        key = hashlib.sha256(cell.tobytes()).hexdigest()[:16]
        require(key in _CELLS[profile], f"Unknown model-title glyph at cell {len(text)+1}")
        text.append(_CELLS[profile][key])
    title = "".join(text).rstrip(" ")
    require(title, "Missing model title and placeholder")
    return title


def match_title(header, observed):
    primary, secondary = header.title, header.title2
    require(isinstance(primary, str) and isinstance(secondary, str)
            and primary.rstrip(" ") == secondary.rstrip(" "), "Inconsistent or truncated model titles")
    title = primary.rstrip(" ")
    require(len(title) <= 72 and all(x in _ALPHABET for x in title), "Unsupported source title")
    require((title and observed == title) or (not title and observed is None),
            "Image and D3plot model titles differ")
    return dict(status="named" if title else "empty_source_placeholder", source=title, observed=observed)


def verify_titles(header, png, file_version, quantity, state, family, scl, *, avg_opt=0):
    require(family in ("solid", "shell", "node") and type(state) is int and state > 0,
            "Invalid result family or state")
    require(type(avg_opt) is int and avg_opt in (0, 1), "Unknown SCL averaging option")
    name = result_name(quantity)
    call = f'SCLFringeDCToModel({family.upper()},{avg_opt},n,v,{state},"{name}");'
    require(scl.count("SCLFringeDCToModel(") == 1 and call in scl.splitlines(),
            "Wrong result caption, state or entity type")
    image = read_fringe(png, quantity)
    with Image.open(png, formats=("PNG",)) as raw:
        title = decode_title(np.asarray(raw)[:, :, :3], file_version)
    labels = match_title(header, title)
    labels.update(quantity=quantity, result_name=name,
                  result_label_kind="derived" if quantity == "mean_stress" else "native")
    return labels, image
