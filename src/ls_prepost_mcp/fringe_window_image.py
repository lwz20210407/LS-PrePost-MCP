"""Read the observed LS-PrePost 4.14 window PNG profile, independent of the native CSV.

This decodes labels and a legend. The caller must still check the source,
native job, values (fringe_image.compare), mesh projection and averaging.
A PNG cannot identify a desktop, numbered state or storage point on its own.
"""

from __future__ import annotations

import hashlib
import re

import numpy as np
from PIL import Image

from .fringe_image import _region_pixels
from .fringe_presentation import NODE_CHANNELS, WINDOW_FIELDS, result_name, window_field_id
from .fringe_validation import require
from .fringe_window_title import decode_cells, match_title

# SHA256 prefixes of complete observed RGB cells, including the background.
# The lowercase m extends one pixel into the next cell (A/E/I/# below).
# The 'node#' sign has no overlap. Keep its mask distinct until decoding.
_HEAD = dict(
    zip(
        (
            "23b08da305801e86 2905bfbde2a5a3f8 5ef7bef76ecaa10e 1a4d64a2e32d0e95 c37af0af6c5b4fc9 "
            "9b0d51d590d9ab1c 1359019684b72421 134710123989c04b 900d9797207ccb5e 32e2914d55406d56 "
            "dea6dcd1944c6b1e fab7731c8314b9b1 7dcd6d396777f4f8 9438fbd3a7a80013 a75795b34de932b4 "
            "013482df757476ef b8fef7b87cdc5f87 ca69b238840c2c98 2ec10926deda61b5 058279291e095ccb "
            "5056c9acdb0edfaf 9f30ed2a395d2f41 ab4ebdbcd3c5c30a b1eea4d75df39dba aa6604d2fd8b9d46 "
            "75fb295b64f24cb9 a6dacd84d9e66812 1ebb3aa2aa06ff43 4b4121e44911aa07 3cca1872f24110d2 "
            "397af700ecfccd3f aab29e05e38a3f30 594f65a556f779a6 bb9a752e15c7f195 16f909910d1e05d5 "
            "fcddd6e80014f6de 8fadaca72f0e75ec 17f4a7b513a0de3e 1b7ba6fdaa74343e 8a2be90b378247c6 "
            "f3b6cfcd6c8d5cea f2f824e77da5b91e 58bb8df8d11e592e 5f72047a5f9ef639 e24594eb1fee0d98 "
            "013c0ddf4954131e 46469c0b997e9db3 8a3d2ae057eba7f7 e578c8bcd4878a8d 867649fd709f825e "
            "0394716b8d5e531e f912131312c0a786 01dba427c81fd879"
        ).split(),
        " #,-.0123456789=CMTVaAeEfIilmnorstuxyzdpc@vhkZSPRDXY!",
        strict=True,
    )
)
_MODEL = dict(
    zip(
        (
            "e3fecc75fdf6bef9 744620119232e9c1 1cae2abf68837f33 cef508d07cef76ee 558fbdab203268ce "
            "cd05f8eda50ce445 489064f187810b2b 9102c8237705fbe5 78f7bb0d93afa2a8 2099a03b204eedb0 "
            "cc28c4de17cabcfb a95de2faad7833d3 a0618ab0b5261287 04a7a34ac8a02ec0 2ae5465db4f00001 "
            "e3d37206a65a9d25 175830315c27b812 73d7d7856e748ccc"
        ).split(),
        " 05Pacdegijlnoprtu",
        strict=True,
    )
)
_SCALE = dict(
    zip(
        (
            "87e6e207009f7d59 ab7d78a0081cbdd2 37e19ef9d6d53905 4f3162146ff84f67 857d1326400bc156 "
            "1452dc210fbe397e 9df99f283f90ff02 c934fe43e25f10d7 510a86808f350d85 79dacb72fdab7a90 "
            "f8a8e6a105a89377 7611553e6be7b030 cf5f32e9646e6e91 da7464f3093f4254 c41be9c5b100b25a"
        ).split(),
        " +-.0123456789e",
        strict=True,
    )
)
_CAPTIONS = {
    "von_mises": "183fe93035353200",
    "stress_x": "cb0f35f3228dadfd",
    "stress_y": "e3180255955c2e67",
    "stress_z": "4005ba61039fe0c9",
    "stress_xy": "6cfda219363e6c49",
    "stress_yz": "c22b8de2dd54ce2b",
    "stress_zx": "a152aa57e5b509f1",
    "pressure": "833ce15e19b4b3dd",
    "mean_stress": "4262bd14b9fefb42",
    "effective_plastic_strain": "eef1e3237951e88d",
    "disp_z": "dface40f3f0f4257",
    "disp_magnitude": "3386746a1aba7263",
    "velo_z": "148055a422d80184",
    "thickness": "4cb1057109f83f05",
}
# Native Fcomp captions include capitals, and can start at column 1338.
_BUILTIN_CAPTIONS = {
    "stress_x": "c46b79c3bf2000ef",
    "stress_y": "39a890e6c6eb9d83",
    "stress_z": "22f57a6b08d1d662",
    "stress_xy": "ea3fc7380ae5d23d",
    "stress_yz": "f733bb84f0e5c9da",
    "stress_zx": "bc4eee87fcac9e7b",
    "pressure": "d92ba07eff9c0118",
    "effective_plastic_strain": "df366d2c62584b1b",
    "disp_x": "a7bca8b350c146be",
    "disp_y": "99af910e69b696cc",
    "disp_z": "98905c76b8e32c15",
    "disp_magnitude": "06cda85d4f8bcfef",
    "velo_x": "5b368a7f29c305b8",
    "velo_y": "32c4c8cd8f3f09b1",
    "velo_z": "fda048363fd8b30a",
    "thickness": "9919c07bc7ac5035",
}
# Entire RGB bar, 10 bands, all 11 tick marks and margins. The two observed
# palettes differ at 4 colors (226/56 or 227/57). Reject hybrids.
_BARS = {
    "5bf1982f47b7472f93f3c503e12f180e314c6ad2ff7b7453fa9357fe4bfc9ba1",
    "657d92433d165de271fbb430d07afb4e35375d001ea81b648fc4dcc688b8645e",
}
_TICKS = (52, 81, 109, 137, 166, 194, 223, 251, 279, 308, 336)
_NUMBER = r"(-?(?:0|[1-9]\d*)(?:\.\d+)?(?:e[+-]\d{2})?)"


def _key(rgb):
    return hashlib.sha256(rgb.tobytes()).hexdigest()[:16]


def _line(block, width, table):
    letters = []
    for x in range(0, block.shape[1], width):
        token = table.get(_key(block[:, x : x + width]))
        require(token is not None, f"Unrecognized window glyph at column {x // width + 1}")
        if table is _HEAD:
            after_m = bool(letters and letters[-1] == "m")
            if token in "AEI#":
                require(after_m, "Unexpected glyph overlap")
                token = token.lower()
            elif after_m:
                raise ValueError("Missing glyph overlap")
            elif token == "@":
                token = "#"
            elif token == "!":
                token = "E"
        letters.append(token)
    return "".join(letters)


def _pixels(path):
    try:
        with Image.open(path, formats=("PNG",)) as raw:
            require(
                raw.mode == "RGB" and raw.size == (1657, 767) and not raw.is_animated,
                "Unsupported window PNG profile",
            )
            return np.asarray(raw)
    except (OSError, Image.DecompressionBombError) as exc:
        raise ValueError("Unreadable window PNG") from exc


def decode_title(rgb, file_version):
    require(
        file_version == "4.14.0.1" and rgb.shape == (767, 1657, 3) and rgb.dtype == np.uint8,
        "Unsupported window title profile",
    )
    require(
        np.all(rgb[:88, :19] == 255)
        and np.all(rgb[:24, 811:830] == 255)
        and np.all(rgb[23, :830] == 255)
        and np.all(rgb[24:88, 451:470] == 255),
        "Unexpected title margin or overlap",
    )
    return decode_cells(rgb[:23, 19:811], _key, _MODEL)


def _legend(rgb):
    require(
        hashlib.sha256(rgb[52:356, 1586:].tobytes()).hexdigest() in _BARS,
        "Unexpected window color bands or tick marks",
    )
    ticks = []
    y0 = 52
    for y in _TICKS:
        require(
            np.all(rgb[y0:y, 1380:1586] == 255)
            and np.all(rgb[y : y + 13, 1380:1465] == 255)
            and np.all(rgb[y : y + 13, 1575:1586] == 255),
            "Unexpected legend label margin",
        )
        # The first cell reserves a minus sign even when every other label is positive.
        label = _line(rgb[y : y + 13, 1465:1575], 11, _SCALE)
        require(re.fullmatch(r"[ -]\d\.\d{3}e[+-]\d{2}", label), "Malformed window legend")
        ticks.append(label.lstrip(" "))
        y0 = y + 13
    require(np.all(rgb[y0:356, 1380:1586] == 255), "Unexpected trailing legend label")
    palette = rgb[np.array(_TICKS[:-1]) + 13, 1600].tolist()
    return ticks, palette


def _check_frame(rgb):
    # The title's 72 cells and its margins are checked separately. A white
    # frame guards against edge clipping. It cannot establish full visibility.
    require(
        np.all(rgb[:, :12] == 255)
        and np.all(rgb[:, -12:] == 255)
        and np.all(rgb[-12:] == 255)
        and np.all(rgb[:12, 830:] == 255),
        "Unexpected ink at the window edge",
    )


def _read(rgb, quantity, *, builtin=None, mixed_solid_eps=False):
    captions = _CAPTIONS if builtin is None else _BUILTIN_CAPTIONS
    block = rgb[:52, 1380:] if builtin is None else rgb[:42, 1300:]
    require(
        isinstance(quantity, str) and quantity in captions and _key(block) == captions[quantity],
        "Unsupported or conflicting legend caption",
    )
    if builtin is not None:
        require(np.all(rgb[42:52, 1380:] == 255), "Unexpected ink below the field caption")
    if builtin is None and quantity == "effective_plastic_strain":
        require(_key(rgb[:42, 1300:]) == "b49ce7e3b4face00", "Clipped field caption")
    time, caption, low, high = (
        _line(rgb[y : y + 16, 19:451], 9, _HEAD).rstrip(" ") for y in (24, 40, 56, 72)
    )
    # In a mixed model, built-in 7 can label a shell reference surface even
    # for a verified SOLID table. Decode the two shifted rows, never skip a value.
    reference = low == "reference shell surface"
    if reference:
        require(mixed_solid_eps, "Unexpected shell reference in the window labels")
        low, high = high, _line(rgb[88:104, 19:451], 9, _HEAD).rstrip(" ")
        require(np.all(rgb[104:120, 19:451] == 255), "Unexpected extra window label")
    result = _header(quantity, time, caption, low, high, builtin=builtin)
    if reference:
        result["reference_surface_label"] = "reference shell surface"
    ticks, palette = _legend(rgb)
    _check_frame(rgb)
    result.update(ticks=ticks, palette=palette, region_pixels=_region_pixels(rgb[154:613, 332:1325]))
    return result


def _name(quantity, builtin):
    if builtin is None:
        return result_name(quantity)
    for (_, field), (code, name) in WINDOW_FIELDS.items():
        if type(builtin) is int and builtin == code and field == quantity:
            return name
    raise ValueError("Unsupported built-in window result")


def _header(quantity, time, caption, low, high, *, builtin=None):
    require(caption == "Contours of " + _name(quantity, builtin), "Unexpected window field title")
    result = dict(quantity=quantity, time_digits=6)
    entity = "node" if quantity in NODE_CHANNELS else "elem"
    for key, text in (("time", time), ("min", low), ("max", high)):
        pattern = "Time =" + _NUMBER if key == "time" else f" {key}=" + _NUMBER + rf", at {entity}# ([1-9]\d*)"
        match = re.fullmatch(pattern, text)
        require(match and format(float(match[1]), ".6g") == match[1], f"Invalid window {key} label")
        result[key] = match[1]
        if key != "time":
            result[key + "_id"] = int(match[2])
    return result


def read_fringe(path, quantity="von_mises", *, builtin=None):
    rgb = _pixels(path)
    decode_title(rgb, "4.14.0.1")
    return _read(rgb, quantity, builtin=builtin)


def verify_titles(header, png, file_version, quantity, state, family, scl, *, avg_opt=0, builtin=None):
    require(
        file_version == "4.14.0.1"
        and family in ("shell", "solid", "node")
        and type(state) is int
        and state > 0
        and type(avg_opt) is int
        and avg_opt == 0,
        "Unsupported window result scope",
    )
    require(
        isinstance(quantity, str) and isinstance(scl, str)
        and (quantity in _CAPTIONS if builtin is None else window_field_id(family, quantity) == builtin)
        and (family == "node") == (quantity in NODE_CHANNELS)
        and (quantity != "thickness" or family == "shell"),
        "Unsupported window result",
    )
    name = _name(quantity, builtin)
    if builtin is None:
        call = f'SCLFringeDCToModel({family.upper()},0,n,v,{state},"{name}");'
        require(
            scl.count("SCLFringeDCToModel(") == 1 and call in scl.splitlines(),
            "Wrong window result caption, state or entity type",
        )
    else:
        require(
            "SCLFringeDCToModel" not in scl
            and scl.count("SCLSwitchStateTo(") == 1
            and f"SCLSwitchStateTo({state});" in scl.splitlines()
            and f'SCLGetUserId(j,{family.upper()})' in scl
            and f'entity_id,part_id,{quantity}\\n"' in scl,
            "Built-in fringe and native table disagree",
        )
    rgb = _pixels(png)
    labels = match_title(header, decode_title(rgb, file_version))
    labels.update(quantity=quantity, result_name=name,
                  result_label_kind="derived" if quantity == "mean_stress" else "native")
    mixed_solid_eps = (
        family == "solid" and quantity == "effective_plastic_strain" and builtin == 7
        and getattr(header, "n_solids", 0) > 0 and getattr(header, "n_shells", 0) > 0
        and scl.count("SCLGetDataCenterFloatArray(") == 1
        and 'k=SCLGetDataCenterFloatArray("effective_plastic_strain",SOLID,0,&v);' in scl.splitlines()
    )
    return labels, _read(rgb, quantity, builtin=builtin, mixed_solid_eps=mixed_solid_eps)
